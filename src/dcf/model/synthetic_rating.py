"""Rating sintético: de la cobertura de intereses al diferencial de crédito. Puro, sin I/O.

La tabla la introduce el usuario en ``market_inputs.toml`` (``[synthetic_rating]``) con su
fuente y fecha. Fórmulas en ``docs/metodologia.md`` §4. Diferenciales en decimal (0.01 = 1 %).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise


@dataclass(frozen=True, slots=True)
class RatingBand:
    """Un tramo de la tabla de rating sintético.

    Attributes:
        min_coverage: Cobertura de intereses (EBIT / intereses, en veces) desde la que se
            aplica el tramo.
        rating: Calificación crediticia equivalente (p. ej. "A3/A-").
        spread: Diferencial de crédito sobre rf que exige el mercado a ese rating, por el
            riesgo de impago, en decimal.
        default_probability: Probabilidad acumulada de impago a 10 años (0-1); ``None`` si
            la tabla no la incluye.
    """

    min_coverage: float
    rating: str
    spread: float
    default_probability: float | None = None


@dataclass(frozen=True, slots=True)
class SyntheticRatingTable:
    """Tabla cobertura de intereses → rating → diferencial, con su origen.

    Attributes:
        bands: Tramos de mayor a menor cobertura; el último recoge también las coberturas
            inferiores a su mínimo (la empresa no puede tener peor rating).
        source: Fuente de la tabla.
        date: Fecha de los datos, en UTC.
    """

    bands: tuple[RatingBand, ...]
    source: str
    date: datetime

    # Exige tramos ordenados, con diferenciales finitos que suben al bajar la cobertura.
    def __post_init__(self) -> None:
        if not self.bands:
            raise ValueError("La tabla de rating sintético no tiene tramos")
        for b in self.bands:
            if not (math.isfinite(b.min_coverage) and math.isfinite(b.spread) and b.spread >= 0):
                raise ValueError(f"Tramo de rating {b.rating!r} no válido: {b}")
        probabilities = [b.default_probability for b in self.bands]
        known = [p for p in probabilities if p is not None]
        if known and (
            len(known) != len(probabilities)
            or not all(0 <= p <= 1 for p in known)
            or known != sorted(known)
        ):
            raise ValueError(
                "default_probability debe estar en todos los tramos o en ninguno, entre 0 y 1 "
                "y sin bajar al empeorar el rating"
            )
        for high, low in pairwise(self.bands):
            if low.min_coverage >= high.min_coverage or low.spread < high.spread:
                raise ValueError(
                    "Los tramos de rating deben ir de mayor a menor cobertura y con "
                    f"diferencial creciente: revisa {high.rating!r} y {low.rating!r}"
                )

    # Primer tramo (de mejor a peor) cuyo mínimo alcanza la cobertura.
    def band_for(self, coverage: float) -> RatingBand:
        """Busca el tramo de una cobertura de intereses.

        Args:
            coverage: EBIT / intereses, en veces (negativa si hay pérdidas operativas).

        Returns:
            Tramo con su rating y diferencial.
        """
        for band in self.bands:
            if coverage >= band.min_coverage:
                return band
        return self.bands[-1]
