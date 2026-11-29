# Compra y venta de dólares digitales (USDT/USDC) con COP en Colombia: informe técnico

**Fecha del informe:** 2026-11-29 (domingo). **Pruebas de endpoints y datos de mercado:** tomadas ese día entre ~17:15 y ~17:30 UTC (12:15 a 12:30 hora Colombia), con mercado de fin de semana, es decir, baja actividad.

> **Aviso:** este informe es solo educativo y de investigación. No es asesoría financiera, tributaria ni legal. Las cifras de comisiones cambian sin previo aviso; verifique siempre en la app o el sitio oficial de cada plataforma y consulte a un contador antes de operar con volumen.

**Convención de etiquetas usada en todo el documento**

- **[VERIFICADO]**: dato obtenido directamente de un endpoint probado hoy o de una página oficial/primaria leída hoy.
- **[FUENTE SECUNDARIA]**: dato tomado de prensa, blogs o resúmenes. Puede estar desactualizado.
- **[ESTIMACIÓN]**: rango propio, razonado a partir de lo observado. No es un dato publicado.
- **[NO VERIFICADO]**: no se logró confirmar. Se deja como incógnita o con rango amplio.

---

## Resumen ejecutivo

1. En la última semana el USD/COP fue muy volátil (TRM de 3.166,91 el 30-oct a 3.630,89 el 26-nov, y luego 3.498,46 para el 28 al 30-nov). En días de alta volatilidad el rango diario en Binance USDT/COP fue de 86 a 148 COP; en fin de semana fue de 14 a 22 COP.
2. Con el P2P y el spot de Binance **observados hoy**, el costo de ida y vuelta antes de impuestos fue de unos 3 a 7 COP por USDT (0,1 a 0,2 %). No hay "arbitraje estático" sin riesgo visible.
3. El costo dominante para una operación completa comprar y vender es el **4x1000 (GMF)** cuando se supera la exención mensual de 350 UVT (18.330.900 COP con UVT 2026 = 52.374). Con 4x1000 en la entrada y en la salida, el punto de equilibrio exige subir ~0,80 % (≈28 COP sobre 3.463). Con comisión de 0,1 % por lado más 4x1000 en ambos extremos más 1 USDT de red, sube a ~1,07 % (≈37 COP).
4. Los endpoints públicos sin clave probados hoy y funcionales: Binance (`/api/v3/ticker/price`, `bookTicker`, `klines`, `depth`), datos.gov.co (TRM), open.er-api.com, CoinGecko `simple/price`, currency-api en jsDelivr y el endpoint no documentado de anuncios de Binance P2P.
5. Una app de simulación debe parametrizar: comisión por lado, modo y base del 4x1000, fijos de red, slippage y spread, además de tratar impuestos de renta por separado, porque dependen del contribuyente.

---

## 1. Dinámica intradía del dólar en Colombia y diferencias entre TRM, spot y plataformas

### 1.1 Qué es cada precio

| Referencia | Qué mide | Cuándo se publica | Quién | Observación hoy |
|---|---|---|---|---|
| **TRM** | Promedio ponderado por monto de operaciones de compra y venta de dólares por pesos, pactadas para cumplimiento el mismo día, hechas por intermediarios del mercado cambiario entre las 7:30 a. m. y la 1:00 p. m. del **día hábil anterior** | Una vez por día; el valor sirve para un día o para fin de semana y festivos | Superintendencia Financiera la calcula y certifica | 3.498,46 COP, vigente del 28 al 30-nov-2026 [VERIFICADO] |
| **Mercado spot (SET-FX / interbancario)** | Precio en vivo de operaciones en la plataforma SET-FX de SET-ICAP; abre a las 8:00 a. m. hora Colombia | Continuo en horario de mercado (aprox. 8:00 a 13:00; el cierre exacto no se logró confirmar) | Mercado | No se consultó una cotización spot en vivo oficial (SET-FX no tiene API pública sin clave) [NO VERIFICADO] |
| **Binance spot USDT/COP** | Libro de órdenes del par USDT/COP en Binance, 24/7 | Continuo | Binance | Bid 3.459 / Ask 3.460 [VERIFICADO] |
| **Binance P2P USDT/COP** | Anuncios entre usuarios con métodos de pago locales (Nequi, Daviplata, etc.), 24/7 | Continuo; el precio lo fija cada anunciante | Usuarios | Compra 3.463 a 3.468; venta 3.446 a 3.470 según anuncio [VERIFICADO] |
| **Plenti, ARQ (antes DolarApp), Littio** | Apps de billetera en dólares digitales; usan una tasa de referencia más un margen o comisión | Continuo (cotización en la app antes de confirmar) | Cada fintech | Márgenes no publicados en la mayoría de casos (ver 1.4) |

**Punto práctico clave:** la TRM es un **dato rezagado** (promedio del día hábil anterior), no un precio al que se pueda operar. Hoy la TRM publicada (3.498,46) estaba **39,46 COP (1,14 %) por encima** del spot de Binance (3.459), porque el viernes el dólar promedió más alto y luego bajó. Los fines de semana la TRM no se recalcula.

**Fuentes de esta subsección**

- Definición y horario de la TRM: https://www.superfinanciera.gov.co/jsp/10100375 y https://www.superfinanciera.gov.co/publicaciones/60819/tasa-de-cambio-representativa-del-mercado-trm-60819/ [FUENTE PRIMARIA; la regla exacta de fin de semana quedó cortada en la lectura]
- Quién la calcula: https://www.banrep.gov.co/en/node/53258/
- Apertura SET-FX 8:00 a. m.: https://www.larepublica.co/apertura-de-dolar
- Valor TRM: endpoint datos.gov.co (sección 2)

### 1.2 Dinámica intradía observada (datos reales de Binance USDT/COP, 19 al 29 de noviembre de 2026)

Datos calculados hoy con velas públicas de 15 minutos y de 1 hora (`/api/v3/klines`) [VERIFICADO]. El par USDT/COP en Binance sigue de cerca el spot del dólar, pero **no es idéntico al spot interbancario**: además refleja la oferta y demanda cripto 24/7.

| Día (UTC) | Máximo | Mínimo | Rango alto-bajo (COP) | Apertura | Cierre |
|---|---|---|---|---|---|
| 22-nov (dom) | 3.478 | 3.455 | 23 | 3.474 | 3.477 |
| 23-nov (lun) | 3.524 | 3.454 | 70 | 3.477 | 3.485 |
| 24-nov (mar) | 3.611 | 3.463 | **148** | 3.485 | 3.586 |
| 25-nov (mié) | 3.648 | 3.505 | **143** | 3.586 | 3.521 |
| 26-nov (jue) | 3.554 | 3.467 | 87 | 3.522 | 3.511 |
| 27-nov (vie) | 3.536 | 3.450 | 86 | 3.510 | 3.468 |
| 28-nov (sáb) | 3.477 | 3.455 | 22 | 3.468 | 3.459 |
| 29-nov (dom, parcial) | 3.464 | 3.450 | 14 | 3.460 | 3.459 |

Estadísticas adicionales (15 min, últimos ~10 días):

