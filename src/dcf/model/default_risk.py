"""Riesgo de impago: del valor como empresa en marcha al valor esperado de la acción.

Funciones puras, sin I/O. Fórmulas en ``docs/metodologia.md`` §6. Importes en EUR.
"""

from __future__ import annotations

from dcf.model.cost_of_debt import CostOfDebtResult


# Probabilidad acumulada de impago a 10 años del rating sintético (None = sin dato).
def default_probability(debt_cost: CostOfDebtResult | None, debt: float | None) -> float | None:
    """Busca la probabilidad de impago que corresponde al rating sintético.

    Args:
        debt_cost: Kd con su rating; ``None`` si no se pudo calcular.
        debt: Deuda total del último balance, en EUR.

    Returns:
        Probabilidad acumulada a 10 años (0-1). ``None`` si no hay deuda, rating o
        probabilidades en la tabla: el valor no se ajusta.
    """
    if not debt or debt_cost is None or debt_cost.band is None:
        return None
    return debt_cost.band.default_probability


# Valor esperado = máx(fondos propios, 0) · (1 − p): en el impago el accionista pierde todo.
def expected_equity(going_concern: float, probability: float | None) -> float:
    """Ajusta los fondos propios por responsabilidad limitada y riesgo de impago.

    Args:
        going_concern: Fondos propios si la empresa sobrevive, en EUR (pueden ser negativos).
        probability: Probabilidad de impago (0-1); ``None`` = sin ajuste por impago.

    Returns:
        Valor esperado de los fondos propios, en EUR (≥ 0).
    """
    return max(going_concern, 0.0) * (1.0 - (probability or 0.0))


# Aviso si la deuda no queda cubierta por el valor de empresa.
def uncovered_debt_warning(going_concern: float) -> tuple[str, ...]:
    """Avisa de que los fondos propios salen negativos y el valor se limita a 0.

    Args:
        going_concern: Fondos propios antes del límite, en EUR.

    Returns:
        Tupla con el aviso, o vacía si los fondos propios no son negativos.
    """
    if going_concern >= 0:
        return ()
    return (
        f"El valor de empresa no cubre la deuda: faltan {-going_concern / 1e6:,.1f} M EUR. El "
        "accionista no responde de la deuda, así que el valor por acción se limita a 0. No "
        "significa que la acción no valga nada, sino que con estos supuestos el modelo no "
        "encuentra valor para el accionista",
    )
