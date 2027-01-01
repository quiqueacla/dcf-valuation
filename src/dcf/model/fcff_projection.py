"""Modelo FCFF (por defecto): FCFF desde el EBIT con márgenes sobre ventas. Puro, sin I/O.

FCFF = EBIT · (1 − t) + D&A − Capex − ΔNWC, con NWC = clientes + existencias − proveedores
(circulante comercial). Se proyecta con el crecimiento de ventas y las medianas históricas de
margen EBIT, D&A/ventas, Capex/ventas y NWC/ventas; t es la mediana de los tipos efectivos.
Desde el año +6 el Capex converge al que financia el crecimiento terminal.
Fórmulas en ``docs/metodologia.md`` §11 (``docs/dcf_metodos.md`` §1.1).
Tasas en decimal (0.08 = 8 %), importes en EUR.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from dcf.company import Company, HistoricalYear, ValuationModel, required
from dcf.defaults import CAPEX_SHIFT_WARNING, GROWTH_YEARS
from dcf.model.cost_of_equity import MarketRate
from dcf.model.revenue_projection import (
    EstimateCase,
    RevenueProjection,
    RevenueSource,
    net_margin_by_year,
    project_revenue,
    revenue_growth_by_year,
)
from dcf.model.tax import TaxRates, tax_rates

FCFF = ValuationModel.FCFF


@dataclass(frozen=True, slots=True)
class FcffRatios:
    """Ratios históricos del modelo FCFF (desde el EBIT).

    Attributes:
        revenue_growth_by_year: Crecimiento de ventas de cada ejercicio respecto al anterior.
        net_margin_by_year: Margen neto; solo informativo (el FCFF no sale del Net Income).
        ebit_margin_by_year: Margen operativo (EBIT / ventas): beneficio de la actividad
            antes de intereses e impuestos por cada euro vendido.
        da_to_revenue_by_year: Amortizaciones / ventas.
        capex_to_revenue_by_year: Inversión en activo fijo / ventas.
        nwc_by_year: Circulante operativo al cierre (clientes + existencias + otros activos
            operativos − proveedores − otros pasivos operativos): lo que la empresa tiene
            invertido en su ciclo de explotación. Negativo si los pasivos de la operación
            (proveedores, anticipos de clientes) financian más que los activos.
        nwc_to_revenue_by_year: Circulante operativo / ventas.
        nwc_change_by_year: Inversión en circulante de cada ejercicio, ΔNWC = NWC_i −
            NWC_{i−1} del balance (positiva si consume caja), desde el segundo ejercicio.
        fcff_by_year: FCFF histórico con el mismo criterio: EBIT·(1−t) + D&A − Capex − ΔNWC,
            desde el segundo ejercicio.
        taxes: Tipos efectivos por año y su mediana (t del NOPAT).
        average_revenue_growth: Mediana de los crecimientos históricos.
        average_net_margin: Mediana de los márgenes netos (para el Net Income informativo).
        average_ebit_margin: Mediana de los márgenes EBIT.
        average_da_to_revenue: Mediana de D&A / ventas.
        average_capex_to_revenue: Mediana de Capex / ventas.
        average_nwc_to_revenue: Mediana de NWC / ventas.
        warnings: Avisos (años excluidos del tipo impositivo).
    """

    revenue_growth_by_year: dict[int, float]
    net_margin_by_year: dict[int, float]
    ebit_margin_by_year: dict[int, float]
    da_to_revenue_by_year: dict[int, float]
    capex_to_revenue_by_year: dict[int, float]
    nwc_by_year: dict[int, float]
    nwc_to_revenue_by_year: dict[int, float]
    nwc_change_by_year: dict[int, float]
    fcff_by_year: dict[int, float]
    taxes: TaxRates
    average_revenue_growth: float
    average_net_margin: float
    average_ebit_margin: float
    average_da_to_revenue: float
    average_capex_to_revenue: float
    average_nwc_to_revenue: float
    warnings: tuple[str, ...]

    # Tipo impositivo del NOPAT: mediana de los tipos efectivos o, sin ella, tipo legal.
    @property
    def tax_rate(self) -> float:
        """Tipo impositivo normalizado (mediana), en decimal."""
        return self.taxes.median


@dataclass(frozen=True, slots=True)
class FcffFlow:
    """Un año proyectado del modelo FCFF, antes de descontar.

    Attributes:
        fiscal_year: Ejercicio proyectado.
        revenue: Ventas proyectadas.
        revenue_growth: Crecimiento de ventas respecto al año anterior.
        revenue_source: Si las ventas vienen de analistas o del crecimiento medio.
        net_income: Beneficio neto informativo (ventas × margen neto medio).
        ebit: Resultado operativo (ventas × margen EBIT medio).
        nopat: Beneficio operativo después de impuestos: EBIT · (1 − t).
        depreciation_amortization: Amortizaciones (ventas × D&A/ventas medio).
        capital_expenditure: Inversión en activo fijo (ventas × Capex/ventas mediano; desde
            el año +6, el ratio converge al del estado estable).
        nwc: Circulante comercial (ventas × NWC/ventas medio).
        nwc_change: Variación del circulante: NWC_t − NWC_{t−1} (positiva = consume caja).
        fcff: NOPAT + D&A − Capex − ΔNWC.
    """

    fiscal_year: int
    revenue: float
    revenue_growth: float
    revenue_source: RevenueSource
    net_income: float
    ebit: float
    nopat: float
    depreciation_amortization: float
    capital_expenditure: float
    nwc: float
    nwc_change: float
    fcff: float


@dataclass(frozen=True, slots=True)
class FcffProjection:
    """Proyección FCFF del horizonte explícito.

    Attributes:
        flows: Años proyectados, en orden.
        projection_growth: Crecimiento aplicado a los años sin estimación de analistas.
        warnings: Avisos de la proyección.
        capex_warnings: Avisos de la convergencia del Capex; aparte para no repetirlos en
            cada escenario.
    """

    flows: tuple[FcffFlow, ...]
    projection_growth: float
    warnings: tuple[str, ...] = ()
    capex_warnings: tuple[str, ...] = ()


# Circulante operativo de un ejercicio: clientes + existencias + otros − proveedores − otros.
def trade_working_capital(year: HistoricalYear) -> float:
    """Calcula el circulante operativo (NWC) de un ejercicio.

    NWC = clientes + existencias + otros activos operativos − proveedores − otros pasivos
    operativos (anticipos de clientes, impuestos, provisiones corrientes). Los «otros» que
    no se publican cuentan 0.

    Args:
        year: Ejercicio con clientes, existencias y proveedores.

    Returns:
        NWC en EUR.

    Raises:
        ValueError: Si falta clientes, existencias o proveedores.
    """
    label = str(year.fiscal_year)
    return (
        required(year.receivables, f"los clientes de {label}", FCFF)
        + required(year.inventory, f"las existencias de {label}", FCFF)
        + (year.other_operating_assets or 0.0)
        - required(year.payables, f"los proveedores de {label}", FCFF)
        - (year.other_operating_liabilities or 0.0)
    )


# Ratios FCFF: márgenes sobre ventas, NWC, t mediano y FCFF histórico.
def compute_fcff_ratios(company: Company, statutory: MarketRate | None = None) -> FcffRatios:
    """Calcula los ratios históricos del modelo FCFF.

    Args:
        company: Compañía con ventas, EBIT, D&A, Capex, circulante comercial, BAI e
            impuestos de cada ejercicio.
        statutory: Tipo legal del país, para cuando ningún ejercicio tiene t válido.

    Returns:
        Ratios por ejercicio y medianas.

    Raises:
        ValueError: Si falta algún dato necesario o no hay ni un año con t válido ni tipo legal.
    """
    ebit_by_year = {d.fiscal_year: d.ebit for d in company.debt_cost_data}
    missing = [h.fiscal_year for h in company.historicals if h.fiscal_year not in ebit_by_year]
    if missing:
        raise ValueError(
            f"Falta el EBIT de los ejercicios {missing}, necesario para el modelo fcff"
        )
    taxes = tax_rates(company.debt_cost_data, "el t del NOPAT", statutory)

    ebit_margin: dict[int, float] = {}
    da_ratio: dict[int, float] = {}
    capex_ratio: dict[int, float] = {}
    nwc: dict[int, float] = {}
    nwc_ratio: dict[int, float] = {}
    for h in company.historicals:
        y = h.fiscal_year
        ebit_margin[y] = ebit_by_year[y] / h.revenue
        da_ratio[y] = required(h.depreciation_amortization, f"la D&A de {y}", FCFF) / h.revenue
        capex_ratio[y] = required(h.capital_expenditure, f"el Capex de {y}", FCFF) / h.revenue
        nwc[y] = trade_working_capital(h)
        nwc_ratio[y] = nwc[y] / h.revenue

    t = taxes.median
    # ΔNWC = variación del circulante operativo del balance (cálculo estándar del FCFF).
    nwc_change = {
        curr.fiscal_year: nwc[curr.fiscal_year] - nwc[prev.fiscal_year]
        for prev, curr in zip(company.historicals, company.historicals[1:], strict=False)
    }
    fcff = {
        h.fiscal_year: ebit_by_year[h.fiscal_year] * (1.0 - t)
        + da_ratio[h.fiscal_year] * h.revenue
        - capex_ratio[h.fiscal_year] * h.revenue
        - nwc_change[h.fiscal_year]
        for h in company.historicals
        if h.fiscal_year in nwc_change
    }
    growth = revenue_growth_by_year(company.historicals)
    margin = net_margin_by_year(company.historicals)

    # Mediana: un año atípico no arrastra el ratio (metodología §2).
    def mean(values: dict[int, float]) -> float:
        return float(np.median(list(values.values())))

    return FcffRatios(
        revenue_growth_by_year=growth,
        net_margin_by_year=margin,
        ebit_margin_by_year=ebit_margin,
        da_to_revenue_by_year=da_ratio,
        capex_to_revenue_by_year=capex_ratio,
        nwc_by_year=nwc,
        nwc_to_revenue_by_year=nwc_ratio,
        nwc_change_by_year=nwc_change,
        fcff_by_year=fcff,
        taxes=taxes,
        average_revenue_growth=mean(growth),
        average_net_margin=mean(margin),
        average_ebit_margin=mean(ebit_margin),
        average_da_to_revenue=mean(da_ratio),
        average_capex_to_revenue=mean(capex_ratio),
        average_nwc_to_revenue=mean(nwc_ratio),
        warnings=taxes.warnings,
    )


# Aviso si no hay RONIC con el que normalizar la inversión.
def missing_ronic_warning(ronic: float | None) -> tuple[str, ...]:
    """Avisa de que el Capex no converge por falta de ROIC histórico.

    Args:
        ronic: RONIC de la valoración, o ``None``.

    Returns:
        Aviso, o tupla vacía si hay RONIC.
    """
    if ronic is not None:
        return ()
    return ("El Capex / ventas se mantiene constante: no hay ROIC histórico para normalizarlo",)


# Capex/ventas del año N tal que Capex − D&A + ΔNWC = NOPAT · g / RONIC.
def steady_capex_ratio(
    ratios: FcffRatios, revenue: RevenueProjection, terminal_growth: float, ronic: float
) -> tuple[float | None, tuple[str, ...]]:
    """Calcula el Capex / ventas que financia el crecimiento terminal en el año N.

    Al crecer a g con rentabilidad RONIC hay que reinvertir g / RONIC del NOPAT, la misma
    reinversión que supone el valor terminal con value driver.

    Args:
        ratios: Ratios FCFF históricos.
        revenue: Ventas proyectadas (al menos dos años).
        terminal_growth: Crecimiento terminal g, en decimal.
        ronic: Rentabilidad de las nuevas inversiones, en decimal.

    Returns:
        Ratio Capex / ventas del año N (``None`` si no se puede calcular) y avisos.
    """
    before, last = revenue.years[-2].revenue, revenue.years[-1].revenue
    nopat = last * ratios.average_ebit_margin * (1.0 - ratios.tax_rate)
    if nopat <= 0 or ronic <= 0:
        return None, (
            "El Capex / ventas se mantiene constante: con NOPAT o RONIC ≤ 0 no hay un nivel "
            "de inversión coherente con el crecimiento terminal",
        )
    nwc_change = ratios.average_nwc_to_revenue * (last - before)
    capex = nopat * terminal_growth / ronic + ratios.average_da_to_revenue * last - nwc_change
    if capex < 0:
        return 0.0, (
            "El Capex del último año se limita a 0: el circulante absorbe más que toda la "
            "reinversión del crecimiento terminal",
        )
    if ronic <= terminal_growth:
        return capex / last, (
            f"El RONIC ({ronic:.2%}) no supera el crecimiento terminal ({terminal_growth:.2%}): "
            "crecer exige reinvertir más que todo el beneficio y el valor terminal es negativo o "
            "nulo; la valoración no es significativa",
        )
    ratio, median = capex / last, ratios.average_capex_to_revenue
    if median > 0 and abs(ratio / median - 1.0) > CAPEX_SHIFT_WARNING:
        return ratio, (
            f"El Capex / ventas pasa del {median:.2%} histórico al {ratio:.2%} en el último año "
            f"para financiar un crecimiento del {terminal_growth:.2%}: el valor depende mucho de "
            "ese cambio",
        )
    return ratio, ()


# FCFF_t = EBIT_t·(1−t) + D&A_t − Capex_t − ΔNWC_t, todo como % medio de las ventas.
def project_fcff(
    company: Company,
    ratios: FcffRatios,
    projection_years: int,
    estimate_case: EstimateCase = EstimateCase.AVERAGE,
    terminal_growth: float | None = None,
    ronic: float | None = None,
) -> FcffProjection:
    """Proyecta los FCFF del horizonte explícito desde el EBIT.

    Las ventas salen de :func:`project_revenue` (analistas +1/+2, después el crecimiento
    medio). NWC_t = ventas_t × NWC/ventas (mediana) y el circulante de partida es el real
    del último ejercicio, así que ΔNWC del primer año proyectado = NWC_1 − NWC del último
    histórico: si ese año el circulante estaba por encima (o por debajo) de su nivel
    normal, el primer año libera (o consume) la diferencia. Desde el segundo año,
    ΔNWC_t = NWC/ventas × (ventas_t − ventas_{t−1}).

    Con ``ronic`` y ``terminal_growth``, el Capex / ventas va en línea recta desde la mediana
    (año ``GROWTH_YEARS``) hasta el de :func:`steady_capex_ratio` (año N).

    Args:
        company: Compañía con históricos y, opcionalmente, estimaciones de ventas.
        ratios: Ratios FCFF (ver :func:`compute_fcff_ratios`).
        projection_years: Número de años a proyectar (≥ 1).
        estimate_case: Estimación de analistas a usar (baja, media o alta).
        terminal_growth: g al que baja el crecimiento desde el año ``GROWTH_YEARS`` + 1;
            ``None`` = sin bajada.
        ronic: Rentabilidad de las nuevas inversiones; ``None`` = Capex / ventas constante.

    Returns:
        FCFF proyectados, crecimiento medio aplicado y avisos.

    Raises:
        ValueError: Si ``projection_years`` < 1.
    """
    revenue = project_revenue(
        company,
        list(ratios.revenue_growth_by_year.values()),
        ratios.average_net_margin,
        projection_years,
        estimate_case,
        terminal_growth,
    )
    t = ratios.tax_rate
    steady: float | None = None
    capex_warnings: tuple[str, ...] = ()
    if ronic is not None and terminal_growth is not None and projection_years > GROWTH_YEARS:
        steady, capex_warnings = steady_capex_ratio(ratios, revenue, terminal_growth, ronic)
    # Circulante real del último ejercicio (punto de partida del ΔNWC del año +1).
    nwc_prev = ratios.nwc_by_year[company.historicals[-1].fiscal_year]
    flows: list[FcffFlow] = []
    for k, y in enumerate(revenue.years, start=1):
        ebit = y.revenue * ratios.average_ebit_margin
        nopat = ebit * (1.0 - t)
        da = y.revenue * ratios.average_da_to_revenue
        capex_ratio = ratios.average_capex_to_revenue
        if steady is not None and k > GROWTH_YEARS:
            weight = (k - GROWTH_YEARS) / (projection_years - GROWTH_YEARS)
            capex_ratio += (steady - capex_ratio) * weight
        capex = y.revenue * capex_ratio
        nwc = y.revenue * ratios.average_nwc_to_revenue
        change = nwc - nwc_prev
        flows.append(
            FcffFlow(
                fiscal_year=y.fiscal_year,
                revenue=y.revenue,
                revenue_growth=y.revenue_growth,
                revenue_source=y.revenue_source,
                net_income=y.net_income,
                ebit=ebit,
                nopat=nopat,
                depreciation_amortization=da,
                capital_expenditure=capex,
                nwc=nwc,
                nwc_change=change,
                fcff=nopat + da - capex - change,
            )
        )
        nwc_prev = nwc
    return FcffProjection(
        flows=tuple(flows),
        projection_growth=revenue.projection_growth,
        warnings=revenue.warnings,
        capex_warnings=capex_warnings,
    )
