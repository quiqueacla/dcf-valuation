"""Lectura de rf, prima de riesgo, Kd por defecto y beta desde ``market_inputs.toml``."""

from __future__ import annotations

import tomllib
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from dcf.company import WORKING_CURRENCY
from dcf.model.cost_of_equity import BetaMode, BetaSettings, MarketInputs, MarketRate
from dcf.model.synthetic_rating import RatingBand, SyntheticRatingTable

DEFAULT_MARKET_INPUTS_PATH = Path("config/data/market_inputs.toml")
"""Ubicación por defecto (relativa a la raíz del repo). Plantilla en ``*.example.toml``."""

BETA_KEYS = frozenset({"mode", "value", "source", "date"})
"""Claves admitidas en ``[beta]`` y en cada ``[beta."TICKER"]``."""


# Sección por clave en minúsculas, con valor ≥ 0 ([sector_beta."x"], [country_risk_premium."X"]).
def _parse_named_rates(data: dict[str, Any], path: Path, section: str) -> dict[str, MarketRate]:
    raw: dict[str, Any] = data.get(section, {})
    rates: dict[str, MarketRate] = {}
    for key, table in raw.items():
        label = f'{section}."{key}"'
        if not isinstance(table, dict):
            raise ValueError(
                f'{path}: [{section}] solo admite subsecciones, p. ej. [{section}."clave"] '
                f"(clave {key!r})"
            )
        unknown = sorted(set(table) - {"value", "source", "date"})
        if unknown:
            raise ValueError(f"{path}: claves desconocidas {unknown} en [{label}]")
        rate = _parse_rate({label: table}, label, path)
        if rate.value < 0:
            raise ValueError(
                f"{path}: [{label}].value no puede ser negativo, recibido {rate.value}"
            )
        rates[key.strip().lower()] = rate
    return rates


# Países con betas europeas ([europe].countries), en minúsculas; obligatorios si hay tabla.
def _parse_european_countries(data: dict[str, Any], path: Path) -> frozenset[str]:
    countries = data.get("europe", {}).get("countries", [])
    if not isinstance(countries, list) or not all(isinstance(c, str) for c in countries):
        raise ValueError(f"{path}: [europe].countries debe ser una lista de países")
    if "sector_beta_europe" in data and not countries:
        raise ValueError(f"{path}: [sector_beta_europe] necesita los países en [europe].countries")
    return frozenset(c.strip().lower() for c in countries)


# Convierte una sección TOML {value, source, date} en MarketRate, con errores claros.
def _parse_rate(data: dict[str, Any], section: str, path: Path) -> MarketRate:
    if section not in data:
        raise ValueError(f"{path}: falta la sección [{section}]")
    raw = data[section]
    missing = [k for k in ("value", "source", "date") if k not in raw]
    if missing:
        raise ValueError(f"{path}: faltan las claves {missing} en [{section}]")
    value, source, when = raw["value"], raw["source"], raw["date"]
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{path}: [{section}].value debe ser un número en decimal (0.03 = 3 %)")
    if not isinstance(source, str):
        raise ValueError(f"{path}: [{section}].source debe ser texto")
    if isinstance(when, datetime):
        moment = when if when.tzinfo is not None else when.replace(tzinfo=UTC)
    elif isinstance(when, date):
        moment = datetime(when.year, when.month, when.day, tzinfo=UTC)
    else:
        raise ValueError(f"{path}: [{section}].date debe ser una fecha TOML (AAAA-MM-DD)")
    return MarketRate(value=float(value), source=source, date=moment)


# Tipo legal por país ([statutory_tax_rate."Spain"]), entre 0 y 1.
def _parse_statutory_tax_rates(data: dict[str, Any], path: Path) -> dict[str, MarketRate]:
    rates = _parse_named_rates(data, path, "statutory_tax_rate")
    for country, rate in rates.items():
        if rate.value > 1:
            raise ValueError(
                f'{path}: [statutory_tax_rate."{country}"].value va en decimal (0.25 = 25 %), '
                f"recibido {rate.value}"
            )
    return rates


