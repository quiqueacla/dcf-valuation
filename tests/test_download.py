"""Caché reciente, pausa entre descargas, parada ante el bloqueo y ``--download`` (sin red)."""

import dataclasses
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from dcf import cli
from dcf.data import download, yahoo
from dcf.data.download import Downloader, recent_raw
from dcf.data.yahoo import YahooRateLimitError, YahooRawData, build_company, save_raw
from tests.test_report_cli import _files
from tests.test_yahoo import FX, _raw

NOW = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
DAY = timedelta(hours=24)


# Datos crudos sintéticos de un ticker, descargados hace unas horas.
def _raw_of(ticker: str, hours: float = 1.0) -> YahooRawData:
    return dataclasses.replace(_raw(), ticker=ticker, fetched_at=NOW - timedelta(hours=hours))


@pytest.fixture
def pauses(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    done: list[float] = []
    monkeypatch.setattr(download.time, "sleep", done.append)
    return done


@pytest.mark.parametrize(
    ("hours", "found"), [(0.0, True), (23.9, True), (24.0, False), (50.0, False), (-1.0, False)]
)
def test_antiguedad_de_la_cache(tmp_path: Path, hours: float, found: bool) -> None:
    save_raw(_raw_of("AAA", hours), tmp_path)
    assert (recent_raw("AAA", tmp_path, NOW, DAY) is not None) is found
    assert recent_raw("AAA", tmp_path, NOW, timedelta(0)) is None  # --cache-hours 0
    assert recent_raw("OTRO", tmp_path, NOW, DAY) is None


def test_usa_la_mas_reciente_que_este_completa(tmp_path: Path) -> None:
    save_raw(_raw_of("AAA", 10), tmp_path)
    save_raw(_raw_of("AAA", 5), tmp_path)
    broken = _raw_of("AAA", 2)
    save_raw(
        dataclasses.replace(broken, income_stmt=broken.income_stmt.drop("Total Revenue")), tmp_path
    )
    (save_raw(_raw_of("AAA", 1), tmp_path) / "meta.json").unlink()  # interrumpida a medias
    (tmp_path / "AAA" / "otra").mkdir()
    raw = recent_raw("AAA", tmp_path, NOW, DAY)
    assert raw is not None and raw.fetched_at == NOW - timedelta(hours=5)


def test_pausa_entre_descargas_y_parada_tras_el_bloqueo(
    tmp_path: Path, pauses: list[float]
) -> None:
    d = Downloader(tmp_path, NOW, DAY, 10.0)
    calls: list[str] = []

    def limited() -> None:
        calls.append("429")
        raise YahooRateLimitError("HTTP 429")

    assert d.download(lambda: 1) == 1 and pauses == []  # la primera no espera
    with pytest.raises(YahooRateLimitError, match="429"):
        d.download(limited)
    assert pauses == [10.0]
    with pytest.raises(YahooRateLimitError, match="ya había bloqueado"):
        d.download(limited)
    assert calls == ["429"] and pauses == [10.0]


@pytest.mark.parametrize("option", [["--pause", "-1"], ["--cache-hours", "-1"], ["--pause", "nan"]])
def test_opciones_no_validas(
    tmp_path: Path, option: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["AAA", "--download", "--cache-dir", str(tmp_path), *option], now=NOW) == 1
    assert option[0] in capsys.readouterr().err


def test_valora_con_la_descarga_reciente_sin_red(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_network(ticker: str) -> YahooRawData:
        raise AssertionError("no debe pedir nada a Yahoo")

    monkeypatch.setattr(yahoo, "fetch_yahoo", no_network)
    save_raw(_raw_of("AAA"), tmp_path / "cache")
    files = _files(tmp_path)
    cut = files.index("--from-cache")
    argv = ["AAA", *files[1:cut], *files[cut + 2 :], "--cache-dir", str(tmp_path / "cache")]
    argv += ["--model", "fcff_cfo", "--vt", "gordon"]
    assert cli.main(argv, now=NOW) == 0
    err = capsys.readouterr().err
    assert "uso la descarga del 2026-11-19 11:00 UTC" in err
    assert "No se ha podido pedir la cotización actual (sin red)" in err


def test_download_para_con_el_bloqueo_y_se_reanuda(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    pauses: list[float],
) -> None:
    from yfinance.exceptions import YFRateLimitError

    asked: list[str] = []
    limited = {"CCC"}

    def fake(ticker: str) -> YahooRawData:
        asked.append(ticker)
        if ticker in limited:
            raise YFRateLimitError()
        if ticker == "MAL":
            raise ConnectionError("sin red")
        return _raw_of(ticker)

    monkeypatch.setattr(yahoo, "fetch_yahoo", fake)
    argv = ["AAA", "MAL", "BBB", "CCC", "DDD", "--download", "--cache-dir", str(tmp_path)]
    assert cli.main([*argv, "--pause", "30"], now=NOW) == 1
    out, err = capsys.readouterr()
    assert asked == ["AAA", "MAL", "BBB", "CCC"]  # tras el bloqueo no se pide DDD
    assert pauses == [30.0] * 3
    assert "ConnectionError: sin red" in err and "HTTP 429" in err
    assert "2 de 5 tickers listos, 1 con error, 2 pendientes" in out

    limited.clear()
    asked.clear()
    assert cli.main([a for a in argv if a != "MAL"], now=NOW) == 0
    assert asked == ["CCC", "DDD"]  # continúa donde se quedó
    assert "[1/4] AAA: ya descargado" in capsys.readouterr().out


def test_download_avisa_si_la_descarga_esta_incompleta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    raw = _raw_of("AAA")
    empty = dataclasses.replace(raw, cashflow=raw.cashflow.iloc[0:0])
    monkeypatch.setattr(yahoo, "fetch_yahoo", lambda ticker: empty)
    assert cli.main(["AAA", "--download", "--cache-dir", str(tmp_path)], now=NOW) == 1
    assert "incompleta" in capsys.readouterr().err


def test_download_no_admite_from_cache(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["AAA", "--download", "--from-cache", str(tmp_path)], now=NOW) == 1
    assert "--download y --from-cache" in capsys.readouterr().err


def test_cotizacion_actual_al_reutilizar_la_descarga(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pauses: list[float]
) -> None:
    """Las cuentas son de la descarga; el precio (20 USD · 0,9 = 18 EUR), del momento."""
    asked: list[str] = []

    def price(ticker: str) -> float:
        asked.append(ticker)
        return 20.0

    monkeypatch.setattr(yahoo, "fetch_price", price)
    d = Downloader(tmp_path, NOW, DAY, 10.0)
    raw = _raw_of("AAA", 5)
    updated = d.with_current_price(raw)
    c = build_company(updated)
    assert c.balance.share_price == pytest.approx(20 * FX)
    assert c.info.price_date == NOW and c.info.data_date == NOW - timedelta(hours=5)
    assert raw.info["currentPrice"] == 11.0  # la descarga original no cambia
    d.with_current_price(_raw_of("BBB", 5))
    assert pauses == [1.0]  # pausa corta solo entre peticiones
    fresh = _raw_of("CCC", 0.1)
    assert d.with_current_price(fresh) is fresh and asked == ["AAA", "BBB"]


@pytest.mark.parametrize("price", [0.0, -1.0, float("nan")])
def test_cotizacion_no_valida_usa_la_guardada_con_aviso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, price: float
) -> None:
    monkeypatch.setattr(yahoo, "fetch_price", lambda ticker: price)
    c = build_company(Downloader(tmp_path, NOW, DAY, 10.0).with_current_price(_raw_of("AAA", 5)))
    assert c.balance.share_price == pytest.approx(11 * FX) and c.info.price_date is None
    assert any("se usa la del 2026-11-19 07:00 UTC" in w for w in c.info.data_warnings)


def test_bloqueo_al_pedir_la_cotizacion_detiene_las_peticiones(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def limited(ticker: str) -> float:
        asked.append(ticker)
        raise YahooRateLimitError("HTTP 429")

    monkeypatch.setattr(yahoo, "fetch_price", limited)
    d = Downloader(tmp_path, NOW, DAY, 10.0)
    for ticker in ("AAA", "BBB"):
        assert d.with_current_price(_raw_of(ticker, 5)).notes
    assert asked == ["AAA"] and d.blocked
    with pytest.raises(YahooRateLimitError, match="ya había bloqueado"):
        d.download(lambda: 1)
