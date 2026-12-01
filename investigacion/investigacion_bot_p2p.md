# Informe de investigación y diseño: asistente de precios P2P USDT/COP (Fase 1 · Sonnet)

Fecha: 2026-12-01 · Estado: **solo investigación y diseño; no se modificó código** · Implementa: Opus (Fase 2).
Leyenda: ✅ verificado hoy con una petición real o leyendo el código · ⚠ NO verificado (fuente secundaria o inferido) · 🔶 decisión de diseño propia.

> Herramienta educativa; no es asesoría financiera, tributaria ni legal.

---

## 0. Hallazgos que cambian el plan (leer primero)

1. **La app hoy firma solo con HMAC-SHA256, no con Ed25519/RSA.** ✅ `simulador/binance_privado.py:85` (`firmar`) y `simulador/credenciales.py` (el archivo cifrado guarda `{"api_key","api_secret"}`). El usuario indica que su credencial es «Autogenerada (Ed25519/RSA)»; con ese tipo Binance **no entrega Secret Key**: el usuario conserva una clave privada (PEM) y solo registra la pública. Con el código actual esa clave no puede usarse. No descifré el archivo de credenciales, así que **no sé qué tipo hay guardado**. Hay que ampliar el cliente (sección 2).
2. **El motor actual usa `float`** (129 apariciones en `simulador/motor.py`), mientras `movimientos.py` ya usa `Decimal` ✅. Todo lo nuevo debe ser `Decimal` de punta a punta; el parser P2P actual (`api.py:408 parsear_anuncio`) convierte a `float`, por lo que el bot necesita su propio parser con `Decimal(str(valor))`.
3. **No pude ver el video ni las capturas.** ✅ Solo obtuve título, canal y miniatura (oEmbed): canal **Metavic96**. Su contenido reciente es **venezolano** (SENIAT, Kontigo, Pago Móvil) ✅ (feed RSS), no colombiano. Por eso el diseño sale del texto del encargo; los valores por defecto de niveles y márgenes son **propuestas mías** (🔶), no copiadas del video. Si el usuario quiere los valores exactos de las capturas, debe dictarlos.
4. **El bot del video modifica anuncios (escritura); eso queda fuera de esta entrega.** Los endpoints de escritura de P2P exigen cuenta merchant y una clave con permisos de escritura ⚠, y dos fuentes dan rutas distintas (`/sapi/v1/c2c/agent/ads/update` vs `/sapi/v1/c2c/ads/update`) ⚠. Además la app rechaza por diseño cualquier clave con permisos peligrosos. **Decisión: diagnóstico y simulación únicamente (modo seco).** Se deja una interfaz de ejecución con una sola implementación permitida (simulación) y las salvaguardas ya diseñadas para el futuro.
5. **Datos P2P reales (probé 40 anuncios COP/Nequi hoy):** hay trampas visibles, p. ej. un anuncio con mín. 409.000 y máx. 409.001 COP, otro 57.500–58.000, y tres precios de compra (3.479–3.484) unos 12 COP por debajo del grueso (3.496) con límites pequeños ✅.
6. **Filtros «Holding de BTC» y «antigüedad»:** el anuncio trae `adv.buyerBtcPositionLimit`, `adv.buyerRegDaysLimit`, `adv.buyerKycLimit`, `adv.userTradeCompleteRateMin`, `adv.userTradeCompleteCountMin` ✅ (existen como claves), pero **vinieron `None` en los 40 anuncios** ✅, así que su semántica no se pudo confirmar ⚠. El `advertiser.registrationTime` también vino `None` ✅: la antigüedad del *anunciante rival* **no se puede leer** en la búsqueda pública. Se implementan tolerantes: si el dato existe se aplica; si no, el motivo dice «no verificable» (no se descarta en silencio ni se asume bueno).
7. **El `.exe` no está en Git** (por diseño: `.gitignore` excluye `ejecutable/`; se distribuye en Releases) ✅. El «commit» de Fase 2 incluye código y pruebas, no el binario. El `.exe` actual pesa 19 MB (el README dice ~12 MB) ✅: ya incluye `cryptography`/`keyring`; verificar que sigan empaquetados tras los cambios.

