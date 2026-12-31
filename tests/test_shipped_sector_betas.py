"""Tabla de betas sectoriales que trae el repositorio (config/data/market_inputs.toml)."""

import re
from pathlib import Path

import pytest
from yfinance import const

from dcf.company import ValuationModel
from dcf.data.company_types import classify_company, load_company_type_rules
from dcf.data.market_inputs import load_market_inputs
from dcf.model.cost_of_equity import MarketRate

ROOT = Path(__file__).resolve().parents[1]
MIN_COMPANIES = 10


@pytest.fixture(scope="module")
def betas() -> dict[str, MarketRate]:
    inputs = load_market_inputs(ROOT / "config/data/market_inputs.toml")
    return dict(inputs.sector_beta_by_key)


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
    # Damodaran, Betas.html, enero de 2026.
    assert betas["information-technology-services"].value == 0.96
    assert betas["banks-regional"].value == 0.40
    assert "engineering-construction" not in betas and "oil-gas-integrated" not in betas