# Una tabla de beta {mode?, value?, source?, date?}: value, source y date van juntos.
def _parse_beta_settings(raw: dict[str, Any], label: str, path: Path) -> BetaSettings:
    unknown = sorted(set(raw) - BETA_KEYS)
    if unknown:
        raise ValueError(f"{path}: claves desconocidas {unknown} en [{label}]")
    mode: BetaMode | None = None
    if "mode" in raw:
        valid = [m.value for m in BetaMode]
        if raw["mode"] not in valid:
            raise ValueError(f"{path}: [{label}].mode = {raw['mode']!r} no válido; usa {valid}")
        mode = BetaMode(raw["mode"])
    has_value = bool({"value", "source", "date"} & raw.keys())
    value = _parse_rate({label: raw}, label, path) if has_value else None
    return BetaSettings(mode=mode, value=value)


# Sección [beta]: claves generales y subtablas por ticker ([beta."REP.MC"]).
def _parse_beta(data: dict[str, Any], path: Path) -> tuple[BetaSettings, dict[str, BetaSettings]]:
    raw: dict[str, Any] = data.get("beta", {})
    general = {k: v for k, v in raw.items() if not isinstance(v, dict)}
    by_ticker = {
        ticker.upper(): _parse_beta_settings(table, f'beta."{ticker}"', path)
        for ticker, table in raw.items()
        if isinstance(table, dict)
    }
    return _parse_beta_settings(general, "beta", path), by_ticker


# Sección por ticker ([discount_rate."REP.MC"], [exit_multiple."X"], [ronic."X"]).
def _parse_discount_rates(
    data: dict[str, Any], path: Path, section: str = "discount_rate"
) -> dict[str, MarketRate]:
    raw: dict[str, Any] = data.get(section, {})
    rates: dict[str, MarketRate] = {}
    for ticker, table in raw.items():
        label = f'{section}."{ticker}"'
        if not isinstance(table, dict):
            raise ValueError(
                f"{path}: [{section}] solo admite secciones por ticker, "
                f'p. ej. [{section}."REP.MC"] (clave {ticker!r})'
            )
        unknown = sorted(set(table) - {"value", "source", "date"})
        if unknown:
            raise ValueError(f"{path}: claves desconocidas {unknown} en [{label}]")
        rate = _parse_rate({label: table}, label, path)
        if rate.value <= 0:
            raise ValueError(f"{path}: [{label}].value debe ser positivo, recibido {rate.value}")
        rates[ticker.upper()] = rate
    return rates


# rf por moneda ([risk_free_rate_by_currency."USD"]); el euro va en [risk_free_rate].
def _parse_currency_rates(data: dict[str, Any], path: Path) -> dict[str, MarketRate]:
    section = "risk_free_rate_by_currency"
    tables = {
        currency: {k: v for k, v in table.items() if k != "default_spread"}
        if isinstance(table, dict)
        else table
        for currency, table in data.get(section, {}).items()
    }
    rates = _parse_named_rates({section: tables}, path, section)
    if WORKING_CURRENCY.lower() in rates:
        raise ValueError(
            f"{path}: la rf de {WORKING_CURRENCY} va en [risk_free_rate], no en "
            "[risk_free_rate_by_currency]"
        )
    return rates


# Diferencial de impago restado a la rf de cada moneda (clave opcional default_spread), en decimal.
def _parse_default_spreads(data: dict[str, Any], path: Path) -> dict[str, float]:
    section = "risk_free_rate_by_currency"
    spreads: dict[str, float] = {}
    for currency, table in data.get(section, {}).items():
        if "default_spread" not in table:
            continue
        value = table["default_spread"]
        if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value < 1:
            raise ValueError(
                f'{path}: [{section}."{currency}"].default_spread va en decimal, entre 0 y 1 '
                f"(0.01 = 1 %), recibido {value!r}"
            )
        spreads[currency.strip().lower()] = float(value)
    return spreads


