# Simulador USDT/COP: compra → venta

Aplicación de escritorio (Python 3, solo biblioteca estándar, tkinter) que simula operaciones
de comprar USDT con pesos y venderlos después, descontando comisiones, 4x1000 (GMF) con su
cupo exento mensual, red USDT y slippage. Calcula el neto, el punto de equilibrio y genera
gráficos propios.

> **Aviso:** herramienta **educativa**. No es asesoría financiera, tributaria ni legal.
> Las comisiones cambian sin aviso; verifique en su plataforma y su banco, y consulte a un contador.

## Cómo abrirlo

**Lo más fácil:** descargue `SimuladorUSDT.exe` desde la sección **Releases** de este repositorio
y haga doble clic. Funciona **sin tener Python instalado** (un solo archivo de ~12 MB; la primera apertura tarda unos segundos). Windows SmartScreen
puede advertir porque no está firmado: «Más información» → «Ejecutar de todas formas».

**Desde el código** (en esta carpeta, con Python 3.14; no requiere instalar nada):

```powershell
python -m simulador            # abre la interfaz
python -m simulador --smoke    # prueba automática de punta a punta (sin red) y se cierra
python -m unittest -v          # pruebas del motor y del parseo/cálculos P2P (sin red)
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
| **Inicio** | Qué hace la app, los 4 pasos y un resumen del último cálculo (resultado total, cuántas ganan, el costo que más pesa y el cupo de 4x1000 usado). |
| **1 · Mi configuración** | Elija un **perfil** (Binance P2P, Spot, peor caso, caso ideal, Davivienda + Daviplata) y la **cuenta que paga**. Los parámetros están agrupados por tema (comisiones, 4x1000, costos fijos, precio real, billetera, criterios); cada uno tiene un «?» con su explicación y un estado ✓ verificado / ⚠ estimado. |
| **2 · Precios del mercado** | Opcional. «Precio de referencia» (Binance spot y TRM, en tarjetas, con la explicación de qué pasa si compra y vende ya) y «Anuncios P2P reales» (con «Copiar a operaciones»). Sin internet se escriben a mano. |
| **3 · Mis operaciones** | Las 10 filas: *Compro a*, *Vendo a*, *¿Cuánto?* (COP o USDT). Al calcular muestra *Gano / pierdo*, *%*, *Vender mínimo a* (punto de equilibrio), *Margen* y *Resultado*. |
| **4 · Resultados** | Tarjetas de resumen, tabla de operaciones (clic = detalle línea por línea a la derecha), conclusiones automáticas e informe completo. Botones para guardar en CSV (Excel) y Markdown. |
| **5 · Gráficos** | Ganancia por operación, precios contra el mínimo, costos por operación y cascada total (con tooltips). |
| **6 · Maker (COP)** | Ciclo inverso como maker, en pesos: vende USDT a una tasa, recibe COP y recompra USDT a otra. Tabla *Capital inicial → Tasa venta → COP recibidos → 4x1000 → Tasa compra → USDT recomprados → Comisión plataforma → Capital final → Ganancia neta*, calculada en vivo, con el equilibrio de cada tasa. |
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
| `simulador/graficos.py` | Gráficos en `tkinter.Canvas`: barras +/−, líneas, barras apiladas y cascada, con ejes, grilla, miles en COP, leyenda, tooltips y redibujado al redimensionar. |
| `simulador/exportar.py` | Exportación a CSV (`;`, coma decimal, para Excel en español) y resumen Markdown. |
| `simulador/interfaz/app.py` | Ventana principal: encabezado con «Calcular», aviso de cambios sin calcular, pestañas y barra de estado. |
| `simulador/interfaz/pestana_*.py` | Una pestaña por archivo: `inicio` (Inicio y Ayuda), `config`, `mercado`, `operaciones`, `resultados`, `graficos`. |
| `simulador/interfaz/textos.py` | Textos en lenguaje sencillo: nombres y ayudas de cada parámetro, grupos, perfiles y glosario. |
| `simulador/interfaz/comun.py` | Estilo visual, números en formato colombiano, globos de ayuda «?» y tarjetas. |
| `simulador/interfaz/smoke.py` | Prueba automática de la interfaz (`--smoke`). |
| `pruebas/tests_motor.py` | Pruebas `unittest` (casos A a G de la tabla 5.3, verificación a mano, tope exento). |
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
  el crédito de la venta no lo causa (`gmf_salida_activo` = no, ESTIMACIÓN). Selector **«Cuenta desde la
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
conservan red 1 USDT y slippage 3 COP de los valores generales (editables).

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

## Modelo (sección 5 del informe)

```
C_neto = C/(1+g_in) − Fb        Q = C_neto/(Pb(1+cb)) − Fn
R = Q·Ps(1−cs) − Fs             N = R(1−g_out)        Neto = N − C
Ps_min = (C(1+m)/(1−g_out) + Fs) / ((1−cs)·Q)
```

`Pb` = precio de compra + slippage; `Ps` = precio de venta − slippage. El 4x1000 se cobra solo
sobre la parte que excede el cupo exento restante (350 UVT × 52.374 = 18.330.900 COP en 2026):
`g = 0,004 × max(0, monto − restante) / monto`. Las pruebas reproducen, para C = 5.000.000 y
Pb = 3.463: `Ps_min` = 3.490,82 (4x1000 en la entrada y la salida), 3.493,24 (+1 USDT de red) y
3.500,24 (+0,1 % de comisión por lado).

## Ciclo maker (pestaña 6)

```
COP recibidos    = Capital · Tasa venta
4x1000           = COP recibidos − COP recibidos / 1,004      (débito de la recompra)
USDT recomprados = (COP recibidos − 4x1000) / Tasa compra
Comisión         = USDT recomprados · 0,4 %                  (cobro de la plataforma)
Capital final    = USDT recomprados − Comisión
Ganancia neta    = Capital final − Capital inicial
```

Los dos 0,4 % son editables. No se pierde mientras `Tasa compra ≤ Tasa venta · 0,996 / 1,004`.
El 4x1000 del maker es plano (no descuenta el cupo exento de «Mi configuración»).

## Supuestos

- **“10 operaciones”** = 10 operaciones simuladas compra → venta, independientes y editables
  (precio de compra, precio de venta, monto en COP o USDT), procesadas **en orden** para acumular
  el cupo mensual exento del 4x1000. Los datos de ejemplo están en el rango 3.450 a 3.650 COP
  e incluyen operaciones que ganan, que pierden y una cercana al equilibrio.
- Los precios que se ingresan son **cotizados**; la app aplica el slippage de la pestaña Mi configuración.
- Un monto en USDT se convierte a COP al precio de compra cotizado.
- Valores por defecto de la sección 6: P2P sin comisión, 1 USDT de red, slippage de 3 COP,
  4x1000 en la entrada (con cupo exento) y no en la salida (ciclo reinvertido).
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
- La aplicación del 4x1000 a operaciones P2P de cripto es una interpretación (sección 7 del informe).
