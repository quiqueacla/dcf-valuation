"""Riesgo de impago y valores negativos, calculados a mano (cifras sintéticas)."""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

import pytest

from dcf.company import Company
from dcf.data.market_inputs import load_market_inputs
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs
from dcf.model.default_risk import expected_equity
from dcf.model.synthetic_rating import RatingBand, SyntheticRatingTable
from dcf.reports.markdown import render_report
from dcf.valuation import fcfe, fcff, fcff_cfo
from dcf.valuation.scenarios import ScenarioConfig, ScenarioMode
from tests.test_fcff import industrial  # noqa: F401

NOW = datetime(2026, 12, 31, tzinfo=UTC)
SCENARIOS = ScenarioConfig(frozenset({ScenarioMode.COST}), 0.005, 0.0)
SHIPPED = Path(__file__).parents[1] / "config" / "data" / "market_inputs.toml"


# Misma tabla de un solo tramo (mismo Kd), con o sin probabilidad de impago.
def _inputs(base: MarketInputs, probability: float | None) -> MarketInputs:
    table = SyntheticRatingTable((RatingBand(-1e5, "X", 0.01, probability),), "fixture", NOW)
    return dataclasses.replace(base, synthetic_rating=table)


@pytest.mark.parametrize(
    ("equity", "probability", "expected"),
    [(100.0, None, 100.0), (100.0, 0.2, 80.0), (-50.0, None, 0.0), (-50.0, 0.2, 0.0)],
)
def test_valor_esperado(equity: float, probability: float | None, expected: float) -> None:
    assert expected_equity(equity, probability) == pytest.approx(expected)


@pytest.mark.parametrize("model", [fcff, fcff_cfo, fcfe])
def test_impago_reduce_valor_escenarios_y_sensibilidad(
    industrial: Company,  # noqa: F811
    market_inputs: MarketInputs,
    model: ModuleType,
) -> None:
    """Con p = 20 %, todo vale el 80 %; los fondos propios se informan sin ajustar."""
    years = tuple(
        dataclasses.replace(h, operating_cash_flow=1.5 * h.net_income)
        for h in industrial.historicals
    )
    industrial = dataclasses.replace(industrial, historicals=years)
    assumptions = Assumptions(terminal_growth=0.02)
    base, risky = (
        model.value_company(industrial, _inputs(market_inputs, p), assumptions, NOW, SCENARIOS)
        for p in (None, 0.2)
    )
    assert risky.value_per_share == pytest.approx(0.8 * base.value_per_share)
    assert risky.equity_value == pytest.approx(base.equity_value)
    assert risky.default_probability == 0.2
    for a, b in zip(base.scenarios, risky.scenarios, strict=True):
        assert a.value_per_share is not None
        assert b.value_per_share == pytest.approx(0.8 * a.value_per_share)
    ratio = (risky.sensitivity / base.sensitivity).stack().dropna()
    assert len(ratio) > 0
    assert ratio.to_numpy() == pytest.approx(0.8)
    assert "1 − 20,00 %" in render_report(industrial, risky)
    assert "probabilidad de impago" not in render_report(industrial, base)


def test_deuda_no_cubierta_da_cero_con_aviso(
    industrial: Company,  # noqa: F811
    market_inputs: MarketInputs,
) -> None:
    """Más deuda que valor de empresa: 0 por acción, aviso y fondos propios negativos visibles."""
    assumptions = Assumptions(terminal_growth=0.02)
    balance = dataclasses.replace(industrial.balance, total_debt=1e6)
    company = dataclasses.replace(industrial, balance=balance)
    result = fcff.value_company(company, market_inputs, assumptions, NOW, SCENARIOS)
    assert result.equity_value < 0
    assert result.value_per_share == 0
    assert any("no cubre la deuda" in c for c in result.checks)
    assert (result.sensitivity.stack().dropna() == 0).all()
    assert "Fondos propios esperados" in render_report(company, result)


def test_sin_deuda_no_hay_ajuste(
    industrial: Company,  # noqa: F811
    market_inputs: MarketInputs,
) -> None:
    company = dataclasses.replace(
        industrial, balance=dataclasses.replace(industrial.balance, total_debt=0.0)
    )
    inputs = _inputs(market_inputs, 0.2)
    result = fcff.value_company(company, inputs, Assumptions(terminal_growth=0.02), NOW)
    assert result.default_probability is None


@pytest.mark.parametrize("values", [(0.1, None), (0.2, 0.1), (-0.1, 0.1), (0.1, 1.1)])
def test_probabilidades_no_validas(values: tuple[float | None, float | None]) -> None:
    bands = (RatingBand(3.0, "A", 0.01, values[0]), RatingBand(1.0, "B", 0.02, values[1]))
    with pytest.raises(ValueError, match="default_probability"):
        SyntheticRatingTable(bands, "x", NOW)


def test_tabla_del_repositorio() -> None:
    """Cifras de Altman publicadas por Damodaran; BB+ es el punto medio de BBB y BB."""
    table = load_market_inputs(SHIPPED).synthetic_rating
    assert table is not None
    p = {b.rating.split("/")[1]: b.default_probability for b in table.bands}
    assert (p["AAA"], p["BBB"], p["BB"], p["CCC"]) == (0.0007, 0.0754, 0.1963, 0.5902)
    assert p["BB+"] == pytest.approx((0.0754 + 0.1963) / 2, abs=1e-4)
