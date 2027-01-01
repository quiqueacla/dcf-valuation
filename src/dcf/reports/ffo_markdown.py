"""Informe Markdown del modelo FFO (función pura: devuelve texto, no escribe).

Secciones: 1) compañía, 2) coste de los fondos propios (Ke) y riesgo de impago, 3) FFO
histórico y proyectado, 4) valor intrínseco, NAV de referencia, escenarios y sensibilidad.
Formato en :mod:`dcf.reports.format`.
"""

from __future__ import annotations

from dcf.company import Company
from dcf.reports.format import (
    TERMINAL_LABEL,
    amount,
    checks_block,
    company_section,
    cost_of_equity_rows,
    default_risk_rows,
    discount_rate_note,
    eur,
    num,
    pct,
    report_header,
    scenarios_block,
    sensitivity_block,
    table,
    terminal_block,
    vs_price,
    warnings_block,
)
from dcf.valuation.ffo_result import FfoValuationResult


# Sección 2: Ke por CAPM y rating sintético del que sale la probabilidad de impago.
def _cost_section(result: FfoValuationResult) -> str:
    ke, debt = result.cost_of_equity, result.debt_cost
    text = (
        "## 2. Coste de los fondos propios (Ke)\n\n"
        "El FFO ya resta los intereses: es del accionista y se descuenta a Ke, sin WACC.\n"
        + discount_rate_note(result.discount_rate)
    )
    rows = [] if ke is None else cost_of_equity_rows(ke)
    if debt is not None and debt.band is not None and debt.coverage is not None:
        rows.append(
            [
                "Rating sintético (solo para el impago)",
                debt.band.rating,
                f"Resultado operativo sin revalorizaciones / intereses, mediana "
                f"{num(debt.coverage, 2)}x",
            ]
        )
    if not rows:
        return text
    return text + "\n" + table(["Componente", "Valor", "Fuente"], rows) + "\n"


# Sección 3: del resultado operativo al FFO, en los históricos, y FFO proyectado.
def _history_section(company: Company, result: FfoValuationResult, scale: float, unit: str) -> str:
    r = result.ratios
    revenue = {h.fiscal_year: h.revenue for h in company.historicals}
    net_income = {h.fiscal_year: h.net_income for h in company.historicals}

    def row(label: str, values: list[str]) -> list[str]:
        return [label, *values]

    hist_rows = [
        row(f"Ventas ({unit})", [amount(revenue.get(y.fiscal_year), scale) for y in r.years]),
        row(
            f"Resultado operativo sin revalorizaciones ({unit})",
            [amount(y.operating_income, scale) for y in r.years],
        ),
        *(
            [
                row(
                    f"+ Amortización de los inmuebles ({unit})",
                    [amount(y.depreciation_added, scale) for y in r.years],
                )
            ]
            if r.fair_value is False
            else []
        ),
        row(
            f"− Intereses netos ({unit})", [amount(y.net_interest_expense, scale) for y in r.years]
        ),
        row(f"− Impuestos pagados ({unit})", [amount(y.income_tax, scale) for y in r.years]),
        row("Parte de los minoritarios", [pct(y.minority_share) for y in r.years]),
        row(f"**FFO** ({unit})", [f"**{amount(y.ffo, scale)}**" for y in r.years]),
        row(
            f"Net Income, con revalorizaciones ({unit})",
            [amount(net_income.get(y.fiscal_year), scale) for y in r.years],
        ),
        row(f"NAV ({unit})", [amount(y.nav, scale) for y in r.years]),
        row("NAV por acción", [eur(y.nav_per_share) for y in r.years]),
    ]
    flows = [p.flow for p in result.projections]
    proj_rows = [
        ["Crecimiento (g)", *[pct(f.growth) for f in flows]],
        [f"**FFO** ({unit})", *[f"**{amount(f.ffo, scale)}**" for f in flows]],
        ["Factor de descuento (Ke)", *[num(p.discount_factor, 4) for p in result.projections]],
        [
            f"Valor actual del FFO ({unit})",
            *[amount(p.present_value, scale) for p in result.projections],
        ],
    ]
    last = r.last
    return (
        "## 3. Históricos y proyecciones\n\n"
        "### 3.1 Históricos\n\n"
        + table(["Partida", *[str(y.fiscal_year) for y in r.years]], hist_rows)
        + "\n\n### 3.2 Proyecciones\n\n"
        f"FFO de partida ({last.fiscal_year}) = {amount(last.pretax_ffo, scale)} antes de "
        f"impuestos × (1 − {pct(r.tax_rate)} de impuesto normal) × (1 − "
        f"{pct(last.minority_share)} de minoritarios) = **{amount(r.base_ffo, scale)} {unit}**. "
        "Crece a g: la subida de las rentas de los inmuebles actuales. Crecer más exige "
        "comprar o construir, y eso no se valora. No se usan las ventas de los analistas.\n\n"
        + table(["Partida", *[f"{f.fiscal_year}e" for f in flows]], proj_rows)
        + "\n"
        + warnings_block("Avisos", result.warnings)
    )


