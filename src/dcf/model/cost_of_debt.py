"""Coste de la deuda (Kd) antes de impuestos, común a los FCFF y al FCFE. Puro, sin I/O.

Kd = rf + impago del Estado + diferencial del rating sintético; sin tabla de ratings, la
media histórica.
Fórmulas en ``docs/metodologia.md`` §4. Tasas en decimal (0.05 = 5 %), importes en EUR.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from dcf.company import Company
from dcf.model.cost_of_equity import MarketInputs
from dcf.model.synthetic_rating import RatingBand


@dataclass(frozen=True, slots=True)
class CostOfDebtResult:
    """Kd utilizado y los datos de los que sale.

    Attributes:
        value: Kd utilizado, antes de impuestos: lo que costaría hoy endeudarse a largo
            plazo. ``None`` si ningún ejercicio permite calcularlo.
        historical_by_year: Intereses / deuda total de cada ejercicio con deuda: lo que
            pagó la empresa por su deuda pasada.
        historical: Media de los anteriores (informativa si hay rating sintético).
        coverage_by_year: Cobertura EBIT / intereses de cada ejercicio, en veces.
        coverage: Mediana de las coberturas: capacidad normal de pagar los intereses.
        band: Rating sintético y diferencial; ``None`` si se usa el Kd histórico.
        warnings: Ejercicios excluidos.
        sovereign_spread: Riesgo de impago del Estado incluido en el Kd, en decimal: una
            empresa rara vez se financia más barato que su Estado. 0 si no se suma.
    """

    value: float | None
    historical_by_year: dict[int, float]
    historical: float | None
    coverage_by_year: dict[int, float]
    coverage: float | None
    band: RatingBand | None
    warnings: tuple[str, ...]
    sovereign_spread: float = 0.0


# Kd = rf + diferencial(mediana de EBIT / intereses); sin tabla, media de intereses / deuda.
def compute_cost_of_debt(
    company: Company, market_inputs: MarketInputs, current_debt: float
) -> CostOfDebtResult:
    """Calcula el coste de la deuda antes de impuestos.

    Con la tabla ``[synthetic_rating]``, Kd es la rf de la moneda de las cuentas más el
    impago del Estado que se restó a esa rf y el diferencial del rating que corresponde a
    la cobertura de intereses mediana. Sin la tabla, Kd es la media histórica
    de intereses / deuda total.

    Args:
        company: Compañía con EBIT, intereses y deuda históricos.
        market_inputs: rf y, si está, tabla de rating sintético.
        current_debt: Deuda total del último balance, en EUR.

    Returns:
        Kd con su origen y avisos.

    Raises:
        ValueError: Si la empresa tiene deuda pero ningún ejercicio permite calcular Kd.
    """
    warnings: list[str] = []
    by_year: dict[int, float] = {}
    coverage: dict[int, float] = {}
    table = market_inputs.synthetic_rating
    for d in company.debt_cost_data:
        if d.total_debt <= 0:
            warnings.append(f"{d.fiscal_year} excluido del Kd medio: deuda total 0")
            continue
        by_year[d.fiscal_year] = d.interest_expense / d.total_debt
        if d.interest_expense > 0:
            coverage[d.fiscal_year] = d.ebit / d.interest_expense
        elif table is not None:
            warnings.append(f"{d.fiscal_year} excluido de la cobertura de intereses: intereses 0")
    historical = float(np.mean(list(by_year.values()))) if by_year else None
    median = float(np.median(list(coverage.values()))) if coverage else None
    value, band, sovereign = historical, None, 0.0
    if table is not None:
        band = None if median is None else table.band_for(median)
        sovereign = market_inputs.sovereign_default_spread
        rf = market_inputs.risk_free_rate.value
        value = None if band is None else rf + sovereign + band.spread
    if current_debt > 0 and value is None:
        raise ValueError("La empresa tiene deuda pero ningún ejercicio permite calcular Kd")
    return CostOfDebtResult(
        value, by_year, historical, coverage, median, band, tuple(warnings), sovereign
    )