- **Rango promedio por vela de 15 min en horario de mercado colombiano** (13:00 a 22:00 UTC = 8:00 a 17:00 hora Colombia, solo días hábiles): **≈ 9 a 14 COP**. Entre 02:00 y 08:00 hora UTC (madrugada de Colombia 21:00 a 03:00), baja a **1 a 6 COP**. Esto indica que la actividad se concentra cuando abre el mercado local.
- **Rango promedio de las velas horarias (últimos 7 días): 15,5 COP; máximo de una sola hora: 86 COP.**
- **Oscilaciones (reversiones) de al menos 20 COP en velas de 15 min:** 7 a 12 por día el 24 y 25 de noviembre (promedio de ~47 COP por oscilación); 2 a 6 en otros días hábiles; 0 a 1 en fin de semana. Con umbral de 30 COP: 7 a 9 oscilaciones el 24 y 25-nov, y 0 en fin de semana.
- **Tendencia reciente de la TRM:** 3.166,91 (30-oct) → 3.301,91 (13-nov) → 3.415,10 (20-nov) → 3.505,92 (24-nov) → 3.592,03 (25-nov) → **3.630,89 (26-nov, máximo del período)** → 3.498,46 (28-nov). Es decir, +14,6 % en 4 semanas hasta el pico y −3,6 % después. [VERIFICADO con datos.gov.co]. No investigué la causa macro de ese movimiento.
- **Lectura práctica:** la "dinámica de rebotes y saltos amplios varias veces al día" existió de verdad en la semana del 23 al 27-nov (dólar en tendencia con retrocesos), pero **no es el estado normal**. Los fines de semana y madrugadas el precio es casi plano, y el pronóstico de Bancolombia para noviembre (3.120 a 3.300, según una nota de prensa) fue superado, lo que muestra que no se puede asumir un rango estable.

**Fuentes de esta subsección**

- Endpoint de velas: https://api.binance.com/api/v3/klines?symbol=USDTCOP&interval=15m&limit=1000
- TRM histórica: https://www.datos.gov.co/resource/32sa-8pi3.json
- Cierre 13-nov y pronóstico Bancolombia: https://www.noticiasrcn.com/economia/precio-del-dolar-en-colombia-en-el-cierre-de-hoy-13-de-noviembre-de-2026-1081896 [FUENTE SECUNDARIA]

### 1.3 Diferencias prácticas: TRM vs spot vs P2P

| Aspecto | TRM | Spot (interbancario/Binance spot) | Binance P2P |
|---|---|---|---|
| Se puede operar a ese precio | No (es un promedio histórico) | Sí, en libro de órdenes (con spread y slippage) | Sí, al precio del anuncio, si cumple monto mínimo y máximo |
| Frecuencia | 1 por día hábil | Continuo | Continuo, pero cada anuncio se actualiza cuando su dueño lo cambia |
| Liquidez | Irrelevante | Profunda en horario local; en Binance USDT/COP, ~190.000 USDT de profundidad vendedora y ~137.000 USDT compradora en 100 niveles hoy [VERIFICADO] | Limitada por anuncio (de decenas a miles de USDT) |
| Medio de pago | N/A | Depende de la plataforma | Nequi, Daviplata, Bancolombia, Davivienda y llaves Bre-B según anuncio [FUENTE SECUNDARIA: Rankia] |
| Riesgo operativo | Ninguno | Bajo | **Triangulación y bloqueo bancario** (ver sección 4) |

### 1.4 Plataformas específicas (qué se pudo confirmar)

| Plataforma | Qué se confirmó | Qué NO se confirmó |
|---|---|---|
| **Binance P2P** | Precios de anuncios en vivo (sección 2.6). Comisión: hay evidencia contradictoria; ver sección 4.1. | Comisión vigente para el mercado COP. |
| **Binance spot** | Comisión regular 0,100 % maker/taker; 0,075 % con descuento por pagar con BNB [VERIFICADO]. Par USDT/COP en estado TRADING; filtro de precio entre 3.200 y 4.000 COP, tick de 1 COP [VERIFICADO en exchangeInfo]. | Cómo se fondea COP en spot (PSE, etc.) y su comisión. |
| **Littio** | Tomó como referencia SET-ICAP y OpenExchange. Hasta el **4-sep-2026** aplicaba un margen de **$70** por debajo de la spot (o **$25** para quienes recargaron por ACH o blockchain en los últimos 30 días). Desde esa fecha, "mejora de hasta $50" para el margen general y $5 para el preferencial [FUENTE SECUNDARIA: Valora Analitik]. Retiro a banco colombiano: 0 si supera 20.000 COPm, 0,50 USDc si es menor; blockchain USDc: **1 %**; transferencia a terceros en Colombia: 2 USDc; recarga PSE/Nequi/Botón Bancolombia: 0 si es superior a 20 USDc, 2.000 COPm si es menor [VERIFICADO en el centro de ayuda de Littio, artículos con fecha 23-oct-2026]. | Margen actual exacto tras el cambio. Inferencia: $70 − $50 ≈ $20 por USDC para el margen general y ≈ $20 para el preferencial. [ESTIMACIÓN, no publicado como cifra final]. |
| **ARQ (antes DolarApp)** | Afirma cambiar "a la tasa real del mercado, sin comisiones ocultas"; pago internacional estándar 3 USD/EUR; recarga por Bre-B, PSE, Botón Bancolombia o Nequi. Página actualizada el 21-nov-2026 [VERIFICADO como declaración de la empresa; es contenido promocional]. | Margen sobre mid-market, costos de retiro, límites. Un blog antiguo citó una "tasa de compra" 4.310 COP, que no es vigente. |
| **Plenti** | Billetera de USDT apoyada por Tether; planeó integración con Bre-B (anunciada en oct-2025) [FUENTE SECUNDARIA]. | **Comisiones, spread, red USDT y límites: no publicados en fuentes accesibles.** Se debe consultar la app. |

**Fuentes de esta subsección**

- Littio, comisiones de retiro: https://intercom.help/littio/es/articles/6443593-cuales-son-las-comisiones-por-retirar-o-transferir-desde-mi-cuenta-littio
- Littio, comisiones de recarga: https://intercom.help/littio/es/articles/6442709-cuales-son-las-comisiones-por-recargar-mi-cuenta-littio
- Littio, márgenes frente a spot: https://www.valoraanalitik.com/?p=612724
- ARQ: https://www.arqfinance.com/es-CO/blog/your-money/where-can-i-buy-dollars-in-colombia-best-price
- Plenti (2023): https://www.larepublica.co/finanzas/ahorrar-dolares-con-plenti-la-nueva-billetera-digital-de-usdt-en-colombia-3611910 ; Bre-B: https://www.larepublica.co/finanzas/plenti-dijo-que-permitira-recargar-o-adquirir-dolares-a-traves-de-bre-b-en-tiempo-real-4245818
- Binance comisiones spot: https://www.binance.com/en/fee/schedule

---

## 2. APIs y endpoints públicos sin autenticación para consultar USD/COP o USDT/COP

Todas las pruebas se hicieron hoy con `curl` desde un equipo en Colombia, sin cabeceras de autenticación. Resultado: **HTTP 200 en todos** los listados abajo.

### 2.1 Resumen

| # | Endpoint | Qué entrega | Frecuencia | Estado hoy |
|---|---|---|---|---|
| 1 | Binance `GET /api/v3/ticker/price?symbol=USDTCOP` | Último precio USDT/COP | Tiempo real | 200, `3459.00` |
| 2 | Binance `GET /api/v3/ticker/bookTicker?symbol=USDTCOP` | Mejor bid/ask y cantidades | Tiempo real | 200, bid 3459 / ask 3460 |
| 3 | Binance `GET /api/v3/ticker/price?symbol=USDCUSDT` | Paridad USDC/USDT | Tiempo real | 200, `1.00087` |
| 4 | Binance `GET /api/v3/depth`, `/klines`, `/ticker/24hr` | Libro, velas, estadísticas 24 h | Tiempo real | 200 (usadas en este informe) |
| 5 | datos.gov.co (Socrata) TRM | TRM oficial histórica | Diaria | 200, 3.498,46 |
| 6 | `open.er-api.com/v6/latest/USD` | Tipos de cambio fiat (campo `COP`) | **Una vez al día** | 200, COP = 3.574,69 (actualizado 00:02 UTC) |
| 7 | CoinGecko `/simple/price` | USDT y USDC en COP y USD | Agregado, algunos minutos de desfase | 200, USDT = 3.488,27 COP |
| 8 | jsDelivr `@fawazahmed0/currency-api` | Fiat y cripto, 1 archivo JSON por día | Diaria | 200, fecha 2026-11-28, COP = 3.492,07 |
| 9 | Binance P2P `POST .../adv/search` (no documentado) | Anuncios reales USDT/COP por método de pago | Tiempo real | 200 |