8. **Comisiones P2P reales para COP (verificado 2026-12-01 en `binance.com/es/fee/p2pFeeRate`, sin iniciar sesión, Fiat COP + Zona «Sección P2P»)** ✅ — aportado por el usuario con captura y confirmado por mí en la página:

   | Activo | Maker (compra/venta) | Taker (compra/venta) |
   |---|---|---|
   | **USDT** | **0,25 % / 0,25 %** | **0,07 USDT / 0,07 USDT (monto fijo, no %)** |
   | USDC | 0 % / 0 % | 0 % / 0 % |
   | BTC, ETH, BNB, SOL, ADA, DOGE, FDUSD, XRP… | 0,25 % / 0,25 % | 0 % / 0 % |

   - La captura del usuario no incluía la fila de USDT; en ella el taker de USDT **no es 0 %**: es **0,07 USDT fijos por orden** (≈ 245 COP con USDT a 3.500; en una orden de 500.000 COP ≈ 0,05 %, en una de 100.000 COP ≈ 0,25 %).
   - En zona **Exprés** (otra zona) el taker de USDT es 0,2 %/0,2 % ✅: la zona importa; este proyecto usa **Sección P2P**.
   - La propia página avisa: «El descuento de tasa varía según el nivel de usuario P2P»; son las tarifas **sin sesión**. Las del usuario pueden ser menores ⚠ → contrastar con el campo `commission` de sus órdenes reales en `movimientos.db`.
   - **Contradice supuestos del repositorio:** el README dice «P2P sin comisión» por defecto y la pestaña Maker usa **0,4 %** por defecto (`README.md`, sección «Ciclo maker»; `motor.py`). Lo verificado es **maker 0,25 % por lado**, y **taker 0,07 USDT fijos**. Opus debe reconciliar esos valores por defecto (y las pruebas que los fijan) citando esta fuente, sin romper los casos A–G del motor.
   - El bot **publica anuncios → actúa como maker** (0,25 % por lado). Las compras/ventas manuales del usuario tomando anuncios ajenos son **taker** (0,07 USDT fijos por orden).

---

## 1. Estado del proyecto (inspección)

Python 3.14.0, `cryptography 46.0.3`, `keyring 25.7.0`, PyInstaller 6.22.3 instalados ✅. App tkinter con mixins por pestaña (`simulador/interfaz/app.py`), 7 commits, árbol limpio ✅. Pruebas `unittest` en `pruebas/` sin red.

| Pieza existente | Qué aporta | Cómo se reutiliza |
|---|---|---|
| `credenciales.py` | Fernet + keyring, `sanitizar()`, `FiltroSecretos`, `Credenciales` inmutable | Se extiende (tipo de clave + PEM); la sanitización se amplía a bloques PEM/base64 |
| `binance_privado.py` | Cliente de solo lectura, lista blanca de rutas, `apiRestrictions`, resync de hora ante -1021, errores sanitizados | Se añade firmador Ed25519/RSA; **lista blanca no cambia** |
| `movimientos.py` | `Movimiento` (Decimal), SQLite `movimientos.db` con upsert por `uid`, respaldos, sync incremental, CSV/XLSX propios | Base del reporte y del Libro; se añaden tablas |
| `api.py` | Búsqueda P2P (POST no oficial), `LimitadorConsultas` (10 s), mapa `LADOS_P2P`, métodos de pago verificados | Se reutiliza transporte y limitador; parser Decimal nuevo |
| `exportar.py`, `exportar_xlsx` | CSV con `;` y XLSX sin dependencias | Se reutilizan |
| `compilar_exe.ps1` | PyInstaller one-file | Sin cambios salvo verificación |

`.gitignore` ya excluye `.env*`, `*.enc`, `secretos/`, `*.key`, `*.db*`, `datos/`, `exportes/`, `movimientos*.csv|xlsx`. **Faltan** `*.pem`, `*.p8`, `*.pfx`, `*.der`, `*ed25519*`, `*_rsa*` (la clave privada autogenerada) → agregarlas.

Prueba de que no hay secretos ya expuestos: `credenciales.sanitizar` cubre `signature=`, `X-MBX-APIKEY`, claves de 64 alfanuméricos y secretos registrados. **No cubre**: bloques `-----BEGIN ... PRIVATE KEY-----` ni firmas base64 (Ed25519 = 88 caracteres con `=`; RSA-2048 = 344). Se deben agregar.

---

## 2. Credenciales Ed25519/RSA y prueba segura

### 2.1 Firma (fuente oficial leída hoy: developers.binance.com, «Request security») ✅
- Payload = query string (+ body) con `parámetro=valor` unidos por `&`, percent-encoded; no hace falta ordenar. `timestamp` obligatorio; `recvWindow` por defecto 5000, máximo 60000; el servidor exige `timestamp < serverTime + 1 s` y `serverTime − timestamp ≤ recvWindow`.
- **Ed25519:** firma el payload y **codifica en base64**; al enviarla en la query hay que **percent-encodear** (`+ / =`). Binance recomienda Ed25519.
- **RSA:** RSASSA-PKCS1-v1_5 con SHA-256, base64 + percent-encode; solo claves **PKCS#8**.
- **HMAC:** SHA-256, salida hex (no necesita encode).
- ⚠ El doc es ambiguo en Ed25519 (el ejemplo de shell usa `openssl ... -sha256 -sign`, el de Python firma el payload directo con `private_key.sign`). 🔶 Se implementa «Ed25519 puro» (`Ed25519PrivateKey.sign(payload)`, igual que el ejemplo Python y que el SDK oficial) y **se confirma con `apiRestrictions`** (consulta de lectura): si responde sin `-1022`, la firma es correcta.

