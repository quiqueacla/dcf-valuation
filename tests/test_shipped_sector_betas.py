"""Tabla de betas sectoriales que trae el repositorio (config/data/market_inputs.toml)."""

import re
from pathlib import Path

import pytest
from yfinance import const

from dcf.company import ValuationModel
from dcf.data.company_types import classify_company, load_company_type_rules
from dcf.data.market_inputs import load_market_inputs
from dcf.model.cost_of_equity import MarketInputs, MarketRate
from tests.test_market_inputs import VALID

ROOT = Path(__file__).resolve().parents[1]
MIN_COMPANIES = 10


@pytest.fixture(scope="module")
def inputs() -> MarketInputs:
    return load_market_inputs(ROOT / "config/data/market_inputs.toml")


@pytest.fixture(scope="module", params=["EE. UU.", "Europa"])
def betas(request: pytest.FixtureRequest, inputs: MarketInputs) -> dict[str, MarketRate]:
    us = request.param == "EE. UU."
    table = inputs.sector_beta_by_key if us else inputs.european_sector_beta_by_key
    assert all(request.param in beta.source for beta in table.values())
    return dict(table)


def test_las_claves_existen_en_yahoo(betas: dict[str, MarketRate]) -> None:
    """Una clave mal escrita no daría error: la empresa usaría la beta de Yahoo."""
    names = {i for group in const.SECTOR_INDUSTY_MAPPING_LC.values() for i in group}
    known = {re.sub("[—&]", "-", name) for name in names}
    assert betas and set(betas) <= known


def test_financieras_apalancadas_e_industriales_desapalancadas(
    betas: dict[str, MarketRate],
) -> None:
    """Las que se valoran con fcfe_fin no se reapalancan: su beta debe ser la apalancada."""
    rules = load_company_type_rules(ROOT / "config/company_types.toml")
    for key, beta in betas.items():
        model = rules.model_for(classify_company(None, key, rules))
        financial = model is ValuationModel.FCFE_FIN
        assert ("beta apalancada" in beta.source) == financial, key


def test_muestra_minima_y_valores_de_la_fuente(betas: dict[str, MarketRate]) -> None:
    for key, beta in betas.items():
        found = re.search(r"(\d+) empresas$", beta.source)
        assert found is not None and int(found[1]) >= MIN_COMPANIES, key


@pytest.mark.parametrize(
    ("country", "industry", "expected"),
    [
        ("Spain", "engineering-construction", 0.7981),
        ("spain", "banks-diversified", 1.0761),
        ("United States", "engineering-construction", 1.14),
        (None, "banks-diversified", 0.76),
        ("Germany", "tobacco", None),  # 5 empresas en Europa: no se toma la de EE. UU.
        ("United States", "tobacco", 0.69),
    ],
)
def test_la_tabla_depende_del_pais(
    inputs: MarketInputs, country: str | None, industry: str, expected: float | None
) -> None:
    """Valores de Damodaran, Betas.html y betaEurope.xls, enero de 2026."""
    found = inputs.sector_beta_for(industry, None, country)
    assert (found[1].value if found else None) == expected


def test_los_paises_europeos_tienen_prima_pais(inputs: MarketInputs) -> None:
    """Un nombre mal escrito haría usar la tabla de EE. UU. sin avisar."""
    without_premium = {"gibraltar", "monaco", "andorra", "guernsey", "jersey"}
    names = inputs.european_countries - without_premium
    assert len(names) == 34 and names <= set(inputs.country_risk_premium_by_country)


def test_tabla_europea_sin_paises_da_error(tmp_path: Path) -> None:
    path = tmp_path / "m.toml"
    path.write_text(
        VALID + '\n[sector_beta_europe."steel"]\nvalue = 0.9\nsource = "x"\ndate = 2026-01-05\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=r"\[europe\]"):
        load_market_inputs(path)