### 2.2 Binance (mercado spot)

```bash
curl -s "https://api.binance.com/api/v3/ticker/price?symbol=USDTCOP"
# {"symbol":"USDTCOP","price":"3459.00000000"}

curl -s "https://api.binance.com/api/v3/ticker/bookTicker?symbol=USDTCOP"
# {"symbol":"USDTCOP","bidPrice":"3459.00000000","bidQty":"347.00000000","askPrice":"3460.00000000","askQty":"4234.00000000"}

curl -s "https://api.binance.com/api/v3/ticker/price?symbol=USDCUSDT"
# {"symbol":"USDCUSDT","price":"1.00087000"}
```

- **Autenticación:** ninguna para datos de mercado (probado). **Límites:** según la documentación, las consultas de un solo símbolo (`ticker/price`, `bookTicker`, `ticker/24hr`, `klines`) pesan **2** y `depth` con límite 100 pesa **5**; el límite por IP en `exchangeInfo` es **6.000 de peso por minuto** y la respuesta incluye `x-mbx-used-weight-1m` para monitorear [VERIFICADO]. Si se excede, Binance responde 429/418 con bloqueos temporales.
- **Nota técnica:** el par USDT/COP no es un par de referencia global; tiene profundidad menor que USDT/USD. Úselo como referencia de **precio operable en Binance**, no como "el dólar spot".
- **USDC:** no hay un par directo USDC/COP probado; se obtiene el precio USDC/COP como `USDTCOP × USDCUSDT` (aproximación). Hoy: 3.459 × 1,00087 ≈ 3.462. [ESTIMACIÓN por composición].
- **Profundidad y slippage observados hoy (libro de órdenes `/depth?limit=100`):**

| Tamaño | Precio promedio de compra (taker) | Precio promedio de venta (taker) |
|---|---|---|
| 300 USDT | 3.460,00 | 3.458,93 |
| 1.000 USDT | 3.460,00 | 3.458,28 |
| 3.000 USDT | 3.460,00 | 3.457,51 |
| 10.000 USDT | 3.461,88 | 3.447,02 |

### 2.3 datos.gov.co (TRM oficial)

```bash
curl -s "https://www.datos.gov.co/resource/32sa-8pi3.json?\$order=vigenciadesde%20DESC&\$limit=3"
# [{"valor":"3498.46","unidad":"COP","vigenciadesde":"2026-11-28T00:00:00.000","vigenciahasta":"2026-11-30T00:00:00.000"},
#  {"valor":"3630.89","unidad":"COP","vigenciadesde":"2026-11-26T00:00:00.000","vigenciahasta":"2026-11-27T00:00:00.000"},
#  {"valor":"3592.03","unidad":"COP","vigenciadesde":"2026-11-25T00:00:00.000","vigenciahasta":"2026-11-25T00:00:00.000"}]
```

- **Autenticación:** ninguna. Es una API Socrata (SoQL). **Límites:** Socrata aplica estrangulamiento a solicitudes sin token de aplicación; el límite exacto de este portal [NO VERIFICADO]. Con una consulta por día o por hora, no hay problema.
- **Caveat:** el campo `vigenciadesde` y `vigenciahasta` define para qué días rige el valor; no es una cotización en vivo.

### 2.4 open.er-api.com (tipos de cambio fiat)

```bash
curl -s "https://open.er-api.com/v6/latest/USD"
# {"result":"success","provider":"https://www.exchangerate-api.com", ... "time_last_update_utc":"Sun, 29 Nov 2026 00:02:31 +0000",
#  "time_next_update_utc":"Mon, 30 Nov 2026 00:27:41 +0000","base_code":"USD","rates":{"USD":1, ... "COP":3574.686737, ...}}
```

- **Autenticación:** ninguna. **Límites:** se actualiza **una vez al día**; la documentación indica que pedir cada hora no activa el límite y que quien lo excede recibe HTTP 429 con bloqueo de unos 20 minutos; exige atribución con enlace a ExchangeRate-API cuando se muestran las tasas [VERIFICADO en la documentación].
- **Advertencia:** hoy marcó 3.574,69 COP, **115,69 COP (3,3 %) por encima** del spot de Binance (3.459). **No sirve para decisiones intradía**, solo como referencia aproximada diaria.

### 2.5 CoinGecko y currency-api

```bash
curl -s "https://api.coingecko.com/api/v3/simple/price?ids=tether,usd-coin&vs_currencies=cop,usd"
# {"tether":{"cop":3488.27,"usd":0.999315},"usd-coin":{"cop":3489.48,"usd":0.999661}}

curl -s "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"
# {"date":"2026-11-28","usd":{ ... "cop":3492.06609737, ... }}
```

- **CoinGecko:** respondió 200 sin clave (probado). El límite de la capa gratuita sin clave **[NO VERIFICADO]**: la documentación consultada no lo indicó; en la práctica es bajo y variable (del orden de decenas de llamadas por minuto como máximo) [ESTIMACIÓN]. Es un **precio agregado** que quedó 29,27 COP por encima de Binance hoy, así que no representa el precio de ejecución de ningún sitio concreto.
- **currency-api (jsDelivr):** un archivo diario, sin límites declarados de forma explícita en la prueba [NO VERIFICADO]; la fecha del dato fue 2026-11-28, o sea un día de rezago.

### 2.6 Binance P2P: endpoint de anuncios (no oficial)

```bash
curl -s -X POST "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search" \
  -H "Content-Type: application/json" \
  -d '{"fiat":"COP","page":1,"rows":5,"tradeType":"BUY","asset":"USDT","countries":[],"proMerchantAds":false,"shieldMerchantAds":false,"publisherType":null,"payTypes":["Nequi"],"classifies":["mass","profession"]}'
# {"code":"000000","total":193,"data":[{"adv":{"price":"3463.00","minSingleTransAmount":"157000", ...},"advertiser":{...}}, ...]}
```

- **Estado:** respondió 200 sin autenticación. Es un endpoint **interno, no documentado ni garantizado**; puede cambiar, limitar o bloquear sin aviso, y su uso automatizado puede contravenir los términos de Binance [NO VERIFICADO el aspecto de términos de uso]. Para un proyecto serio, se recomienda usarlo solo como referencia informativa con baja frecuencia (por ejemplo, 1 consulta por minuto como máximo) y tener un plan alternativo.
- **Semántica de `tradeType`:** `BUY` = el usuario compra USDT (anunciante vende); `SELL` = el usuario vende USDT.
- **Resultados de hoy (domingo, 12:15 hora Colombia):**

| Método | Lado | Anuncios (total) | Mejores precios (COP/USDT) | Observación |
|---|---|---|---|---|
| Nequi | Usuario compra | 193 | 3.463 (mín. 157.000), 3.464 (mín. 1.000.000), 3.464,73 (mín. 150.000) | Spread vs ask spot: +3 a +5 |
| Daviplata | Usuario compra | 90 | 3.464 a 3.468,19 | Montos mínimos de 300.000 a 1.100.000 COP |
| Nequi | Usuario vende | 317 | 3.470 (mín. 34.000, solo 26 USDT disponibles), 3.460 (mín. 300.000, 89 USDT), 3.456, 3.455, 3.450 | El "mejor precio" nominal es de un anuncio diminuto |
| Daviplata | Usuario vende | 122 | 3.465 (mín. 5.000.000, 1.450 USDT), 3.460, 3.450, 3.448, 3.446 | |
| Bancolombia | Ambos | **0 resultados** con el identificador `"Bancolombia"` | | El identificador correcto del método de pago puede ser otro [NO VERIFICADO]. |