### 2.2 Diseño (🔶)
- `credenciales.py`: nuevo campo `tipo` ∈ {`hmac`, `ed25519`, `rsa`} dentro del blob Fernet (`SIMULADOR-BINANCE-v2`; **seguir leyendo v1 = HMAC**). Para Ed25519/RSA el blob guarda `api_key` + `clave_privada_pem` (no `api_secret`). `Credenciales.__repr__` sigue enmascarando; el PEM nunca sale de la propiedad privada.
- `herramientas/guardar_credenciales.py`: nuevo flag `--tipo {hmac,ed25519,rsa}` y `--pem RUTA`. Lee el archivo PEM, valida que cargue (`cryptography.hazmat…load_pem_private_key`), **rechaza claves PEM con contraseña no provistas**, cifra, y **recomienda borrar el PEM original** (o guardarlo fuera de OneDrive). Nunca imprime el contenido.
- `binance_privado.py`: función `firmar(cred, query)` despacha por tipo; para Ed25519/RSA devuelve `urllib.parse.quote(base64, safe="")`. `_firmado_una_vez` arma la URL igual. Cabecera `X-MBX-APIKEY` sin cambios. Lista blanca y `interpretar_permisos` **sin cambios** (siguen rechazando retiro/trading/transferencia).
- Importante: `PERMISOS_OBLIGATORIOS` y `apiRestrictions` funcionan igual con los tres tipos ⚠ (a confirmar al probar).

### 2.3 Prueba segura de credenciales (botón «Probar credenciales»)
Pasos, todos de lectura, en hilo aparte: (1) cargar y descifrar en memoria; (2) `GET /api/v3/time` (público) y calcular desfase de reloj; (3) `apiRestrictions` → `solo_lectura`, IP restringida; (4) una lectura mínima (`/api/v3/account` con `omitZeroBalances`). Resultado en pantalla: tipo de clave, `****1234`, ✓/✗ por paso, desfase en ms y **causa legible** (`-1022` firma, `-1021` hora, `-2015` clave/IP, 401, 429/418). **No muestra ni registra** firma, query firmada, PEM ni respuesta completa. El estado de salud (sección 5) guarda solo `ok/falló + código + hora`.

---

## 3. Motor de evaluación y posicionamiento P2P (USDT/COP)

Todo en `simulador/bot_p2p.py` (puro, sin tkinter ni red) con `Decimal`, contexto `prec=28`; precios con 2 decimales (`priceScale`=2 ✅). Redondeo conservador: pisos hacia arriba, techos hacia abajo (`ROUND_CEILING`/`ROUND_FLOOR`). Se prohíbe `float` salvo para el jitter aleatorio del modo Humano.

### 3.1 Lados (trampa conocida ✅)
Mi modo **Venta** (yo vendo USDT) compite contra anuncios con `adv.tradeType == "SELL"`, que se piden con `tradeType="BUY"` en la petición; modo **Compra** al revés. Usar `api.LADOS_P2P` y su aviso `_TIPO_ANUNCIANTE_ESPERADO`. En Venta, mejor precio = **más bajo**; en Compra, **más alto**.

### 3.2 Modelo de datos
```
AnuncioMercado   adv_no, precio, min_cop, max_cop, disponible_usdt, apodo, user_type,
                 finalizacion (Decimal 0..1), ordenes_mes, reg_dias (None=desconocido),
                 btc_min (adv.buyerBtcPositionLimit|None), reg_dias_min (buyerRegDaysLimit|None),
                 metodos
ConfigBot        modo{VENTA,COMPRA}, metodo_pago, monto_objetivo_cop, monto_min_cop, monto_max_cop,
                 referencia{ULTIMA_OPERACION|FIJA}, precio_ref, margen_min_pct, margen_proteccion_pct,
                 comision_pct_lado, diferencia_min_cop, agresividad{CAUTELOSO|BALANCEADO|AGRESIVO|PERSONALIZADO},
                 niveles[3], emergencia{minutos_sin_ordenes, accion}, frecuencia{FIJO|HUMANO,...},
                 filtros{finalizacion_min, ordenes_min, antiguedad_min_dias, desconocido_politica,
                         desvio_precio_pct, rango_estrecho_pct, liquidez_min_usdt, btc_holding_max}
Decision         precio_actual, precio_calculado, precio_final, accion{MANTENER|CAMBIAR|FRENO|EMERGENCIA},
                 posicion_simulada, tabla (lista ordenada), descartes[(anuncio,codigo,texto)], por_que[Motivo]
```
Persistencia de `ConfigBot`: JSON en `%LOCALAPPDATA%\SimuladorUSDT\datos\bot_config.json` (sin secretos; validación estricta al cargar, valores inválidos → defaults + aviso).

