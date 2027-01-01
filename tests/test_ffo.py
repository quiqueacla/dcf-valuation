"""Modelo FFO sobre una inmobiliaria sintética, calculado a mano (tolerancia relativa 1e-9).

Cifras inventadas y redondas (no son de ninguna entidad real):

- 2024: resultado operativo 100, intereses netos 20, impuesto 0. Tipo 0 %.
- 2025: resultado operativo 110, intereses netos 30, impuesto 8. FFO antes de impuestos 80, tipo
  10 %. Minoritarios 100 / (900 + 100) = 10 %. FFO 2025 = (80 − 8) · 0,9 = 64,8.
- FFO de partida = 80 · (1 − 5 %, mediana de 0 % y 10 %) · 0,9 = 68,4.
- Ke = 3 % + 1,2 · 5 % = 9 %; g = 2 %. Con crecimiento constante el valor no depende del
  horizonte: 68,4 · 1,02 / 0,07 = 996,6857… → 9,97 € por acción (100 acciones).
- NAV = 900 + 50 − 10 = 940; entre 94 acciones al cierre, 10,00 €.
- Inmuebles a coste (amortización 60 sobre 2.000, 3 %): tipos 0 y 8/140, mediana 4/140;
  FFO de partida = 140 · (1 − 4/140) · 0,9 = 122,4.
"""

import dataclasses
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from dcf.company import (
    BalanceSnapshot,
    Company,
    CompanyInfo,
    CompanyType,
    DebtCostYear,
    HistoricalYear,
    PropertyYear,
    TerminalMethod,
    ValuationModel,
)
from dcf.data.company_types import load_company_type_rules
from dcf.data.yahoo import YahooRawData, build_company
from dcf.model.assumptions import Assumptions
from dcf.model.cost_of_equity import MarketInputs, MarketRate
from dcf.model.ffo_projection import compute_ffo_ratios, project_ffo
from dcf.model.synthetic_rating import RatingBand, SyntheticRatingTable
from dcf.model.terminal_methods import TerminalOptions
from dcf.reports.markdown import render_report
from dcf.reports.summary import render_summary, summary_frame, summary_row
from dcf.valuation.ffo import value_company
from dcf.valuation.ffo_result import FfoValuationResult
from dcf.valuation.run import run_valuation
from dcf.valuation.scenarios import ScenarioConfig, ScenarioMode
from tests.test_yahoo import FX, _raw

REL = 1e-9
NOW = datetime(2026, 11, 19, tzinfo=UTC)
VALUE = 68.4 * 1.02 / 0.07 / 100
COST = ScenarioConfig(frozenset({ScenarioMode.COST}), 0.01, 0.005)


# Ejercicio de la inmobiliaria sintética, con los inmuebles a valor de mercado.
def _property(year: int, operating: float, interest: float, tax: float) -> PropertyYear:
    return PropertyYear(
        fiscal_year=year,
        operating_income=operating,
        net_interest_expense=interest,
        income_tax=tax,
        depreciation_amortization=1.0,
        investment_properties=2000.0,
        stockholders_equity=900.0,
        minority_interest=100.0,
        net_deferred_tax=50.0,
        intangible_assets=10.0,
        shares_outstanding=94.0,
    )


@pytest.fixture
def reit() -> Company:
    info = CompanyInfo(
        country="Spain",
        ticker="REIT",
        name="Inmuebles Sintéticos Socimi",
        source="fixture",
        data_date=NOW,
        original_currency="EUR",
        fx_rate_to_eur=1.0,
        fx_date=None,
        company_type=CompanyType.REAL_ESTATE,
        valuation_model=ValuationModel.FFO,
        terminal_method=TerminalMethod.GORDON,
    )
    balance = BalanceSnapshot(
        balance_date=datetime(2025, 12, 31, tzinfo=UTC),
        cash=None,
        total_debt=900.0,
        minority_interest=100.0,
        diluted_shares=100.0,
        share_price=8.0,
        beta=1.2,
    )
    return Company(
        info=info,
        historicals=(
            HistoricalYear(2024, 150.0, 300.0, None, None, 25.0, None, None, 900.0),
            HistoricalYear(2025, 160.0, -500.0, None, None, 40.0, None, None, 900.0),
        ),
        debt_cost_data=(
            DebtCostYear(2024, 900.0, 25.0, 100.0, 80.0, 0.0),
            DebtCostYear(2025, 900.0, 40.0, 110.0, 80.0, 8.0),
        ),
        balance=balance,
        property_data=(_property(2024, 100.0, 20.0, 0.0), _property(2025, 110.0, 30.0, 8.0)),
    )


# Cambia datos del último ejercicio.
def _with_last(company: Company, **changes: float | None) -> Company:
    *first, last = company.property_data
    new = dataclasses.replace(last, **changes)  # type: ignore[arg-type]
    return dataclasses.replace(company, property_data=(*first, new))


