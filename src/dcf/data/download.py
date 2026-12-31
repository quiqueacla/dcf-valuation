"""Uso moderado de Yahoo: caché reciente, pausa entre descargas y parada ante un bloqueo.

Yahoo Finance limita las peticiones por conexión (HTTP 429) sin publicar el límite. Aquí no
se intenta esquivarlo: se pide menos, más despacio, y se deja de pedir en cuanto bloquea.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from dcf.data.yahoo import (
    CACHE_FOLDER_FORMAT,
    YahooRateLimitError,
    YahooRawData,
    is_complete,
    load_raw,
)


# Descarga completa más reciente de un ticker, si no supera la antigüedad máxima.
def recent_raw(
    ticker: str, cache_dir: Path, now: datetime, max_age: timedelta
) -> YahooRawData | None:
    """Busca en la caché una descarga reciente y completa.

    Args:
        ticker: Símbolo de Yahoo.
        cache_dir: Carpeta raíz de la caché.
        now: Momento actual, en UTC.
        max_age: Antigüedad máxima; una descarga con esa edad exacta ya no vale.

    Returns:
        Datos de la descarga más reciente que valga, o ``None``. Se ignoran las carpetas
        con otro nombre, las incompletas o ilegibles y las posteriores a ``now``.
    """
    found: list[tuple[datetime, Path]] = []
    for folder in (cache_dir / ticker).glob("*"):
        try:
            moment = datetime.strptime(folder.name, CACHE_FOLDER_FORMAT).replace(tzinfo=UTC)
        except ValueError:
            continue
        if timedelta(0) <= now - moment < max_age:
            found.append((moment, folder))
    for _, folder in sorted(found, reverse=True):
        try:
            raw = load_raw(folder)
        except (OSError, ValueError, KeyError):
            continue  # descarga interrumpida a medias: no sirve, se vuelve a pedir
        if raw.ticker == ticker and is_complete(raw):
            return raw
    return None


@dataclass(slots=True)
class Downloader:
    """Reparte las descargas de una ejecución para no saturar Yahoo.

    Attributes:
        cache_dir: Carpeta raíz de la caché.
        now: Momento de la ejecución, en UTC.
        max_age: Antigüedad máxima de una descarga para reutilizarla; 0 = descargar siempre.
        pause_seconds: Espera entre dos descargas seguidas, en segundos.
        attempts: Descargas intentadas en esta ejecución.
        blocked: Si Yahoo ya ha bloqueado las peticiones: no se intentan más.
    """

    cache_dir: Path
    now: datetime
    max_age: timedelta
    pause_seconds: float
    attempts: int = 0
    blocked: bool = False

    # Valida la pausa y la antigüedad.
    def __post_init__(self) -> None:
        if not math.isfinite(self.pause_seconds) or self.pause_seconds < 0:
            raise ValueError(f"--pause debe ser ≥ 0 segundos, recibido {self.pause_seconds}")
        if self.max_age < timedelta(0):
            raise ValueError("--cache-hours debe ser ≥ 0")

    # Descarga reciente del ticker, si la hay.
    def cached(self, ticker: str) -> YahooRawData | None:
        """Devuelve la descarga reciente de un ticker, o ``None`` (ver :func:`recent_raw`)."""
        return recent_raw(ticker, self.cache_dir, self.now, self.max_age)

    # Espera la pausa y descarga; tras un bloqueo de Yahoo no vuelve a pedir nada.
    def download[T](self, fetch: Callable[[], T]) -> T:
        """Ejecuta una descarga respetando la pausa y el bloqueo.

        Args:
            fetch: Función que hace la descarga.

        Returns:
            Lo que devuelva ``fetch``.

        Raises:
            YahooRateLimitError: Si Yahoo bloquea esta descarga o ya había bloqueado una
                anterior de la misma ejecución (entonces no se hace ninguna petición).
        """
        if self.blocked:
            raise YahooRateLimitError(
                "No se ha descargado: Yahoo ya había bloqueado las peticiones en esta ejecución"
            )
        if self.attempts > 0:
            time.sleep(self.pause_seconds)
        self.attempts += 1
        try:
            return fetch()
        except YahooRateLimitError:
            self.blocked = True
            raise