### 3.3 Pipeline de filtrado de anuncios (orden fijo; cada descarte guarda código y texto)
1. `FORMATO` — falta precio/monto, no es `Decimal` finito, `tradeType` inesperado.
2. `PRECIO_ANOMALO` — |precio − mediana(20)| / mediana > `desvio_precio_pct` (🔶 0,50 %; en la muestra de hoy marcaría 3.479/3.483/3.484 frente a una mediana ≈3.500).
3. `RANGO_ESTRECHO` — `max ≤ min × (1 + rango_estrecho_pct)` (🔶 10 %; atrapa 409.000–409.001 y 57.500–58.000) o `max − min` < 50.000 COP (🔶).
4. `FUERA_DE_RANGO` — no admite mi `monto_objetivo_cop` o su `[min,max]` no se cruza con mi `[monto_min, monto_max]`.
5. `LIQUIDEZ` — `disponible_usdt < liquidez_min_usdt` (🔶 100).
6. `CONTRAPARTE` — finalización < mínimo, `ordenes_mes` < mínimo, `reg_dias` ≤ 100 (🔶 valores del encargo). `reg_dias=None` → política `desconocido_politica` ∈ {`ACEPTAR_CON_AVISO` (por defecto), `DESCARTAR`}; el motivo lo dice.
7. `HOLDING_BTC` / `ANTIGUEDAD_EXIGIDA` — si `btc_min` ≥ `btc_holding_max` o `reg_dias_min` > umbral (el anuncio exige requisitos que sus contrapartes no cumplen) → descartar. Si el campo es `None`, no aplica (⚠ semántica sin confirmar; ver 0.6).
8. Los sobrevivientes se ordenan por precio y numeran 1..N (**tabla**).

### 3.4 Precio, piso y margen
- **Referencia:** `ULTIMA_OPERACION` (tomada del último P2P completado del lado opuesto en `movimientos.db`) o `FIJA`.
- **Comisión (✅ sección 0, punto 8):** `ConfigBot.rol ∈ {MAKER, TAKER}` (por defecto **MAKER**, porque el bot publica anuncios). `comision_maker_pct = 0,25 %` por lado; `comision_taker_fija_usdt = 0,07` por orden (se convierte a % con el monto de la operación: `0,07 / usdt_operado`). Campos editables por si el nivel del usuario tiene descuento; con aviso «tarifa pública sin sesión».
- **Venta:** `piso = ref_compra × (1 + margen_min + c_compra + c_venta)` (`CEILING`), donde `c_compra`/`c_venta` son los % efectivos del rol (maker: 0,25 % + 0,25 %). **Compra:** `techo = ref_venta × (1 − margen_min − c_compra − c_venta)` (`FLOOR`). Con maker en ambos lados el costo de ida y vuelta es 0,50 %; con taker, 0,14 USDT por ciclo. 🔶 Se puede añadir 4x1000 con `motor` como parámetro opcional (`gmf_pct`); por defecto 0.
- **Margen de protección:** colchón extra sobre el piso/techo; si el precio candidato cae dentro del colchón → acción **FRENO** (no ceder más posición; se queda en el último precio que respeta el colchón). Si cae bajo el piso duro → **no se publica ese precio** (se usa el piso).
- **Diferencia mínima:** si |nuevo − actual| < `diferencia_min_cop` (🔶 1,00) → `MANTENER` (evita micro-ajustes).
- **Ventaja:** el precio candidato es el del rival en la posición objetivo ± `incremento` (Venta: − incremento; Compra: + incremento; 🔶 0,01–1,00 COP) acotado por el piso/techo.

### 3.5 Agresividad por órdenes activas
Número de órdenes activas/por pagar = entrada del usuario o, si hay clave, conteo de P2P no finales en `movimientos.db` (`estado_final=0`). La **posición objetivo** (en la tabla filtrada) depende del tier:

| Preset (🔶 propuestas) | 0 activas | 1–2 | 3–4 | ≥5 |
|---|---|---|---|---|
| Cauteloso | #2 | #3 | #4 | #5 |
| Balanceado | #1 | #2 | #3 | #4 |
| Agresivo | #1 | #1 | #2 | #3 |
| Personalizado | `Nivel 1: n_activas ≥ a₁ → pos p₁`, `Nivel 2: ≥ a₂ → p₂`, `Nivel 3: ≥ a₃ → p₃`; por debajo de a₁ → #1 | | | |

Validación: a₁ < a₂ < a₃, posiciones ≥ 1 y no decrecientes. «Ceder escalón» = subir el número de posición objetivo, **nunca** forzar #1 cuando hay órdenes acumuladas. Ver «Por qué» (3.7).

### 3.6 Emergencia / freno
- **Emergencia:** `minutos_sin_ordenes` (🔶 30) ≥ umbral **o** margen efectivo < margen de protección. Acción configurable: `MANTENER_PRECIO` (por defecto), `SUBIR_AL_PISO`, `PAUSAR`. Los minutos salen de la última orden P2P en `movimientos.db` (o entrada manual).
- **Freno:** el precio candidato cruzaría el colchón de protección.
Ambos se muestran con su causa en «Por qué».

### 3.7 Frecuencia (Fijo vs Humano) — solo proyección en esta entrega
`FIJO`: intervalo `s` fijo. `HUMANO`: intervalo uniforme `[min_s, max_s]` + magnitud del cambio uniforme `[min_cop, max_cop]` + incremento de ventaja. `random.Random` inyectable (pruebas con semilla). 🔶 Por defecto intervalo mín. 60 s (el limitador P2P de la app ya exige ≥10 s por consulta; **nunca** consultar más rápido). La interfaz muestra la **agenda proyectada** (siguientes N ajustes); no hay bucle automático ni escritura.

