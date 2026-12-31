"""Rentabilidad libre de riesgo por moneda de los estados financieros (cifras sintéticas)."""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dcf.company import Company
from dcf.data.market_inputs import load_market_inputs
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs, MarketRate
from dcf.valuation.run import run_valuation

DATE = datetime(2026, 11, 18, tzinfo=UTC)
USD_RATE = MarketRate(0.05, "fixture rf USD", DATE)
BASE = """
[risk_free_rate]
value = 0.03
source = "fixture rf"
date = 2026-11-17

[market_risk_premium]
value = 0.05
source = "fixture prm"
date = 2026-11-01
"""


# Compañía sintética con los estados en otra moneda (importes ya en EUR).
def _in_currency(company: Company, currency: str) -> Company:
    info = dataclasses.replace(
        company.info, original_currency=currency, fx_rate_to_eur=0.9, fx_date=DATE
    )
    return dataclasses.replace(company, info=info)


# Fichero TOML con BASE y una sección extra.
def _file(tmp_path: Path, extra: str) -> Path:
    path = tmp_path / "market_inputs.toml"
    path.write_text(BASE + extra, encoding="utf-8")
    return path


def test_wacc_con_la_rf_de_la_moneda(company: Company, market_inputs: MarketInputs) -> None:
    """A mano: E = 1000, D = 200, β = 1,2, PRM = 5 %, Kd = 5 %, t = 25 %.

    EUR: Ke = 3 % + 6 % = 9 %;  WACC = 5/6 · 9 % + 1/6 · 5 % · 0,75 = 8,125 %.
    USD: Ke = 5 % + 6 % = 11 %; WACC = 5/6 · 11 % + 1/6 · 5 % · 0,75 = 9,79167 %.
    """
    market = dataclasses.replace(market_inputs, risk_free_rate_by_currency={"usd": USD_RATE})
    assumptions = Assumptions(terminal_growth=0.02, projection_years=5)
    eur = run_valuation(company, market, assumptions, DATE)
    usd = run_valuation(_in_currency(company, "USD"), market, assumptions, DATE)
    assert eur.discount_rate.value == pytest.approx(0.08125, abs=1e-9)
    assert usd.discount_rate.value == pytest.approx(0.0979166667, abs=1e-9)
    assert usd.market_inputs.risk_free_rate == USD_RATE
    assert usd.value_per_share < eur.value_per_share


def test_g_se_valida_con_la_rf_de_la_moneda(company: Company, market_inputs: MarketInputs) -> None:
    low = MarketRate(0.01, "fixture rf CHF", DATE)
    market = dataclasses.replace(market_inputs, risk_free_rate_by_currency={"chf": low})
    with pytest.raises(ValueError, match="menor que rf"):
        run_valuation(_in_currency(company, "CHF"), market, Assumptions(0.02, 5), DATE)


def test_error_si_falta_la_moneda(company: Company, market_inputs: MarketInputs) -> None:
    with pytest.raises(ValueError, match=r'risk_free_rate_by_currency\."USD"'):
        run_valuation(_in_currency(company, "USD"), market_inputs, Assumptions(0.02, 5), DATE)


def test_carga_rf_por_moneda(tmp_path: Path) -> None:
    section = (
        '\n[risk_free_rate_by_currency."USD"]\nvalue = 0.05\nsource = "x"\ndate = 2026-11-17\n'
    )
    market = load_market_inputs(_file(tmp_path, section))
    assert market.for_currency("usd").risk_free_rate.value == 0.05
    assert market.for_currency("EUR").risk_free_rate.value == 0.03


def test_el_euro_no_va_en_la_tabla_por_moneda(tmp_path: Path) -> None:
    section = (
        '\n[risk_free_rate_by_currency."EUR"]\nvalue = 0.05\nsource = "x"\ndate = 2026-11-17\n'
    )
    with pytest.raises(ValueError, match="va en"):
        load_market_inputs(_file(tmp_path, section))
