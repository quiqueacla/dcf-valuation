"""Tipo legal de respaldo cuando ningún ejercicio da un tipo efectivo válido (metodología §2)."""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dcf.company import Company, ValuationModel
from dcf.data.market_inputs import load_market_inputs
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import BetaMode, BetaSettings, MarketInputs, MarketRate
from dcf.model.tax import tax_rates
from dcf.model.wacc import compute_wacc
from dcf.reports.markdown import render_report
from dcf.valuation.run import run_valuation
from tests.test_market_inputs import VALID

NOW = datetime(2026, 11, 18, tzinfo=UTC)
LEGAL = MarketRate(0.25, "fixture legal", NOW)


@pytest.fixture
def losses(company: Company) -> Company:
    """BAI negativo todos los años, con EBIT positivo y los datos del modelo fcff."""
    return dataclasses.replace(
        company,
        debt_cost_data=tuple(
            dataclasses.replace(d, pretax_income=-50.0, tax_provision=-5.0)
            for d in company.debt_cost_data
        ),
        historicals=tuple(
            dataclasses.replace(
                h,
                depreciation_amortization=40.0,
                receivables=100.0,
                inventory=50.0,
                payables=80.0,
                stockholders_equity=800.0,
                cash=100.0,
            )
            for h in company.historicals
        ),
    )


@pytest.fixture
def with_legal(market_inputs: MarketInputs) -> MarketInputs:
    return dataclasses.replace(market_inputs, statutory_tax_rate_by_country={"spain": LEGAL})


def test_usa_el_tipo_legal_sin_anos_validos(losses: Company) -> None:
    t = tax_rates(losses.debt_cost_data, "el t del WACC", LEGAL)
    assert t.median == 0.25 and t.by_year == {}
    assert len(t.warnings) == 5
    assert "tipo legal del país, 25.00% (fixture legal, 2026-11-18)" in t.warnings[-1]


def test_con_un_ano_valido_no_se_usa(company: Company) -> None:
    debt = [dataclasses.replace(d, pretax_income=-1.0) for d in company.debt_cost_data]
    debt[0] = dataclasses.replace(debt[0], pretax_income=100.0, tax_provision=40.0)
    t = tax_rates(debt, "el t del WACC", LEGAL)
    assert t.median == pytest.approx(0.40) and len(t.warnings) == 3


def test_sin_tipo_legal_da_error_con_la_seccion(losses: Company) -> None:
    with pytest.raises(ValueError, match=r"\[statutory_tax_rate"):
        tax_rates(losses.debt_cost_data, "el t del WACC")


def test_wacc_de_referencia_con_tipo_legal(losses: Company, with_legal: MarketInputs) -> None:
    """A mano: E 1.000, D 200; Ke 3 % + 1,2 · 5 % = 9 %; Kd 5 %; t 25 %."""
    w = compute_wacc(losses, with_legal)
    assert w.wacc == pytest.approx(1000 / 1200 * 0.09 + 200 / 1200 * 0.05 * 0.75, rel=1e-9)


def test_beta_reapalancada_con_tipo_legal(losses: Company, with_legal: MarketInputs) -> None:
    """A mano: βu 0,8 · (1 + 0,75 · 200 / 1.000) = 0,92."""
    company = dataclasses.replace(
        losses, info=dataclasses.replace(losses.info, industry_key="steel")
    )
    inputs = dataclasses.replace(
        with_legal,
        beta=BetaSettings(mode=BetaMode.BOTTOM_UP),
        sector_beta_by_key={"steel": MarketRate(0.8, "fixture", NOW)},
    )
    assert compute_wacc(company, inputs).beta == pytest.approx(0.92, rel=1e-9)


@pytest.mark.parametrize(
    ("model", "label"),
    [(ValuationModel.FCFF, "t legal"), (ValuationModel.FCFE, "t (tipo legal del país)")],
)
def test_valoracion_e_informe(
    losses: Company, with_legal: MarketInputs, model: ValuationModel, label: str
) -> None:
    company = dataclasses.replace(
        losses, info=dataclasses.replace(losses.info, valuation_model=model)
    )
    result = run_valuation(company, with_legal, Assumptions(0.02), NOW)
    assert result.value_per_share > 0
    report = render_report(company, result)
    assert label in report and "tipo legal del país, 25.00%" in report


def test_fcff_cfo_sigue_sin_poder_valorar(losses: Company, with_legal: MarketInputs) -> None:
    """Su conversión FCFF / Net Income necesita un tipo efectivo de algún ejercicio."""
    with pytest.raises(ValueError, match="FCFF / Net Income"):
        run_valuation(losses, with_legal, Assumptions(0.02), NOW)


def _load(tmp_path: Path, value: str) -> MarketInputs:
    path = tmp_path / "m.toml"
    section = f'\n[statutory_tax_rate."Spain"]\nvalue = {value}\nsource = "x"\ndate = 2026-01-05\n'
    path.write_text(VALID + section, encoding="utf-8")
    return load_market_inputs(path)


def test_carga_por_pais(tmp_path: Path) -> None:
    rate = _load(tmp_path, "0.25").statutory_tax_rate_for("SPAIN")
    assert rate is not None and rate.value == 0.25


@pytest.mark.parametrize("value", ["25", "-0.1"])
def test_valor_fuera_de_rango_da_error(tmp_path: Path, value: str) -> None:
    with pytest.raises(ValueError, match="statutory_tax_rate"):
        _load(tmp_path, value)


def test_fichero_del_repositorio() -> None:
    """Damodaran, ctryprem.html, enero de 2026."""
    inputs = load_market_inputs(Path(__file__).parents[1] / "config/data/market_inputs.toml")
    for country, expected in (("Spain", 0.25), ("Germany", 0.2993), ("United States", 0.25)):
        rate = inputs.statutory_tax_rate_for(country)
        assert rate is not None and rate.value == expected
    known = set(inputs.country_risk_premium_by_country)
    assert set(inputs.statutory_tax_rate_by_country) <= known
