"""Modelo FFO (inmobiliarias patrimonialistas): FFO descontado a Ke, con el NAV al lado.

Funciones puras, sin I/O. Fórmulas en ``docs/metodologia.md`` §14.
Tasas en decimal (0.08 = 8 %), importes en EUR (``float``, sin redondeo interno).
"""

from __future__ import annotations

from datetime import datetime

import dcf
from dcf.company import Company
from dcf.model.assumptions import Assumptions
from dcf.model.checks import historical_flow_warnings
from dcf.model.cost_of_debt import CostOfDebtResult, compute_cost_of_debt
from dcf.model.cost_of_equity import MarketInputs, MarketRate
from dcf.model.default_risk import default_probability, expected_equity
from dcf.model.discount_rate import rate_warnings
from dcf.model.ffo_projection import FfoFlow, compute_ffo_ratios, project_ffo
from dcf.model.revenue_projection import EstimateCase
from dcf.model.terminal_methods import (
    TerminalBasis,
    TerminalOptions,
    terminal_function,
    terminal_value,
)
from dcf.valuation.discounting import require_positive_value, sensitivity_grid, value_per_share
from dcf.valuation.enterprise import TerminalFn
from dcf.valuation.equity import compute_equity_scenarios, discount_equity, resolve_cost_of_equity
from dcf.valuation.ffo_result import FfoProjectedYear, FfoValuationResult
from dcf.valuation.scenarios import ScenarioConfig


# Base del VT: FFO_N para Gordon, para el múltiplo P/FFO y, con ROE forzado, value driver.
def terminal_basis(last: FfoFlow, options: TerminalOptions) -> TerminalBasis:
    """Construye los datos del año N para el valor terminal.

    Args:
        last: Último año proyectado.
        options: Opciones del VT. El ROE del value driver solo puede ser forzado: el FFO
            crece con las rentas, sin reinversión, y no hay uno histórico comparable.

    Returns:
        Base del VT.
    """
    return TerminalBasis(
        last_flow=last.ffo,
        profit_last=last.ffo,
        profit_name="FFO",
        metric_last=last.ffo,
        metric_name="FFO",
        return_name="ROE",
        ronic=options.ronic,
    )


# Rating sintético para el impago; aviso en lugar de error porque el FFO no usa el Kd.
def _debt_cost(
    company: Company, market_inputs: MarketInputs
) -> tuple[CostOfDebtResult | None, tuple[str, ...]]:
    try:
        cost = compute_cost_of_debt(company, market_inputs, company.balance.total_debt or 0.0)
    except ValueError as exc:
        return None, (f"Sin ajuste por impago: {exc}",)
    return cost, cost.warnings


# Valoración FFO: FFO de partida → proyección a g → Ke → impago → por acción.
def value_company(
    company: Company,
    market_inputs: MarketInputs,
    assumptions: Assumptions,
    valuation_date: datetime,
    scenario_config: ScenarioConfig | None = None,
    rate_override: MarketRate | None = None,
    terminal: TerminalOptions | None = None,
) -> FfoValuationResult:
    """Valora una inmobiliaria con su FFO descontado a Ke.

    Args:
        company: Datos de la compañía en EUR, con ``property_data``.
        market_inputs: rf, PRM, beta y tabla de rating sintético.
        assumptions: g y horizonte.
        valuation_date: Momento de la valoración, en UTC.
        scenario_config: Modos de escenario; ``None`` = sin escenarios. El modo ``ventas`` no
            cambia nada: el FFO no usa las ventas de los analistas.
        rate_override: Ke forzado; el calculado pasa a informativo.
        terminal: Método de VT, múltiplo P/FFO, ROE y umbrales; ``None`` = el método de
            ``company.info.terminal_method``.

    Returns:
        Resultado completo y trazable.

    Raises:
        ValueError: Si algún dato o supuesto es inválido (ver cada paso).
    """
    options = terminal or TerminalOptions(company.info.terminal_method)
    ratios = compute_ffo_ratios(company)
    equity_cost, rate = resolve_cost_of_equity(company, market_inputs, rate_override)
    ke, rf, g = rate.value, market_inputs.risk_free_rate.value, assumptions.terminal_growth
    debt_cost, debt_warnings = _debt_cost(company, market_inputs)
    default = default_probability(debt_cost, company.balance.total_debt)
    shares = company.balance.diluted_shares

    def project(growth: float) -> tuple[FfoFlow, ...]:
        return project_ffo(
            ratios.base_ffo, company.last_fiscal_year, assumptions.projection_years, growth
        )

    def flows_for(
        _case: EstimateCase, growth: float
    ) -> tuple[list[float], tuple[str, ...], TerminalFn]:
        flows = project(growth)
        fn = terminal_function(options, terminal_basis(flows[-1], options), rf, "Ke")
        return [f.ffo for f in flows], (), fn

    def value_for(r: float, growth: float) -> float:
        flows, _, fn = flows_for(EstimateCase.AVERAGE, growth)
        equity = discount_equity(flows, r, growth, fn).total
        return value_per_share(expected_equity(equity, default), shares)

    projection = project(g)
    tv = terminal_value(options, terminal_basis(projection[-1], options), ke, g, rf, "Ke")
    flows, _, fn = flows_for(EstimateCase.AVERAGE, g)
    d = discount_equity(flows, ke, g, fn)
    require_positive_value(
        "Fondos propios", d.total, sum(d.present_values), d.terminal_value_present, "FFO"
    )
    return FfoValuationResult(
        ticker=company.info.ticker,
        source=company.info.source,
        data_date=company.info.data_date,
        valuation_date=valuation_date,
        code_version=dcf.__version__,
        assumptions=assumptions,
        ratios=ratios,
        cost_of_equity=equity_cost,
        discount_rate=rate,
        market_inputs=market_inputs,
        debt_cost=debt_cost,
        default_probability=default,
        projections=tuple(
            FfoProjectedYear(flow=f, discount_factor=factor, present_value=pv)
            for f, factor, pv in zip(projection, d.discount_factors, d.present_values, strict=True)
        ),
        terminal_value=d.terminal_value,
        terminal_value_present=d.terminal_value_present,
        equity_value=d.total,
        value_per_share=value_per_share(expected_equity(d.total, default), shares),
        sensitivity=sensitivity_grid(value_for, ke, g, rf),
        terminal=tv,
        scenarios=(
            compute_equity_scenarios(
                company,
                flows_for,
                ke,
                assumptions,
                scenario_config,
                max_growth_gap=options.thresholds.scenario_growth_gap,
                default_probability=default,
            )
            if scenario_config is not None
            else ()
        ),
        warnings=(
            rate_warnings(rate)
            + (() if equity_cost is None else equity_cost.warnings)
            + ratios.warnings
            + debt_warnings
        ),
        checks=historical_flow_warnings("FFO", ratios.ffo_by_year, options.thresholds)
        + tv.warnings,
    )
