"""Modelo FFO (inmobiliarias): FFO histórico, FFO de partida, proyección y NAV. Puro, sin I/O.

FFO (Funds From Operations) = resultado operativo sin revalorizaciones − intereses netos −
impuestos − parte de los minoritarios. NAV (Net Asset Value) = valor de mercado de los inmuebles
menos la deuda. Fórmulas en ``docs/metodologia.md`` §14. Tasas en decimal (0.08 = 8 %), importes
en EUR.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from dcf.company import Company, PropertyYear
from dcf.defaults import FAIR_VALUE_MAX_DEPRECIATION


@dataclass(frozen=True, slots=True)
class FfoYear:
    """FFO y NAV de un ejercicio histórico.

    Attributes:
        fiscal_year: Ejercicio fiscal.
        operating_income: Resultado operativo sin revalorizaciones.
        depreciation_added: Amortización que se suma: la de los inmuebles a coste, un gasto
            contable sin salida de caja. 0 con los inmuebles a valor de mercado.
        net_interest_expense: Intereses pagados menos cobrados.
        pretax_ffo: FFO antes de impuestos y minoritarios.
        income_tax: Impuesto pagado en el año.
        tax_rate: Impuesto pagado / FFO antes de impuestos; ``None`` si este no es positivo.
        minority_share: Parte del FFO de los socios externos de las filiales (0-1), estimada
            con su parte del patrimonio contable.
        ffo: FFO del accionista de la dominante.
        nav: Valor neto de los activos; ``None`` si los inmuebles no están a valor de mercado.
        nav_per_share: NAV entre las acciones en circulación al cierre; ``None`` si falta algo.
    """

    fiscal_year: int
    operating_income: float
    depreciation_added: float
    net_interest_expense: float
    pretax_ffo: float
    income_tax: float
    tax_rate: float | None
    minority_share: float
    ffo: float
    nav: float | None
    nav_per_share: float | None


@dataclass(frozen=True, slots=True)
class FfoRatios:
    """FFO histórico y el de partida de la proyección.

    Attributes:
        years: Ejercicios históricos, en orden.
        fair_value: Si los inmuebles están en el balance a valor de mercado; ``None`` si no se
            puede saber.
        tax_rate: Impuesto normal sobre el FFO: mediana de los pagados, mínimo 0.
        base_ffo: FFO de partida (FFO_0): el del último ejercicio con el impuesto normal.
        warnings: Avisos sobre los datos del FFO y del NAV.
    """

    years: tuple[FfoYear, ...]
    fair_value: bool | None
    tax_rate: float
    base_ffo: float
    warnings: tuple[str, ...] = ()

    # Último ejercicio histórico.
    @property
    def last(self) -> FfoYear:
        """FFO y NAV del último ejercicio."""
        return self.years[-1]

    # FFO por ejercicio, para las comprobaciones.
    @property
    def ffo_by_year(self) -> dict[int, float]:
        """FFO histórico de cada ejercicio, en EUR."""
        return {y.fiscal_year: y.ffo for y in self.years}


@dataclass(frozen=True, slots=True)
class FfoFlow:
    """Un año proyectado, antes de descontar.

    Attributes:
        fiscal_year: Ejercicio proyectado.
        growth: Crecimiento respecto al año anterior (g).
        ffo: FFO del accionista proyectado.
    """

    fiscal_year: int
    growth: float
    ffo: float


# Si los inmuebles están a valor de mercado: apenas se amortizan (None = no se puede saber).
def is_fair_value(year: PropertyYear) -> bool | None:
    """Deduce si los inmuebles están en el balance a valor de mercado o a coste.

    Args:
        year: Ejercicio con amortización e inmuebles.

    Returns:
        ``True`` si la amortización es menor que ``FAIR_VALUE_MAX_DEPRECIATION`` de los
        inmuebles; ``None`` si falta alguno de los dos datos o no hay inmuebles.
    """
    if year.depreciation_amortization is None or not year.investment_properties:
        return None
    return year.depreciation_amortization / year.investment_properties < FAIR_VALUE_MAX_DEPRECIATION


# NAV = fondos propios + impuestos diferidos netos − intangibles (≈ EPRA NTA).
def net_asset_value(year: PropertyYear) -> float:
    """Calcula el valor neto de los activos de la dominante.

    Solo tiene sentido con los inmuebles a valor de mercado. Suma los impuestos diferidos
    porque solo se pagan si se venden los inmuebles, y resta los intangibles, que no se
    pueden vender por separado.

    Args:
        year: Ejercicio con las partidas del balance.

    Returns:
        NAV en EUR.
    """
    return year.stockholders_equity + year.net_deferred_tax - year.intangible_assets


# Parte de los socios externos: minoritarios / (fondos propios + minoritarios), entre 0 y 1.
def minority_share(year: PropertyYear) -> float:
    """Estima la parte del FFO que corresponde a los socios externos de las filiales.

    Args:
        year: Ejercicio con fondos propios y minoritarios.

    Returns:
        Fracción (0-1); 0 si los minoritarios no son positivos.

    Raises:
        ValueError: Si los fondos propios no son positivos y hay minoritarios.
    """
    if year.minority_interest <= 0:
        return 0.0
    if year.stockholders_equity <= 0:
        raise ValueError(
            f"Fondos propios no positivos en {year.fiscal_year}: no se puede estimar la parte "
            "de los minoritarios en el FFO"
        )
    return year.minority_interest / (year.stockholders_equity + year.minority_interest)


# FFO y NAV de un ejercicio.
def _ffo_year(year: PropertyYear, fair_value: bool | None) -> FfoYear:
    depreciation = (year.depreciation_amortization or 0.0) if fair_value is False else 0.0
    pretax = year.operating_income + depreciation - year.net_interest_expense
    share = minority_share(year)
    nav = net_asset_value(year) if fair_value else None
    shares = year.shares_outstanding
    return FfoYear(
        fiscal_year=year.fiscal_year,
        operating_income=year.operating_income,
        depreciation_added=depreciation,
        net_interest_expense=year.net_interest_expense,
        pretax_ffo=pretax,
        income_tax=year.income_tax,
        tax_rate=year.income_tax / pretax if pretax > 0 else None,
        minority_share=share,
        ffo=(pretax - year.income_tax) * (1.0 - share),
        nav=nav,
        nav_per_share=None if nav is None or shares is None else nav / shares,
    )


# FFO histórico, impuesto normal y FFO de partida.
def compute_ffo_ratios(company: Company) -> FfoRatios:
    """Calcula el FFO y el NAV de cada ejercicio y el FFO de partida.

    FFO_0 = FFO antes de impuestos del último ejercicio × (1 − impuesto normal) × (1 − parte
    de los minoritarios). El criterio contable de los inmuebles es el del último ejercicio.

    Args:
        company: Compañía con ``property_data``.

    Returns:
        FFO y NAV por ejercicio, impuesto normal y FFO de partida.

    Raises:
        ValueError: Si no hay datos de inmobiliaria o el FFO de partida no es positivo.
    """
    if not company.property_data:
        raise ValueError("Faltan los datos de inmobiliaria, necesarios para el modelo ffo")
    warnings: list[str] = []
    fair_value = is_fair_value(company.property_data[-1])
    if fair_value is None:
        warnings.append(
            "La fuente no publica la amortización o los inmuebles del último ejercicio: no se "
            "sabe si están a valor de mercado. No se suma la amortización al FFO ni se calcula "
            "el NAV"
        )
    elif not fair_value:
        warnings.append(
            "Los inmuebles están en el balance a coste, no a valor de mercado: se suma su "
            "amortización al FFO y no se calcula el NAV"
        )
    years = tuple(_ffo_year(y, fair_value) for y in company.property_data)
    rates = [y.tax_rate for y in years if y.tax_rate is not None]
    tax_rate = max(float(np.median(rates)), 0.0) if rates else 0.0
    last = years[-1]
    base = last.pretax_ffo * (1.0 - tax_rate) * (1.0 - last.minority_share)
    if base <= 0:
        raise ValueError(
            f"El FFO de {last.fiscal_year} no es positivo ({base:,.0f} EUR): las rentas no "
            "cubren los gastos y los intereses, y el modelo ffo no da un valor significativo"
        )
    return FfoRatios(years, fair_value, tax_rate, base, tuple(warnings))


# FFO_t = FFO_0 · (1 + g)^t.
def project_ffo(
    base_ffo: float, last_fiscal_year: int, projection_years: int, growth: float
) -> tuple[FfoFlow, ...]:
    """Proyecta el FFO del horizonte explícito creciendo a g desde el primer año.

    Args:
        base_ffo: FFO de partida, en EUR.
        last_fiscal_year: Último ejercicio histórico.
        projection_years: Número de años a proyectar (≥ 1).
        growth: g en decimal: subida de las rentas de los inmuebles actuales.

    Returns:
        Años proyectados, en orden.

    Raises:
        ValueError: Si ``projection_years`` < 1.
    """
    if projection_years < 1:
        raise ValueError(f"projection_years debe ser ≥ 1, recibido {projection_years}")
    return tuple(
        FfoFlow(last_fiscal_year + t, growth, base_ffo * (1.0 + growth) ** t)
        for t in range(1, projection_years + 1)
    )