### 2.7 Por qué el precio real en anuncios P2P varía frente a estas consultas

1. **Cada anuncio es un precio individual**, no un libro agregado. Se debe recorrer varios anuncios para hallar uno con monto suficiente (el mejor precio nominal suele tener monto mínimo bajo, saldo mínimo o pocos USDT disponibles).
2. **Método de pago:** Nequi, Daviplata y banco tienen diferentes primas porque el anunciante asume el riesgo de reversos, límites y 4x1000 propio. Hoy Daviplata en el lado comprador cotizó ligeramente por encima de Nequi (3.464 a 3.468 contra 3.463 a 3.465).
3. **Monto mínimo, máximo y tasa de finalización:** el anunciante con 60.000 órdenes al mes y 99,7 % de finalización puede cobrar poco margen; el anunciante nuevo con 4 órdenes puede cobrar más o exigir condiciones.
4. **Rezago:** el anunciante no actualiza el precio cada segundo; en horas con rango de 15 min de ~14 COP, el precio fijado puede quedar obsoleto en minutos. Algunos anuncios flotan con el mercado (indexados) y otros son fijos.
5. **Comisión del P2P y del retiro:** el precio publicado no incluye comisiones de plataforma (si las hay), 4x1000 ni redes.
6. **Referencias distintas:** TRM (rezagada), er-api (diaria), CoinGecko (agregado con desfase) y Binance spot (en vivo). Hoy entre ellas hubo diferencias de 29 a 116 COP.

**Fuentes de esta sección**

- Documentación de pesos de Binance: https://developers.binance.com/docs/binance-spot-api-docs/rest-api/market-data-endpoints
- Prueba de endpoints: https://api.binance.com/api/v3/ticker/price?symbol=USDTCOP ; https://api.binance.com/api/v3/ticker/bookTicker?symbol=USDTCOP ; https://api.binance.com/api/v3/exchangeInfo?symbol=USDTCOP
- TRM: https://www.datos.gov.co/resource/32sa-8pi3.json
- er-api: https://open.er-api.com/v6/latest/USD ; documentación: https://www.exchangerate-api.com/docs/free
- CoinGecko: https://api.coingecko.com/api/v3/simple/price?ids=tether,usd-coin&vs_currencies=cop,usd ; documentación general: https://docs.coingecko.com/v3.0.1/reference/introduction
- currency-api: https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json
- Binance P2P (interno): https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search
- P2P y medios de pago en Colombia: https://www.rankia.co/blog/criptomonedas-colombia/7557327-p2p-colombia-como-comprar-vender-usdt-pesos-bloqueos

---

## 3. Spreads y márgenes realistas en operaciones rápidas, rebotes intradía y arbitraje P2P en COP

### 3.1 Spreads observados hoy [VERIFICADO, pero en una tarde de domingo con baja volatilidad]

| Concepto | Valor (COP por USDT) | % sobre 3.460 |
|---|---|---|
| Spread bid-ask de Binance spot USDT/COP | 1 | 0,03 % |
| Prima P2P (usuario compra, Nequi) vs ask spot | +3 a +5 | +0,09 a +0,14 % |
| Descuento P2P (usuario vende, anuncios con volumen razonable) vs bid spot | −1 a −13 (3.446 a 3.460 frente a 3.459) | −0,03 a −0,38 % |
| **Ida y vuelta P2P instantáneo** comprando a 3.463 y vendiendo a 3.460 | **−3 COP** (pérdida ≈ 0,09 %), antes de impuestos | |
| Ida y vuelta P2P más realista (compra 3.464, venta 3.456) | **−8 COP** (≈ 0,23 %) | |

**Conclusión:** en calma, **comprar y vender en el mismo momento siempre pierde**, y esa pérdida ya es de 3 a 8 COP antes del 4x1000. No existe un arbitraje estático entre P2P Nequi y P2P Daviplata con diferencias de 1 a 5 COP, porque no cubre costos.

### 3.2 Rangos de referencia por escenario [ESTIMACIÓN salvo donde se indique]

| Escenario | Spread típico bid-ask | Prima/descuento P2P vs spot por lado | Ida y vuelta (costo, sin impuestos) |
|---|---|---|---|
| Calma (fin de semana, madrugada) [observado hoy] | 1 COP | 1 a 13 COP | 3 a 8 COP |
| Día hábil normal (8:00 a 17:00 Colombia) [ESTIMACIÓN] | 1 a 5 COP | 3 a 15 COP | 6 a 30 COP |
| Día de alta volatilidad como 24-25 nov [ESTIMACIÓN] | 2 a 15 COP | 5 a 30 COP o más (anuncios desactualizados) | 10 a 60 COP |
| Conversión en fintech de billetera (Littio, referencia 2026) | N/A | Margen sobre spot ≈ 20 COP (inferido) a 70 COP (histórico antes del 4-sep-2026) | 20 a 140 COP por la ida y vuelta si el margen se aplica a ambos sentidos [ESTIMACIÓN; no confirmado que aplique en ambos sentidos] |

### 3.3 ¿Qué movimiento intradía hace falta para ganar?

- **Movimiento que puede ocurrir:** el rango diario alto-bajo en la semana del 23 al 27-nov fue de **70 a 148 COP**, y con un umbral de 30 COP hubo hasta **9 oscilaciones el mismo día** (24-nov). Esos saltos son reales.
- **Movimiento que hace falta:** según la sección 5, el punto de equilibrio con 4x1000 en ambos extremos es de **≈ 28 a 38 COP sobre un precio de 3.463** (0,80 a 1,10 %). Con exención del GMF y sin comisión de plataforma, el equilibrio baja a 0 a 7 COP.
- **Por qué el rango diario no equivale a ganancia capturable:**
  1. Nadie compra en el mínimo exacto ni vende en el máximo exacto; una captura de 30 a 50 % de la oscilación es un supuesto razonable [ESTIMACIÓN].
  2. Una orden P2P tarda minutos (pago, verificación, liberación). En horas con rango de 15 min de ~14 COP, el precio puede cambiar entre que se fija y se ejecuta.
  3. Los saltos amplios se concentran en pocos días; en 5 de los últimos 10 días hubo 0 a 4 oscilaciones de 20 COP o más.
  4. El monto exento mensual del GMF (18.330.900 COP) se agota con ~3,7 compras de 5.000.000 COP; con alta rotación, casi todo el volumen paga 4x1000 (ver 4.2).
- **Regla práctica:** con costos totales del orden de 0,6 a 1,1 %, una estrategia de rebote intradía solo tiene esperanza positiva en días de oscilación de **≥ 40 a 60 COP** y con buena ejecución. En días de calma o con rotación pequeña, el resultado esperado es negativo.

