"""Resultado completo y trazable de una valoración con el modelo FFO (inmobiliarias).

Importes en EUR (unidades, ``float``); tasas en decimal (0.08 = 8 %).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd

from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_debt import CostOfDebtResult
from dcf.model.cost_of_equity import CostOfEquityResult, MarketInputs
from dcf.model.discount_rate import DiscountRateChoice
from dcf.model.ffo_projection import FfoFlow, FfoRatios
from dcf.model.terminal_methods import TerminalValueResult
from dcf.model.terminal_value import validate_terminal_growth
from dcf.valuation.scenarios import ScenarioResult


@dataclass(frozen=True, slots=True)
class FfoProjectedYear:
    """Un año de la proyección, con su descuento.

    Attributes:
        flow: FFO del año y su crecimiento.
        discount_factor: 1 / (1 + Ke)^t, con t = años desde la valoración.
        present_value: Valor actual del FFO (ffo × discount_factor).
    """

    flow: FfoFlow
    discount_factor: float
    present_value: float


@dataclass(frozen=True)
class FfoValuationResult:
    """Resultado de la valoración FFO con todo lo necesario para reproducirla.

    Attributes:
        ticker: Símbolo de la compañía valorada.
        source: Fuente de los datos.
        data_date: Fecha de los datos utilizados, en UTC.
        valuation_date: Momento en que se calculó la valoración, en UTC.
        code_version: Versión del paquete ``dcf`` que produjo el resultado.
        assumptions: Supuestos completos utilizados.
        ratios: FFO y NAV históricos y FFO de partida.
        cost_of_equity: Ke calculado; ``None`` si no se pudo calcular y la tasa está forzada.
        discount_rate: Tasa con la que se descuenta (Ke calculado o forzado) y su origen.
        market_inputs: rf, PRM y configuración de la beta usados.
        debt_cost: Rating sintético y cobertura de intereses, de los que sale la probabilidad
            de impago; ``None`` si no se pudo calcular.
        default_probability: Probabilidad de impago a 10 años (0-1); ``None`` = sin ajuste.
        projections: Años de la proyección explícita, en orden.
        terminal_value: Valor terminal al final del horizonte, sin descontar.
        terminal_value_present: Valor terminal descontado a hoy.
        equity_value: Fondos propios si la empresa sobrevive. No hay puente de deuda: el FFO
            ya resta los intereses.
        value_per_share: Valor intrínseco por acción diluida, en EUR.
        sensitivity: Valor por acción por Ke (filas) × g (columnas).
        terminal: Valor terminal con su método, entradas y chequeos.
        scenarios: Escenarios bajista, neutro y alcista (vacío si no se pidieron).
        warnings: Avisos de la valoración.
        checks: Comprobaciones de consistencia.
    """

    ticker: str
    source: str
    data_date: datetime
    valuation_date: datetime
    code_version: str
    assumptions: Assumptions
    ratios: FfoRatios
    cost_of_equity: CostOfEquityResult | None
    discount_rate: DiscountRateChoice
    market_inputs: MarketInputs
    debt_cost: CostOfDebtResult | None
    default_probability: float | None
    projections: tuple[FfoProjectedYear, ...]
    terminal_value: float
    terminal_value_present: float
    equity_value: float
    value_per_share: float
    sensitivity: pd.DataFrame
    terminal: TerminalValueResult
    scenarios: tuple[ScenarioResult, ...] = ()
    warnings: tuple[str, ...] = ()
    checks: tuple[str, ...] = ()

    # Valida fechas con zona, g < Ke y g < rf, horizonte coherente y fondos propios positivos.
    def __post_init__(self) -> None:
        validate_terminal_growth(
            self.assumptions.terminal_growth,
            self.discount_rate.value,
            self.market_inputs.risk_free_rate.value,
            "Ke",
        )
        for name in ("data_date", "valuation_date"):
            value: datetime = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} debe ser un datetime con zona horaria (UTC)")
        if len(self.projections) != self.assumptions.projection_years:
            raise ValueError(
                f"Se esperaban {self.assumptions.projection_years} años proyectados, "
                f"recibidos {len(self.projections)}"
            )
        if self.equity_value <= 0:
            raise ValueError(f"equity_value debe ser positivo, recibido {self.equity_value}")

    # Crecimiento del FFO: g en todos los años.
    @property
    def projection_growth(self) -> float:
        """Crecimiento anual del FFO proyectado, en decimal."""
        return self.assumptions.terminal_growth

    # NAV por acción del último ejercicio (referencia; no interviene en el valor).
    @property
    def nav_per_share(self) -> float | None:
        """NAV por acción en EUR; ``None`` si no se puede calcular."""
        return self.ratios.last.nav_per_share

    # Peso del valor terminal descontado sobre el valor de los fondos propios (0-1).
    @property
    def terminal_value_weight(self) -> float:
        """Fracción del valor de los fondos propios que aporta el valor terminal."""
        return self.terminal_value_present / self.equity_value