# Subsección del NAV: cálculo, por acción y comparación con la cotización y con el valor.
def _nav_block(company: Company, result: FfoValuationResult, scale: float, unit: str) -> str:
    title = "\n### NAV de referencia\n\n"
    last, nav = result.ratios.last, result.nav_per_share
    if last.nav is None or nav is None:
        return (
            title + "No se calcula: necesita los inmuebles a valor de mercado en el balance y las "
            "acciones en circulación al cierre.\n"
        )
    year = company.property_data[-1]
    price = company.balance.share_price
    rows = [
        [f"Fondos propios de la dominante ({unit})", amount(year.stockholders_equity, scale)],
        [f"+ Impuestos diferidos netos ({unit})", amount(year.net_deferred_tax, scale)],
        [f"− Fondo de comercio e intangibles ({unit})", amount(year.intangible_assets, scale)],
        [f"**NAV** ({unit})", f"**{amount(last.nav, scale)}**"],
        ["÷ Acciones en circulación al cierre (millones)", _millions(year.shares_outstanding)],
        ["**NAV por acción**", f"**{eur(nav)}**"],
        ["Cotización frente al NAV", pct(price / nav - 1.0) if nav > 0 else "—"],
        [
            "Valor intrínseco (FFO) frente al NAV",
            pct(result.value_per_share / nav - 1.0) if nav > 0 else "—",
        ],
    ]
    return (
        title + f"Lo que quedaría por acción si se vendieran los inmuebles al valor de tasación "
        f"de {last.fiscal_year} y se pagara la deuda. No interviene en el valor intrínseco.\n\n"
        + table(["Concepto", "Valor"], rows)
        + "\n"
    )


# Número de acciones en millones.
def _millions(shares: float | None) -> str:
    return num(None if shares is None else shares / 1e6, 2)


# Sección 4: valor por acción, NAV, valor terminal, comprobaciones, escenarios y sensibilidad.
def _value_section(company: Company, result: FfoValuationResult, scale: float, unit: str) -> str:
    b, price = company.balance, company.balance.share_price
    pv_flows = sum(p.present_value for p in result.projections)
    base_per_share = result.ratios.base_ffo / b.diluted_shares
    method = TERMINAL_LABEL[result.terminal.method.value]
    rows = [
        [f"Valor actual de los FFO ({unit})", amount(pv_flows, scale)],
        [f"Valor terminal, {method} ({unit})", amount(result.terminal_value, scale)],
        [f"Valor actual del valor terminal ({unit})", amount(result.terminal_value_present, scale)],
        ["Peso del valor terminal sobre los fondos propios", pct(result.terminal_value_weight)],
        [f"**Valor de los fondos propios** ({unit})", f"**{amount(result.equity_value, scale)}**"],
        *default_risk_rows(result.equity_value, result.default_probability, scale, unit),
        ["÷ Acciones diluidas (millones)", num(b.diluted_shares / 1e6, 2)],
        ["**Valor intrínseco por acción**", f"**{eur(result.value_per_share)}**"],
        ["Cotización", eur(price)],
        ["Diferencia valor intrínseco vs. cotización", vs_price(result.value_per_share, price)],
        ["FFO de partida por acción", eur(base_per_share)],
        ["Cotización / FFO (veces)", num(price / base_per_share, 2)],
    ]
    return (
        "## 4. Valor intrínseco\n\n"
        "### 4.1 Del FFO al valor por acción\n\n"
        "No hay puente de deuda ni caja: los intereses ya están restados del FFO.\n\n"
        + table(["Concepto", "Valor"], rows)
        + "\n"
        + _nav_block(company, result, scale, unit)
        + terminal_block(
            result.terminal, "Ke", result.assumptions.terminal_growth, scale, unit, "FFO"
        )
        + checks_block(result.checks)
        + scenarios_block(result.scenarios, "Ke", "Fondos propios", price, scale, unit)
        + sensitivity_block(result.sensitivity, "Ke")
    )


# Informe FFO completo en Markdown.
def render_ffo_report(company: Company, result: FfoValuationResult, scale: float, unit: str) -> str:
    """Genera el informe de una valoración FFO.

    Args:
        company: Compañía valorada (datos de entrada).
        result: Resultado de :func:`dcf.valuation.ffo.value_company`.
        scale: Divisor de los importes para mostrarlos (1e6 = millones).
        unit: Etiqueta de la unidad de los importes.

    Returns:
        Texto Markdown con las cuatro secciones del informe.
    """
    header = report_header(
        company,
        "FFO",
        result.valuation_date,
        result.data_date,
        result.source,
        result.code_version,
        result.assumptions,
        unit,
    )
    sections = [
        company_section(company, scale, unit),
        _cost_section(result),
        _history_section(company, result, scale, unit),
        _value_section(company, result, scale, unit),
    ]
    return header + "\n" + "\n".join(sections)