**Fuentes de esta sección:** las mismas de las secciones 1 y 2 (Binance `bookTicker`, `klines`, `depth`; P2P `adv/search`; Littio vía Valora Analitik: https://www.valoraanalitik.com/?p=612724).

---

## 4. Cobros, comisiones y fricciones reales en Colombia

### 4.1 Comisiones porcentuales de compra y venta

| Canal | Comisión de compra | Comisión de venta | Estado de la evidencia |
|---|---|---|---|
| Binance spot (USDT/COP) | 0,100 % taker/maker; 0,075 % pagando con BNB | igual | [VERIFICADO] en https://www.binance.com/en/fee/schedule |
| Binance P2P | **Contradictoria.** Avisos oficiales antiguos dicen 0 % para quien toma anuncios (taker). La guía para comerciantes indica comisiones para ambos lados desde 2023-09-18, con tasa de 0 % a 0,35 % según mercado y par. Otra versión regional dice que solo el maker paga. | idem | [CONTRADICTORIO]; **no se pudo confirmar para COP**. Se debe revisar en la pantalla de la orden. Rango de simulación: 0 a 0,35 %. |
| Littio (USDC/COP) | Sin comisión porcentual publicada en la compra/venta de USDC; el costo es el **margen sobre la spot** (≈ $20 a $70 por USDC) | idem | [FUENTE SECUNDARIA]; margen exacto actual [NO VERIFICADO] |
| ARQ | "Sin comisiones ocultas"; USD 3 por pago internacional estándar | idem | [Declaración de la empresa] |
| Plenti | No publicado | No publicado | [NO VERIFICADO] |

El simulador debe permitir comisión **separada** de compra y venta, y también un modo **unificado** (una sola comisión por ida y vuelta) porque algunas plataformas la cobran como margen único.

### 4.2 4x1000 (GMF): qué es, cuándo aplica y cuándo se pierde la exención

- **Tarifa:** 4 por mil = **0,4 %** sobre los débitos (retiros, transferencias a terceros, pagos PSE y otros movimientos que sacan dinero de una cuenta), salvo exención. La causación es sobre la **salida de dinero**, no sobre la entrada.
- **Exención mensual:** el numeral 1 del artículo 879 del Estatuto Tributario exime retiros de cuentas de ahorro, depósitos electrónicos y tarjetas prepago hasta **350 UVT por mes**. Con la UVT 2026 de **52.374 COP** (Resolución DIAN 000238 de 2025), eso equivale a **18.330.900 COP al mes**. [VERIFICADO con DIAN/INCP para la UVT y con prensa/Gerencie para el tope]
- **Qué pasa al superar el tope:** el GMF se cobra **solo sobre el exceso** y el conteo se reinicia cada mes (Gerencie). Es decir, no se paga retroactivamente sobre todo el mes.
- **Cuentas de bajo monto (Nequi, Daviplata):** un artículo de La FM indica que las cuentas de bajo monto tienen un tope mensual de **210,5 UVT** (11.024.727 COP) y un umbral de GMF de **65 UVT** (3.404.310 COP), por encima del cual el 0,4 % se aplica automáticamente. La misma fuente dice que la cuenta de ahorros exenta debe estar registrada y que solo se permite una [FUENTE SECUNDARIA; hay otras fuentes que discrepan, ver abajo].
- **Fuentes contradictorias sobre la cantidad de cuentas exentas:** Enter reporta que la regla es de una sola cuenta marcada como exenta y que el cálculo automático del tope global entre todas las cuentas ordenado por la Ley 2277 de 2022 aún no funciona en la práctica; Gerencie dice que desde el 13-dic-2024 el tope de 350 UVT es uno solo, sumando todas las cuentas de ahorro de la persona. **Conclusión: no asumir que el banco aplica la exención automáticamente; conviene marcar la cuenta exenta y verificar el estado con cada entidad.**
- **Transferencias entre cuentas del mismo titular:** exentas si están en el mismo banco y con un único titular, sin límite de monto (Gerencie). Una nota de prensa de 2023 dice que Nequi y Bancolombia con el mismo titular también están exentos, pero no se confirmó con una fuente actual [FUENTE SECUNDARIA, 2023].

**¿Cuándo aplica en una operación P2P (compra y venta de USDT)?**

| Paso | Qué ocurre con el dinero | ¿Genera 4x1000? |
|---|---|---|
| Compra de USDT: usted transfiere COP desde su banco/Nequi al vendedor | **Débito** en su cuenta hacia un tercero | **Sí**, salvo que el mes esté dentro del tope exento |
| Venta de USDT: el comprador le transfiere COP | **Crédito** en su cuenta | No, en su cuenta (el comprador ya pagó el GMF de su lado si le correspondía) |
| Después: usted usa o saca esos COP (otra compra, retiro, transferencia a otro banco o a un tercero) | **Débito** | **Sí**, salvo exención o transferencia entre cuentas propias del mismo banco |
| Envío de USDT on-chain a otra billetera | No es débito bancario | No aplica GMF; aplica fee de red |

**Doble impacto:** es posible pagar GMF más de una vez sobre el mismo dinero si este **pasa por varias cuentas que no están exentas** (por ejemplo, banco A → Nequi (si no se trata como cuenta propia exenta) → vendedor P2P). En una rotación continua donde los COP de la venta se reutilizan para comprar de nuevo, el GMF se paga **una vez por ciclo** (en el débito de compra), porque la entrada no tributa; en una ida y vuelta con retiro final a otra cuenta se pagan **dos** (entrada y salida). El simulador debe ofrecer `gmf_entrada` y `gmf_salida` por separado. [Esta lectura se basa en cómo opera el GMF sobre débitos; ninguna fuente consultada trató específicamente el P2P de cripto, así que es una interpretación y no una confirmación oficial.]

**Efecto de la alta rotación:** con compras de 5.000.000 COP, el tope de 18.330.900 COP se agota en ~3,7 compras en el mes. Por encima de eso, cada compra adicional paga 0,4 % (20.000 COP por cada 5.000.000 COP).

### 4.3 Comisiones fijas, de retiro y de red

| Concepto | Valor encontrado | Estado |
|---|---|---|
| Depósito de cripto en Binance | Sin comisión | [VERIFICADO] https://www.binance.com/en/fee/cryptoFee |
| Retiro USDT por TRC20 desde Binance | ~1 USDT (mínimo ~10 USDT) | [FUENTE SECUNDARIA, página de comparación; la página oficial no cargó la tabla] |
| Retiro USDT por BEP20 desde Binance | ~0,8 USDT (valor de MEXC, no de Binance) | [NO VERIFICADO para Binance] |
| Transferencia USDT en red TRC20 (referencia general) | 0,5 a 1 USD | [FUENTE SECUNDARIA] |
| Transferencia USDT en red ERC20 | 3 a 15 USD según congestión | [FUENTE SECUNDARIA] |
| Littio: recargar por blockchain | Sin costo desde 10 USDc | [VERIFICADO] |
| Littio: retirar USDc a billetera blockchain | **1 %** del valor | [VERIFICADO] |
| Littio: retiro a banco en Colombia | 0 si supera 20.000 COPm; 0,50 USDc si es menor | [VERIFICADO] |
| Littio: transferencia a cuenta de tercero en Colombia | 2 USDc | [VERIFICADO] |
| Littio: recarga inferior a 20 USDc por PSE/Nequi/Botón Bancolombia/Bre-B | 2.000 COPm | [VERIFICADO] |
| Littio: entrada desde ACH/IBAN | 2,99 (en la moneda recibida), desde el 4-sep-2026; antes 0,6 % | [FUENTE SECUNDARIA] |
| ARQ: pago internacional estándar | 3 USD o 3 EUR | [Declaración de la empresa] |
| Binance P2P: apelación | Las 3 primeras gratis; luego 1 % (tope 10 USDT), solo para quien abre la disputa | [FUENTE SECUNDARIA: Rankia, 19-nov-2026] |
| Transferencias entre bancos (ACH/Bre-B) o Nequi a otros bancos | Existen notas de prensa de 2025 que mencionan cobros por transferencias en Nequi/Daviplata; monto exacto no confirmado | [NO VERIFICADO]; rango de simulación 0 a ~3.500 COP por transferencia |

### 4.4 Slippage

- **Spot Binance (observado hoy):** para 300 a 3.000 USDT, el precio promedio de compra no se movió del mejor ask (3.460) y la venta perdió 1 a 2,5 COP; para 10.000 USDT, la compra costó +1,9 COP y la venta −12 COP frente al mejor precio [VERIFICADO, libro del domingo].
- **Esa cifra empeora en horas de volatilidad**, cuando el libro se adelgaza [ESTIMACIÓN].
- **P2P:** no hay slippage de libro (el precio del anuncio es fijo), pero hay "slippage de tiempo": el precio puede alejarse mientras se paga y se libera. Rango de simulación 0 a 10 COP por lado en horas hábiles [ESTIMACIÓN].

### 4.5 Alertas, topes y bloqueos bancarios por alta rotación

- Los bancos aplican el sistema SARLAFT de prevención de lavado de activos; transferencias de terceros o montos incoherentes con los ingresos del cliente pueden activar revisiones, congelamientos temporales o cierre de cuenta. La decisión es **discrecional de cada banco** (Criptonoticias).
- La causa de bloqueo más citada en P2P es la **triangulación**: un estafador engaña a una víctima para que pague la orden hacia su cuenta; la víctima denuncia y la cuenta receptora puede congelarse. Recomendaciones de Rankia (19-nov-2026): usar una sola cuenta a su nombre, rechazar pagos de terceros, no fragmentar una compra con muchas contrapartes, guardar comprobantes y empezar con montos pequeños.
- Proveedores de activos virtuales reportan a la UIAF operaciones desde **USD 150** y las sospechosas (cifra de Rankia, **[FUENTE SECUNDARIA]**; no confirmada en fuente primaria).
- **Topes de billeteras:** una guía de terceros indica un tope de transferencia diaria de 3.000.000 COP en Nequi [FUENTE SECUNDARIA, blog]; La FM cita un tope mensual de 210,5 UVT en cuentas de bajo monto [FUENTE SECUNDARIA]. No encontré noticias confirmadas de 2026 sobre una oleada de bloqueos por cripto ni una directriz específica de la UIAF; el riesgo existe pero su frecuencia **no está cuantificada**.

### 4.6 Implicaciones tributarias (renta, volumen movido y tratamiento de criptoactivos)

**Esto es una síntesis informativa, no asesoría tributaria.**

- **Patrimonio:** los criptoactivos y stablecoins (como USDT) que un residente fiscal posea al 31 de diciembre forman parte del patrimonio y se declaran **por su costo de adquisición** más costos atribuibles, no por el saldo de mercado (La FM, citando criterio DIAN). Los saldos en Littio también hacen parte del patrimonio (ayuda de Littio).
- **Ganancia o pérdida:** no hay ingreso gravable por simplemente comprar o por la variación de precio sin vender. Vender o permutar con utilidad genera un ingreso: según el caso, **renta ordinaria** (tarifas marginales de hasta 39 %) o **ganancia ocasional** (15 %) si se trata de un activo fijo poseído más de 2 años (Asuntos Legales, 2023; La FM). Para una operación de trading de rotación rápida, lo más probable es renta ordinaria, pero esa clasificación depende del caso: consulte a un contador [ESTIMACIÓN].
- **Obligación de declarar (año gravable 2025, declaración de agosto a octubre de 2026):** basta superar uno de estos topes: patrimonio bruto > 4.500 UVT (≈ 224,1 millones), ingresos ≥ 1.400 UVT (≈ 69,7 millones), o compras, consumos con tarjeta, consignaciones, depósitos o inversiones por 1.400 UVT o más (La FM). En P2P, el valor recibido no es utilidad, pero **sí puede contar para el tope de consignaciones**. Con la UVT 2026 (52.374), los topes del año gravable 2026 equivaldrían a ≈ 235,7 millones de patrimonio y ≈ 73,3 millones de ingresos o consignaciones; **ese cálculo es mío y supone que los umbrales se mantienen en UVT** [ESTIMACIÓN].
- **Ejemplo de volumen:** una rotación de 5.000.000 COP por día hábil son ~100 millones al mes, que supera ≥ 1.400 UVT en menos de un mes. Cualquier operador activo debe asumir que **sí debe declarar** y llevar soportes.
- **Reporte de plataformas (CARF):** la Resolución DIAN 000240 de 2025 obliga a los proveedores de servicios de criptoactivos sujetos a reporte a informar a la DIAN datos de usuarios y transacciones a partir del año gravable 2026; según La FM, el primer reporte llegaría desde mayo de 2027 [FUENTE SECUNDARIA para la fecha]. La DIAN aclara que esa información, por sí sola, no determina la base gravable.
- **IVA:** la enajenación de criptoactivos no está gravada con IVA; sí lo están servicios de intermediación o minería (Asuntos Legales, 2023) [FUENTE SECUNDARIA, antigua].
- **Retención en la fuente:** en plataformas internacionales no se practica, pero eso no exime del impuesto (idem).
- **Soportes:** conservar historial de órdenes, extractos, direcciones de billetera y comprobantes de comisiones. Littio ofrece "Certificado Tributario" anual.
- **Sanción por declaración tardía:** 5 % del impuesto a cargo por cada mes o fracción (La FM).

**Fuentes de esta sección**

- UVT 2026: https://incp.org.co/publicaciones/infoincp-publicaciones/impuestos/2025/12/dian-fijo-en-52-374-en-valor-de-la-uvt-para-el-ano-gravable-2026/ y https://normograma.dian.gov.co/dian/compilacion/docs/resolucion_dian_0238_2025.htm
- GMF y exención: https://www.gerencie.com/exencion-gmf.html ; https://www.enter.co/?p=589131 ; https://www.lafm.com.co/economia/nequi-daviplata-nuevos-topes-4x1000-2026-390551 ; https://www.noticiasrcn.com/economia/topes-maximos-para-declarar-renta-en-2026-y-el-4x1000-974379
- Bloqueos y P2P: https://www.rankia.co/blog/criptomonedas-colombia/7557327-p2p-colombia-como-comprar-vender-usdt-pesos-bloqueos ; https://www.criptonoticias.com/regulacion/colombia-bancos-conservan-potestad-cuentas-exchanges/
- Nequi: https://dev.to/_6cb115b49e192cf6d2ce/how-to-buy-usdt-in-colombia-using-bancolombia-or-nequi-2026-guide-4jfh
- Tributación: https://www.lafm.com.co/economia/declaracion-de-renta-como-declarar-criptomonedas-y-dolares-digitales-407024 ; https://www.asuntoslegales.com.co/analisis/diego-velandia-509895/15-cosas-que-tienes-que-saber-en-materia-tributaria-si-te-dedicas-a-los-criptoactivos-3745642
- CARF: https://www.hklaw.com/es/insights/publications/2026/01/la-dian-busca-regular-el-reporte-de-informacion-sobre-criptoactivos ; https://www.valoraanalitik.com/?p=541781
- Littio tributario: https://intercom.help/littio/es/articles/6264629-cuales-son-tus-responsabilidades-tributarias-al-usar-littio
- Comisiones Binance: https://www.binance.com/en/fee/schedule ; https://www.binance.com/en/fee/cryptoFee ; guía para comerciantes P2P: https://www.binance.com/en/support/faq/binance-p2p-merchant-guidelines-360043895111 ; aviso regional: https://www.binance.com/en-TR/support/announcement/binance-p2p-to-update-fees-scheme-a2616be2618b490abbaba15fea9a80fe
- Redes (secundaria): https://plisio.net/es/crypto/usdt-transfer-fee ; https://www.mexc.com/crypto-pulse/article/crypto-withdrawal-fees-in-2026-110097

---

## 5. Punto de equilibrio y criterios de decisión

### 5.1 Variables

| Símbolo | Significado | Unidad |
|---|---|---|
| `C` | Capital total que sale de su cuenta para comprar (incluye el GMF de entrada) | COP |
| `Pb` | Precio **efectivo** de compra = cotización de compra + slippage de compra | COP/USDT |
| `Ps` | Precio **efectivo** de venta = cotización de venta − slippage de venta | COP/USDT |
| `cb` | Comisión porcentual de compra (fracción: 0,001 = 0,1 %) | fracción |
| `cs` | Comisión porcentual de venta | fracción |
| `g_in` | 4x1000 aplicado en la entrada (0,004 si el débito de compra no está exento; 0 si está exento). Puede ser fracción ponderada si solo parte del monto excede el tope | fracción |
| `g_out` | 4x1000 aplicado a la salida del COP resultante (0 si se reutiliza en la misma cuenta; 0,004 si se retira a un tercero sin exención) | fracción |
| `Fb` | Fijo en COP por operación de compra (transferencia, recarga pequeña, etc.) | COP |
| `Fs` | Fijo en COP por operación de venta | COP |
| `Fn` | Fijo de red en USDT (retiro/depósito on-chain; 0 si todo ocurre dentro del mismo exchange/P2P) | USDT |
| `m` | Margen neto objetivo (fracción de `C`) | fracción |

### 5.2 Fórmulas (modelo de ida y vuelta completa)

Supuestos: el GMF de entrada se cobra **encima** del valor transferido; la comisión de compra se paga en COP encima del precio; la de venta se descuenta del producto; el GMF de salida se descuenta del COP recibido.

```
1) COP que llegan efectivamente al vendedor:
   C_neto = C / (1 + g_in) - Fb

2) USDT recibidos:
   Q = C_neto / ( Pb * (1 + cb) ) - Fn

3) COP brutos al vender:
   R = Q * Ps * (1 - cs) - Fs

4) COP netos finales en su cuenta:
   N = R * (1 - g_out)

5) Resultado neto:   Ganancia = N - C        Retorno % = (N / C) - 1
```

**Precio mínimo de venta (punto de equilibrio) para un margen objetivo `m`** (con `m = 0` es equilibrio puro):

```
Ps_min = ( C*(1+m) / (1 - g_out) + Fs ) / ( (1 - cs) * Q )
         con Q = C_neto / ( Pb*(1+cb) ) - Fn   (de la fórmula 2)
```

**Forma simplificada sin fijos (`Fb = Fs = Fn = 0`):**

```
Ps_min = Pb * (1 + cb) * (1 + g_in) / ( (1 - cs) * (1 - g_out) ) * (1 + m)
```

Es decir, el equilibrio exige subir un factor `k = (1+cb)(1+g_in) / ((1-cs)(1-g_out))`.

**Precio máximo de compra** dado un precio objetivo de venta `Ps` (sin fijos):

```
Pb_max = Ps * (1 - cs) * (1 - g_out) / ( (1 + cb) * (1 + g_in) * (1 + m) )
```

**Mínimo spread requerido en COP:** `Ps_min - Pb`.

**Monto mínimo para que un fijo no destruya la operación:** como el fijo en USDT `Fn` pesa `Fn / Q` del monto, para que pese menos de `x` % se requiere `Q ≥ Fn / x`. Ejemplo: con `Fn = 1 USDT` y `x = 0,1 %`, se necesitan al menos 1.000 USDT por operación (≈ 3,46 millones COP).

**Cuánto comprar:** limitar `C` por tres topes:
1. Liquidez: el volumen del anuncio (P2P) o la profundidad del libro (spot), ver sección 4.4.
2. Exención GMF restante del mes: `exento_restante = 18.330.900 − débitos acumulados del mes`; la parte de `C` sobre ese remanente paga `g_in`. Puede usarse `g_in_efectivo = 0,004 × max(0, C − exento_restante) / C`.
3. Riesgo bancario/regulatorio: por encima de umbrales que activen revisiones (ver 4.5) y de los topes de declaración de renta (4.6).

**Cuándo vender:** cuando el precio **ejecutable neto** supere `Ps_min`. Para decidir, comparar `Ps_ejecutable` (precio del anuncio menos slippage de tiempo) con `Ps_min`; la operación solo tiene sentido si `Ps_ejecutable − Ps_min ≥ colchón`, donde el colchón cubre la incertidumbre del precio durante la ejecución (≈ el rango medio de 15 min en el horario, es decir, 9 a 14 COP en horas hábiles, [ESTIMACIÓN basada en 1.2]).

### 5.3 Ejemplo numérico verificable

**Datos base (hoy, P2P Nequi):** `C = 5.000.000 COP`, `Pb = 3.463 COP/USDT` (primer anuncio, usuario compra). Todos los resultados fueron recalculados con código.

| Caso | Supuestos | `Ps_min` (COP) | Spread requerido | % |
|---|---|---|---|---|
| E. Sin ningún costo | `cb=cs=g=0` | 3.463,00 | 0 | 0,000 % |
| D. Spot 0,1 % por lado, **cuenta exenta** | `cb=cs=0,001`, `g=0` | 3.469,93 | 6,93 | 0,200 % |
| C. Spot 0,1 % por lado, 4x1000 solo a la salida | `cb=cs=0,001`, `g_out=0,004` | 3.483,87 | 20,87 | 0,603 % |
| A. P2P sin comisión, 4x1000 en entrada y salida | `cb=cs=0`, `g_in=g_out=0,004` | **3.490,82** | 27,82 | 0,803 % |
| B. Caso A más fijo de red de 1 USDT | + `Fn=1` | 3.493,24 | 30,24 | 0,873 % |
| G. Comisión 0,1 % por lado, 4x1000 ambos, fijo 1 USDT | `cb=cs=0,001`, `g_in=g_out=0,004`, `Fn=1` | 3.500,24 | 37,24 | 1,075 % |
| F. Caso A con margen neto objetivo 0,3 % | `m=0,003` | 3.501,29 | 38,29 | 1,106 % |

**Verificación a mano del caso A:**

- `C_neto = 5.000.000 / 1,004 = 4.980.079,68 COP`; `Q = 4.980.079,68 / 3.463 = 1.438,082 USDT`.
- Si se vende a `Ps = 3.500`: `R = 1.438,082 × 3.500 = 5.033.287 COP`; `N = 5.033.287 × 0,996 = 5.013.155 COP` → ganancia **+13.156 COP** (+0,26 %).
- Si se vende a `3.480`: `N = 4.984.509 COP` → **−15.491 COP**.
- Si se vende a `3.490,82`: `N ≈ 5.000.007 COP` → equilibrio.

**Comparación con el mercado de hoy:** comprando P2P a 3.463 y vendiendo P2P a 3.460 (mejor precio con volumen), la ida y vuelta pierde **−4.332 COP** sin 4x1000 y **−44.138 COP** con 4x1000 en ambos extremos, sobre 5.000.000 COP. La conclusión práctica es que hace falta un movimiento de mercado a favor, no basta el diferencial entre anuncios.

### 5.4 Criterios de decisión resumidos

1. Calcular `Ps_min` con las condiciones reales del momento (GMF, comisión, fijos).
2. Exigir un colchón de al menos 1 vez el rango típico de 15 min en horario (≈ 10 a 15 COP) más un margen objetivo.
3. No operar si el monto no supera el mínimo que diluye los fijos.
4. Dimensionar `C` por liquidez, por el cupo exento restante y por riesgo bancario.
5. Registrar cada operación (fecha, precio, costos, cuentas) para soporte tributario.

---

## 6. Parámetros recomendados para un simulador (insumo para una app en Python)

**Notas de uso:** "Por defecto" es un valor prudente para simular; el rango cubre lo encontrado o razonablemente esperable. La columna Estado indica cuánta confianza tiene el dato. Todos los valores monetarios están en COP salvo que se indique.

| Parámetro | Nombre sugerido | Por defecto | Rango | Estado / nota |
|---|---|---|---|---|
| Comisión de compra, P2P Binance | `comision_compra_pct` | 0,00 % | 0 a 0,35 % | [CONTRADICTORIO] Revisar en la orden |
| Comisión de venta, P2P Binance | `comision_venta_pct` | 0,00 % | 0 a 0,35 % | [CONTRADICTORIO] |
| Comisión spot Binance (por lado) | `comision_spot_pct` | 0,10 % | 0,075 a 0,10 % | [VERIFICADO] (0,075 % con BNB) |
| Margen de conversión fintech (Littio, ARQ, Plenti) | `margen_fintech_cop` | 20 COP por USDC | 0 a 70 COP | Littio: [ESTIMACIÓN inferida]; ARQ y Plenti [NO VERIFICADO] |
| 4x1000 (GMF) tasa | `gmf_tasa` | 0,004 | 0,004 | [VERIFICADO] |
| UVT 2026 | `uvt` | 52.374 | fijo | [VERIFICADO] |
| Tope mensual exento de GMF | `gmf_exento_uvt` | 350 UVT = 18.330.900 | 0 a 350 UVT (0 si la cuenta no está marcada como exenta) | [VERIFICADO] valor; la aplicación automática es incierta |
| GMF en entrada (débito de compra) | `gmf_entrada_activo` | `true` | `true/false` | Débito a tercero; usar `g_in_efectivo` según cupo restante |
| GMF en salida (retiro del COP) | `gmf_salida_activo` | `false` en ciclos reinvertidos; `true` al cerrar/retirar | `true/false` | Ver 4.2 |
| Fijo de red TRC20 (retiro on-chain) | `fijo_red_usdt` | 1,0 USDT | 0,5 a 2 USDT | [FUENTE SECUNDARIA] |
| Fijo de red BEP20 | `fijo_red_usdt_bep20` | 0,8 USDT | 0,1 a 1 USDT | [NO VERIFICADO para Binance] |
| Fijo de red ERC20 | `fijo_red_usdt_erc20` | 5 USDT | 3 a 15 USDT | [FUENTE SECUNDARIA] |
| Fijo por transferencia bancaria/recarga (COP) | `fijo_cop_por_operacion` | 0 COP | 0 a 3.500 COP | [NO VERIFICADO] |
| Fijo Littio, recarga < 20 USDc | `littio_fijo_recarga_pequena_cop` | 2.000 COP | 0 o 2.000 | [VERIFICADO] |
| Littio retiro a billetera blockchain | `littio_retiro_chain_pct` | 1,0 % | 1,0 % | [VERIFICADO] |
| Littio transferencia a tercero en Colombia | `littio_tercero_usdc` | 2,0 USDC | 2,0 | [VERIFICADO] |
| Slippage spot, ≤ 3.000 USDT | `slippage_spot_cop` | 1 COP | 0 a 3 COP | [VERIFICADO] (domingo; volátil puede ser mayor) |
| Slippage spot, ~10.000 USDT | `slippage_spot_grande_cop` | 2 (compra) / 12 (venta) COP | 2 a 30 COP | [VERIFICADO] hoy; [ESTIMACIÓN] para volátil |
| Slippage de tiempo en P2P | `slippage_p2p_cop` | 3 COP | 0 a 10 COP | [ESTIMACIÓN] |
| Spread bid-ask spot USDT/COP | `spread_spot_cop` | 1 COP | 1 a 15 COP | 1 observado; el resto [ESTIMACIÓN] |
| Prima P2P compra vs spot ask | `prima_p2p_compra_cop` | 4 COP | 0 a 30 COP | 3 a 5 observado; resto [ESTIMACIÓN] |
| Descuento P2P venta vs spot bid | `desc_p2p_venta_cop` | 5 COP | 0 a 30 COP | 1 a 13 observado; resto [ESTIMACIÓN] |
| Rango típico de 15 min en horario hábil | `rango_15min_cop` | 12 COP | 9 a 14 (normal); hasta 40+ (volátil) | [VERIFICADO] como promedio histórico reciente |
| Colchón de decisión mínimo | `colchon_cop` | 12 COP | 5 a 30 | [ESTIMACIÓN] |
| Margen neto objetivo `m` | `margen_objetivo_pct` | 0,30 % | 0 a 1 % | Parámetro del usuario |
| Monto mínimo por operación (para diluir fijos) | `monto_min_usdt` | 1.000 USDT | 300 a 3.000 | Derivado de fijos |
| Cap de exención mensual consumido | `gmf_acumulado_mes` | 0 | 0 a 18.330.900 | Estado que el simulador debe llevar |
| Tasa de ganancia ocasional | `tarifa_ganancia_ocasional` | 15 % | 15 % | [FUENTE SECUNDARIA] |
| Tarifa marginal máxima renta ordinaria | `tarifa_renta_max` | 39 % | 0 a 39 % | [FUENTE SECUNDARIA] |
| Umbral de declarar por ingresos/consignaciones | `umbral_declarar_uvt` | 1.400 UVT = 73.323.600 (con UVT 2026) | fijo | Umbral en UVT [FUENTE SECUNDARIA]; cálculo en pesos [ESTIMACIÓN] |
| Umbral de patrimonio bruto | `umbral_patrimonio_uvt` | 4.500 UVT = 235.683.000 (con UVT 2026) | fijo | idem |
| Precio spot de referencia | `precio_spot_ref` | Leer de Binance `bookTicker` | | Endpoint 2.2 |
| TRM de referencia (solo informativa) | `trm_ref` | Leer de datos.gov.co | | Endpoint 2.3 |

**Esquema de función sugerido (el mismo modelo de la sección 5):**

```python
def resultado_ida_y_vuelta(C, Pb, Ps, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0,
                           Fb=0.0, Fs=0.0, Fn=0.0):
    C_neto = C / (1 + g_in) - Fb
    Q = C_neto / (Pb * (1 + cb)) - Fn
    R = Q * Ps * (1 - cs) - Fs
    N = R * (1 - g_out)
    return N - C, Q

def precio_minimo_venta(C, Pb, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0,
                        Fb=0.0, Fs=0.0, Fn=0.0, m=0.0):
    C_neto = C / (1 + g_in) - Fb
    Q = C_neto / (Pb * (1 + cb)) - Fn
    return (C * (1 + m) / (1 - g_out) + Fs) / ((1 - cs) * Q)
```

**Validación de referencia para pruebas unitarias** (valores calculados hoy): `precio_minimo_venta(5_000_000, 3463, g_in=0.004, g_out=0.004)` ≈ **3.490,82**; con `Fn=1` ≈ **3.493,24**; con `cb=cs=0.001`, `g_in=g_out=0.004`, `Fn=1` ≈ **3.500,24**.

---

## 7. Limitaciones del informe

- Las cifras de mercado son de **un solo momento** (domingo, baja actividad). Las estimaciones para días hábiles volátiles no se midieron, se infirieron de las velas históricas de los últimos 10 días.
- No se pudo confirmar: comisión P2P de Binance para COP, comisiones y spread de Plenti, margen actual de ARQ y Littio, tabla oficial de retiro USDT de Binance, horario exacto de cierre SET-FX y límite de CoinGecko sin clave.
- La aplicación del 4x1000 a operaciones P2P de cripto es una **interpretación** del funcionamiento del GMF sobre débitos; ninguna fuente consultada la trató de forma específica.
- No se investigó la causa macroeconómica del movimiento de la TRM en noviembre de 2026.
- Las cifras tributarias deben validarse con un contador, ya que dependen de la situación de cada contribuyente y las normas pueden cambiar.

*Informe educativo; no constituye asesoría financiera, legal ni tributaria.*
