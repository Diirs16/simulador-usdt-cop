# Opus · Prompt 3 de 6 — Vigilante de comisiones P2P (enlace guardado y revisado con frecuencia)

Eres Opus. Proyecto: simulador USDT/COP (Python 3.14, tkinter, `unittest`, solo biblioteca estándar). Lee primero `investigacion/investigacion_bot_p2p.md`, secciones 0.8 y **3.10** (es la especificación) y la memoria `comisiones-p2p-binance-cop`.

**Reglas comunes:** solo lectura; `Decimal` para tarifas (llegan como cadenas, p. ej. `"0.0025"`); sin red en las pruebas; ningún dato del usuario en las peticiones; si algo no cuadra con el código real, dilo.

## Contexto verificado (2026-12-01)
- Enlace a vigilar: `https://www.binance.com/es/fee/p2pFeeRate` (Fiat COP, Zona «Sección P2P»).
- Fuente de datos estable (probada sin cookies, HTTP 200): `POST https://www.binance.com/bapi/c2c/v1/friendly/c2c/commission-rate/overview`, cabeceras `Content-Type: application/json` y `User-Agent` genérico, cuerpo `{"fiat":"COP"}`. Respuesta: `data.userLevel`, `data.userDiscountOffRateMaker/Taker`, `data.assetRetList[].asset` y `.items[]` con `area` (`p2pZone` = Sección P2P, `express`), `makerBuyCommissionRate`, `makerSellCommissionRate`, `takerBuyCommissionRate`, `takerSellCommissionRate`, `takerMinBuyFee`, `takerMinSellFee`, `takerTierFeePricing`.
- Valores hoy para USDT/COP en `p2pZone`: maker 0,0025 / 0,0025; taker 0 / 0 con mínimo fijo 0,07 USDT; en `express`: taker 0,002. Nivel 0 sin sesión.
- El usuario **aún no es comerciante verificado**: guardar siempre **ambas** tarifas (maker y taker). Endpoint interno no oficial ⚠ (puede cambiar o bloquearse).

## Qué hacer
1. `simulador/comisiones.py` (puro + transporte inyectable): `consultar_tarifas(transporte, timeout=8)` → `SnapshotTarifas` normalizado (`Decimal`; todos los activos y ambas zonas); `TarifasP2P` (vista USDT/COP de una zona) con `maker_compra/venta`, `taker_compra/venta`, `taker_fija_compra/venta_usdt`, `nivel`, `fecha`. Si faltan campos esperados o cambia la estructura → error «formato de la fuente cambió» (nunca «sin cambios»).
2. **Detección de cambios:** hash SHA-256 del snapshot canónico (claves ordenadas); si cambia, diff campo a campo `(activo, area, campo, anterior, nuevo)`. Resalta los cambios de USDT y de la zona `p2pZone`.
3. **Almacenamiento** (tablas aditivas en `movimientos.db`, `meta.esquema='2'`): `comisiones_snapshots(id, consulta_ms, hash, contenido_json)`, `comisiones_cambios(id, detectado_ms, activo, area, campo, anterior, nuevo, visto)`, y en `meta`: `comisiones_ultima_ok_ms`, `comisiones_proxima_ms`.
4. **Frecuencia:** al abrir la app (a los 5 s, hilo aparte) y cada 6 h mientras esté abierta (configurable 1–24 h, piso duro 15 min, jitter ±10 %); botón «Revisar ahora» (mín. 5 min entre manuales). Una petición por revisión. Sin red → intento fallido registrado y espera doble (máx. 24 h); 429/403 → parar 24 h; JSON inválido → «formato cambió». Reloj y transporte inyectables.
5. **Aviso:** banda discreta en Inicio + texto en la barra de estado + marca en la pestaña; **nunca modal**: «Cambió la comisión de USDT: taker 0,07 → 0,10 USDT». Botón «Actualizar valores por defecto» **con confirmación**; jamás cambia parámetros del usuario en silencio. Panel «Comisiones vigentes» con maker y taker, fecha de la última revisión, nivel, y enlace a la página (se abre solo con clic y confirmación).
6. **Integración:** `TarifasP2P` alimenta los defaults del motor del prompt 2 y de la pestaña Maker. Reconcilia los defaults actuales (README dice «P2P sin comisión»; Maker usa 0,4 %) con los valores verificados (maker 0,25 % por lado; taker 0,07 USDT fijos), citando la fuente y la fecha; actualiza solo las pruebas que dependan de esos defaults y explícalo.
7. **Descuento propio:** si el campo `commission` de órdenes P2P reales en `movimientos.db` difiere de la tarifa pública, mostrar «su comisión observada» (solo números) y permitir fijar tarifas propias.

## Pruebas (`pruebas/tests_comisiones.py`, sin red)
Parseo con la respuesta real de ejemplo (usa un fixture con los valores de arriba); sin cambios → no hay diff; USDT taker 0,07→0,10 → diff y aviso; maker 0,25→0,20; estructura distinta → «formato cambió»; sin red → intento fallido y próxima revisión doble; 429 → 24 h; hash estable independiente del orden de claves; reloj inyectado dispara la revisión a las 6 h y no antes; piso de 15 min; ningún dato del usuario en la petición; ningún `float`.

## Entrega
Archivos creados/modificados, resultado de `python -m unittest -v` y qué defaults reconciliaste. No hagas commit.
