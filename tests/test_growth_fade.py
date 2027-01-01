"""Horizonte de 10 años: el crecimiento baja en línea recta hasta g (cifras sintéticas)."""

from datetime import UTC, datetime

import pytest

from dcf.company import Company, TerminalMethod, ValuationModel
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs
from dcf.model.fcff_cfo_projection import project_cash_flows
from dcf.model.fcff_cfo_ratios import compute_historical_ratios
from dcf.model.revenue_projection import RevenueSource
from dcf.model.terminal_methods import TerminalOptions
from dcf.reports.markdown import render_report
from dcf.valuation import fcfe, fcfe_fin, fcff, fcff_cfo, ffo
from dcf.valuation.run import AnyValuationResult
from dcf.valuation.scenarios import ScenarioConfig, ScenarioMode
from tests.test_fcfe_fin import bank  # noqa: F401
from tests.test_fcff import industrial  # noqa: F401
from tests.test_ffo import reit  # noqa: F401

NOW = datetime(2026, 12, 31, tzinfo=UTC)
COST = ScenarioConfig(frozenset({ScenarioMode.COST}), 0.01, 0.005)
GORDON = TerminalOptions(TerminalMethod.GORDON)


def test_bajada_lineal_hasta_g(company: Company) -> None:
    """Crecimiento mediano 10 %, g 2 %: +6..+10 = 8,4 %, 6,8 %, 5,2 %, 3,6 % y 2 %."""
    p = project_cash_flows(company, compute_historical_ratios(company), 10, terminal_growth=0.02)
    growth = [f.revenue_growth for f in p.flows]
    assert growth[2:] == pytest.approx([0.10] * 3 + [0.084, 0.068, 0.052, 0.036, 0.02], rel=1e-9)
    revenue = 1550.0 * 1.1**3 * 1.084 * 1.068 * 1.052 * 1.036 * 1.02
    assert p.flows[-1].revenue == pytest.approx(revenue, rel=1e-9)
    assert [f.revenue_source for f in p.flows[4:6]] == [
        RevenueSource.AVERAGE_GROWTH,
        RevenueSource.FADE,
    ]


@pytest.mark.parametrize("years", [2, 5])
def test_sin_bajada_hasta_cinco_anos(company: Company, years: int) -> None:
    ratios = compute_historical_ratios(company)
    assert (
        project_cash_flows(company, ratios, years, terminal_growth=0.02).flows
        == project_cash_flows(company, ratios, years).flows
    )


# Valora con el modelo indicado, 10 años y escenarios de coste.
def _value(
    model: ValuationModel,
    companies: dict[ValuationModel, Company],
    market: MarketInputs,
    growth: float = 0.02,
) -> AnyValuationResult:
    module = {
        ValuationModel.FCFF: fcff,
        ValuationModel.FCFF_CFO: fcff_cfo,
        ValuationModel.FCFE: fcfe,
        ValuationModel.FCFE_FIN: fcfe_fin,
        ValuationModel.FFO: ffo,
    }[model]
    result: AnyValuationResult = module.value_company(
        companies[model], market, Assumptions(growth), NOW, COST, None, GORDON
    )
    return result


@pytest.mark.parametrize("model", list(ValuationModel))
def test_sensibilidad_y_escenarios_recalculan_los_flujos(
    model: ValuationModel,
    company: Company,
    industrial: Company,  # noqa: F811
    bank: Company,  # noqa: F811
    reit: Company,  # noqa: F811
    market_inputs: MarketInputs,
) -> None:
    """Cada columna de g y cada escenario deben valer lo mismo que una valoración con ese g."""
    companies = {
        ValuationModel.FCFF: industrial,
        ValuationModel.FCFF_CFO: company,
        ValuationModel.FCFE: industrial,
        ValuationModel.FCFE_FIN: bank,
        ValuationModel.FFO: reit,
    }
    r = _value(model, companies, market_inputs)
    assert len(r.projections) == 10
    rate = round(r.discount_rate.value, 10)
    assert r.sensitivity.loc[rate, 0.02] == pytest.approx(r.value_per_share, rel=1e-6)
    low = _value(model, companies, market_inputs, 0.015)
    assert r.sensitivity.loc[rate, 0.015] == pytest.approx(low.value_per_share, rel=1e-6)
    neutral = r.scenarios[1]
    assert neutral.value_per_share == pytest.approx(r.value_per_share, rel=1e-9)
    bearish = r.scenarios[0]  # tasa + 1 punto, g 1,5 %
    assert bearish.value_per_share == pytest.approx(
        r.sensitivity.loc[round(rate + 0.01, 10), 0.015], rel=1e-6
    )


def test_informe_explica_la_bajada(company: Company, market_inputs: MarketInputs) -> None:
    r = fcff_cfo.value_company(company, market_inputs, Assumptions(0.02), NOW)
    md = render_report(company, r)
    assert "después baja en línea recta hasta g = **2,00 %** en el año +10" in md
    assert "Bajada a g" in md
