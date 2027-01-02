"""Kd = rf + diferencial del rating sintético, calculado a mano (cifras sintéticas)."""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import pytest

from dcf.company import Company
from dcf.data.market_inputs import load_market_inputs
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs
from dcf.model.fcfe_projection import leverage_inputs
from dcf.model.synthetic_rating import RatingBand, SyntheticRatingTable
from dcf.model.wacc import compute_wacc
from dcf.reports.format import cost_of_debt_note
from dcf.reports.markdown import render_report
from dcf.valuation import fcff_cfo

REL = 1e-9
NOW = datetime(2026, 12, 31, tzinfo=UTC)
TABLE = SyntheticRatingTable(
    (RatingBand(8.0, "AAA", 0.004), RatingBand(3.0, "A-", 0.01), RatingBand(-1e5, "D", 0.19)),
    "fixture",
    NOW,
)
RATES = """
[risk_free_rate]
value = 0.03
source = "x"
date = 2026-12-01
[market_risk_premium]
value = 0.05
source = "x"
date = 2026-12-01
"""


# Compañía con el EBIT / intereses indicado en cada ejercicio (deuda 200, intereses 10).
def _with_coverage(company: Company, coverage: list[float]) -> Company:
    data = tuple(
        dataclasses.replace(d, ebit=c * d.interest_expense)
        for d, c in zip(company.debt_cost_data, coverage, strict=True)
    )
    return dataclasses.replace(company, debt_cost_data=data)


@pytest.fixture
def rated(market_inputs: MarketInputs) -> MarketInputs:
    return dataclasses.replace(market_inputs, synthetic_rating=TABLE)


def test_kd_por_rating_sintetico(company: Company, rated: MarketInputs) -> None:
    """Coberturas 2, 4, 6 y 20: mediana 5 → A-, Kd = 3 % + 1 % = 4 % (histórico 5 %).

    WACC = 5/6 · 9 % + 1/6 · 4 % · 0,75 = 7,5 % + 0,5 % = 8 %.
    """
    c = _with_coverage(company, [2.0, 4.0, 6.0, 20.0])
    w = compute_wacc(c, rated)
    assert w.cost_of_debt == pytest.approx(0.04, rel=REL)
    assert w.wacc == pytest.approx(0.08, rel=REL)
    assert w.debt_cost is not None and w.debt_cost.band is not None
    assert w.debt_cost.band.rating == "A-"
    assert w.debt_cost.historical == pytest.approx(0.05, rel=REL)
    assert leverage_inputs(c, 0.25, rated).cost_of_debt == pytest.approx(0.04, rel=REL)


@pytest.mark.parametrize(
    ("coverage", "rating"), [(8.0, "AAA"), (7.99, "A-"), (3.0, "A-"), (-2.0, "D"), (-1e9, "D")]
)
def test_tramos(coverage: float, rating: str) -> None:
    assert TABLE.band_for(coverage).rating == rating


def test_intereses_cero_se_excluyen(company: Company, rated: MarketInputs) -> None:
    data = _with_coverage(company, [5.0] * 4).debt_cost_data
    one = (dataclasses.replace(data[0], interest_expense=0.0), *data[1:])
    w = compute_wacc(dataclasses.replace(company, debt_cost_data=one), rated)
    assert w.cost_of_debt == pytest.approx(0.04, rel=REL)
    assert any("intereses 0" in x for x in w.warnings)
    none = tuple(dataclasses.replace(d, interest_expense=0.0) for d in data)
    with pytest.raises(ValueError, match="ningún ejercicio permite calcular Kd"):
        compute_wacc(dataclasses.replace(company, debt_cost_data=none), rated)


@pytest.mark.parametrize(
    "bands",
    [
        (),
        (RatingBand(3.0, "A", 0.01), RatingBand(8.0, "AAA", 0.02)),
        (RatingBand(8.0, "AAA", 0.02), RatingBand(3.0, "A", 0.01)),
        (RatingBand(8.0, "AAA", -0.01),),
        (RatingBand(float("nan"), "AAA", 0.01),),
    ],
)
def test_tabla_no_valida(bands: tuple[RatingBand, ...]) -> None:
    with pytest.raises(ValueError):
        SyntheticRatingTable(bands, "x", NOW)


