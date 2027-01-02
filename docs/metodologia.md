# Metodología del modelo DCF

Qué calcula la aplicación, con qué fórmulas y supuestos, y dónde falla. Es la referencia del
modelo; cómo instalarlo y usarlo está en el [manual de usuario](manual_usuario.md) y la teoría
de partida, en [dcf_metodos.md](dcf_metodos.md).

> Herramienta educativa y analítica. Sus resultados no son recomendación de inversión.

Tasas en decimal en los ficheros (0.08 = 8 %). Importes en EUR.

**Contenido**

- [Visión general](#visión-general)
- [1. Datos históricos](#1-datos-históricos)
- [2. Ratios históricos](#2-ratios-históricos)
- [3. Proyección de ventas](#3-proyección-de-ventas)
- [4. Tasa de descuento](#4-tasa-de-descuento)
- [5. Descuento y valor de empresa](#5-descuento-y-valor-de-empresa)
- [6. Valor por acción](#6-valor-por-acción)
- [7. Sensibilidad](#7-sensibilidad)
- [8. Escenarios](#8-escenarios)
- [9. Informe](#9-informe)
- [10. Modelo `fcfe_fin`: bancos y aseguradoras](#10-modelo-fcfe_fin-bancos-y-aseguradoras)
- [11. Modelo `fcff`: industriales](#11-modelo-fcff-industriales)
- [12. Valor terminal y comprobaciones de consistencia](#12-valor-terminal-y-comprobaciones-de-consistencia)
- [13. Modelo `fcfe`: industriales con mucha deuda](#13-modelo-fcfe-industriales-con-mucha-deuda)
- [14. Modelo `ffo`: inmobiliarias](#14-modelo-ffo-inmobiliarias)
- [15. Ejemplo completo: Indra](#15-ejemplo-completo-indra)
- [16. Parámetros del modelo](#16-parámetros-del-modelo)
- [17. Fiabilidad, limitaciones y pendiente](#17-fiabilidad-limitaciones-y-pendiente)
- [18. Mapa del código](#18-mapa-del-código)

## Visión general

El modelo es un **descuento de flujos de caja (DCF) con un horizonte de 10 años en tres tramos**: dos años
con previsión de analistas, un tramo de crecimiento histórico hasta el año 5 y una bajada
gradual hasta el crecimiento perpetuo en el año 10. Después, un valor terminal.

Valor = Σ Flujo_k / (1 + r)^k + VT / (1 + r)^10, con k = 1..10

| Paso | Qué hace | Sección |
|---|---|---|
| 1 | Descarga de Yahoo 4 ejercicios, cotización, beta y previsión de ventas; pasa todo a EUR | §1 |
| 2 | Clasifica la empresa y elige el modelo de flujo y el método de valor terminal | §1 |
| 3 | Calcula márgenes y ratios históricos (medianas) | §2 |
| 4 | Proyecta las ventas 10 años y, con los ratios, los flujos; la inversión converge a la que exige el crecimiento final | §3, §10, §11, §13, §14 |
| 5 | Calcula la tasa de descuento: rf de la moneda, beta, prima país y rating de la deuda | §4 |
| 6 | Calcula el valor terminal, limitando la rentabilidad a perpetuidad | §12 |
| 7 | Descuenta, resta la deuda, ajusta por la probabilidad de impago y divide entre las acciones | §5, §6 |
| 8 | Repite con otras tasas y crecimientos: sensibilidad y escenarios | §7, §8 |
| 9 | Comprueba la coherencia y avisa de lo que no encaja | §12 |

**Modelo por defecto según la empresa** (`config/company_types.toml`; se fuerza con `--model` y
`--vt`):

| Empresa | Modelo | Valor terminal | Tasa |
|---|---|---|---|
| Industrial (y todo lo que no encaja en otro tipo) | `fcff` | `gordon_value_driver` | WACC |
| Banco o aseguradora | `fcfe_fin` | `gordon` | Ke |
| Inmobiliaria que vive de alquilar (SOCIMI, REIT) | `ffo`, con el NAV como referencia | `gordon` | Ke |
| Resto del sector inmobiliario (promotoras, servicios) | `fcff`, con aviso de modelo no adecuado | `gordon_value_driver` | WACC |

**Los cinco modelos de flujo:**

| Modelo | Para | Flujo | Tasa | Sección |
|---|---|---|---|---|
| `fcff` | Industriales | EBIT·(1−t) + D&A − Capex − ΔNWC | WACC | §11 |
| `fcff_cfo` | Industriales, como contraste | Net Income × (FCFF / Net Income histórico) | WACC | §2, §3 |
| `fcfe` | Industriales con mucha deuda o deuda cambiante | FCFF − Int·(1−t) + ΔDeuda neta | Ke | §13 |
| `fcfe_fin` | Bancos y aseguradoras | Net Income − g · fondos propios | Ke | §10 |
| `ffo` | Inmobiliarias | Resultado operativo sin revalorizaciones − intereses − impuestos − minoritarios | Ke | §14 |

**Los tres métodos de valor terminal**, combinables con cualquier modelo (§12):

| VT | Fórmula |
|---|---|
| `gordon` | CF_N · (1 + g) / (r − g) |
| `gordon_value_driver` | Beneficio_N · (1 + g) · (1 − g / RONIC) / (r − g) |
| `vt_mult` | Múltiplo × EBITDA_N (FCFF), × Net Income_N (FCFE) o × FFO_N (`ffo`) |

**Principios:**

- **No se inventan datos.** Cada cifra sale de Yahoo o de un fichero con valor, fuente y fecha.
  Si falta una imprescindible, error; si se sustituye o se excluye algo, aviso.
- **Medianas, no medias,** en los ratios que se proyectan: un año atípico no arrastra la
  proyección.
- **Prudencia a perpetuidad:** ninguna ventaja competitiva se mantiene entera para siempre
  (límite del RONIC) y ninguna acción se descuenta por debajo del mercado de su país (suelo de
  Ke).
- **El usuario manda:** g, tasa, RONIC, múltiplo, beta y modelo se pueden fijar a mano, y el
  informe lo dice.

## 1. Datos históricos

Por cada ejercicio histórico (4 años anuales de Yahoo Finance):

| Dato | Significado |
|---|---|
| Revenues | Ventas |
| Net Income | Beneficio neto |
| CFO | Flujo de caja de operaciones |
| Capex | Inversión en activo fijo (importe positivo = salida de caja) |
| Intereses | Gasto financiero por intereses |
| Emisión de deuda | Deuda nueva obtenida en el año |
| Reembolso de deuda | Deuda devuelta en el año (importe positivo) |

### Correspondencia con Yahoo Finance

"Obligatorio" se refiere a los modelos `fcff`, `fcff_cfo` y `fcfe`, salvo que se indique.
Con `fcfe_fin` solo son obligatorios ventas, Net Income, fondos propios, acciones diluidas y
cotización; el resto se carga si está (`None` si no). Los datos propios de `ffo` están en §14.

| Dato del modelo | Fila de Yahoo | Estado | Tratamiento |
|---|---|---|---|
| Ventas | Total Revenue; si le falta algún año, Operating Revenue en **todos** (con aviso) | income_stmt | Obligatorio |
| Net Income | Net Income (atribuible a la dominante) | income_stmt | Obligatorio |
| Fondos propios | Stockholders Equity (atribuibles a la dominante) | balance_sheet | Obligatorio en fcfe_fin (cada año); opcional en el resto (ROIC / ROE del value driver, §12) |
| Intereses | Interest Expense | income_stmt | Valor absoluto. Si falta: Kd por defecto × deuda total del año (ver abajo); sin Kd por defecto, error |
| EBIT | EBIT | income_stmt | Obligatorio |
| BAI | Pretax Income | income_stmt | Obligatorio |
| Provisión de impuestos | Tax Provision | income_stmt | Obligatorio |
| Acciones diluidas | Diluted Average Shares (último ejercicio) | income_stmt | Obligatorio |
| CFO | Operating Cash Flow | cashflow | Obligatorio solo en fcff_cfo |
| D&A | Depreciation And Amortization (cashflow; si no, income_stmt) | cashflow | Obligatorio en fcff y fcfe |
| Clientes | Accounts Receivable | balance_sheet | Obligatorio en fcff y fcfe |
| Existencias | Inventory | balance_sheet | 0 con aviso si falta (empresas sin existencias) |
| Proveedores | Accounts Payable; si falta, Payables o Payables And Accrued Expenses (con aviso) | balance_sheet | Obligatorio en fcff y fcfe |
| Otros activos operativos | Other Receivables, Taxes Receivable (solo si hay Accounts Receivable), Prepaid Assets, Other Current Assets | balance_sheet | 0 con aviso cada fila que falte |
| Otros pasivos operativos | Other Payable y Total Tax Payable (solo si hay Accounts Payable: Payables ya los incluye), Other Current Liabilities, Current Provisions | balance_sheet | 0 con aviso cada fila que falte |
| Capex | Capital Expenditure; si falta, Capital Expenditure Reported y luego Purchase Of PPE (con aviso) | cashflow | Obligatorio, valor absoluto |
| Emisión de deuda | Issuance Of Debt | cashflow | 0 con aviso si falta |
| Reembolso de deuda | Repayment Of Debt | cashflow | 0 con aviso si falta, valor absoluto |
| Deuda total | Total Debt (incluye arrendamientos NIIF 16); si falta, deuda a corto + largo plazo (ver abajo) | balance_sheet | Obligatorio; 0 con aviso si no hay ninguna fila de deuda |
| Caja | Cash Cash Equivalents And Short Term Investments | balance_sheet | Obligatorio |
| Minoritarios | Minority Interest | balance_sheet | 0 con aviso si falta; negativo aceptado con aviso |
| Cotización | info.currentPrice; al reutilizar una descarga, último precio de history | info | Obligatorio |
| Beta | info.beta | info | Opcional en la carga; el modo de `[beta]` decide (§4) |
| Ventas estimadas +1, +2 | revenue_estimate "0y", "+1y" (avg), ajustadas con yearAgoRevenue (§3) | revenue_estimate | Opcional, aviso si falta |

- **Años:** los 4 últimos ejercicios comunes a los tres estados; el ejercicio se identifica por el
  año de la fecha de cierre. Si falta un dato obligatorio en esos años, error.
- **Arrendamientos como deuda:** bajo NIIF 16 el CFO no resta los pagos de alquiler (van a
  financiación), así que se tratan como deuda en D, Kd y el puente a fondos propios.
- **Cotización actual:** el margen y toda comparación con el precio usan la cotización del
  momento de valorar, aunque las cuentas sean de una descarga anterior. Si la descarga tiene más de
  `PRICE_MAX_AGE_MINUTES`, se pide solo el precio; si falla, se usa el guardado, con aviso.
  También cambia E en el WACC y en la beta. `--from-cache` usa siempre el precio guardado. El
  valor intrínseco es el de la fecha del último balance: no se capitaliza hasta hoy.
- **Moneda:** importes de estados en `financialCurrency`; cotización en `currency` (las
  subunidades como GBp se pasan a la unidad principal); estimaciones en su columna `currency`.
  Cada moneda ≠ EUR se convierte con el cambio `{MONEDA}EUR=X` de Yahoo en el momento de la
  descarga, que queda registrado.
- **Intereses ausentes:** algunas empresas (p. ej. Apple desde 2024) no desglosan el gasto por
  intereses. Si `config/data/market_inputs.toml` incluye `[default_cost_of_debt]`, se estiman
  como Intereses_i = Kd_defecto · Deuda total_i, con aviso. Así el FCFF_i y el Kd_i de ese año
  son coherentes (Kd_i = Kd_defecto).
- **Ventas ausentes:** Yahoo no publica «Total Revenue» en algunas financieras españolas (SAN.MC,
  BBVA.MC, CABK.MC) o solo en un año (MAP.MC). Se usa «Operating Revenue», que en un banco es
  margen de intereses + resto de ingresos. No se mezclan las dos filas: en algunas empresas
  difieren mucho (BNP.PA) y falsearían el crecimiento. Los analistas pueden usar otra
  definición de ingresos: ver el ajuste de §3.
- **Deuda total ausente:** Yahoo deja vacío «Total Debt» en algunos años (XOM, ISRG, MNST).
  Se suman la deuda a corto («Current Debt And Capital Lease Obligation» o, si no está,
  «Current Debt») y a largo plazo («Long Term Debt And Capital Lease Obligation» o «Long Term
  Debt»), con arrendamientos como «Total Debt». Sin ninguna de esas filas, la empresa no
  tiene deuda ese año: 0 con aviso.
- **Proveedores y Capex ausentes:** «Payables» ya incluye «Other Payable» y «Total Tax
  Payable», que entonces no se suman aparte (no se cuentan dos veces). «Capital Expenditure
  Reported» es el importe que publica la empresa; «Purchase Of PPE» puede no incluir el
  inmovilizado inmaterial ni la exploración (DVN: 322 M$ frente a 3.592 M$ declarados).
- **Minoritarios negativos:** filiales con socios externos y patrimonio negativo (AENA.MC,
  GILD). Se aceptan con aviso; en el puente suman al valor de los fondos propios.
- **Acciones diluidas:** media diluida del último ejercicio (NIC 33). No recoge recompras ni
  emisiones posteriores al cierre.
- **Tipo de empresa:** se guardan `info.sector` e `info.industry` y se clasifica la empresa como
  `industrial`, `banco`, `aseguradora`, `inmobiliaria` o `inmobiliaria_otras` con la tabla `config/company_types.toml`,
  que usa las claves `industryKey` (primero) y `sectorKey`. Lo que no encaja es `industrial`;
  sin sector ni industria queda sin clasificar, con aviso. Si Yahoo pone a una empresa en una
  industria que no es la suya, `[industry_override."TICKER"]` la corrige, con aviso, para el tipo,
  el modelo y la beta sectorial: Cellnex figura como servicios inmobiliarios y se trata como
  `telecom-services`. La misma tabla fija el modelo y el
  VT de cada tipo (`model` y `vt`): `fcfe_fin` con `gordon` para bancos y aseguradoras; `ffo`
  con `gordon` para inmobiliarias; el resto (empresas sin clasificar incluidas) usa `[default]`:
  `fcff` con `gordon_value_driver`.
  Las financieras no bancarias con balance financiero (`capital-markets`,
  `asset-management`, `credit-services`: GS, BLK, AXP…) se clasifican como `banco`; las
  bolsas y proveedores de datos y los corredores de seguros siguen como industriales. Modelos
  adecuados: industrial → fcff, fcff_cfo o fcfe; banco y aseguradora → fcfe_fin;
  inmobiliaria → ffo; inmobiliaria_otras → ninguno (§14). Si el modelo aplicado no es adecuado para el tipo
  (o el tipo no se ha clasificado), se valora igual, pero el informe y el resumen de la línea
  de comandos lo avisan.

## 2. Ratios históricos

Para cada año histórico *i*:

- Crecimiento de ventas: g_i = Ventas_i / Ventas_{i−1} − 1 (con 4 años hay 3 crecimientos: −3, −2, −1)
- Margen neto: m_i = Net Income_i / Ventas_i
- Tipo impositivo efectivo: t_i = Provisión de impuestos_i / BAI_i
- FCFF histórico: FCFF_i = CFO_i + Intereses_i · (1 − t_i) − Capex_i
- Conversión a caja: c_i = FCFF_i / Net Income_i

Se suman los intereses después de impuestos porque el CFO ya los ha restado y el FCFF es el
flujo para todos los financiadores (accionistas y acreedores).

Se usan **medianas** de los años válidos: ḡ_hist, m̄, c̄. Con 4 años, la mediana es la
media de los dos valores centrales, así que un año atípico (p. ej. un circulante que
infla el CFO o un beneficio extraordinario) no arrastra el ratio que se proyecta. Lo
mismo se aplica a los ratios de §10, §11 y §13 y al ROIC / ROE de §12.

**Años excluidos** (se avisa en el resultado; si no queda ningún año válido, error):

- BAI_i ≤ 0, o t_i fuera de [0, 1]: no se puede calcular FCFF_i, el año no entra en c̄.
- Net Income_i ≤ 0: c_i no tiene sentido económico, el año no entra en c̄.
- El margen neto sí incluye años con pérdidas (un margen negativo es información válida).

**Tipo legal de respaldo.** En `fcff` y `fcfe`, si ningún año da un t_i válido (pérdidas todos los
años, o impuesto negativo), t es el tipo legal del país de la sede, `[statutory_tax_rate."PAÍS"]`
de `market_inputs.toml`, con aviso; si falta, error. Vale para el NOPAT, el WACC y la beta
reapalancada. Con un solo año válido se usa ese año, no el legal.

- **Fuente:** Damodaran, columna «Corporate Tax Rate» de la misma tabla que la prima país. El
  repositorio incluye Europa y los principales mercados; quedan fuera los países con un 0 % y el resto.
- **Motivo:** a largo plazo una empresa con beneficios paga el tipo legal; con t = 0 se
  sobrevaloraría.
- **Limitaciones:** es el del país de la sede, no el de donde opera. No recoge regímenes especiales
  (una SOCIMI tributa casi a 0) ni las bases negativas pendientes, así que puede infravalorar.
- `fcff_cfo` no lo usa: necesita el t_i de algún año para su FCFF / Net Income, y sin él da error.

## 3. Proyección de ventas

Horizonte de 10 años, común a todos los modelos. El `ffo` no proyecta ventas: su flujo crece a g
desde el primer año (§14).

**Ventas:**

- Con estimaciones de analistas: Ventas_{+1} (ejercicio en curso) y Ventas_{+2} salen de ellas,
  aplicando su **crecimiento** a las ventas publicadas:
  Ventas_{+k} = Estimadas_{+k} · Ventas_0 / Base_0, con Ventas_0 las publicadas del último año y
  Base_0 las de ese año según los analistas (`yearAgoRevenue`). Los analistas pueden usar otra
  definición de ingresos (SAN.MC 2025: 62.390 M€ frente a 60.023 M€) y su cifra absoluta
  mezclaría ese cambio con el crecimiento. Lo mismo con la estimación baja y la alta. Se avisa
  si difieren más de un 1 %; sin Base_0, se usan las estimadas sin ajustar, con aviso.
  Sus crecimientos g_{+1}, g_{+2} se calculan respecto al año anterior. Los años +3..+5 crecen a
  la mediana g_p de {g_{−3}, g_{−2}, g_{−1}, g_{+1}, g_{+2}}.
- Sin estimaciones: los años +1..+5 crecen a g_p = ḡ_hist.
- **Bajada hasta g (años +6..+N):** g_t = g_p + (g − g_p) · (t − 5) / (N − 5), con g el
  crecimiento terminal; el año N crece ya a g. Evita el salto brusco del crecimiento de la
  proyección al del valor terminal. Con `projection_years` ≤ 5 no hay bajada. Los 5 años de
  crecimiento son `GROWTH_YEARS` y los 10 del horizonte `DEFAULT_PROJECTION_YEARS`
  (`src/dcf/defaults.py`; el horizonte también con `projection_years`).
- **Ratios:** los márgenes, D&A y circulante sobre ventas son constantes. El Capex / ventas también
  lo es hasta el año +5 y después converge al del estado estable (§11). En `fcff_cfo` la conversión
  a caja es constante todo el horizonte.

**Flujos de `fcff_cfo`:** Net Income_t = Ventas_t · m̄ y FCFF_t = Net Income_t · c̄. Los de los
demás modelos están en §10, §11 y §13.

## 4. Tasa de descuento

Los FCFF se descuentan al WACC; los FCFE, solo al coste de los fondos propios Ke.

WACC = E/(D+E) · Ke + D/(D+E) · Kd · (1 − t)

| Componente | Cálculo | Fuente |
|---|---|---|
| rf | Rentabilidad libre de riesgo en la moneda de los estados financieros (ver abajo) | `config/data/market_inputs.toml` (valor, fuente y fecha que introduce el usuario) |
| PRM | Prima de riesgo de mercado | `config/data/market_inputs.toml` |
| β | Beta de la acción | Según `[beta].mode` de `market_inputs.toml` (ver abajo). Por defecto bottom-up: beta sectorial reapalancada o, sin ella, la de Yahoo ajustada por Blume |
| Ke | máx(CAPM, suelo): CAPM = rf + β · PRM + CRP; suelo = rf + PRM + CRP (manda si β < 1) | PRM de mercado maduro; prima de riesgo país CRP en `[country_risk_premium."PAÍS"]` de `market_inputs.toml` (Damodaran) |
| Kd | rf + impago del Estado (fuera del euro y del dólar) + diferencial del rating sintético (ver abajo) | rf de la moneda y tabla `[synthetic_rating]` de `market_inputs.toml` (Damodaran). Sin tabla: media de los Kd_i = Intereses_i / Deuda total_i |
| t | **Mediana** de los t_i = Provisión_i / BAI_i válidos; sin ninguno, tipo legal del país (§2) | Históricos (mismos criterios de exclusión que §2) o `[statutory_tax_rate."PAÍS"]`. La mediana evita que un año anómalo (SCYR.MC 2023: 91,6 %) distorsione el ahorro fiscal |
| E | Cotización × acciones diluidas (valor de mercado) | Último dato |
| D | Deuda financiera total (valor contable) | Último balance |

Los pesos E/(D+E) y D/(D+E) deben sumar 1. Si D = 0, WACC = Ke y no se necesita Kd.

**rf por moneda.** La rf es la de la moneda de los estados financieros (`financialCurrency`):
`[risk_free_rate]` para el euro y `[risk_free_rate_by_currency."USD"]` (value, source, date)
para las demás; si falta la de esa moneda, error. Los flujos crecen con la inflación de su
moneda, así que la tasa debe llevar la misma inflación. Convertirlos a EUR al cambio actual no
la modifica: valor en EUR = valor en USD · cambio. La validación g < rf usa también esa rf.

- **Fuente:** bono público a 10 años, en `market_inputs.toml` con su fecha: OCDE (FRED), Banco
  Asiático de Desarrollo y banco central de Taiwán. Euro y dólar, a diario (BCE y Tesoro).
- **Sin riesgo de impago:** al bono se le resta el diferencial de impago del Estado (Damodaran,
  «Adj. Default Spread»): libra = 5,20 % − 0,51 % = 4,69 %. Ese riesgo ya está en la prima país, y
  sin restarlo se contaría dos veces. El Kd, que no lleva prima país, lo vuelve a sumar. Al dólar
  no se le resta (serían 0,23 puntos).
- **g en monedas con tipos bajos:** el g de la configuración está pensado para el euro. Si la rf de
  la moneda es menor, g = mín(g, rf − (rf del euro − g)), con aviso: se mantiene la distancia que hay
  en el euro (0,84 puntos). Con g = 2,5 %, el yen usa 1,29 % y el franco suizo, −0,26 %. En las
  demás monedas g no cambia, y un g pasado con `--g` o `--set` nunca se toca.
- **Limitación:** una rf muy baja da tasas de descuento bajas y valores altos (Toyota, +165 %
  sobre la cotización; TSMC, +114 %). El valor depende de que esos tipos duren.

**Kd por rating sintético.** Kd = rf + impago del Estado + diferencial, con el diferencial del
tramo de la tabla `[synthetic_rating]` que corresponde a la cobertura de intereses = mediana de EBIT_i /
Intereses_i. Es lo que costaría endeudarse hoy: el Kd histórico refleja deuda emitida con
otros tipos. Se aplica en los dos FCFF y en `fcfe`.

- **Impago del Estado:** es lo que se restó al bono para obtener la rf (`default_spread` de cada
  moneda), así que Kd = rentabilidad del bono público + diferencial de la empresa. Una empresa
  india con la mejor nota: 5,41 % + 1,87 % + 0,40 % = 7,68 %; sin él saldría más barata que su
  Estado (7,28 %). En euros y dólares no se suma: a esas rf no se les resta nada, y en el IBEX el Kd
  ya se acerca a lo que pagan las empresas (4,04 % frente a 3,80 % de mediana).
- Se excluyen, con aviso, los años con deuda 0 o intereses 0. Si la empresa tiene deuda y no
  queda ningún año, error. Con EBIT negativo se aplica el peor tramo.
- En los años sin intereses publicados la cobertura usa los estimados con
  `[default_cost_of_debt]` (§1), una sola tasa para todas las monedas.
- El informe muestra también el Kd histórico medio (Intereses_i / Deuda total_i), que solo
  informa si hay tabla.
- **Limitaciones:** la tabla es la de Damodaran para empresas no financieras grandes de
  EE. UU.; en las pequeñas subestima el diferencial. El impago del Estado es el de la moneda de
  las cuentas, no el del país de la sede: una empresa italiana o una brasileña con cuentas en dólares
  no lo suma.

**Selección de la beta** (`[beta]` en `config/data/market_inputs.toml`, opcional):

| Modo | Beta usada | Error |
|---|---|---|
| `bottom-up` (por defecto) | Beta sectorial desapalancada βu de `[sector_beta_europe."CLAVE"]` o `[sector_beta."CLAVE"]` según el país (clave de industria de Yahoo y, si no está, la de sector), reapalancada: β = βu · (1 + (1 − t) · D / E). Sin beta sectorial: la de Yahoo ajustada por Blume, β = 0,67 · β_Yahoo + 0,33. Si Yahoo no la publica o es negativa, la del fichero (`[beta]`) | Si no hay beta sectorial, ni de Yahoo válida, ni del fichero |
| `yahoo` | La de Yahoo, sin ajustar | Si Yahoo no la publica o es negativa |
| `fichero` | La del fichero (override) | Si no hay beta en el fichero |
| `yahoo-fichero` | La de Yahoo; si no la publica o es negativa, la del fichero, con el motivo en el informe y en los avisos del WACC | Si hace falta la del fichero y no está |

- La beta del fichero lleva `value`, `source` y `date`. Puede ser general (`[beta]`) o por
  ticker (`[beta."REP.MC"]`); la del ticker prevalece campo a campo, también en `mode`.
- Una beta negativa no es válida: daría Ke < rf (p. ej. Repsol en Yahoo, β = −0,181, por la
  correlación negativa con el mercado en 2022). Una beta 0 se acepta (Ke = rf).
- **Bottom-up:** D es la deuda total contable, E la capitalización (cotización × acciones
  diluidas) y t la mediana de los tipos efectivos. La beta sectorial (p. ej. las
  desapalancadas de Damodaran por industria) la introduce el usuario con fuente y fecha.
  En `fcfe_fin` se usa sin reapalancar: la deuda de un banco o una aseguradora es su materia
  prima. Por eso su beta en la tabla debe ser la apalancada.
- **Tabla según el país de la sede** (`info.country`): los países de `[europe].countries` usan
  `[sector_beta_europe."CLAVE"]`; el resto, `[sector_beta."CLAVE"]`. Si a una empresa europea le
  falta la beta europea de su industria, se usa Blume y no la de EE. UU. Sin tabla europea, todas
  usan la general.
- **Tablas del repositorio:** 124 industrias de Yahoo en cada una, con las betas de Damodaran de
  Europa occidental (`betaEurope.xls`) y de EE. UU. (`Betas.html`), de enero de 2026. Industriales:
  la desapalancada corregida por caja, que es la del negocio; financieras: la apalancada. Son
  criterio propio la asociación entre sus industrias y las de Yahoo, y la lista de países (Unión
  Europea, Reino Unido, Suiza, Noruega, Islandia y microestados). Se omiten las industrias con
  menos de 10 empresas (en Europa, tabaco, calzado, camiones y bolsas) y las que no tienen
  equivalente clara.
- **Limitación:** la fórmula de reapalancar supone que la deuda no tiene riesgo, así que con D/E
  alto la beta sale muy alta (GRF.MC: 2,22 con D/E 1,37; SCYR.MC: 2,01 con D/E 2,59). Donde β < 1
  manda el suelo de Ke y la beta no cambia el valor: eléctricas, gas, bancos regionales y seguros.
- **Blume** (1971): la beta de regresión tiende a 1 con el tiempo; 0,67 · β + 0,33 es la
  beta ajustada que publica Bloomberg. Peso en `src/dcf/defaults.py` (`BLUME_WEIGHT`).
- El informe muestra la beta publicada por Yahoo y la utilizada, con fuente, fecha, modo y,
  si se usa una de respaldo, el motivo.

**Prima de riesgo país y suelo de Ke.** Ke = máx(rf + β · PRM + CRP, rf + 1 · PRM + CRP),
con PRM la prima de un **mercado maduro** (Damodaran: la «Equity Risk Premium» de un país
Aaa, 4,23 % en enero de 2026) y CRP la «Country Risk Premium» del país de la sede
(`info.country` de Yahoo, p. ej. "Spain" 1,55 %) en `[country_risk_premium."Spain"]` de
`market_inputs.toml` (value ≥ 0, source, date). La prima país se suma al CAPM sin
multiplicarla por la beta (enfoque de Damodaran) y el suelo hace que ninguna acción se
descuente a menos que el mercado de su país (manda cuando β < 1). Si Yahoo no publica el
país o falta su prima, error (para un país sin prima, value = 0). Se aplica al Ke de los
cinco modelos (en los FCFF, dentro del WACC); con tasa de descuento forzada no se aplica.

- **No cuentes la prima país dos veces:** la PRM del fichero debe ser la de mercado maduro.
  Si fuera la prima total de un país (madura + país, la «Total Equity Risk Premium» de
  Damodaran), su prima país ya estaría dentro.

**Tasa de descuento forzada** (WACC en FCFF, Ke en FCFE). Precedencia:

1. Argumento `--set rate=8%` (o `discount_rate=`): todos los tickers de la ejecución.
2. `[discount_rate."TICKER"]` en `market_inputs.toml`, con `value`, `source` y `date`: solo
   ese ticker. No hay valor general en el fichero.
3. La calculada (§4 para el WACC, CAPM para Ke).

- Con tasa forzada, la calculada se muestra solo como información y, si no se puede calcular
  (p. ej. beta negativa o sin Kd), pasa a ser un aviso en lugar de un error.
- El descuento, el valor terminal, la sensibilidad y los escenarios (modo `coste`, desplazados
  desde la tasa forzada) usan la tasa forzada; se sigue validando g < tasa y g < rf.
- La tasa forzada debe ser positiva. El informe y el resumen del lote indican que está
  forzada, su fuente y fecha, y la tasa calculada.

## 5. Descuento y valor de empresa

- Descuento a final de año: FD_k = 1 / (1 + WACC)^k, con k entero = 1, 2, …, N (el +1 es el ejercicio en curso).
- VA de los flujos = Σ FCFF_k · FD_k
- VT según el método elegido (§12); en todos, g < WACC y g < rf (error si no se cumple).
  Gordon clásico: VT = FCFF_N · (1 + g) / (WACC − g).
- VA del VT = VT · FD_N
- VE = VA de los flujos + VA del VT

Se informa siempre el peso del VT descontado sobre el VE.

Si el VE (o, en los FCFE, los fondos propios) sale negativo o nulo, la valoración falla con
el desglose: valor actual de los flujos proyectados y del VT. Sale de flujos o un VT
negativos (márgenes, Capex o circulante que consumen más caja de la que se genera): el DCF
no da un valor significativo con ese modelo. En fcff se sugiere probar fcff_cfo, y al revés.
En los FCFF, si el VE es positivo pero no cubre la deuda, el valor por acción es 0, con aviso (§6).

## 6. Valor por acción

Fondos propios = VE − deuda total + caja − minoritarios

Valor por acción = máx(Fondos propios, 0) · (1 − p) / acciones diluidas

con p la probabilidad de impago a 10 años (0 en `fcfe_fin`). La primera fórmula es equivalente a VE − deuda neta − minoritarios, con deuda neta = deuda − caja.
Nunca se resta la deuda neta y se suma la caja a la vez.

**Probabilidad de impago.** Los flujos proyectados suponen que la empresa sobrevive. Siguiendo a
Damodaran, ese valor se pondera por la probabilidad de que lo haga:

Valor esperado = Valor si sobrevive · (1 − p) + Valor en el impago · p, con valor en el impago = 0

- p es la probabilidad acumulada de impago a 10 años del rating sintético de la empresa (§4), en
  `default_probability` de cada tramo de `[synthetic_rating]`:

| Rating | AAA | AA | A+ | A | A− | BBB | BB+ | BB | B+ | B | B− | CCC | CC | C | D |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| p (%) | 0,07 | 0,51 | 0,57 | 0,66 | 5,00 | 7,54 | 13,58 | 19,63 | 28,25 | 36,80 | 42,12 | 59,02 | 66,60 | 81,03 | 87,16 |

- **Fuente:** Altman, bonos de 1971 a 2007, en Damodaran, *Valuing Distressed and Declining
  Companies*, tabla 5. BB+ y D no están en ella: BB+ es el punto medio de BBB y BB (como hace
  Damodaran con BBB−) y D usa la de C−, la peor publicada.
- **En el impago el accionista recibe 0** (criterio propio): cobra después de todos los acreedores.
- Se aplica en `fcff`, `fcff_cfo`, `fcfe` y `ffo`, también a los escenarios y a la sensibilidad, con la
  misma p. No se aplica sin deuda, sin tabla de ratings, si no se pudo calcular el Kd ni en
  `fcfe_fin` (el rating sintético no sirve para financieras).
- **Limitaciones:** p mide el impago de un bono, y muchas empresas siguen funcionando después; la
  tabla es antigua y no recoge apoyos públicos ni venta de activos. Con otro horizonte
  (`projection_years`), p sigue siendo a 10 años. Una deuda dudosa sube además el Kd y la beta:
  Damodaran recomienda valorar la empresa como en marcha y ajustar aparte, pero una parte del
  riesgo puede quedar contada dos veces.

**Valores negativos.** Si el VE no cubre la deuda, los fondos propios salen negativos. El accionista
no responde de la deuda, así que el valor por acción se limita a 0; el informe muestra los fondos
propios sin limitar y avisa de cuánto falta. Un 0 no dice que la acción no valga nada (conserva el
valor de una posible recuperación), sino que con estos supuestos el modelo no encuentra valor.

**Limitaciones conocidas:**

- No se suman asociadas ni otros activos no operativos, ni se restan preferentes o
  pensiones. Los arrendamientos (NIIF 16) sí se restan: están en la deuda total (§1).
- Se suma toda la caja, no solo la excedente.
- En fcff_cfo, el FCFF sale del CFO, que puede incluir intereses cobrados por la caja y dividendos de
  asociadas. Ese rendimiento ya está en el VE, así que sumar la caja lo cuenta en parte dos veces.
  Suele ser un efecto pequeño.

## 7. Sensibilidad

Tabla de valor por acción con WACC (filas) × g terminal (columnas), centrada en los valores
de la valoración. Pasos en `src/dcf/defaults.py`. Las celdas con g ≥ WACC o g ≥ rf quedan vacías (NaN).
Los flujos proyectados no dependen del WACC, pero sí de g (el crecimiento baja hasta él, §3):
cada columna los recalcula, igual que el VT con el mismo método (§12). Con `vt_mult` el
múltiplo no depende de g ni de la tasa: cambian el descuento y los flujos.

## 8. Escenarios

Se configuran en `config/settings.toml` (`[scenarios]`). Hay dos modos combinables:

| Modo | Bajista | Neutro | Alcista |
|---|---|---|---|
| `ventas` | Ventas +1/+2 = estimación **baja** de analistas | Estimación media | Estimación **alta** |
| `coste` | WACC + `wacc_shift`, g − `growth_shift` | WACC y g centrales | WACC − `wacc_shift`, g + `growth_shift` |

- Con los dos modos, el bajista combina estimación baja con WACC↑ y g↓, y el alcista al revés.
- En el modo `ventas`, los años +3..+5 crecen a la mediana de los crecimientos históricos y de los
  +1/+2 de **ese** escenario. Si falta la estimación baja o alta, se usa la media (con aviso).
  Sin estimaciones de analistas, los tres escenarios usan el crecimiento histórico.
- En el modo `coste`, los años +6..+N bajan hasta el g de **ese** escenario (§3).
- Márgenes, conversión FCFF/Net Income y el puente a fondos propios son comunes a todos.
- Un escenario que incumple g < WACC o g < rf se marca como no válido en el informe; no detiene
  la valoración.
- **Exclusión por g implícito:** un escenario bajista o alcista cuyo g implícito en el VT
  (§12) difiere más de `scenario_growth_gap` (1 punto por defecto,
  `config/thresholds.toml`) de su g se excluye: se marca no válido, con el motivo, y queda
  vacío en el resumen. La valoración central (neutro) nunca se excluye; si la incumple, el
  aviso de g implícito de §12 lo indica. Con `gordon` el g implícito es el g y nunca se
  excluye.

## 9. Informe

`uv run python -m dcf <TICKER>` muestra el informe en consola y lo guarda en
`output/<TICKER>_<fecha UTC>.md`. Secciones: compañía, WACC, históricos y proyecciones, valor
intrínseco (puente, escenarios y sensibilidad). La columna resumen de la tabla de históricos
es la mediana (§2). Importes en millones de EUR con 1 decimal, valor
por acción con 2 decimales y tasas en % con 2 decimales, con redondeo comercial (mitad hacia
arriba) solo en la presentación.

En una terminal el informe se muestra formateado con `rich`; si la salida se redirige o se usa
`--raw`, se escribe el Markdown tal cual. El fichero `.md` guardado es siempre Markdown.

Con `fcfe_fin` el informe cambia la sección 2 (solo Ke, sin WACC ni Kd), la 3 (fondos
propios, ROE y reinversión) y la 4 (sin puente deuda/caja; añade valor contable y P/VC).
Con `fcfe` cambia la 2 (Ke y supuestos de deuda: Kd, t, D/(D+E) y deuda neta inicial), la 3
(paso del FCFF al FCFE) y la 4 (solo se restan los minoritarios, sin puente deuda/caja).
Con `ffo` cambia la 2 (Ke y rating sintético), la 3 (del resultado operativo al FFO, y NAV de cada
año) y la 4 (sin puente; añade cotización / FFO y el NAV de referencia).

En los modelos fcff, fcff_cfo y fcfe, la tabla de históricos (3.1) incluye EBIT_i y margen EBIT,
NOPAT_i = EBIT_i · (1 − t), con t la mediana de los tipos efectivos; capital invertido_i = deuda total + fondos
propios − caja al cierre; y ROIC_i = NOPAT_i / capital invertido_{i−1}, con su mediana (de la
que sale el RONIC del value driver, §12). El primer año no tiene ROIC (falta el capital inicial). En
fcfe_fin se muestra el ROE.
En fcfe, entre el FCFF y el capital invertido, se muestra el paso al FCFE histórico:
− intereses · (1 − t), deuda neta (deuda total − caja), + ΔDeuda neta y FCFE_i (§12).

La sección 4 incluye la subsección **Valor terminal** (método, fórmula, datos del año N, VT,
g implícito y múltiplo implícito) y **Comprobaciones de consistencia** con los avisos de §12.

**Resumen de un lote** (varios tickers): `output/resumen_<fecha UTC>.md` y `.csv` (con `-f`, junto a
los informes en `output/<lista>_<fecha UTC>/`), una fila por
ticker con empresa, modelo, método de VT, cotización, valor bajista / neutro / alcista y su margen potencial
= valor / cotización − 1, tasa de descuento (WACC o Ke) y g con sus fuentes (rf, PRM, beta y,
en FCFF, Kd y t), y todos los avisos (carga, modelo, tasa, proyección, escenarios no válidos
y comprobaciones de consistencia). Las inmobiliarias llevan además su NAV por acción: en una tabla
aparte del Markdown y en la columna `nav_eur` del CSV.
Sin escenarios, bajista y alcista quedan vacíos y el neutro es la valoración central. Los
tickers que fallan se incluyen con su error. CSV con separador `;`, decimal `,` y UTF-8 con
BOM (Excel en español); números sin redondear, tasas y márgenes en decimal.

## 10. Modelo `fcfe_fin`: bancos y aseguradoras

En una financiera la deuda (depósitos, reservas técnicas) es la materia prima del negocio, no
su financiación, y el CFO incluye la variación de préstamos y depósitos (SAN.MC: CFO 2025 de
−14.835 M€). Por eso no se usa FCFF ni WACC: se valora directamente el flujo del accionista.

**Datos:** ventas, Net Income y fondos propios (Stockholders Equity) de cada ejercicio (§1).

**Ratios históricos:** crecimiento de ventas y margen neto como en §2. Se informa el ROE de
cada año (Net Income_i / FP_{i−1}), que el modelo no usa para proyectar.
La tabla de históricos muestra también el FCFE_i = Net Income_i − (FP_i − FP_{i−1}): el
beneficio que no se retiene en fondos propios (dividendos y recompras netos de emisiones).

**Proyección:** ventas y Net Income exactamente como en §3 (analistas +1/+2, después el
crecimiento mediano y bajada hasta g; Net Income = ventas × margen mediano). Los fondos propios crecen al ritmo de
las ventas y ese crecimiento se financia reteniendo beneficio (capital regulatorio):

- FP_0 = fondos propios del último ejercicio (debe ser > 0).
- Reinversión_t = g_t · FP_{t−1}, con g_t el crecimiento de ventas del año t.
- FCFE_t = Net Income_t − g_t · FP_{t−1}
- FP_t = FP_{t−1} · (1 + g_t)

**Descuento y valor terminal:** a Ke (CAPM, §4, misma selección de beta), a final de año. El
VT sigue el método elegido (§12); por defecto, Gordon clásico.

- `gordon`: VT = FCFE_N · (1 + g) / (Ke − g).
- `gordon_value_driver`: VT = Net Income_N · (1 + g) · (1 − g / ROE) / (Ke − g), con ROE el
  histórico mediano (Net Income_i / FP_{i−1}), limitado (§12), o el forzado. Con ROE = Net Income_{N+1} / FP_N
  equivale a Net Income_N · (1 + g) − g · FP_N.
- `vt_mult`: VT = P/E × Net Income_N.
- En todos, g < Ke y g < rf (error si no se cumple).
- Fondos propios = Σ FCFE_k / (1 + Ke)^k + VT / (1 + Ke)^N (debe ser > 0).

**Valor por acción** = Fondos propios / acciones diluidas. No hay puente: el FCFE ya es del
accionista y el Net Income es el atribuible a la dominante, así que no se restan minoritarios
ni se suma caja. El informe añade el valor contable por acción (FP_0 / acciones) y el P/VC
implícito como control de coherencia.

**Sensibilidad y escenarios:** como en §7-§8, con Ke en lugar del WACC (el modo `coste`
desplaza Ke con `wacc_shift`).

**Limitaciones conocidas:**

- Supone un ratio fondos propios / ventas constante; no modela el capital regulatorio (CET1 ×
  activos ponderados por riesgo) ni el exceso de capital actual, que se reparte implícitamente
  solo a través del valor terminal.
- Con crecimientos de ventas altos la reinversión puede superar al beneficio y dar FCFE
  negativos en el horizonte.
- No resta dividendos preferentes ni cupones de instrumentos AT1, si Yahoo no los descuenta ya
  del Net Income.
- Las betas de Yahoo de algunas financieras son muy bajas (CABK.MC 0,12; MAP.MC 0,29 el
  2026-11-19): conviene revisarlas con `[beta]` en `market_inputs.toml`.

## 11. Modelo `fcff`: industriales

Fórmula 1.1 de `docs/dcf_metodos.md`:

FCFF = EBIT · (1 − t) + D&A − Capex − ΔNWC

**Ratios históricos** (medianas de los 4 años, como t; §2):

- Margen EBIT = EBIT_i / Ventas_i; D&A / ventas; Capex / ventas.
- Circulante **operativo** NWC_i = clientes_i + existencias_i + otros activos operativos_i −
  proveedores_i − otros pasivos operativos_i (§1); NWC / ventas. Es el circulante de la
  literatura (McKinsey, Damodaran): todos los activos y pasivos corrientes de la explotación
  sin coste financiero, incluidos los anticipos de clientes (Yahoo no los separa: suelen ir en
  «Other Current Liabilities» u «Other Payable»). No incluye caja, deuda, activos financieros,
  coberturas ni activos mantenidos para la venta.
- t = mediana de los tipos efectivos o, sin ninguno válido, tipo legal (§2, §4).
- ΔNWC histórico_i = NWC_i − NWC_{i−1} del balance (cálculo estándar del FCFF), desde el
  segundo año. Limitación: la variación del balance incluye el circulante de las empresas
  adquiridas o vendidas y el efecto del tipo de cambio (IDR.MC 2025: +777 M€, frente a una
  inversión en circulante de −63 M€ en el estado de flujos), lo que puede dar un FCFF
  histórico negativo en años de adquisiciones.
- FCFF histórico_i = EBIT_i · (1 − t) + D&A_i − Capex_i − ΔNWC_i, desde el segundo año.

**Proyección:** ventas como en §3. Para cada año t:

- NOPAT_t = Ventas_t · margen EBIT · (1 − t)
- D&A_t = Ventas_t · D&A/ventas; Capex_t = Ventas_t · κ_t, con κ_t el Capex/ventas del año (abajo)
- NWC_t = Ventas_t · NWC/ventas; ΔNWC_t = NWC_t − NWC_{t−1}, con NWC_0 el circulante real del
  último ejercicio. El primer año recoge, además del crecimiento, la vuelta del circulante a su
  nivel normal (NWC/ventas mediano): si el último año estaba alto, libera caja; si estaba bajo,
  la consume. Desde el segundo año, ΔNWC_t = NWC/ventas · (Ventas_t − Ventas_{t−1}). El informe
  muestra NWC_t y ΔNWC_t de cada año proyectado.
  Un NWC negativo (proveedores > clientes + existencias) genera caja al crecer.
- FCFF_t = NOPAT_t + D&A_t − Capex_t − ΔNWC_t

**Convergencia del Capex (años +6..+N).** κ_t es la mediana histórica κ̄ hasta el año +5 y después
va en línea recta hasta κ_N: κ_t = κ̄ + (κ_N − κ̄) · (t − 5) / (N − 5). κ_N es el que hace que la
empresa reinvierta en el año N justo lo que exige crecer a g (la misma reinversión del value
driver, §12):

Capex_N − D&A_N + ΔNWC_N = NOPAT_N · g / RONIC, es decir, FCFF_N = NOPAT_N · (1 − g / RONIC)

- **Motivo:** el Capex histórico corresponde al crecimiento histórico, no a g. En una empresa en
  expansión κ_t baja (Solaria: del 187 % al 43 %); en una que creció invirtiendo poco, sube
  (Indra: del 1,9 % al 3,0 %).
- El RONIC es el de §12 (forzado o ROIC histórico limitado). Se recalcula κ_N con el g de cada
  escenario y de cada columna de la sensibilidad. Afecta también a `gordon` y a `vt_mult`.
- Con `projection_years` ≤ 5 no hay convergencia.
- **Avisos:** κ_N difiere de κ̄ más de un 50 % (`CAPEX_SHIFT_WARNING`); RONIC ≤ g, que exige
  reinvertir más que el beneficio y hace la valoración no significativa; κ_N negativo, que se
  limita a 0; y NOPAT o RONIC ≤ 0, o sin ROIC histórico: el Capex se mantiene constante.

**Descuento, VT y puente:** como en §5-§6 (WACC, final de año, VE − deuda + caja −
minoritarios), con el VT de §12.

## 12. Valor terminal y comprobaciones de consistencia

`r` es la tasa del modelo (WACC en fcff y fcff_cfo, Ke en fcfe, fcfe_fin y ffo) y `CF_N` el flujo
del último año proyectado (FCFF, FCFE o FFO).

| Método | Fórmula | Datos del año N |
|---|---|---|
| `gordon` | VT = CF_N · (1 + g) / (r − g) | CF_N |
| `gordon_value_driver` | VT = Beneficio_N · (1 + g) · (1 − g / RONIC) / (r − g) | NOPAT_N y RONIC (FCFF); Net Income_N y ROE (FCFE) |
| `vt_mult` | VT = M × métrica_N | EBITDA_N y EV/EBITDA (FCFF); Net Income_N y P/E (FCFE); FFO_N y P/FFO (`ffo`) |

- **Value driver:** g / RONIC es la parte del beneficio que hay que reinvertir para crecer a
  g. Con RONIC = r el crecimiento no crea valor (VT = Beneficio_N · (1 + g) / r).
  - NOPAT_N: en fcff, el de la proyección; en fcff_cfo, Ventas_N · margen EBIT mediano · (1 − t).
  - RONIC por precedencia: `--set ronic=` > `[ronic."TICKER"]` de `market_inputs.toml` >
    ROIC histórico mediano limitado, con ROIC_i = NOPAT_i / capital invertido_{i−1} y capital
    invertido = deuda total + fondos propios − caja. En los FCFE, el análogo es el ROE
    histórico mediano (Net Income_i / FP_{i−1}). Sin RONIC disponible, error.
  - **Límite a perpetuidad:** si el ROIC (o ROE) histórico supera la tasa,
    RONIC = r + mín(0,5 · (ROIC − r), 5 puntos): la competencia erosiona la ventaja. Si no la
    supera, se usa el histórico (no se supone que el negocio mejore). r es la tasa central: el
    RONIC no cambia en la sensibilidad ni en los escenarios. El forzado no se limita.
    Constantes `RONIC_EXCESS_SHARE` y `RONIC_MAX_EXCESS` de `src/dcf/defaults.py`.
- **Múltiplo de salida:** precedencia `--set exit_multiple=` > `[exit_multiple."TICKER"]` de
  `market_inputs.toml` (con fuente y fecha); sin múltiplo, error. EBITDA_N = EBIT_N + D&A_N
  (en fcff_cfo, ventas_N · (margen EBIT + D&A/ventas) medianos; sin D&A, no disponible).
- **g implícito:** el g que, con Gordon clásico sobre CF_N, da el mismo VT:
  g_impl = (r · VT − CF_N) / (VT + CF_N). Se informa siempre, junto con el múltiplo implícito
  VT / métrica_N. En `fcff` con value driver coincide con g por construcción (§11): ahí este
  control no detecta nada y los que cuentan son los avisos del Capex. Sigue siendo útil en
  `fcff_cfo`, `fcfe`, `vt_mult`, horizontes de 5 años o menos y cuando el Capex no converge.

**Comprobaciones (avisos, no detienen la valoración).** Se muestran en el informe
(«Comprobaciones de consistencia») y en el resumen del lote:

| Aviso | Condición | Umbral (`config/thresholds.toml`, `[warnings]`) |
|---|---|---|
| Flujo histórico negativo | FCFF_i < 0 (o FCFE_i en los FCFE) | — |
| Último año atípico | \|CF_último − media de los anteriores\| / \|media\| > umbral; por encima, posible sobrevaloración si es puntual | `last_flow_deviation` = 0.33 |
| VT incoherente | \|g_impl − g\| > umbral (value driver y múltiplo) | `implied_growth_gap` = 0.0075 (0,75 puntos) |
| RONIC muy alto | RONIC (o ROE) > umbral × r: supone una ventaja competitiva duradera; un RONIC cercano a r es más prudente | `ronic_to_rate` = 2 |
| VT muy incoherente | \|g_impl − g\| > umbral: el aviso de «VT incoherente» añade que un escenario así se excluiría (§8) | `scenario_growth_gap` = 0.01 (1 punto) |

- Los flujos históricos comprobados: FCFF en fcff y fcff_cfo (el de cada modelo); FCFE
  (FCFF_i − Int_i·(1−t) + ΔDeuda neta_i) y FCFF en fcfe; Net Income_i − ΔFP_i en fcfe_fin; FFO_i en ffo.
- `config/thresholds.toml` es opcional (`dcf --thresholds` usa otro); sin él, los valores de
  `src/dcf/defaults.py`. Claves desconocidas o valores no positivos → error.

## 13. Modelo `fcfe`: industriales con mucha deuda

Fórmula 1.2 de `docs/dcf_metodos.md`: FCFE = FCFF − Int · (1 − t) + ΔDeuda neta. Útil en
empresas con mucha deuda o con una deuda que cambia mucho, donde el WACC con pesos constantes
encaja peor.

**Supuestos de deuda:**

- FCFF_t como en §11, con la misma convergencia del Capex. El RONIC es el ROIC histórico limitado
  con el WACC de estos supuestos: (1 − D/(D+E)) · Ke + D/(D+E) · Kd · (1 − t). `--set ronic=` fija
  en este modelo el ROE del VT, no este RONIC.
- Kd = rf + impago del Estado + diferencial del rating sintético (§4); t = mediana de los tipos efectivos.
- D/(D+E) con D contable (deuda total) y E a mercado (cotización × acciones diluidas),
  constante: la deuda neta financia esa parte de la reinversión neta.
- DN_0 = deuda total − caja del último balance.

**Proyección:**

- Intereses_t = Kd · DN_{t−1}
- Reinversión neta_t = Capex_t − D&A_t + ΔNWC_t
- ΔDeuda neta_t = D/(D+E) · reinversión neta_t; DN_t = DN_{t−1} + ΔDeuda neta_t
- FCFE_t = FCFF_t − Intereses_t · (1 − t) + ΔDeuda neta_t
- Net Income_t = (EBIT_t − Intereses_t) · (1 − t) (base del value driver y del P/E)

**Descuento y valor:** a Ke (CAPM, §4), a final de año, con el VT de §12.
Valor descontado = Σ FCFE_k / (1 + Ke)^k + VT / (1 + Ke)^N. El FCFF es consolidado, así que
fondos propios = valor descontado − minoritarios, que se ajustan por la probabilidad de impago como
en §6. No se suma caja ni se resta deuda: ya están
en el flujo (intereses y variación de deuda neta).

**Limitaciones:** el apalancamiento D/(D+E) es constante y a valor de mercado del momento; el
Kd es el mismo para la deuda y para la caja; la caja inicial reduce la deuda neta y, con ella,
los intereses.

## 14. Modelo `ffo`: inmobiliarias

Para las que viven de alquilar inmuebles propios (SOCIMI, REIT). Los modelos anteriores no les
sirven: el EBIT de Yahoo suma las revalorizaciones de los inmuebles, que no son dinero (Colonial
2023: −1.117 M€, con un resultado de alquilar de 304 M€), y comprar inmuebles es crecer, no
mantener el negocio. El FFO (*Funds From Operations*) es la medida habitual del sector.

**A quién se aplica** (`config/company_types.toml`): industrias `reit-*`, salvo `reit-mortgage`, que
invierte en hipotecas. El resto del sector (`inmobiliaria_otras`: promotoras y servicios
inmobiliarios) sigue con `fcff` y un aviso. Yahoo clasifica ahí también a algunas que sí
alquilan inmuebles propios: con ellas, `--model ffo --vt gordon`.

**FFO de cada ejercicio:**

FFO_i = (Resultado operativo_i + Amortización_i − Intereses netos_i − Impuestos_i) · (1 − m_i)

| Dato | Fila de Yahoo | Tratamiento |
|---|---|---|
| Resultado operativo | Operating Income | Obligatorio. No incluye revalorizaciones; EBIT sí |
| Amortización | Depreciation And Amortization | Solo si los inmuebles están a coste (abajo) |
| Intereses netos | Net Interest Income | Pagados − cobrados. Si falta, Interest Expense, con aviso |
| Impuestos | Taxes Refund Paid o Income Tax Paid Supplemental Data | Los pagados: el gasto contable incluye diferidos por revalorizaciones. Si faltan, Tax Provision, con aviso |
| m, parte de los minoritarios | Minority Interest, Stockholders Equity | m_i = minoritarios / (fondos propios + minoritarios), mínimo 0. Es una estimación: Yahoo solo da su parte del beneficio con revalorizaciones |

**FFO de partida:** FFO_0 = (Resultado operativo + Amortización − Intereses netos del último
ejercicio) · (1 − τ) · (1 − m), con τ la mediana de Impuestos_i / FFO antes de impuestos_i, mínimo 0.
Así un pago puntual no se repite para siempre (Colonial 2025: 40 M€, frente a 0,6-5 M€ los otros
años). Si no es positivo, error.

**¿A valor de mercado o a coste?** Con las normas internacionales (NIC 40) casi todas llevan los
inmuebles a valor de tasación y no los amortizan; en EE. UU. van a coste y se amortizan. Se deduce de
la amortización / inmuebles (Investment Properties) del último año, con el límite
`FAIR_VALUE_MAX_DEPRECIATION` = 1 %: Colonial, Merlin y Gecina están entre el 0,04 % y el 0,06 %, y
Realty Income en el 4,7 %.

- **A valor de mercado:** no se suma la amortización y se calcula el NAV.
- **A coste:** se suma, porque es un gasto sin salida de caja, y no hay NAV, con aviso.
- **Sin esos datos:** ni una cosa ni la otra, con aviso.

**Proyección y valor:**

- FFO_t = FFO_0 · (1 + g)^t desde el primer año: la subida de las rentas de los inmuebles actuales.
  Crecer más exige comprar o construir, y ese dinero no está restado del FFO. Por eso no se usan las
  ventas de los analistas.
- Descuento a Ke (§4), a final de año, con VT `gordon`. Como el crecimiento es constante, el
  resultado es el mismo con cualquier horizonte: Fondos propios = FFO_0 · (1 + g) / (Ke − g).
- Valor por acción = Fondos propios · (1 − p) / acciones diluidas, con p la probabilidad de impago
  (§6). Su cobertura de intereses usa el resultado operativo sin revalorizaciones. No se resta la
  deuda: el FFO ya paga los intereses.
- `vt_mult` usa un múltiplo P/FFO. `gordon_value_driver` exige el ROE con `--set ronic=`.
- Sensibilidad y escenarios como en §7 y §8. El modo `ventas` no cambia nada.

**NAV de referencia** (*Net Asset Value*, lo que quedaría al vender los inmuebles y pagar la deuda):

NAV = Fondos propios + impuestos diferidos netos − fondo de comercio e intangibles

NAV por acción = NAV / acciones en circulación al cierre (Ordinary Shares Number)

Los impuestos diferidos (pasivo − activo no corriente) se suman porque solo se pagan si se vende. Se
parece al EPRA NTA que publican las empresas. Se muestra junto al valor, pero **no interviene en
él**: depende de las tasaciones, y la bolsa suele cotizar por debajo.

**Ejemplo, datos del 2027-01-01 (M€):**

| | Colonial | Merlin |
|---|---:|---:|
| Resultado operativo 2025 | 318,2 | 398,0 |
| − Intereses netos | 87,9 | 105,5 |
| × (1 − τ) | 1 − 2,05 % | 1 − 0,13 % |
| × (1 − m) | 1 − 14,28 % | 1 − 0 % |
| **FFO_0** | **193,4** | **292,1** |
| × 1,025 / (9,12 % − 2,50 %) | 2.995,7 | 4.523,4 |
| × (1 − 5 %), impago de una A− | 2.845,9 | 4.297,3 |
| ÷ acciones diluidas (millones) | 615,45 | 562,70 |
| **Valor por acción** | **4,62 €** | **7,64 €** |
| Cotización | 5,08 € | 11,42 € |
| NAV por acción | 9,73 € | 15,36 € |

**Limitaciones:**

- No valora los proyectos en marcha: infravalora a quien está construyendo (los centros de datos de
  Merlin).
- No resta la inversión de mantenimiento de los edificios, que Yahoo no separa: en eso sobrevalora.
- Supone que la deuda se renueva al coste actual. Si vence deuda barata, los intereses subirán.
- El FFO sale de las filas de Yahoo y no coincide con el que publica cada empresa, que hace sus
  propios ajustes.
- Las acciones son las del último ejercicio: no recogen ampliaciones posteriores (Merlin, 2026).

## 15. Ejemplo completo: Indra

IDR.MC con el modelo por defecto (`fcff` + `gordon_value_driver`) y datos de Yahoo del
2026-12-31. Importes en M€. Se reproduce con `dcf IDR.MC`; las cifras cambiarán con la fecha.

**1. Ratios históricos (medianas de 2022-2025, §2 y §11).** Margen EBIT 8,62 %, D&A 2,24 %,
Capex 1,87 % y circulante 18,82 % de las ventas; t = 29,35 %; ROIC = 20,68 %.

**2. Ventas (§3).** Las publicadas de 2025 son 5.456,7 y coinciden con las de partida de los
analistas, así que no hay ajuste.

- 2026 y 2027, analistas: 6.951,0 (+27,39 %) y 7.867,8 (+13,19 %).
- 2028-2030: mediana de {12,77; 11,51; 12,67; 27,39; 13,19} = **12,77 %** al año.
- 2031-2035: bajada en línea recta: 10,71; 8,66; 6,61; 4,55 y **2,50 %** (= g).
- Ventas de 2035: 15.506,3.

**3. Flujo de 2035 (§11).**

| | M€ |
|---|---:|
| EBIT = 15.506,3 × 8,62 % | 1.337,3 |
| NOPAT = EBIT × (1 − 29,35 %) | 944,8 |
| + D&A | 348,1 |
| − Capex | 458,4 |
| − ΔNWC | 71,2 |
| **FCFF** | **763,2** |

El Capex pasa del 1,87 % de las ventas en 2030 al 2,96 % en 2035: el que hace que la reinversión
(458,4 − 348,1 + 71,2 = 181,5) sea el 19,22 % del NOPAT, g / RONIC (paso 5).

**4. Tasa (§4).**

- β = 0,9044 · (1 + (1 − 29,35 %) · 3.358,2 / 12.714,5) = 1,073 (Damodaran, Europa, Computer
  Services, reapalancada; la de Yahoo, 1,011, solo informa).
- Ke = 3,34 % + 1,073 · 4,23 % + 1,55 % = **9,43 %**, por encima del suelo (9,12 %).
- Kd: cobertura mediana 8,56 veces → rating AAA → 3,34 % + 0,40 % = **3,74 %**. El histórico
  medio (3,94 %) solo informa.
- Pesos: E = 12.714,5 (79,11 %), D = 3.358,2 (20,89 %).
- WACC = 79,11 % · 9,43 % + 20,89 % · 3,74 % · (1 − 29,35 %) = **8,01 %**.

**5. Valor terminal (§12).** El ROIC supera al WACC en 12,67 puntos; la mitad son 6,3, más que el
máximo de 5: RONIC = 8,01 % + 5 % = **13,01 %**.

VT = 944,8 · 1,025 · (1 − 2,50 / 13,01) / (8,01 % − 2,50 %) = **14.199,4**

**6. Del flujo a la acción (§5 y §6).**

| | M€ |
|---|---:|
| Valor actual de los FCFF de 2026-2035 | 3.708,9 |
| + Valor actual del VT = 14.199,4 × 0,4628 | 6.571,2 |
| **Valor de empresa** (63,9 % es VT) | **10.280,1** |
| − Deuda total | 3.358,2 |
| + Caja | 978,1 |
| − Minoritarios | 258,6 |
| **Fondos propios** | **7.641,4** |
| × (1 − 0,07 %), impago a 10 años de una AAA (§6) | 7.636,1 |
| ÷ 175,66 millones de acciones | **43,47 €** |

La cotización era 72,38 € (−39,9 %).

**7. Cómo leerlo (§8 y §12).** El escenario bajista da 32,85 € y el alcista 61,63 €. El
informe avisa de que el Capex final es un 58 % mayor que el histórico y de que el FCFF de 2025
fue negativo (−336,5) porque el circulante subió 776,8 M€ ese año. Es una valoración orientativa, no una cifra firme.

## 16. Parámetros del modelo

**En el código** (`src/dcf/defaults.py`), con su motivo. Son criterios, no datos:

| Constante | Valor | Efecto | Se cambia con |
|---|---|---|---|
| `HISTORICAL_YEARS` | 4 | Ejercicios históricos | — |
| `DEFAULT_PROJECTION_YEARS` | 10 | Horizonte | `--set projection_years=` |
| `ANALYST_ESTIMATE_YEARS` | 2 | Años con previsión de analistas | — |
| `GROWTH_YEARS` | 5 | Años antes de la bajada hasta g | — |
| `ANALYST_BASE_GAP` | 1 % | Aviso si las ventas de partida difieren | — |
| `BLUME_WEIGHT` | 0,67 | Peso de la beta de regresión | — |
| `KE_FLOOR_BETA` | 1 | Beta del suelo de Ke | — |
| `RONIC_EXCESS_SHARE` | 50 % | Exceso de rentabilidad que perdura | `--set ronic=` |
| `RONIC_MAX_EXCESS` | 5 puntos | Máximo de ese exceso | `--set ronic=` |
| `CAPEX_SHIFT_WARNING` | 50 % | Aviso si el Capex / ventas final se aleja del histórico | — |
| `FAIR_VALUE_MAX_DEPRECIATION` | 1 % | Amortización / inmuebles que separa valor de mercado y coste en `ffo` | — |
| `SENSITIVITY_*_STEP` | 0,5 puntos | Pasos de la tabla (± 2 pasos) | — |
| `CACHE_MAX_AGE_HOURS` | 24 | Horas que se reutiliza una descarga | `--cache-hours` |
| `PRICE_MAX_AGE_MINUTES` | 15 | Minutos desde los que se pide de nuevo la cotización | — |
| `PRICE_PAUSE_SECONDS` | 1 | Segundos entre dos peticiones de cotización | — |
| `DOWNLOAD_PAUSE_SECONDS` | 10 | Pausa entre descargas | `--pause` |

**En `config/settings.toml` y `config/thresholds.toml`:** g = 2,5 %; escenarios en modo `coste`
con ± 1 punto de tasa y ∓ 0,5 puntos de g; umbrales de los avisos (§12).

**En `config/data/market_inputs.toml`**, con fuente y fecha. Hay que actualizarlos: caducan.

| Dato | Valor del repositorio | Fuente y fecha |
|---|---|---|
| rf del euro | 3,34 % | BCE, curva AAA a 10 años, 2026-12-29 |
| rf del dólar | 5,07 % | FRED, DGS10, 2026-12-29 |
| rf de otras 27 monedas | 0,58 % (franco suizo) a 11,38 % (peso colombiano) | OCDE, ADB y banco central de Taiwán, octubre a diciembre de 2026, menos el impago de Damodaran |
| PRM de mercado maduro | 4,23 % | Damodaran, 2026-01-05 |
| Betas sectoriales, Europa | 124 industrias, de 0,30 a 1,69 | Damodaran, enero de 2026 |
| Betas sectoriales, EE. UU. (resto de países) | 124 industrias, de 0,15 a 1,59 | Damodaran, enero de 2026 |
| Prima país (España) | 1,55 % | Damodaran, 2026-01-05 |
| Diferenciales por rating | 0,40 % (AAA) a 19 % (D) | Damodaran, enero de 2026 |
| Impago a 10 años por rating | 0,07 % (AAA) a 87,16 % (D) | Altman (1971-2007), en Damodaran |
| Tipo legal de sociedades (España) | 25 % | Damodaran, 2026-01-05 (54 países) |
| Kd para intereses no publicados | 4,45 % | rf del euro + diferencial BBB |

## 17. Fiabilidad, limitaciones y pendiente

### Qué resultados da

IBEX 35 con datos del 2027-01-01 y los parámetros de §16: se valoran 34 de 35 empresas.

| | Empresas | Mediana valor / cotización − 1 | Mediana de la diferencia absoluta | A menos de ± 25 % |
|---|---:|---:|---:|---:|
| Industriales (`fcff`) | 25 | −36,9 % | 40,1 % | 7 |
| Bancos y aseguradoras (`fcfe_fin`) | 7 | −8,3 % | 18,5 % | 4 |
| Inmobiliarias (`ffo`): Colonial −9,0 %, Merlin −33,1 % | 2 | −21,0 % | 21,0 % | 1 |

- El peso mediano del valor terminal es del 58 %.
- En 9 de las 25 de `fcff` el informe avisa de que el Capex final se aleja más de un 50 % del histórico: ahí
  el valor depende mucho de que la inversión cambie así.
- La cotización no es «la verdad»: la diferencia mide discrepancia, no error. Pero diferencias
  de más del 100 % (ACS, IAG) o un valor de 0 (Telefónica, ANE, Grifols, Cellnex) señalan que el modelo no
  describe bien esa empresa.

**Conclusión:** es más coherente con el mercado en bancos y aseguradoras y en algunas industriales
(Acerinox, Amadeus, Puig, Aena); la cercanía de Acciona es frágil, y el valor de Sacyr también: con ± 1 punto de tasa su
valor se reduce a la mitad o se duplica. En constructoras, concesiones, eléctricas, renovables
y telecos (Cellnex incluida) úsalo solo como punto de partida. En inmobiliarias da una cifra prudente: compárala
con el NAV.

### Limitaciones conocidas

| Limitación | Efecto | Dónde se ve |
|---|---|---|
| Capex / ventas y márgenes constantes hasta el año +5 | Una empresa en expansión quema caja cinco años y casi todo su valor queda en el VT | Solaria: Capex del 187 % de las ventas hasta 2030; el VT pesa el 140 % del VE |
| La inversión final depende del RONIC | Con un ROIC contable bajo, crecer a g exige mucho Capex; si el ROIC no supera a g, el VT es negativo | Cellnex (ROIC 0,7 %), Telefónica (1,9 %) |
| El crecimiento de los años +3..+5 es una mediana histórica | Extrapola años excepcionales, como la subida de tipos en la banca | BBVA: 16,8 % anual |
| Valor 0 cuando el VE no cubre la deuda | El modelo no estima el valor de una posible recuperación | Telefónica, ANE, Grifols y Cellnex |
| Torres de telecomunicaciones: el `fcff` no las describe | La inversión para crecer no se separa de la de mantenimiento; el valor no es útil | Cellnex |
| El FFO solo crece a g | Infravalora a las inmobiliarias con proyectos en marcha | Merlin |
| Impago según la cobertura de intereses | Penaliza a quien tiene poca cobertura aunque su deuda sea sólida o esté ligada a concesiones | Sacyr (B): −37 % |
| Tipo legal si ningún año sirve | Puede ser mayor que el que paga la empresa. En Cellnex no cambia el resultado (también vale 0 con un tipo del 0 %) y en Colonial solo afecta a la beta, con el suelo de Ke ya aplicado | Cellnex, Colonial |
| Datos incompletos de Yahoo | Si falta un dato obligatorio en un año, no se valora | Logista: Net Income de 2025 |
| Betas reapalancadas con mucha deuda | Se disparan, porque la fórmula supone deuda sin riesgo | Grifols: β 2,22; Sacyr: β 2,01 |
| Betas de EE. UU. fuera de Europa | No recogen las diferencias de otros mercados | Asia, Latinoamérica |
| Beta de regresión de Yahoo donde no hay sectorial | La beta depende de una regresión ruidosa; el suelo de Ke lo amortigua | Tabaco, calzado y camiones en Europa |
| Tabla de rating de empresas grandes de EE. UU. | Kd bajo en las pequeñas | Empresas medianas |
| El Kd en euros y dólares no suma el riesgo del país | Kd bajo en países con más riesgo | Italia, Grecia, Latinoamérica con cuentas en dólares |
| Sin asociadas, preferentes ni pensiones en el puente | Infravalora a quien tiene participaciones importantes | Holdings |
| rf muy baja en algunas monedas | Ke bajo y valores altos | Japón, China, Taiwán, Suiza, Tailandia |
| Monedas sin rf | Error al valorar | Real brasileño, lira turca, leu rumano, corona islandesa y monedas del Golfo |
| Último balance anual | No recoge deuda, caja ni acciones posteriores al cierre | Todas, a final de año |

### Pendiente

- **Activos fuera de la explotación** en el puente: asociadas, preferentes y pensiones.

## 18. Mapa del código

Bajo `src/dcf/`. `model/` y `valuation/` son funciones puras; la red y los ficheros están en
`data/`.

| Parte | Módulos |
|---|---|
| Datos de la empresa | `company.py`, `data/yahoo.py`, `data/download.py` (caché y pausas), `data/company_types.py` |
| Datos de mercado y supuestos | `data/market_inputs.py`, `settings.py`, `defaults.py`, `model/assumptions.py` |
| Ventas y ratios | `model/revenue_projection.py`, `model/tax.py`, `model/returns.py` (ROIC, ROE y límite del RONIC) |
| Tasa | `model/cost_of_equity.py`, `model/cost_of_debt.py`, `model/synthetic_rating.py`, `model/wacc.py`, `model/discount_rate.py` |
| Impago y valor mínimo 0 | `model/default_risk.py` |
| VT y avisos | `model/terminal_methods.py`, `model/terminal_value.py`, `model/checks.py` |
| `fcff` | `model/fcff_projection.py`, `valuation/fcff*.py`, `reports/fcff_markdown.py` |
| `fcff_cfo` | `model/fcff_cfo_*.py`, `valuation/fcff_cfo*.py`, `reports/fcff_cfo_markdown.py` |
| `fcfe` | `model/fcfe_projection.py`, `valuation/fcfe.py`, `valuation/fcfe_result.py`, `reports/fcfe_markdown.py` |
| `fcfe_fin` | `model/fcfe_fin_projection.py`, `valuation/fcfe_fin*.py`, `reports/fcfe_fin_markdown.py` |
| `ffo` | `model/ffo_projection.py`, `valuation/ffo.py`, `valuation/ffo_result.py`, `reports/ffo_markdown.py` |
| Común a los FCFF | `valuation/enterprise.py` (VE, puente, sensibilidad, escenarios), `reports/enterprise_markdown.py` |
| Común a los FCFE y al `ffo` | `valuation/equity.py` |
| Orquestación | `valuation/run.py` (elige modelo y VT), `valuation/discounting.py`, `valuation/scenarios.py`, `cli.py` |
| Informes | `reports/format.py`, `reports/markdown.py`, `reports/console.py`, `reports/summary.py` |

Las decisiones de diseño, con su motivo y sus alternativas, están en `CLAUDE.md` §10.