# Sección [synthetic_rating]: source, date y bands = [{min_coverage, rating, spread}, ...], con
# default_probability opcional en cada tramo.
def _parse_synthetic_rating(data: dict[str, Any], path: Path) -> SyntheticRatingTable | None:
    if "synthetic_rating" not in data:
        return None
    label = "synthetic_rating"
    raw: dict[str, Any] = data[label]
    unknown = sorted(set(raw) - {"source", "date", "bands"})
    if unknown:
        raise ValueError(f"{path}: claves desconocidas {unknown} en [{label}]")
    rows = raw.get("bands")
    if not isinstance(rows, list):
        raise ValueError(f"{path}: falta la lista bands en [{label}]")
    bands: list[RatingBand] = []
    for row in rows:
        required = {"min_coverage", "rating", "spread"}
        if not isinstance(row, dict) or set(row) - {"default_probability"} != required:
            raise ValueError(
                f"{path}: cada tramo de [{label}].bands lleva min_coverage, rating, "
                f"spread y, opcional, default_probability: {row}"
            )
        origin = {"source": raw.get("source"), "date": raw.get("date")}
        coverage = _parse_rate({label: {"value": row["min_coverage"], **origin}}, label, path)
        spread = _parse_rate({label: {"value": row["spread"], **origin}}, label, path)
        probability: float | None = None
        if "default_probability" in row:
            cell = {label: {"value": row["default_probability"], **origin}}
            probability = _parse_rate(cell, label, path).value
        bands.append(RatingBand(coverage.value, str(row["rating"]), spread.value, probability))
    if not bands:
        raise ValueError(f"{path}: [{label}].bands está vacía")
    try:
        return SyntheticRatingTable(tuple(bands), spread.source, spread.date)
    except ValueError as error:
        raise ValueError(f"{path}: [{label}]: {error}") from error


# Lee el fichero TOML de datos de mercado y devuelve MarketInputs validado.
def load_market_inputs(path: Path = DEFAULT_MARKET_INPUTS_PATH) -> MarketInputs:
    """Carga rf, PRM y, si están, Kd por defecto y configuración de beta.

    La sección ``[beta]`` es opcional (sin ella, modo ``bottom-up``). Admite ``mode``
    (``bottom-up``, ``yahoo``, ``fichero`` o ``yahoo-fichero``), una beta general con ``value``,
    ``source`` y ``date``, y subtablas por ticker ``[beta."REP.MC"]`` con las mismas
    claves, que prevalecen sobre la general. ``[risk_free_rate]`` es la rf del euro; las
    de otras monedas van en ``[risk_free_rate_by_currency."USD"]``.

    Args:
        path: Ruta al fichero (ver ``config/data/market_inputs.example.toml``).

    Returns:
        Datos de mercado con valor, fuente y fecha.

    Raises:
        FileNotFoundError: Si el fichero no existe.
        ValueError: Si falta alguna sección o clave, o tiene un tipo incorrecto.
    """
    if not path.is_file():
        raise FileNotFoundError(
            f"No existe {path}. Copia config/data/market_inputs.example.toml y rellena los datos."
        )
    with path.open("rb") as f:
        data = tomllib.load(f)
    beta, beta_by_ticker = _parse_beta(data, path)
    return MarketInputs(
        discount_rate_by_ticker=_parse_discount_rates(data, path),
        exit_multiple_by_ticker=_parse_discount_rates(data, path, "exit_multiple"),
        ronic_by_ticker=_parse_discount_rates(data, path, "ronic"),
        risk_free_rate=_parse_rate(data, "risk_free_rate", path),
        market_risk_premium=_parse_rate(data, "market_risk_premium", path),
        default_cost_of_debt=(
            _parse_rate(data, "default_cost_of_debt", path)
            if "default_cost_of_debt" in data
            else None
        ),
        beta=beta,
        beta_by_ticker=beta_by_ticker,
        sector_beta_by_key=_parse_named_rates(data, path, "sector_beta"),
        european_sector_beta_by_key=_parse_named_rates(data, path, "sector_beta_europe"),
        european_countries=_parse_european_countries(data, path),
        country_risk_premium_by_country=_parse_named_rates(data, path, "country_risk_premium"),
        statutory_tax_rate_by_country=_parse_statutory_tax_rates(data, path),
        risk_free_rate_by_currency=_parse_currency_rates(data, path),
        default_spread_by_currency=_parse_default_spreads(data, path),
        synthetic_rating=_parse_synthetic_rating(data, path),
    )