### 3.8 Diagnóstico y simulación («Por qué»)
Botón «Diagnosticar ahora» (hilo aparte; una consulta P2P por lado y ≥10 s entre consultas) devuelve: precio calculado, posición simulada en la tabla, anuncios filtrados con su código/motivo, y el bloque **Por qué**:
```
Tier: Balanceado, 3 órdenes activas → posición objetivo #3
Precio rival en #3: 3.496,03 · ventaja −0,01 → candidato 3.496,02
Piso (ref 3.463,00 + 0,60 % + 2×0,00 %): 3.483,78 · colchón protección 0,20 % → 3.490,75
Resultado: 3.496,02 ≥ colchón → CAMBIAR (cambio 5,02 ≥ diferencia mínima 1,00)
Distancia con el lado opuesto: spread de ida y vuelta 38,2 COP (1,10 %)
Descartados: 7 (2 PRECIO_ANOMALO, 3 RANGO_ESTRECHO, 1 LIQUIDEZ, 1 CONTRAPARTE)
```
**Estado de salud:** tabla `bot_estado` (errores consecutivos, última consulta exitosa, última decisión, frecuencia efectiva, freno/emergencia activos). Semáforo: verde (<2 errores, dato <5 min), ámbar, rojo (≥5 errores o sin dato >15 min).

### 3.9 Salvaguardas de escritura (diseño, sin implementar escritura)
`EjecutorAjustes` es una interfaz con **una única implementación**, `EjecutorSimulado` (registra la decisión en `bot_decisiones`, no toca Binance). Un `EjecutorBinance` futuro exigiría: clave aparte con permiso de escritura y merchant ⚠, confirmación humana por cada cambio, tope de cambio por paso y por día, interruptor de parada, y un cliente distinto del de solo lectura. **No se agrega ninguna ruta de escritura a `RUTAS_*_LECTURA`.** Prueba obligatoria: `test_ninguna_ruta_de_escritura_en_lista_blanca`.

### 3.10 Vigilante de comisiones P2P (pedido del usuario: «tener ese link guardado y revisarlo a cada rato»)
- **Fuente estable (✅ probada sin cookies, HTTP 200):** `POST https://www.binance.com/bapi/c2c/v1/friendly/c2c/commission-rate/overview` con cuerpo `{"fiat":"COP"}` (el mismo que usa la página `https://www.binance.com/es/fee/p2pFeeRate`). Devuelve `userLevel`, `userDiscountOffRateMaker/Taker` y, por activo, `items[]` con `area` (`p2pZone` = «Sección P2P», `express`), `makerBuy/SellCommissionRate`, `takerBuy/SellCommissionRate`, `takerMinBuy/SellFee` (USDT p2pZone = 0,07) y `takerTierFeePricing`. Tarifas como **cadenas** (`"0.0025"`) → `Decimal`. Es un endpoint interno no oficial ⚠: puede cambiar.
- **El usuario aún no es comerciante verificado** → se guardan **ambas** tarifas (maker y taker); las de maker son las públicas sin descuento (nivel 0 sin sesión). No tiene acceso a la gestión de anuncios por API.
- **Frecuencia razonable, no «a cada rato» literal:** al abrir la app y cada **6 h** mientras esté abierta (configurable 1–24 h, piso duro 15 min), con jitter ±10 %; botón «Revisar ahora» (mín. 5 min entre manuales). Una sola petición por revisión, timeout 8 s. La app no corre en segundo plano al cerrarse (no hay servicio).
- **Detección de cambios:** snapshot normalizado (todos los activos, ambas zonas) + hash SHA-256; si el hash cambia se calcula el diff campo a campo y se guarda. Se resaltan los cambios de **USDT** y de **COP/p2pZone/express**. Si faltan campos esperados o cambia la estructura → aviso «el formato de la fuente cambió» (no «sin cambios»).
- **Almacenamiento:** `comisiones_snapshots(id, consulta_ms, hash, contenido_json)` y `comisiones_cambios(id, detectado_ms, activo, area, campo, anterior, nuevo, visto)`; `meta`: `comisiones_ultima_ok_ms`, `comisiones_proxima_ms`.
- **Aviso:** banda discreta en Inicio + texto en la barra de estado + marca en la pestaña (nunca modal): «Cambió la comisión de USDT: taker 0,07 → 0,10 USDT». Ofrece «Actualizar valores por defecto» **con confirmación**; jamás cambia parámetros del usuario en silencio.
- **Errores:** sin red → se registra intento fallido y se reintenta con espera doble (máx. 24 h); `429/403` → parar 24 h; JSON inválido → «formato cambió». Los valores por defecto del motor/bot leen el último snapshot válido; si no hay, constantes de respaldo con fecha («0,25 % / 0,07 USDT, verificado 2026-12-01»).
- **Nivel del usuario:** sin sesión `userLevel = 0`. Si en sus órdenes reales `commission` difiere de la tarifa pública, la app lo muestra como «su descuento observado» y permite fijar tarifas propias.