def test_lee_la_tabla_del_fichero(tmp_path: Path) -> None:
    path = tmp_path / "m.toml"
    head = RATES + '[synthetic_rating]\nsource = "Damodaran"\ndate = 2026-01-05\n'
    path.write_text(
        head + 'bands = [{min_coverage = 3, rating = "A", spread = 0.01}]\n', encoding="utf-8"
    )
    table = load_market_inputs(path).synthetic_rating
    assert table is not None and table.source == "Damodaran"
    assert table.bands == (RatingBand(3.0, "A", 0.01),)
    path.write_text(RATES, encoding="utf-8")
    assert load_market_inputs(path).synthetic_rating is None
    for bad in (
        "",
        "bands = []\n",
        "bands = [{min_coverage = 3, spread = 0.01}]\n",
        'bands = [{min_coverage = 3, rating = "A", spread = "x"}]\n',
        "otra = 1\n",
    ):
        path.write_text(head + bad, encoding="utf-8")
        with pytest.raises(ValueError, match="synthetic_rating"):
            load_market_inputs(path)


def test_informe_muestra_el_rating(company: Company, rated: MarketInputs) -> None:
    c = _with_coverage(company, [5.0] * 4)
    md = render_report(c, fcff_cfo.value_company(c, rated, Assumptions(0.02), NOW))
    assert "Kd utilizado: **4,00 %** = rf + 1,00 % (rating sintético A-, cobertura" in md
    assert "Kd histórico medio" in md


def test_kd_suma_el_impago_del_estado_restado_a_la_rf(
    company: Company, rated: MarketInputs
) -> None:
    """Rupia: rf 5 % + impago 2 % + A- 1 % = 8 %; el Ke solo cambia por la rf."""
    rupee = dataclasses.replace(rated.risk_free_rate, value=0.05)
    market = dataclasses.replace(rated, risk_free_rate_by_currency={"inr": rupee})
    spread = dataclasses.replace(market, default_spread_by_currency={"inr": 0.02})
    c = _with_coverage(company, [5.0] * 4)
    without, with_spread = (compute_wacc(c, m.for_currency("INR")) for m in (market, spread))
    assert without.cost_of_debt == pytest.approx(0.06, rel=REL)
    assert with_spread.cost_of_debt == pytest.approx(0.08, rel=REL)
    assert with_spread.cost_of_equity == without.cost_of_equity
    assert compute_wacc(c, spread.for_currency("EUR")).cost_of_debt == pytest.approx(0.04, rel=REL)
    note = cost_of_debt_note(with_spread.debt_cost)
    assert note.startswith("rf + 2,00 % (impago del Estado) + 1,00 % (rating sintético A-")


@pytest.mark.parametrize("value", ["-0.01", "1.87", "true", '"x"'])
def test_default_spread_no_valido(tmp_path: Path, value: str) -> None:
    path = tmp_path / "m.toml"
    section = '[risk_free_rate_by_currency."INR"]\nvalue = 0.05\nsource = "x"\ndate = 2026-12-01\n'
    path.write_text(f"{RATES}{section}default_spread = {value}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="default_spread"):
        load_market_inputs(path)


def test_default_spread_del_repositorio() -> None:
    """Coincide con la rf: 7,28 % del bono indio − 1,87 %; euro, dólar y países Aaa, 0."""
    market = load_market_inputs(Path("config/data/market_inputs.toml"))
    india = market.for_currency("INR")
    assert india.risk_free_rate.value + india.sovereign_default_spread == pytest.approx(0.0728)
    for currency in ("EUR", "USD", "CHF", "SEK"):
        assert market.for_currency(currency).sovereign_default_spread == 0
    for currency, rate in market.risk_free_rate_by_currency.items():
        assert ("de impago" in rate.source) == (currency in market.default_spread_by_currency)
