"""Supuestos por defecto del modelo. Único lugar para constantes del modelo.

Cada valor indica su fuente o el motivo de la elección.
"""

DEFAULT_PROJECTION_YEARS = 10
"""Horizonte de proyección en años: ``GROWTH_YEARS`` de crecimiento y el resto de bajada a g.

Motivo: evitar el salto brusco del crecimiento a g en el año 6; decisión del usuario
(2026-12-31). Antes, 5 años (2026-11-18).
"""

GROWTH_YEARS = 5
"""Años proyectados sin bajada: analistas (+1, +2) y crecimiento mediano hasta el +5.

Desde el +6 el crecimiento baja en línea recta hasta g, que alcanza el último año. Con
``projection_years`` ≤ 5 no hay bajada. Motivo: decisión del usuario (2026-12-31).
"""

ANALYST_ESTIMATE_YEARS = 2
"""Años proyectados (+1 ejercicio en curso, +2) que usan estimaciones de analistas.

Motivo: decisión del usuario (2026-11-18); Yahoo Finance publica consenso para el
ejercicio en curso y el siguiente.
"""

HISTORICAL_YEARS = 4
"""Ejercicios históricos que se toman de la fuente. Motivo: decisión del usuario (2026-11-18)."""

SENSITIVITY_WACC_STEP = 0.005
"""Paso del WACC en la tabla de sensibilidad (0,5 puntos). Motivo: granularidad habitual."""

SENSITIVITY_GROWTH_STEP = 0.005
"""Paso del g terminal en la tabla de sensibilidad (0,5 puntos). Motivo: granularidad habitual."""

SENSITIVITY_STEPS_EACH_SIDE = 2
"""Pasos a cada lado del valor central: tabla 5 × 5. Motivo: legible en un informe."""

DEFAULT_VALUATION_MODEL = "fcff"
"""Modelo por defecto (industriales y tipos sin ``model`` ni sección ``[default]``).

Motivo: FCFF desde el EBIT (``docs/dcf_metodos.md`` §1.1), caso general; elección del
usuario (2026-11-21).
"""

DEFAULT_TERMINAL_METHOD = "gordon_value_driver"
"""Valor terminal por defecto: Gordon con value driver (``docs/dcf_metodos.md`` §3.3).

Motivo: obliga a pagar la reinversión que sostiene g; elección del usuario (2026-11-21).
"""

LAST_FLOW_DEVIATION = 0.33
"""Aviso si el último flujo histórico se desvía más de un 33 % de la media de los anteriores.

Motivo: alertar de una valoración apoyada en un año puntual; elección del usuario
(2026-11-21). Se puede cambiar en ``config/thresholds.toml``.
"""

IMPLIED_GROWTH_GAP = 0.0075
"""Aviso si el g implícito en el valor terminal difiere más de 0,75 puntos del g supuesto.

Motivo: comprobación de consistencia del VT; elección del usuario (2026-11-21).
"""

RONIC_TO_RATE = 2.0
"""Aviso si el RONIC (o ROE) del value driver supera 2 veces la tasa de descuento.

Motivo: la ventaja competitiva tiende a erosionarse; un RONIC muy superior a la tasa
infla el VT. Elección del usuario (2026-11-21).
"""

DEFAULT_BETA_MODE = "bottom-up"
"""Modo de beta si ``market_inputs.toml`` no indica ``[beta].mode``.

Motivo: la beta de regresión de Yahoo es ruidosa (p. ej. REP.MC −0,181, CABK.MC 0,12);
una beta sectorial reapalancada es más estable. Elección del usuario (2026-11-24).
"""

BLUME_WEIGHT = 0.67
"""Peso de la beta de regresión en el ajuste de Blume: β_aj = 0,67 · β + 0,33 · 1.

Fuente: Blume (1971), «On the assessment of risk»; es la beta ajustada que publica
Bloomberg. Se usa cuando no hay beta sectorial para la industria de la empresa.
"""

CACHE_MAX_AGE_HOURS = 24.0
"""Horas durante las que se reutiliza una descarga de Yahoo en vez de repetirla.

Motivo: elección del usuario (2026-12-31), para reducir los bloqueos por exceso de
peticiones. Las cuentas cambian una vez al trimestre; la cotización puede tener hasta un día.
Se cambia con ``--cache-hours``.
"""

DOWNLOAD_PAUSE_SECONDS = 10.0
"""Espera entre dos descargas seguidas de Yahoo, en segundos. Se cambia con ``--pause``.

Motivo: Yahoo no publica su límite; es una elección prudente, no un dato.
"""

PRICE_MAX_AGE_MINUTES = 15.0
"""Minutos desde los que se pide de nuevo la cotización al reutilizar una descarga.

Motivo: el valor se compara con la cotización actual (elección del usuario, 2027-01-01). Yahoo da
la bolsa española con unos 15 minutos de retraso: pedirla antes no aportaría nada.
"""

PRICE_PAUSE_SECONDS = 1.0
"""Espera entre dos peticiones de cotización. Motivo: es una sola petición pequeña por empresa."""

ANALYST_BASE_GAP = 0.01
"""Diferencia entre las ventas publicadas y las de partida de los analistas que se avisa: 1 %.

Por debajo se atribuye a redondeos. Solo decide el aviso; la corrección se aplica siempre.
"""

KE_FLOOR_BETA = 1.0
"""Beta del suelo de Ke: Ke ≥ rf + 1 · PRM + prima de riesgo país.

Motivo: ninguna acción debería exigir menos que el mercado de su país; elección del
usuario (2026-11-24).
"""

RONIC_EXCESS_SHARE = 0.5
"""Parte del exceso del ROIC (o ROE) histórico sobre la tasa que se mantiene a perpetuidad.

RONIC = tasa + 0,5 · (ROIC − tasa). Motivo: la competencia erosiona la ventaja; criterio del
modelo demodaran_dcf_value, aprobado por el usuario (2026-12-31). Es un juicio, no un dato.
"""

RONIC_MAX_EXCESS = 0.05
"""Exceso máximo del RONIC (o ROE) sobre la tasa a perpetuidad: 5 puntos. Mismo motivo."""

CAPEX_SHIFT_WARNING = 0.5
"""Cambio relativo del Capex / ventas (mediana histórica → año N) a partir del cual se avisa.
Motivo: si la inversión final es menos de la mitad (o más de vez y media) de la histórica, el
valor depende de ese cambio y no de lo que la empresa ha hecho hasta ahora."""

FAIR_VALUE_MAX_DEPRECIATION = 0.01
"""Amortización / inmuebles a partir de la cual se considera que están a coste (1 % al año).

Con los inmuebles a valor de mercado (NIC 40) no se amortizan y queda solo la de oficinas y
equipos (Colonial, Merlin y Gecina: 0,04-0,06 %); a coste, un edificio se amortiza en 25-50
años (Realty Income: 4,7 %). Decide si se suma la amortización al FFO y si se muestra el NAV.
"""

SCENARIO_GROWTH_GAP = 0.01
"""Un escenario bajista o alcista se excluye si su g implícito difiere más de 1 punto del g.

Motivo: elección del usuario (2026-11-24). La valoración central no se excluye: solo avisa.
Se puede cambiar en ``config/thresholds.toml`` (``scenario_growth_gap``).
"""