def test_ffo_y_nav_a_mano(reit: Company) -> None:
    r = compute_ffo_ratios(reit)
    assert r.ffo_by_year == pytest.approx({2024: 80 * 0.9, 2025: 64.8}, rel=REL)
    assert r.tax_rate == pytest.approx(0.05, rel=REL)
    assert r.base_ffo == pytest.approx(68.4, rel=REL)
    assert r.fair_value is True and r.warnings == ()
    assert r.last.nav == pytest.approx(940.0) and r.last.nav_per_share == pytest.approx(10.0)


@pytest.mark.parametrize("years", [2, 5, 10])
def test_valor_a_mano_no_depende_del_horizonte(
    reit: Company, market_inputs: MarketInputs, years: int
) -> None:
    r = value_company(reit, market_inputs, Assumptions(0.02, years), NOW)
    assert r.discount_rate.value == pytest.approx(0.09)
    assert r.value_per_share == pytest.approx(VALUE, rel=REL)
    assert r.nav_per_share == pytest.approx(10.0)


def test_inmuebles_a_coste_suman_amortizacion_y_no_tienen_nav(
    reit: Company, market_inputs: MarketInputs
) -> None:
    years = tuple(
        dataclasses.replace(p, depreciation_amortization=60.0) for p in reit.property_data
    )
    at_cost = dataclasses.replace(reit, property_data=years)
    r = value_company(at_cost, market_inputs, Assumptions(0.02), NOW)
    assert r.ratios.base_ffo == pytest.approx(122.4, rel=REL)
    assert r.nav_per_share is None
    assert any("a coste" in w for w in r.warnings)
    md = render_report(at_cost, r)
    assert "+ Amortización de los inmuebles" in md and "No se calcula" in md


@pytest.mark.parametrize("field", ["depreciation_amortization", "investment_properties"])
def test_sin_criterio_contable_no_hay_nav(reit: Company, field: str) -> None:
    r = compute_ffo_ratios(_with_last(reit, **{field: None}))
    assert r.fair_value is None and r.last.nav is None
    assert r.base_ffo == pytest.approx(68.4, rel=REL)
    assert any("no se sabe" in w for w in r.warnings)


def test_devolucion_de_impuestos_no_aumenta_el_ffo_de_partida(reit: Company) -> None:
    years = tuple(dataclasses.replace(p, income_tax=-8.0) for p in reit.property_data)
    r = compute_ffo_ratios(dataclasses.replace(reit, property_data=years))
    assert r.tax_rate == 0.0 and r.base_ffo == pytest.approx(72.0, rel=REL)


def test_minoritarios_negativos_no_aumentan_el_ffo(reit: Company) -> None:
    assert compute_ffo_ratios(_with_last(reit, minority_interest=-50.0)).last.minority_share == 0.0


def test_ffo_no_positivo_es_error(reit: Company) -> None:
    with pytest.raises(ValueError, match="no cubren los gastos"):
        compute_ffo_ratios(_with_last(reit, net_interest_expense=120.0))


def test_sin_datos_de_inmobiliaria_es_error(reit: Company) -> None:
    with pytest.raises(ValueError, match="datos de inmobiliaria"):
        compute_ffo_ratios(dataclasses.replace(reit, property_data=()))


def test_horizonte_invalido() -> None:
    with pytest.raises(ValueError, match="projection_years"):
        project_ffo(1.0, 2025, 0, 0.02)


@pytest.mark.parametrize("g", [0.03, 0.09])
def test_g_no_valido_es_error(reit: Company, market_inputs: MarketInputs, g: float) -> None:
    with pytest.raises(ValueError):
        value_company(reit, market_inputs, Assumptions(g), NOW)


def test_ajuste_por_impago(reit: Company, market_inputs: MarketInputs) -> None:
    """Coberturas 100/25 = 4 y 110/40 = 2,75: mediana 3,375 → tramo con p = 20 %."""
    bands = (RatingBand(3.0, "A", 0.01, 0.2), RatingBand(-1e5, "D", 0.1, 0.9))
    table = SyntheticRatingTable(bands, "fixture", NOW)
    market = dataclasses.replace(market_inputs, synthetic_rating=table)
    r = value_company(reit, market, Assumptions(0.02), NOW, COST)
    assert r.default_probability == 0.2
    assert r.value_per_share == pytest.approx(VALUE * 0.8, rel=REL)
    assert r.scenarios[1].value_per_share == pytest.approx(VALUE * 0.8, rel=REL)
    assert "Rating sintético (solo para el impago)" in render_report(reit, r)


