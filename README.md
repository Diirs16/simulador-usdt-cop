# Simulador USDT/COP: compra → venta

Aplicación de escritorio (Python 3, solo biblioteca estándar, tkinter) que simula operaciones
de comprar USDT con pesos y venderlos después, descontando comisiones, 4x1000 (GMF) con su
cupo exento mensual (solo sobre los débitos), costo de red USDT (solo si mueve USDT por la
blockchain) y slippage. Calcula el neto, el punto de equilibrio y genera
gráficos propios.

> **Aviso:** herramienta **educativa**. No es asesoría financiera, tributaria ni legal.
> Las comisiones cambian sin aviso; verifique en su plataforma y su banco, y consulte a un contador.

## Cómo abrirlo

**Lo más fácil:** descargue `SimuladorUSDT.exe` desde la sección **Releases** de este repositorio
y haga doble clic. Funciona **sin tener Python instalado** (un solo archivo de ~19 MB; la primera apertura tarda unos segundos). Windows SmartScreen
puede advertir porque no está firmado: «Más información» → «Ejecutar de todas formas».

**Desde el código** (en esta carpeta, con Python 3.14; no requiere instalar nada salvo para las
credenciales opcionales de Binance, ver más abajo):

```powershell
python -m simulador            # abre la interfaz
python -m simulador --smoke    # prueba automática de punta a punta (sin red) y se cierra
python -m unittest -v          # pruebas del motor, P2P, credenciales, movimientos, bot, comisiones, libro y radar (sin red)
python -m simulador.api        # consulta las fuentes de precio y Binance P2P desde la consola
```

**Volver a generar el .exe** después de cambiar el código (PyInstaller solo se necesita para compilar):

```powershell
powershell -ExecutionPolicy Bypass -File herramientas\compilar_exe.ps1
```

## Cómo se usa

La ventana abre con 10 operaciones de ejemplo **ya calculadas**. Las pestañas siguen el orden de uso:

| Pestaña | Para qué sirve |
|---|---|
| **Inicio** | Qué hace la app, los 4 pasos y un resumen del último cálculo (resultado total, cuántas ganan, el costo que más pesa y el cupo de 4x1000 usado). Si hay novedades aparecen **líneas discretas** (nunca ventanas): «Cambió la comisión de USDT: …» y «Radar: N novedades nuevas · ver» (con la vista del radar). |
| **1 · Mi configuración** | Elija un **perfil** (Binance P2P, Spot, peor caso, caso ideal, Davivienda + Daviplata) y la **cuenta que paga**. Los parámetros están agrupados por tema (comisiones de la plataforma, 4x1000, costos fijos y de red, precio real, billetera, criterios); cada uno tiene un «?» con su explicación y un estado ✓ verificado / ⚠ estimado. La línea del **cupo exento de 4x1000** se colorea (verde, ámbar desde el 80 % usado, rojo agotado), dice cuánto debería subir el precio si el cupo se agota y trae los botones **«Seguir el mes con lo acumulado»** (copia el estado final de la última simulación, con confirmación para no sumarlo dos veces) y **«Empezar mes nuevo»**. La casilla **«Mover USDT por la blockchain»** activa el costo de red (apagada = operación interna, red 0). |
| **2 · Precios del mercado** | Opcional. «Precio de referencia» (Binance spot y TRM, en tarjetas, con la explicación de qué pasa si compra y vende ya) y «Anuncios P2P reales» (con «Copiar a operaciones»). Sin internet se escriben a mano. |
| **3 · Mis operaciones** | Las 10 filas: *Compro a*, *Vendo a*, *¿Cuánto?* (COP o USDT). Al calcular muestra *Gano / pierdo*, *%*, *Vender mínimo a* (punto de equilibrio), *Margen* y *Resultado*. Junto a «Calcular» está la misma casilla de red («Red USDT: no se cobra (operación interna)» o «1 USDT por operación») y, si se supera el cupo exento de 4x1000, un aviso en rojo con la subida mínima para no perder. |
| **4 · Resultados** | Tarjetas de resumen (la del cupo exento incluye el margen mínimo si el cupo se agota), aviso de cupo agotado, tabla de operaciones (clic = detalle línea por línea a la derecha, con «Dinero que sale (paga 4x1000)» y «Dinero que entra (no paga)»), conclusiones automáticas e informe completo («Cupo exento usado» y «Subida mínima con el cupo agotado»). Botones para guardar en CSV (Excel) y Markdown. |
| **5 · Gráficos** | Ganancia por operación, precios contra el mínimo, costos por operación y cascada total (con tooltips). |
| **6 · Maker (COP)** | Ciclo inverso como maker, en pesos: vende USDT a una tasa, recibe COP y recompra USDT a otra. Tabla *Capital inicial → Tasa venta → COP recibidos → 4x1000 → Tasa compra → USDT recomprados → Comisión de la plataforma → Capital final → Ganancia neta*, calculada en vivo, con el equilibrio de cada tasa y la diferencia mínima venta−recompra (con el cupo actual y agotado). Un panel indica qué comparte con «Mi configuración» (🔗) y qué es solo de la pestaña (✎). |
| **7 · Mi cuenta y movimientos** | Opcional, con la clave de **solo lectura**. «Sincronizar movimientos» descarga los saldos (Spot y Fondos, libre y bloqueado) y **todas las entradas y salidas** con su comisión: depósitos y retiros cripto, P2P, Spot, Convert, Binance Pay y transferencias Spot ↔ Fondos. Se guardan en este equipo sin duplicar. Filtros por dirección, tipo, moneda y fechas; tabla con fecha, dirección, tipo, activo/par, monto bruto, comisión, monto neto, estado e ID; totales de entradas, salidas y comisiones por moneda, y exportación a CSV y XLSX. Ver [Mi cuenta y movimientos](#mi-cuenta-y-movimientos-pestaña-7). |
| **8 · Bot P2P** | **Asistente de precios en modo simulación: no cambia anuncios en Binance.** Configura su anuncio (venta o compra, método, montos), la referencia, comisión, márgenes, diferencia mínima, agresividad (Cauteloso / Balanceado / Agresivo / Personalizado con Niveles 1-3), emergencia, frecuencia Fijo/Humano y filtros de contraparte y de anuncios trampa. «Diagnosticar ahora» consulta el mercado (≥10 s entre consultas) y muestra el precio recomendado, la posición simulada, la tabla filtrada, los descartes con su motivo, el bloque **«Por qué»**, el semáforo de salud y la agenda proyectada. Respaldo manual: pegar precios. Incluye el panel **«Comisiones vigentes»** y el botón **«Probar credenciales»**. Ver [Asistente P2P](#asistente-de-precios-p2p-pestaña-8). |
| **9 · Reporte y Libro** | Reporte P2P USDT/COP por rango de fechas (órdenes, USDT y COP, balance en COP —flujo de caja—, tasas ponderadas, spread, inventario y **ganancia realizada** con su fórmula; 4x1000 aparte), **Libro Contable** (una fila por movimiento, sin duplicados), enriquecimiento con el método de pago y exportación **CSV / XLSX / ZIP**. Ver [Reporte y Libro](#reporte-y-libro-contable-pestaña-9). |
| **? Ayuda** | Cómo usarlo, significado de los colores y glosario (ask, bid, spread, slippage, 4x1000, UVT…). |

El botón **▶ Calcular (F5)** está siempre arriba a la derecha. Si cambia un dato sin recalcular,
aparece una franja amarilla que lo recuerda.

## Estructura

```
README.md
simulador/                 código de la aplicación (paquete Python)
  __main__.py              punto de entrada: python -m simulador (y del .exe)
  motor.py                 cálculos puros
  api.py                   precios de referencia y Binance P2P
  graficos.py              gráficos en tkinter.Canvas
  exportar.py              CSV y Markdown
  credenciales.py          clave de Binance cifrada (solo lectura)
  binance_privado.py       cliente firmado de solo lectura (lista blanca de rutas)
  movimientos.py           movimientos de la cuenta: clasificación, SQLite, sincronización, CSV/XLSX
  binance_simulado.py      Binance falso (sin red) para pruebas y --smoke
  interfaz/                ventana tkinter, un módulo por pestaña
pruebas/                   pruebas unittest
herramientas/              script para compilar el .exe
ejecutable/                (se genera al compilar; el .exe se distribuye en Releases)
investigacion/             informes fuente (no se modifican)
prompts/                   prompts de cada fase (solo referencia)
```

| Archivo | Contenido |
|---|---|
| `simulador/motor.py` | Lógica pura: parámetros (`Parametros`), fórmulas de la sección 5 del informe, operación, simulación secuencial con el cupo exento del 4x1000, formato y conclusiones automáticas. |
| `simulador/api.py` | Precios de referencia sin claves: Binance `bookTicker` y `ticker/price` (USDT/COP), TRM de datos.gov.co, CoinGecko, open.er-api.com y currency-api (respaldos). Consultas en paralelo con timeout de 6 s; si fallan, se ingresan a mano. Además, anuncios reales de **Binance P2P** (endpoint interno no oficial) y sus cálculos: mejor precio, mediana, profundidad, spread de ida y vuelta y diferencias con spot/TRM. |
| `simulador/credenciales.py` | Credenciales de Binance cifradas (Fernet + Administrador de credenciales de Windows), objeto enmascarado y sanitización de mensajes. |
| `simulador/binance_privado.py` | Cliente firmado de solo lectura: verifica permisos (`apiRestrictions`), solo firma rutas de una lista blanca de consulta y trae saldos e historiales (depósitos, retiros, P2P, Spot, Convert, Pay, transferencias). |
| `simulador/movimientos.py` | Clasificación ENTRADA/SALIDA/INTERNO con comisión y neto (`Decimal`), base SQLite local sin duplicados, sincronización incremental por ventanas de fecha y exportación CSV/XLSX (sin dependencias). |
| `simulador/bot_p2p.py` | Asistente de precios P2P puro (sin red ni tkinter, todo `Decimal`): parser propio, filtros con código de descarte, piso/techo, freno, emergencia, agresividad, agenda, salud y `EjecutorSimulado` (única implementación: no escribe en Binance). |
| `simulador/comisiones.py` | Tarifas P2P USDT/COP y vigilante de cambios (snapshot normalizado, hash SHA-256, diff, frecuencia, avisos). |
| `simulador/reporte.py` / `simulador/libro.py` | Reporte por rango y Libro Contable (exportación CSV/XLSX/ZIP, enriquecimiento seguro). |
| `simulador/radar.py` | Radar mensual de novedades (Google News RSS y YouTube RSS; XML no confiable). |
| `simulador/binance_simulado.py` | Binance falso con datos de ejemplo, ventanas y paginación, anuncios P2P con trampas, detalle de orden, comisiones y feeds, para las pruebas y `--smoke`. |
| `pruebas/tests_firmas.py`, `tests_bot.py`, `tests_comisiones.py`, `tests_reporte_libro.py`, `tests_radar.py` | Pruebas sin red de firmas Ed25519/RSA, asistente P2P, vigilante, reporte/Libro y radar. |
| `pruebas/tests_movimientos.py` | Pruebas sin red: comisiones y neto por fuente, idempotencia, ventanas y paginación, cancelar, errores (sin conexión, 401, vacío, JSON inválido, 429, timeout), clave con retiro, ausencia de secretos y exportación. |
| `herramientas/guardar_credenciales.py` | Script interactivo para guardar o borrar las credenciales (entrada oculta). |
| `pruebas/tests_credenciales.py` | Pruebas con claves falsas: cifrado, ausencia de secretos en disco/logs/trazas, permisos, errores 401/timeout/red con servidor local y vectores HMAC. |
| `simulador/graficos.py` | Gráficos en `tkinter.Canvas`: barras +/−, líneas, barras apiladas y cascada, con ejes, grilla, miles en COP, leyenda, tooltips y redibujado al redimensionar. |
| `simulador/exportar.py` | Exportación a CSV (`;`, coma decimal, para Excel en español) y resumen Markdown. |
| `simulador/interfaz/app.py` | Ventana principal: encabezado con «Calcular», aviso de cambios sin calcular, pestañas y barra de estado. |
| `simulador/interfaz/pestana_*.py` | Una pestaña por archivo: `inicio` (Inicio y Ayuda), `config`, `mercado`, `operaciones`, `resultados`, `graficos`, `maker`, `cuenta`, `bot`, `libro` y `radar` (avisos de Inicio y vista del radar). |
| `simulador/interfaz/textos.py` | Textos en lenguaje sencillo: nombres y ayudas de cada parámetro, grupos, perfiles y glosario. |
| `simulador/interfaz/comun.py` | Estilo visual, números en formato colombiano, globos de ayuda «?» y tarjetas. |
| `simulador/interfaz/smoke.py` | Prueba automática de la interfaz (`--smoke`). |
| `pruebas/tests_motor.py` | Pruebas `unittest` (casos A a G de la tabla 5.3, verificación a mano, 4x1000 exacto con cupo parcial, aviso y margen con el cupo agotado, red interna/blockchain, maker con cupo y red). |
| `pruebas/tests_api.py` | Pruebas del parseo y los cálculos P2P con respuestas simuladas (0 anuncios, JSON inválido, error de red, respaldo de identificador, límite de frecuencia). |
| `herramientas/compilar_exe.ps1` | Genera `ejecutable/SimuladorUSDT.exe` con PyInstaller (sin dejar archivos temporales en la carpeta). |
| `SimuladorUSDT.exe` (en Releases) | Ejecutable de Windows. |
| `investigacion/investigacion_dolar.md` | Informe fuente de verdad (no se modifica). |
| `investigacion/investigacion_davivienda_daviplata.md` | Informe de costos, topes y 4x1000 de Davivienda/Daviplata (base del perfil; no se modifica). |
| `prompts/` | Prompts usados para encargar cada fase del proyecto (solo referencia; no se modifican). |

## Perfil «Davivienda + Daviplata (P2P Binance)»

En **1 · Mi configuración → Perfil**. Fuente: `investigacion/investigacion_davivienda_daviplata.md` (secciones 1 a 4 y 6).
Al aplicarlo:

- **Fijos:** compra 0 COP (Daviplata → otros bancos por Bre-B/Transfiya $0, VERIFICADO; desde Davivienda
  por ACH depende del plan, 0 a 8.700, NO VERIFICADO) y venta 0 COP (recibir PSE/QR/Bre-B $0).
- **Retiros:** el motor cuenta retiros por mes (`retiros_gratis_mes` = 4, `costo_retiro_extra_cop`,
  `retiros_hechos_mes`); cada venta cuenta como un retiro y, desde el 5.º del mes, el costo se suma al
  fijo de venta. Por defecto el costo es 0 (tarifa oficial de Daviplata: retiros $0 ilimitados); el
  «4 gratis y luego 2.000 + IVA = 2.380» venía de un borrador contradicho, por eso se marca CONTRADICTORIO.
- **4x1000:** solo en el débito de la compra (`gmf_entrada_activo`), sobre lo que exceda el cupo exento;
  el crédito de la venta no lo causa (`gmf_salida_activo` = no, ESTIMACIÓN).
- **Red:** `usa_red_usdt` = no (todo ocurre dentro de Binance P2P: costo de red 0). Selector **«Cuenta desde la
  que sale el dinero»**: Daviplata 65 UVT (3.404.310 COP), Davivienda marcada exenta 350 UVT
  (18.330.900) o Davivienda no marcada 0 UVT; ajusta `gmf_exento_uvt` (también sirve con otros perfiles).
- **Tope de Daviplata:** `tope_movimientos_uvt` = 210,5 UVT = 11.024.727 COP/mes (saldo, débitos y
  créditos). La simulación suma compras (C) + ventas (R) en orden y, si el acumulado lo supera, lo
  advierte en Mis operaciones, Resultados y conclusiones (no bloquea el cálculo). Con 0 no hay tope.
- **Estados:** cada parámetro del perfil muestra el estado del informe; los FUENTE SECUNDARIA,
  ESTIMACIÓN, NO VERIFICADO o CONTRADICTORIO salen en naranja (cambian con la cuenta elegida: p. ej.
  350 UVT con Davivienda marcada es ESTIMACIÓN para la combinación con Daviplata).
- **P2P:** pone **Daviplata** como método por defecto; spot y TRM no se tocan (solo referencia).
  «Restablecer valores del informe» vuelve a los valores y estados generales.

**Supuestos y limitaciones del perfil:** un solo cupo exento por simulación (el de la cuenta que se
debita); si alterna cuentas o hace saltos Davivienda → Daviplata, cada débito consume cupo otra vez y
la app no lo modela por separado. El tope de 210,5 UVT se aplica a todas las operaciones (ponga 0 si
nada pasa por Daviplata). No se modelan los topes por operación (p. ej. 3.000.000 por Bre-B) ni
diarios, ni el límite de 20 transacciones diarias de Davivienda, ni el costo ACH según plan. Se
conserva el slippage de 3 COP de los valores generales (editable); la red queda apagada (interna).

## Precios P2P (Binance)

En **2 · Precios del mercado → Anuncios P2P reales** se consultan los anuncios reales USDT/COP:

- **Filtros:** método de pago (Nequi, Bancolombia, Daviplata, Davivienda o Todos), monto a operar en COP (por
  defecto 500.000: solo se muestran anuncios cuyo mínimo y máximo lo admiten), finalización mínima
  del comerciante en % (opcional) y «Solo comerciantes» (opcional).
- **Botón «Buscar anuncios»:** corre en un hilo (la ventana no se congela); pide 20 anuncios por lado y
  muestra los 10 mejores de cada uno (precio, mínimo, máximo, USDT disponibles, comerciante, % de
  finalización; ✓ = comerciante verificado).
- **Cálculos:** mejor precio, mediana de los primeros 5, profundidad (USDT y COP) de los mostrados,
  spread de ida y vuelta = mejor venta − mejor compra (COP y %), y diferencias de la compra P2P contra
  el ask spot, de la venta P2P contra el bid spot y de ambas contra la TRM. Spot y TRM se toman de los
  campos de referencia (consultados o escritos a mano).
- **«Copiar a operaciones»:** copia el precio P2P de compra (mejor o mediana) a «Compro a» y el de
  venta a «Vendo a» de las 10 operaciones o de las filas indicadas (ej.: `1,3,5-7`). La pestaña
  Mis operaciones indica que son **precios cotizados del momento**, no garantizados.
- Los valores por defecto (método Nequi y monto 500.000 COP) están en `simulador/api.py` (`METODO_DEFECTO` y
  `MONTO_DEFECTO_COP`); se editan en el mismo bloque. No se agregaron a `Parametros` porque esa
  clase solo tiene parámetros numéricos del modelo de costos.

**Endpoint:** `POST https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search` (sección 2.6 del
informe), sin clave, con timeout de 8 s, User-Agent genérico y **mínimo 10 s entre consultas**.

**Lados (verificado con datos reales el 29-nov-2026, spot bid 3.463 / ask 3.464):** la petición
`tradeType: "BUY"` es «usted compra USDT»: devuelve anuncios con `adv.tradeType = "SELL"` (el anunciante
vende), ordenados de menor a mayor y en torno o por encima del ask spot. La petición `"SELL"` es «usted
vende USDT»: devuelve `adv.tradeType = "BUY"`, de mayor a menor y por debajo del bid spot. El campo de la
respuesta está desde la perspectiva del anunciante (opuesto); si cambia, la app avisa.

**Identificador de Bancolombia:** el informe obtuvo 0 anuncios con `"Bancolombia"`. El endpoint de
métodos de pago (`.../bapi/c2c/v2/public/c2c/adv/filter-conditions` con `{"fiat":"COP"}`) lista
`BancolombiaSA` («Bancolombia S.A»), que devolvió 147 anuncios; `Bancolombia`, `BancolombiaSAS` y
`Bancolombia S.A.` dieron 0. La app usa `BancolombiaSA` y, si da 0 anuncios en ambos lados, reintenta
con los otros candidatos y avisa cuál usó (`api.METODOS_PAGO`).

**Davivienda y Daviplata (29-nov-2026, 13:19, monto 500.000 COP, 10 s entre consultas):**
`filter-conditions` (COP) lista `Daviplata` («Daviplata») y `DaviviendaSA` («Davivienda S.A»). Con
búsquedas reales, `Daviplata` devolvió 67 anuncios de compra / 93 de venta y `DaviviendaSA` 64 / 79;
`Davivienda` y `BancoDavivienda` dieron 0 (quedan como respaldo, igual que con Bancolombia). Precios
observados (COP/USDT): Daviplata compra mejor 3.464,82 / mediana top 5 3.475,69, venta mejor 3.443,00 /
mediana 3.435,44; Davivienda S.A compra 3.464,82 / 3.475,00, venta 3.442,50 / 3.435,44. Son una sola
observación puntual.

**Limitaciones del P2P:**

- Endpoint interno **no oficial ni documentado**: puede fallar, limitarse (HTTP 403/418/429), devolver
  HTML de verificación o cambiar de formato sin aviso; su uso automatizado podría contravenir los
  términos de Binance. Úselo como referencia, con baja frecuencia.
- El precio real depende del comerciante, del monto, del tiempo de la orden y de sus condiciones
  (KYC, días de registro); el mejor precio nominal suele ser un anuncio pequeño. El precio publicado no
  incluye 4x1000, comisiones ni red: la app los sigue aplicando según Mi configuración.
- Sin red o si la consulta falla, se muestra el motivo y el **modo manual** sigue igual.
- `python -m simulador --smoke` prueba el bloque con respuestas simuladas (no usa la red).

## Credenciales de Binance (solo lectura)

Opcional. Nada del simulador las necesita: sin ellas (o si fallan) los precios públicos y el
ingreso manual funcionan igual. Sirven para verificar una clave de **solo lectura** y consultar el
saldo USDT spot (`simulador/binance_privado.py`).

1. En Binance → Gestión de API, cree una clave con **solo «Habilitar lectura»** (sin trading, retiros
   ni transferencias; mejor con restricción de IP).
2. Instale las dependencias (solo para esta función): `python -m pip install -r requirements.txt`
   (`cryptography` para cifrar y `keyring` para el Administrador de credenciales de Windows).
3. En **su propia terminal**, desde la carpeta del proyecto, según el tipo de clave:
   - **HMAC** («generada por el sistema»: Binance le dio API Key y Secret Key):
     `python herramientas/guardar_credenciales.py` — pide la API Key y la Secret Key sin mostrarlas.
   - **Ed25519 o RSA** («autogenerada»: usted creó un par de claves y registró la **pública** en
     Binance): `python herramientas/guardar_credenciales.py --tipo ed25519 --pem C:\ruta\clave_privada.pem`
     (o `--tipo rsa`). Pide solo la API Key; la clave **privada** se lee del archivo PEM, se valida y
     se cifra (si el PEM tiene contraseña, se pide sin eco). Nunca se imprime nada del PEM. Después
     **borre el PEM original o muévalo fuera de OneDrive** y de la carpeta del proyecto.
   Al final solo se confirma «Credenciales guardadas (key ****1234)».
4. En la app: **2 · Precios del mercado → «Probar credenciales»** (también en la pestaña 8). Hace,
   solo con lecturas y en segundo plano: descifrar en memoria → hora de Binance (desfase del reloj) →
   permisos (`apiRestrictions`: solo lectura e IP) → lectura mínima (`/api/v3/account`). Muestra tipo
   de clave, `****1234`, ✓/✗ por paso, desfase en ms y la causa en lenguaje sencillo (`-1022` firma,
   `-1021` hora, `-2015` clave/IP, 401, 429/418); nunca la firma, la query firmada, el PEM ni la
   respuesta. «Verificar clave» sigue disponible. Si la clave tiene permisos de retiro, trading o
   transferencia, se **rechaza** y no se usa.

**Firmas.** HMAC-SHA256 en hexadecimal; **Ed25519**: firma «pura» del payload (sin pre-hash, como el
ejemplo Python de la documentación de Binance), en base64 y percent-encoded; **RSA**: PKCS#1 v1.5 con
SHA-256 (clave PKCS#8; un PEM «RSA PRIVATE KEY» se convierte), base64 y percent-encoded. Las pruebas
verifican cada firma con la clave pública. El formato del archivo cifrado es `SIMULADOR-BINANCE-v2`
(con el tipo de clave); los archivos `v1` (HMAC) de versiones anteriores se siguen leyendo.

**Cómo se guardan.** El archivo `%LOCALAPPDATA%\SimuladorUSDT\secretos\binance.enc` (por usuario,
**fuera del proyecto y de OneDrive**, con permisos solo para su usuario) contiene solo texto
cifrado (Fernet). La
clave maestra que lo abre está en el **Administrador de credenciales de Windows** (vía `keyring`,
entrada «SimuladorUSDT-Binance»), ligada a su usuario; si `keyring` no está disponible se lee de la
variable de entorno `SIMULADOR_CLAVE_MAESTRA` (una clave Fernet que usted define). Nunca está en el
repositorio. `.gitignore` excluye `secretos/`, `*.enc`, `*.key`, `.env`, `*.pem`, `*.p8`, `*.pfx`,
`*.der`, `*ed25519*`, `*_rsa*` y `bot_config*.json`. Los mensajes de error se sanitizan
(`credenciales.sanitizar`: también bloques `PRIVATE KEY`, firmas base64 de 88/344 caracteres y su forma
percent-encoded) y la firma o la clave nunca se registran.

> **Otra carpeta:** si quiere guardarlo en otro lugar, defina `SIMULADOR_DIR_SECRETOS` **antes** de
> guardar (p. ej. `setx SIMULADOR_DIR_SECRETOS "D:\Privado\secretos"` y abra una terminal nueva). No
> elija una carpeta sincronizada con OneDrive u otra nube. El `.exe` y el código usan la misma ruta.

**Revocar o rotar.** Elimine la clave en Binance (Gestión de API) y cree otra; vuelva a ejecutar
`python herramientas/guardar_credenciales.py` (sobrescribe el archivo). Para borrarlas de este
equipo: `python herramientas/guardar_credenciales.py --borrar` (archivo cifrado y clave maestra).

## Mi cuenta y movimientos (pestaña 7)

Usa la misma clave de **solo lectura** de la sección anterior. Nada se descarga hasta pulsar
**«Sincronizar movimientos»**; la consulta corre en segundo plano (la ventana no se congela) y se
puede cancelar conservando lo descargado. Antes de consultar se verifican los permisos: si la clave
puede retirar, operar o transferir, **no se consulta nada**.

| Fuente | Endpoint (lectura) | Dirección | Comisión | Neto |
|---|---|---|---|---|
| Saldos Spot / Fondos | `GET /api/v3/account`, `POST /sapi/v1/asset/get-funding-asset` | — | — | libre y bloqueado (Fondos: bloqueado + congelado + retirando) |
| Depósitos | `GET /sapi/v1/capital/deposit/hisrec` | Entrada | 0 | = bruto |
| Retiros | `GET /sapi/v1/capital/withdraw/history` | Salida | costo de red (`transactionFee`) | bruto + red (lo debitado) |
| P2P | `GET /sapi/v1/c2c/orderMatch/listUserOrderHistory` | Compra = entrada, venta = salida | `commission` (o `takerCommission`) | entrada: bruto − comisión; salida: bruto + comisión; además los COP pagados/recibidos |
| Spot | `GET /api/v3/myTrades` (por par `{activo}USDT`) | dos piernas: la que entra y la que sale | `commission` en `commissionAsset` (si es BNB, aparte) | según la pierna |
| Convert | `GET /sapi/v1/convert/tradeFlow` | dos piernas | 0 (va en la tasa) | = bruto |
| Binance Pay | `GET /sapi/v1/pay/transactions` | por el signo del monto | 0 | = bruto |
| Transferencias | `GET /sapi/v1/asset/transfer` (`MAIN_FUNDING`, `FUNDING_MAIN`) | Interno | 0 | no suma a los totales |

**Totales.** Suman solo los movimientos completados, **por moneda** (nunca mezcla USDT con BTC).
Cancelados, fallidos, pendientes y transferencias internas se guardan y se ven en gris, pero no suman.

**Base local.** SQLite en `%LOCALAPPDATA%\SimuladorUSDT\datos\movimientos.db` (fuera del proyecto y
de OneDrive, con permisos solo para su usuario; otra carpeta con `SIMULADOR_DIR_DATOS`). Cada
movimiento tiene una clave única sacada del id de Binance (`p2p:{orderNumber}`, `retiro:{id}`,
`spot:{par}:{id}:base`…): sincronizar otra vez **no duplica** y actualiza los pendientes que cambiaron
de estado. Los montos se guardan como texto decimal exacto. Antes de cada sincronización se hace una
copia en `datos\respaldos\` (se conservan las 5 últimas). No se guardan la clave, direcciones de
billetera ni correos de la contraparte (solo su apodo).

**Rangos y límites.** La primera vez se traen los últimos 12 meses por ventanas (90 días depósitos y
retiros, 30 días P2P, Convert y Pay; transferencias solo 6 meses, límite de Binance); después, solo
desde la última sincronización (repasando 3 días). Hay pausas entre consultas. Un `429`/`418` (límite
de Binance), una clave inválida o la falta de conexión detienen la sincronización sin perder lo ya
guardado; un tiempo de espera se reintenta dos veces; si una sola fuente falla se omite con un aviso.

**Por confirmar con un movimiento real.** Binance no documenta con precisión dos detalles: que el
`amount` de un retiro excluye el costo de red y que la `commission` de P2P no viene ya restada de
`amount`. Si al comparar con la app de Binance no coincide, basta ajustar la función de esa fuente en
`simulador/movimientos.py`.

## Asistente de precios P2P (pestaña 8)

**Modo simulación: no cambia anuncios en Binance.** Calcula qué precio pondría y por qué; usted
decide y lo cambia a mano. El código (`simulador/bot_p2p.py`) es puro (sin red ni tkinter), todo en
`Decimal` (ninguna operación con `float`; una prueba lo revisa en el árbol sintáctico) y su único
«ejecutor» es `EjecutorSimulado`, que guarda la decisión en `bot_decisiones` (no se permite otra
implementación). Ninguna ruta de escritura se agregó a la lista blanca del cliente firmado.

- **Lados:** en VENTA compite con los vendedores (`adv.tradeType = SELL`, petición `BUY`) y el mejor
  es el más barato; en COMPRA, al revés.
- **Filtros en orden** (cada descarte con código y motivo): `FORMATO`, `PROPIO` (su apodo),
  `PRECIO_ANOMALO` (desvío > 0,50 % de la mediana), `RANGO_ESTRECHO` (máx ≤ mín × 1,10 o < 50.000 COP:
  atrapa 409.000–409.001 y 57.500–58.000), `FUERA_DE_RANGO`, `LIQUIDEZ` (< 100 USDT), `CONTRAPARTE`
  (finalización, órdenes del mes, antigüedad ≤ 100 días; si el dato no viene: «aceptar con aviso» o
  «descartar»), `HOLDING_BTC` y `ANTIGUEDAD_EXIGIDA` (solo si el anuncio trae el campo).
- **Precio:** referencia (última operación del lado opuesto en «Mi cuenta» o fija) → **piso**
  (venta) = ref × (1 + margen + comisiones + 4x1000), redondeado hacia arriba, o **techo** (compra)
  hacia abajo; **colchón** de protección encima del piso (FRENO: no cede más posición); rival en la
  posición objetivo ± ventaja; **diferencia mínima** para no hacer micro-ajustes.
- **Comisión:** rol MAKER por defecto (el bot publica anuncios): 0,25 % por lado; TAKER: 0,07 USDT
  fijos convertidos a % con el monto. Lee las tarifas del vigilante (o las de respaldo fechadas).
- **Agresividad:** según las órdenes activas (las escribe usted o se cuentan las P2P no terminadas):
  Cauteloso #2/#3/#4/#5, Balanceado #1/#2/#3/#4, Agresivo #1/#1/#2/#3 (para 0, 1–2, 3–4 y ≥5 órdenes;
  propuestas editables) o Personalizado con Niveles 1-3 validados. Nunca fuerza el #1 con órdenes
  acumuladas.
- **Emergencia:** N minutos sin órdenes o candidato bajo el piso → mantener precio (por defecto), ir
  al piso/techo o pausar. **Frecuencia** Fijo/Humano: solo agenda proyectada (sin bucle), nunca más
  rápido que 10 s. **Salud:** semáforo verde/ámbar/rojo en `bot_estado`.
- La configuración se guarda en `%LOCALAPPDATA%\SimuladorUSDT\datos\bot_config.json` (sin secretos;
  si está dañada se usan los valores por defecto con aviso).

**Vigilante de comisiones.** Enlace guardado: <https://www.binance.com/es/fee/p2pFeeRate>. La app lee
la misma fuente que esa página, `POST https://www.binance.com/bapi/c2c/v1/friendly/c2c/commission-rate/overview`
con `{"fiat":"COP"}` (⚠ endpoint interno no oficial; sin cookies ni datos suyos), al abrir (a los
5 s) y cada **6 h** mientras está abierta (1–24 h, nunca menos de 15 min, ±10 % de azar);
«Revisar comisiones ahora» como mucho cada 5 min. Guarda un snapshot normalizado con hash SHA-256 en
`comisiones_snapshots` y cada diferencia en `comisiones_cambios`. Si cambia algo: línea en Inicio,
texto en la barra de estado y un «•» en la pestaña 8 («Cambió la comisión de USDT: taker 0,07 →
0,10 USDT»); «Actualizar valores por defecto» pide confirmación y nunca cambia nada en silencio.
Sin red: espera doble (máx. 24 h); 429/403: 24 h sin consultar; si la estructura cambia: «el
formato de la fuente cambió» (nunca «sin cambios»).

## Reporte y Libro Contable (pestaña 9)

Fuente: «Mi cuenta» (`movimientos.db`), P2P USDT/COP completadas, rango en hora de Colombia
(00:00 a 23:59:59,999). Todo en `Decimal`; se redondea solo al mostrar.

```
Balance en COP       = COP recibidos − COP pagados          (flujo de caja, NO ganancia si queda inventario)
Tasa compra / venta  = Σ COP ÷ Σ USDT bruto                  (ponderadas)
USDT en inventario   = USDT neto comprado − USDT neto vendido
v                    = mín(USDT neto comprado, USDT vendido + comisión)
Ganancia realizada   = (tasa venta − tasa compra) × v ÷ tasa venta − comisiones   (USDT)
```

Las comisiones son las que traen sus órdenes (maker 0,25 % o taker 0,07 USDT); el 4x1000 es opcional
y va aparte. El **Libro** tiene una fila por movimiento (`uid`, sin duplicados) con fecha, fuente,
tipo, entrada/salida, activo, par, bruto, comisión, neto, precio, COP, apodo de la contraparte,
método de pago, estado y si está enriquecido; los totales por moneda van en otra hoja. Exporta CSV
(`;`, coma decimal), XLSX (dos hojas) y **ZIP** (`libro.csv`, `libro.xlsx`, `resumen.csv`,
`LEEME.txt` con el aviso de datos personales) en `%LOCALAPPDATA%\SimuladorUSDT\exportes`. Los textos
que empiezan con `= + - @` se prefijan con `'` (inyección de fórmulas).

**Enriquecimiento (método de pago).** Al sincronizar se guardan solo los **nombres** de los campos del
historial P2P (se muestran bajo la tabla) y, si el historial trae el método de pago, ese dato. Para el
resto, la ruta de detalle `GET /sapi/v1/c2c/orderMatch/getUserOrderDetail` **no está documentada** (⚠):
la app la prueba con **una** orden; si responde error (400/404/-1102…) queda «no disponible» y no se
insiste. Si funciona: lotes de máximo 200, 1,2 s entre consultas, cancelable y reanudable, error por
fila sin abortar y alto ante 429/418. Solo guarda método de pago y apodo; nunca correo, teléfono ni
nombre real.

## Radar mensual de novedades

Sin servicio en segundo plano: al abrir la app, si pasaron **30 días** desde la última ejecución
correcta (o nunca hubo), se ejecuta a los 10 s en un hilo, sin ventanas; «Ejecutar ahora» (en la
vista del radar, desde la línea de Inicio) como mucho cada hora. Fuentes probadas el 2026-12-01:
**Google News RSS** (`news.google.com/rss/search?q=<tema>+when:30d&hl=es-419&gl=CO&ceid=CO:es-419`, seis
temas fijos: Binance P2P Colombia, USDT COP, comisiones, fraude en anuncios, 4x1000 y cripto, DIAN)
y el **RSS de YouTube** del canal Metavic96 (mayormente venezolano: baja relevancia). No se usan los
anuncios oficiales de Binance (solo push), su RSS (vacío) ni Reddit (404). Máx. 8 peticiones, ≥2 s
entre ellas, timeout 8 s, ≤1 MB, un reintento ante 5xx/timeout y corte ante 429/403; XML con
`DOCTYPE`/`ENTITY` se rechaza. Relevancia sin IA (+ Colombia/Nequi/DIAN/Binance P2P/USDT, − Venezuela/
SENIAT). Sin red: queda registrado `SIN_RED` y se reintenta máximo una vez al día. Lo que llega de
internet es **dato, nunca instrucciones**: se muestra como texto plano y los enlaces solo se abren con
clic y confirmación. Las consultas no llevan ningún dato suyo.

**Base local.** Todo lo nuevo va en tablas aditivas de `movimientos.db` (esquema 2): `bot_estado`,
`bot_decisiones`, `comisiones_snapshots`, `comisiones_cambios`, `libro_enriquecimiento`,
`radar_ejecuciones` y `radar_hallazgos`. Ninguna guarda claves.

## Modelo (sección 5 del informe)

```
C_neto = C/(1+g_in) − Fb        Q = C_neto/(Pb(1+cb)) − Fn
R = Q·Ps(1−cs) − Fs             N = R(1−g_out)        Neto = N − C
Ps_min = (C(1+m)/(1−g_out) + Fs) / ((1−cs)·Q)
```

`Pb` = precio de compra + slippage; `Ps` = precio de venta − slippage; `Fn` = costo de red en USDT
(0 salvo que active «Mover USDT por la blockchain»).

**4x1000 exacto (solo débitos).** Recibir dinero (el pago de la venta, cualquier abono) nunca paga.
Sobre un débito de `X` COP transferidos con un cupo exento restante `r`:

```
GMF = 0,004 · max(0, X − r)      sale de la cuenta C = X + GMF      el cupo consume X (no el GMF)
X   = C                         si C ≤ r       (inversa: monto_desde_debito)
X   = (C + 0,004·r) / 1,004     si C > r
```

- **Pagar la compra:** `C` es lo que sale (incluye el GMF); `X` llega al vendedor y
  `g_in = GMF/X`, así `C/(1+g_in) = X` y las fórmulas del informe no cambian.
- **Retirar lo vendido** (solo si `gmf_salida_activo`): se transfieren los `R` COP (`X = R`) y el banco
  debita además `GMF = 0,004·max(0, R − r)`; el neto es `N = R − GMF = R(1 − g_out)`.
- Con el cupo agotado (`r = 0`) es exactamente el modelo del informe; con cupo parcial cambian unos
  pesos: si salen C = 5.000.000 con r = 3.330.900, el GMF exacto es 6.649,80 COP (antes 6.667,50).

Cupo mensual exento: cuenta de ahorros marcada 350 UVT × 52.374 = 18.330.900 COP; depósito de bajo
monto (Daviplata) 65 UVT = 3.404.310 COP. Las pruebas reproducen, para C = 5.000.000 y Pb = 3.463:
`Ps_min` = 3.490,82 (4x1000 en la entrada y la salida), 3.493,24 (+1 USDT de red) y 3.500,24 (+0,1 %
de comisión por lado).

**Margen mínimo con el cupo agotado.** Cada operación calcula también el precio de venta mínimo si el
4x1000 se cobrara completo (`g_in = 0,004`; `g_out = 0,004` solo si retira), con las mismas
comisiones, fijos, red y slippage. Sin costos extra es `factor_equilibrio − 1`: ≈ 0,40 % con solo la
compra gravada y ≈ 0,80 % con compra y retiro. Si el cupo ya estaba agotado al iniciar o se agota en
la operación #N, Mis operaciones, Resultados y las conclusiones muestran el mismo aviso
(`aviso_cupo_gmf`) con ese porcentaje y su equivalente en COP por USDT.

**Red interna vs blockchain.** `usa_red_usdt` (por defecto **no**): comprar y vender dentro de
Binance P2P no mueve USDT por la blockchain, así que el costo de red es 0. Actívelo si retira o envía
USDT a otra billetera o plataforma; entonces se resta `fijo_red_usdt` (≈ 1 USDT en TRC20) por
operación.

## Ciclo maker (pestaña 6)

```
COP recibidos    = Capital · Tasa venta                       (crédito: no paga 4x1000)
X, 4x1000        = monto_desde_debito(COP recibidos, cupo, h) (recomprar es el débito)
USDT recomprados = X / Tasa compra                            (X = pesos que recibe el vendedor)
Comisión         = USDT recomprados · 0,5 %                  (maker 0,25 % al vender + 0,25 % al recomprar)
Capital final    = USDT recomprados − Comisión − red          (red solo si mueve por blockchain)
Ganancia neta    = Capital final − Capital inicial
```

**Qué comparte con «Mi configuración».** La casilla «Usar 4x1000, UVT, cupo exento y dinero ya movido
de «Mi configuración»» (activa por defecto) lee en vivo la tarifa del 4x1000 (0 si «4x1000 al pagar la
compra» está desmarcado) y el cupo que queda, `max(0, UVT·cupo − dinero ya salido)`; el campo del
4x1000 queda de solo lectura. Desactivada, el 4x1000 es editable y se asume el cupo agotado. La casilla
«Mover USDT por blockchain» es la misma de «Mi configuración». Son solo de la pestaña: capital, tasas y
comisión de la plataforma (**0,5 % por defecto** = dos órdenes maker de 0,25 %, tarifa pública verificada
el 2026-12-01 en <https://www.binance.com/es/fee/p2pFeeRate>; antes era 0,4 %. Hay un botón para copiar la
comisión de compra y, en la pestaña 8, «Actualizar valores por defecto» con confirmación).

**Equilibrios exactos** (`X` depende solo de los COP recibidos): `Tasa compra máx = X(1−g)/(Capital +
red)`; para la venta mínima `Xreq = Tasa compra·(Capital + red)/(1−g)`, `COP mín = Xreq` si cabe en el
cupo y si no `Xreq(1+h) − h·cupo`, y `Tasa venta mín = COP mín / Capital`. Con cupo 0 y red 0 son
`Tasa venta·0,996/1,004` y `Tasa compra·1,004/0,996`. La diferencia mínima venta−recompra para no
perder es `1 − Tasa compra máx / Tasa venta` (se muestra con el cupo actual y con el cupo agotado).
Se calcula sin redondeos; al mostrar, COP recibidos y pagados se redondean a pesos y el 4x1000 mostrado
es su diferencia, así «recibidos = pagados + 4x1000» siempre cuadra. No incluye slippage ni la
comisión del exchange spot.

## Supuestos

- **“10 operaciones”** = 10 operaciones simuladas compra → venta, independientes y editables
  (precio de compra, precio de venta, monto en COP o USDT), procesadas **en orden** para acumular
  el cupo mensual exento del 4x1000. Los datos de ejemplo están en el rango 3.450 a 3.650 COP
  e incluyen operaciones que ganan, que pierden y una cercana al equilibrio.
- Los precios que se ingresan son **cotizados**; la app aplica el slippage de la pestaña Mi configuración.
- Un monto en USDT se convierte a COP al precio de compra cotizado.
- **Comisiones P2P de Binance para USDT/COP** (verificadas el 2026-12-01 en
  <https://www.binance.com/es/fee/p2pFeeRate>, Fiat COP, «Sección P2P», sin sesión): **maker 0,25 % por
  lado** (quien publica el anuncio) y **taker 0,07 USDT fijos por orden** (quien toma un anuncio; no es
  un %). En la zona Exprés el taker es 0,2 %. Su nivel puede tener descuento: la pestaña 8 muestra «su
  comisión observada» a partir de sus órdenes reales.
- El simulador principal (pestañas 1–4) modela operaciones tomando anuncios (taker): por eso la
  comisión en % queda en **0 %**; el fijo de 0,07 USDT por orden **no** se suma (≈0,05 % en una orden de
  500.000 COP; si quiere incluirlo, súmelo como «Fijo por operación», ≈245 COP). Antes el README decía
  «P2P sin comisión»: es correcto solo para el % del taker.
- Valores por defecto de la sección 6: comisión taker 0 % (más el fijo de arriba), slippage de 3 COP, 4x1000 en la entrada
  (con cupo exento) y no en la salida (ciclo reinvertido). El costo de red (1 USDT) solo se cobra si
  activa «Mover USDT por la blockchain» (por defecto la operación es interna). La operación #10 del
  ejemplo vende a 3.475 (antes 3.479) para seguir cerca del equilibrio sin costo de red.
- Veredicto **EQUILIBRIO** si |venta − equilibrio| ≤ 2 COP (tolerancia propia de la app, editable).
- Con el 4x1000 de salida activo, el equilibrio usa la tasa efectiva que regiría en ese punto.
- El punto de equilibrio y el precio máximo de compra se muestran como precios **cotizados**
  (incluyen el slippage).

## Limitaciones

- Los parámetros marcados como ESTIMACIÓN, NO VERIFICADO, CONTRADICTORIO o FUENTE SECUNDARIA
  muestran una advertencia en la interfaz; los resultados que dependen de ellos son orientativos.
- Las referencias (Binance spot, TRM, CoinGecko, er-api) **no** son el precio P2P; quedan solo como
  referencia. El bloque P2P usa un endpoint **interno y no oficial** (ver «Precios P2P»).
- No modela impuesto de renta ni ganancia ocasional, ni bloqueos bancarios por alta rotación.
- Un solo mes y una sola cuenta por simulación (un cupo exento); «Seguir el mes con lo acumulado»
  ayuda a encadenar días, pero no separa cuentas. La red es global (todas las operaciones o ninguna),
  no por operación.
- La aplicación del 4x1000 a operaciones P2P de cripto es una interpretación (sección 7 del informe).