---

## 4. Reporte resumido y Libro Contable (por rango de fechas, COP)

Fuente: `movimientos.db` (fuente `p2p`, `estado_final=1`, `cuenta_en_totales=1`, par `USDT/COP`). Zona `America/Bogota` fija −05:00 (`ZONA_CO`, sin horario de verano) ✅. Rango `[inicio 00:00, fin 23:59:59.999]`.

### 4.1 Métricas (todas `Decimal`, redondeo solo al mostrar)
| Métrica | Fórmula |
|---|---|
| Total de órdenes / compras / ventas | conteos por `direccion` |
| USDT comprado / vendido | Σ `monto_bruto` (lado entrada / salida) |
| Comisión USDT | Σ `comision` |
| USDT neto comprado / vendido | `monto_neto` (entrada: bruto − comisión; salida: bruto + comisión) |
| COP pagado en compras / recibido en ventas | Σ `monto_contra` por lado |
| **Balance en COP** | COP recibido − COP pagado (**flujo de caja, no ganancia** si queda inventario) |
| Tasa promedio de compra / venta | ponderada: Σ COP / Σ USDT bruto |
| Spread % | (tasa_venta − tasa_compra) / tasa_compra |
| USDT en inventario | USDT neto comprado − USDT neto vendido |
| **Ganancia realizada (USDT)** | `v = min(USDT comprado neto, USDT vendido bruto+com.)`; `(tasa_venta − tasa_compra) × v / tasa_venta − comisiones`; se muestra la fórmula en pantalla |
Opcional: restar 4x1000 de la sección motor como ítem aparte (los datos de Binance no lo traen; es dato bancario) 🔶.

### 4.2 Libro Contable
Vista sobre `movimientos` + tabla nueva `libro_enriquecimiento(uid PK, metodo_pago, banco_ref, contraparte_user_no_hash, detalle_json_reducido, intentos, ultimo_error, actualizado_ms)`.

Columnas exportables: `fecha_col`, `uid`, `fuente`, `tipo`, `entrada_salida`, `activo`, `par`, `monto_bruto`, `comision`, `monto_neto`, `precio`, `cop_bruto`, `contraparte_apodo`, `metodo_pago`, `estado`, `enriquecido (sí/no/error)`. **Sin duplicados** por `uid` (PK) ✅ (idempotente, ya existente). Totales por moneda en una hoja aparte. Sin mezclar monedas.