def test_multiplo_y_value_driver(reit: Company, market_inputs: MarketInputs) -> None:
    ten = MarketRate(10.0, "fixture", NOW)
    options = TerminalOptions(TerminalMethod.MULTIPLE, multiple=ten)
    r = value_company(reit, market_inputs, Assumptions(0.02, 2), NOW, terminal=options)
    ffo_1, ffo_2 = 68.4 * 1.02, 68.4 * 1.02**2
    assert r.equity_value == pytest.approx(ffo_1 / 1.09 + 11 * ffo_2 / 1.09**2, rel=REL)
    assert "P/FFO" in render_report(reit, r)
    with pytest.raises(ValueError, match="Falta el ROE"):
        value_company(
            reit,
            market_inputs,
            Assumptions(0.02),
            NOW,
            terminal=TerminalOptions(TerminalMethod.VALUE_DRIVER),
        )


def test_informe_y_resumen(reit: Company, market_inputs: MarketInputs) -> None:
    r = run_valuation(reit, market_inputs, Assumptions(0.02), NOW, COST)
    assert isinstance(r, FfoValuationResult)
    md = render_report(reit, r)
    assert "# Valoración DCF (FFO)" in md and "Aviso de modelo" not in md
    assert "| **NAV por acción** | **10,00 €** |" in md
    assert "| Cotización frente al NAV | -20,00 % |" in md
    row = summary_row(reit, r, "fixture")
    assert row.model == "ffo" and row.nav_per_share == pytest.approx(10.0)
    assert "## NAV de referencia (inmobiliarias)" in render_summary([row], NOW, "x")
    assert summary_frame([row])["nav_eur"].iloc[0] == pytest.approx(10.0)


# Respuesta de Yahoo de una SOCIMI: añade las filas del modelo ffo a la empresa sintética (USD).
def _reit_raw(drop: tuple[str, ...] = ()) -> YahooRawData:
    raw = _raw()
    income, cashflow, balance = (
        df.copy() for df in (raw.income_stmt, raw.cashflow, raw.balance_sheet)
    )
    income.loc["Operating Income"] = [100.0] * 5
    income.loc["Net Interest Income"] = [-8.0] * 5
    cashflow.loc["Taxes Refund Paid"] = [-3.0] * 5
    balance.loc["Investment Properties"] = [9000.0] * 5
    balance.loc["Non Current Deferred Taxes Liabilities"] = [40.0] * 5
    balance.loc["Goodwill And Other Intangible Assets"] = [5.0] * 5
    balance.loc["Ordinary Shares Number"] = [90.0] * 5
    frames: list[pd.DataFrame] = [
        df.drop(index=[row for row in drop if row in df.index])
        for df in (income, cashflow, balance)
    ]
    info = {**raw.info, "sectorKey": "real-estate", "industryKey": "reit-office"}
    return dataclasses.replace(
        raw, info=info, income_stmt=frames[0], cashflow=frames[1], balance_sheet=frames[2]
    )


RULES = load_company_type_rules(Path(__file__).parents[1] / "config/company_types.toml")


def test_carga_de_yahoo() -> None:
    c = build_company(_reit_raw(), type_rules=RULES)
    assert c.info.valuation_model is ValuationModel.FFO
    assert c.info.terminal_method is TerminalMethod.GORDON
    last = c.property_data[-1]
    assert len(c.property_data) == 4
    assert last.operating_income == pytest.approx(100 * FX)
    assert last.net_interest_expense == pytest.approx(8 * FX)
    assert last.income_tax == pytest.approx(3 * FX)
    assert last.net_deferred_tax == pytest.approx(40 * FX)
    assert last.shares_outstanding == 90.0  # acciones: no se convierten
    # La cobertura usa el resultado sin revalorizaciones, no el EBIT (150).
    assert c.debt_cost_data[-1].ebit == pytest.approx(100 * FX)
    assert c.revenue_estimates == ()
    assert any("Inmobiliaria (2025" in w and "Assets" in w for w in c.info.data_warnings)


def test_carga_con_filas_alternativas() -> None:
    c = build_company(_reit_raw(("Net Interest Income", "Taxes Refund Paid")), type_rules=RULES)
    last = c.property_data[-1]
    assert last.net_interest_expense == pytest.approx(10 * FX)  # intereses brutos
    assert last.income_tax == pytest.approx(35 * FX)  # Tax Provision
    text = " ".join(c.info.data_warnings)
    assert "sin descontar los cobrados" in text and "incluye impuestos diferidos" in text


def test_impuestos_pagados_en_cuentas_de_eeuu() -> None:
    raw = _reit_raw(("Taxes Refund Paid",))
    raw.cashflow.loc["Income Tax Paid Supplemental Data"] = [4.0] * 5
    c = build_company(raw, type_rules=RULES)
    assert c.property_data[-1].income_tax == pytest.approx(4 * FX)


def test_sin_resultado_operativo_es_error() -> None:
    with pytest.raises(ValueError, match="Operating Income"):
        build_company(_reit_raw(("Operating Income",)), type_rules=RULES)


def test_datos_no_finitos_o_negativos_son_error(reit: Company) -> None:
    with pytest.raises(ValueError, match="operating_income"):
        _with_last(reit, operating_income=np.nan)
    with pytest.raises(ValueError, match="investment_properties"):
        _with_last(reit, investment_properties=-1.0)
