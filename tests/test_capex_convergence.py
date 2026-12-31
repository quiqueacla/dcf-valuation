"""El Capex converge al que financia el crecimiento terminal (cifras sintéticas a mano)."""

import dataclasses
from datetime import UTC, datetime

import pytest

from dcf.company import Company, TerminalMethod
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs, MarketRate
from dcf.model.fcff_projection import FcffRatios, compute_fcff_ratios, project_fcff
from dcf.model.terminal_methods import TerminalOptions
from dcf.reports.markdown import render_report
from dcf.valuation import fcfe, fcff
from dcf.valuation.scenarios import ScenarioConfig, ScenarioMode
from tests.test_fcff import industrial  # noqa: F401

NOW = datetime(2026, 12, 31, tzinfo=UTC)
G, RONIC = 0.02, 0.10
# NOPAT 15 % de ventas · g/RONIC 20 % = 3 %; + D&A 5 %; − ΔNWC = 10 % · (1 − 1/1,02).
STEADY = 0.03 + 0.05 - 0.10 * (1 - 1 / 1.02)
VALUE_DRIVER = TerminalOptions(TerminalMethod.VALUE_DRIVER)


def test_capex_en_linea_recta_hasta_el_estado_estable(industrial: Company) -> None:  # noqa: F811
    """8 % hasta +5; después, un quinto del camino cada año. FCFF_N = 12 % de las ventas."""
    p = project_fcff(industrial, compute_fcff_ratios(industrial), 10, terminal_growth=G, ronic=0.1)
    ratio = [f.capital_expenditure / f.revenue for f in p.flows]
    expected = [0.08] * 5 + [0.08 + (STEADY - 0.08) * k / 5 for k in range(1, 6)]
    assert ratio == pytest.approx(expected, rel=1e-9)
    assert p.flows[-1].fcff == pytest.approx(p.flows[-1].revenue * 0.15 * 0.8, rel=1e-9)
    assert p.capex_warnings == ()


@pytest.mark.parametrize(("years", "ronic"), [(5, RONIC), (10, None)])
def test_capex_constante_sin_bajada_o_sin_ronic(
    industrial: Company,  # noqa: F811
    years: int,
    ronic: float | None,
) -> None:
    ratios = compute_fcff_ratios(industrial)
    p = project_fcff(industrial, ratios, years, terminal_growth=G, ronic=ronic)
    ratio = [f.capital_expenditure / f.revenue for f in p.flows]
    assert ratio == pytest.approx([0.08] * years, rel=1e-9)


# Ratios del caso base con cambios.
def _ratios(company: Company, **changes: float) -> FcffRatios:
    return dataclasses.replace(compute_fcff_ratios(company), **changes)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("changes", "ronic", "last_ratio", "match"),
    [
        ({"average_capex_to_revenue": 0.30}, RONIC, STEADY, "pasa del 30.00%"),
        ({"average_ebit_margin": -0.05}, RONIC, 0.08, "se mantiene constante"),
        ({"average_nwc_to_revenue": 6.0}, RONIC, 0.0, "se limita a 0"),
        ({}, 0.01, STEADY + 0.27, "reinvertir más que todo el beneficio"),
    ],
)
def test_avisos(
    industrial: Company,  # noqa: F811
    changes: dict[str, float],
    ronic: float,
    last_ratio: float,
    match: str,
) -> None:
    p = project_fcff(industrial, _ratios(industrial, **changes), 10, terminal_growth=G, ronic=ronic)
    last = p.flows[-1]
    assert last.capital_expenditure / last.revenue == pytest.approx(last_ratio, abs=1e-12)
    assert any(match in w for w in p.capex_warnings)


# Caso base con fondos propios y caja: capital inicial 200 + 1.900 − 100 = 2.000.
def _with_capital(company: Company) -> Company:
    years = tuple(
        dataclasses.replace(h, stockholders_equity=1900.0, cash=100.0) for h in company.historicals
    )
    return dataclasses.replace(company, historicals=years)


def test_valoracion_coherente_en_todos_los_escenarios(
    industrial: Company,  # noqa: F811
    market_inputs: MarketInputs,
) -> None:
    """Con value driver, FCFF_N ya reinvierte g / RONIC: el g implícito es el g."""
    cost = ScenarioConfig(frozenset({ScenarioMode.COST}), 0.01, 0.005)
    company = _with_capital(industrial)
    r = fcff.value_company(company, market_inputs, Assumptions(G), NOW, cost, None, VALUE_DRIVER)
    assert r.terminal is not None
    assert r.terminal.implied_growth == pytest.approx(G, rel=1e-9)
    assert all(s.value_per_share is not None for s in r.scenarios)
    assert "| Capex / ventas | 8,00 %" in render_report(company, r)


def test_fcfe_usa_la_misma_reinversion(
    industrial: Company,  # noqa: F811
    market_inputs: MarketInputs,
) -> None:
    """Con ROIC converge a NOPAT · g / RONIC; sin él, Capex constante y aviso."""
    options = TerminalOptions(TerminalMethod.GORDON)
    r = fcfe.value_company(industrial, market_inputs, Assumptions(G), NOW, None, None, options)
    last = r.projections[-1].flow.operating
    assert last.capital_expenditure / last.revenue == pytest.approx(0.08, rel=1e-9)
    assert any("no hay ROIC histórico" in w for w in r.warnings)
    # ROIC = 220 · 0,75 / 2.000 = 8,25 %, por debajo del WACC: no se limita.
    company = _with_capital(industrial)
    rate = MarketRate(0.10, "prueba", NOW)
    r = fcfe.value_company(company, market_inputs, Assumptions(G), NOW, None, rate, options)
    flow = r.projections[-1].flow
    assert flow.reinvestment == pytest.approx(flow.operating.nopat * G / 0.0825, rel=1e-9)