Exportación: CSV (`;`, coma decimal, ya existente) + XLSX propio + **paquete ZIP** (`zipfile`): `libro.csv`, `libro.xlsx`, `resumen.csv`, `LEEME.txt` (rango, fecha de generación, advertencia de datos personales). 🔶 **Mitigar inyección de fórmulas**: apodos que empiezan con `= + - @` se prefijan con `'`. Carpeta por defecto fuera de OneDrive y de Git (`%LOCALAPPDATA%\SimuladorUSDT\exportes\`).

### 4.3 Enriquecimiento (contraparte / detalle / método de pago)
⚠ **No hay endpoint oficial verificado** para detalle de orden con contraparte: solo el historial (`listUserOrderHistory`, máx. 6 meses ✅) está documentado; `/sapi/v1/c2c/orderMatch/getUserOrderDetail` aparece solo en un foro y en un skill con otra ruta ⚠. Por eso el diseño es de **descubrimiento seguro**:
1. Primero extraer del historial ya descargado los campos adicionales presentes (**imprimir solo las claves, no los valores**, para revisar).
2. Probar la ruta de detalle con **1 orden**; si da error (400/404/-1102…), marcar `enriquecimiento: no disponible` y detener (no reintentar).
3. Si funciona, agregar la ruta a la lista blanca de **lectura** (solo esa) y procesar por lotes: ≥1,2 s entre llamadas, máx. 200 por ejecución, cancelable, reanudable, errores por fila sin abortar, `429/418` → parar y avisar, barra de progreso (patrón de `Sincronizador`).
4. Guardar solo lo mínimo: método de pago y apodo; **no** guardar correo, teléfono ni nombre real.

---

## 5. Radar mensual de novedades (1 vez al mes + «Ejecutar ahora»)

### 5.1 Fuentes (probadas hoy)
| Fuente | Resultado | Decisión |
|---|---|---|
| Google News RSS (`news.google.com/rss/search?q=…&hl=es-419&gl=CO&ceid=CO:es-419`) | ✅ HTTP 200, 29 ítems, `when:30d` funciona | **Principal.** Una consulta por tema (5–6). El feed declara uso «personal, no comercial» → coherente con esta app; no redistribuir |
| YouTube RSS del canal (`youtube.com/feeds/videos.xml?channel_id=UCzPiyanS_NvWC321XjMgV2Q`, canal **Metavic96**) | ✅ HTTP 200, últimos videos | Secundaria. Contenido mayormente venezolano → puntaje de relevancia COP bajo salvo palabras clave de Colombia |
| Anuncios oficiales de Binance (servicio CMS) | ✅ documentado solo como suscripción push (`com_announcement_en`, WebSocket); sin REST; ⚠ no se sabe si pide firma | **No usar** en el radar mensual |
| `binance.com/en/support/rss` | ✅ HTTP 202, cuerpo vacío | Descartada |
| Reddit RSS | ✅ HTTP 404 | Descartada (suele bloquear clientes) |

Temas (consultas): «Binance P2P Colombia», «USDT COP», «Binance P2P comisiones», «Binance P2P fraude anuncios», «4x1000 criptomonedas Colombia», «contabilidad P2P Colombia DIAN criptoactivos». 🔶

### 5.2 Anti-bloqueo y robustez
Máx. 8 peticiones por ejecución, ≥2 s entre ellas, timeout 8 s, `User-Agent` genérico, sin cookies, reintento único con espera ante 5xx/timeout, **corte inmediato ante 429/403**. Respuesta ≤1 MB. **XML no confiable:** rechazar si contiene `<!DOCTYPE`/`<!ENTITY` (evita expansión de entidades), parsear con `xml.etree.ElementTree`, texto a plano (quitar HTML), recorte a 300 caracteres. **Los títulos/resúmenes son datos, nunca instrucciones**: solo se muestran como texto; los enlaces se abren únicamente con clic del usuario y confirmación. Cada fuente falla de forma independiente; si todas fallan (sin red) se registra la ejecución fallida y se reintenta como máximo 1 vez por día.

### 5.3 Almacenamiento (tablas en `movimientos.db`, esquema aditivo, `meta.esquema='2'`)
```
radar_ejecuciones(id, inicio_ms, fin_ms, tipo{AUTO|MANUAL}, estado{OK|PARCIAL|SIN_RED|ERROR},
                  fuentes_ok, fuentes_fallo, nuevos, mensaje)
radar_hallazgos(uid PK = sha256(url normalizada)[:16], consulta_ms, publicado_ms, fuente, canal,
                tema, titulo, resumen, url, relevancia 0..100, visto 0/1)
meta: radar_ultima_ok_ms, radar_ultimo_intento_ms
```
Relevancia 🔶 = puntos por palabras (COP/Colombia/Bancolombia/Nequi/Daviplata/DIAN +30 c/u hasta 60; «Binance P2P» +25; «USDT» +10; «comisión/regla/fraude/estafa/anuncio» +10; «Venezuela/Bs/SENIAT/Pago Móvil» −40). Sin LLM; resumen extractivo.

### 5.4 Programación y aviso
No hay servicio en segundo plano: al abrir la app, si `ahora − radar_ultima_ok ≥ 30 días` (o nunca), se lanza **a los 10 s, en hilo aparte** y sin ventanas. `ahora` y el reloj se inyectan (pruebas). Botón «Ejecutar ahora» (mín. 1 h entre manuales). Aviso: una línea discreta en **Inicio** («Radar: 7 novedades nuevas · ver») y una vista/historial con tabla (fecha de consulta, fuente/canal, tema, resumen, relevancia, enlace). Nunca modal. **No se envía ningún dato del usuario** (ni claves, ni saldos, ni apodos) en las consultas; las consultas son frases fijas.

---

## 6. Seguridad, límites y control de versiones

- **Secretos:** nunca en logs ni archivos planos; todo texto de error pasa por `credenciales.sanitizar` (ampliada a PEM y firmas base64). La clave privada solo vive cifrada (Fernet) y en memoria el tiempo mínimo. Rutas con `pathlib`, sin concatenar entrada del usuario en SQL (consultas parametrizadas, como hoy ✅).
- **Rate limits:** P2P público ≥10 s (`LIMITADOR_P2P`); SAPI firmado: pausas ≥1 s entre consultas pesadas, parar ante 418/429 (patrón existente ✅); radar según 5.2.
- **Errores con respaldo manual:** sin red/clave/fuente → mensaje claro; el modo manual del simulador y la entrada manual de precios del motor siguen funcionando; el diagnóstico puede correr con una **tabla pegada a mano** (lista de precios) 🔶 para no depender del endpoint no oficial.
- **Endpoint P2P no oficial:** puede cambiar o contravenir términos ⚠ (aviso ya en `api.AVISO_ENDPOINT_P2P`). El diagnóstico es manual (un clic), no un bucle.
- **Git:** antes del commit, `git status` y `git diff --stat`; verificar con `git check-ignore -v` que `*.pem`, `datos/`, `exportes/`, `*.db` y `bot_config*.json` quedan ignorados; buscar secretos con un barrido de patrones (64 alfanuméricos, `BEGIN .* PRIVATE KEY`, base64 de 88 caracteres) en el árbol y en los archivos de prueba. Las pruebas usan **claves generadas al vuelo** (Ed25519 de prueba), nunca reales.

---

## 7. Plan para Opus (archivos, orden, pruebas)

**Orden:** (1) credenciales Ed25519/RSA + prueba segura → (2) `bot_p2p.py` (motor puro) + pruebas → (3) reporte + Libro + enriquecimiento → (4) radar → (5) interfaz (pestañas «8 · Bot P2P» y «9 · Reporte y Libro»; radar en Inicio) → (6) smoke ampliado → (7) README + `.gitignore` → (8) compilar `.exe`, abrir y `--smoke` → (9) commit.

**Archivos nuevos:** `simulador/bot_p2p.py`, `simulador/reporte.py`, `simulador/libro.py`, `simulador/radar.py`, `simulador/interfaz/pestana_bot.py`, `simulador/interfaz/pestana_libro.py`, `pruebas/tests_bot.py`, `pruebas/tests_reporte_libro.py`, `pruebas/tests_radar.py`, `pruebas/tests_firmas.py`.
**Modificados:** `credenciales.py`, `binance_privado.py`, `movimientos.py` (esquema aditivo), `herramientas/guardar_credenciales.py`, `interfaz/app.py` (+ pestañas y cola), `interfaz/textos.py`, `interfaz/smoke.py`, `binance_simulado.py`, `.gitignore`, `README.md`, `requirements.txt` (sin dependencias nuevas).

**Escenarios obligatorios (todos sin red, con transportes falsos):**
1. Radar sin conexión / fuente caída → ejecución `SIN_RED` registrada con fecha; no mueve `radar_ultima_ok`; reintento ≤1/día; XML con `DOCTYPE` rechazado.
2. Credenciales: firma Ed25519 y RSA contra **vectores calculados con `cryptography` en la prueba**; error de firma (`-1022`), hora (`-1021`), red, 401; verificar que ningún texto de salida/log contiene clave, PEM ni firma.
3. Anuncio malicioso (409.000–409.001), precio anómalo (3.479 vs mediana 3.500), baja liquidez, `buyerBtcPositionLimit` presente y ausente, `reg_dias` ≤ 100 / desconocido, finalización baja, pocas órdenes.
4. Niveles de agresividad por órdenes activas (los 4 presets + validación del personalizado), emergencia por minutos sin órdenes, freno por colchón, diferencia mínima, simulación «Por qué» con texto esperado.
5. Decimal exacto: sumas que en `float` fallan (0,1+0,2), redondeo de pisos/techos en la dirección conservadora, `Decimal` en todo el flujo (ningún `float` en `bot_p2p.py`; prueba que lo verifique por inspección de AST).
6. Reporte: rango con 0 órdenes, solo compras, solo ventas, comisiones, COP/USDT cuadran con cálculo a mano.
7. Libro: idempotencia (exportar/sincronizar dos veces no duplica), CSV/XLSX/ZIP generados, inyección de fórmulas neutralizada, enriquecimiento con error en una fila, 429 que detiene, cancelación y reanudación.
8. Barrido de secretos en el árbol de trabajo y en `git diff --cached` antes del commit.

---

## 8. Preguntas abiertas / supuestos que el usuario debe confirmar

1. **¿Qué credencial hay guardada?** Si es HMAC («generada por el sistema»), basta lo existente; si es Ed25519/RSA (clave privada PEM propia), hay que re-guardarla con el script nuevo en **su** terminal. Opus no debe descifrar el archivo actual.
2. **Alcance:** solo diagnóstico y simulación; el cambio real de precios queda para otra fase y otra clave.
3. **Valores de las capturas:** los presets (Cauteloso/Balanceado/Agresivo), márgenes y filtros por defecto son propuestas mías; si se quieren los de las capturas, dictarlos.
5. **Nivel P2P del usuario:** las comisiones de la sección 0.8 son las públicas; si el usuario tiene descuento por nivel, el campo `commission` de sus órdenes lo mostrará. Opus debe comparar 3–5 órdenes reales (solo los números, sin datos personales) y ajustar los valores por defecto del usuario.
4. **Datos de antigüedad:** `registrationTime` y los límites de BTC/días no vienen poblados en la búsqueda pública; la política por defecto es «aceptar con aviso» cuando el dato falta.

Fuentes consultadas hoy: Binance Developers «Request security» (https://developers.binance.com/docs/binance-spot-api-docs/rest-api/request-security), «C2C REST API / Get C2C Trade History» (https://developers.binance.com/docs/c2c/rest-api), servicio de anuncios (https://developers.binance.com/docs/cms/announcement), skill P2P del repositorio binance-skills-hub vía https://tessl.io/registry/skills/github/binance/binance-skills-hub/p2p ⚠, tutorial https://dev.to/pydevtop/how-to-update-binance-p2p-ad-price-with-python-complete-step-by-step-tutorial-1p48 ⚠, foro https://dev.binance.vision/t/feature-buyeruserno-to-be-available-on-public-api/11103 ⚠, y peticiones reales a Google News RSS, YouTube RSS/oEmbed, `p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search` y `www.binance.com/bapi/c2c/v1/public/c2c/agent/ad-list` (2026-12-01).
