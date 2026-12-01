# Opus · Prompt 2 de 6 — Motor de posicionamiento P2P (diagnóstico y simulación)

Eres Opus. Proyecto: simulador USDT/COP (Python 3.14, tkinter, `unittest`). Lee primero `investigacion/investigacion_bot_p2p.md` (secciones 0, 3 y 6); es la especificación. Lo marcado ✅ está verificado; lo ⚠ no lo conviertas en hecho.

**Reglas comunes:** solo lectura, **ninguna escritura a Binance** (el «bot» es diagnóstico y simulación); todo en `Decimal` (ningún `float` en el módulo, salvo el jitter aleatorio del modo Humano; con prueba AST); sin red en las pruebas; consultas P2P ≥10 s (`api.LIMITADOR_P2P`); ningún secreto en logs/commits; si algo no cuadra con el código real, dilo.

## Objetivo
`simulador/bot_p2p.py`: módulo puro (sin tkinter ni red) que, dado un conjunto de anuncios del mercado y una configuración, calcula el precio recomendado, la posición simulada, los anuncios descartados con su motivo y el bloque «Por qué».

## Qué hacer
1. **Modelos:** `AnuncioMercado`, `ConfigBot`, `Decision`, `Motivo` (sección 3.2). Parser P2P propio con `Decimal(str(valor))` desde la respuesta de `api.py` (no uses `api.parsear_anuncio`, que usa float); campos: `adv.price`, `minSingleTransAmount`, `dynamicMaxSingleTransAmount`, `tradableQuantity`, `buyerBtcPositionLimit`, `buyerRegDaysLimit`, `advertiser.monthOrderCount`, `monthFinishRate`, `registrationTime` (cualquiera puede ser `None`). Persistencia de `ConfigBot` en `%LOCALAPPDATA%\SimuladorUSDT\datos\bot_config.json` con validación estricta (inválido → defaults + aviso). Sin secretos.
2. **Lados (trampa):** modo Venta compite contra `adv.tradeType=="SELL"` (petición `BUY`), y viceversa; usa `api.LADOS_P2P`. Venta: mejor = precio más bajo; Compra: más alto.
3. **Filtros en este orden, con código y texto de motivo:** `FORMATO`, `PRECIO_ANOMALO` (|p−mediana|/mediana > 0,50 %), `RANGO_ESTRECHO` (`max ≤ min×1,10` o `max−min < 50.000` COP), `FUERA_DE_RANGO` (no admite mi monto o no cruza mi `[min,max]`), `LIQUIDEZ` (< 100 USDT), `CONTRAPARTE` (finalización, órdenes del mes, antigüedad > 100 días; `reg_dias=None` → política `ACEPTAR_CON_AVISO` por defecto o `DESCARTAR`), `HOLDING_BTC`/`ANTIGUEDAD_EXIGIDA` (solo si el campo no es `None`). Valores por defecto = propuestas editables.
4. **Comisión (sección 0.8, verificada):** `rol` MAKER por defecto; maker 0,25 % por lado; taker 0,07 USDT fijos por orden (se convierte a % con el monto). Lee las tarifas de un objeto `TarifasP2P` inyectable (lo entrega el prompt 3); si no hay, usa las constantes de respaldo fechadas.
5. **Piso/techo, margen mínimo, margen de protección, diferencia mínima, ventaja** (sección 3.4): redondeo conservador (pisos `ROUND_CEILING`, techos `ROUND_FLOOR`), precios a 2 decimales.
6. **Agresividad por órdenes activas** (3.5): presets Cauteloso/Balanceado/Agresivo y Personalizado (Nivel 1/2/3, validando a₁<a₂<a₃ y posiciones no decrecientes). Las órdenes activas salen de la entrada del usuario o de P2P no finales (`estado_final=0`) en `movimientos.db`. Ceder escalón = subir la posición objetivo; nunca forzar #1 con órdenes acumuladas.
7. **Emergencia/freno** (3.6): minutos sin órdenes (de la última P2P en la base o manual), margen insuficiente; acciones `MANTENER_PRECIO` (defecto), `SUBIR_AL_PISO`, `PAUSAR`.
8. **Frecuencia Fijo/Humano** (3.7): solo proyección de agenda con `random.Random` inyectable; **sin bucle ni escritura**. Intervalo mínimo 60 s por defecto; nunca consultar más rápido que el limitador.
9. **Diagnóstico y «Por qué»** (3.8): precio calculado, posición simulada, tabla filtrada, descartes por código, tier, margen, freno/emergencia, distancia contra el lado opuesto (spread de ida y vuelta). Estado de salud en tabla `bot_estado` (errores consecutivos, última consulta ok, última decisión, frecuencia efectiva, freno) con semáforo verde/ámbar/rojo. Interfaz `EjecutorAjustes` con **una sola implementación**, `EjecutorSimulado` (registra en `bot_decisiones`, no toca Binance).
10. Modo manual: el diagnóstico acepta una **lista de precios pegada a mano** cuando el endpoint falle.

## Pruebas (`pruebas/tests_bot.py`, sin red)
Anuncio 409.000–409.001 (rango estrecho); 3.479 contra mediana ≈3.500 (precio anómalo); baja liquidez; `buyerBtcPositionLimit` presente y ausente; `reg_dias` ≤100, desconocido y política; finalización baja y pocas órdenes; los 4 presets con 0/1/3/5 órdenes activas y validación del personalizado; emergencia por minutos y por margen; freno por colchón; diferencia mínima; texto del «Por qué» esperado; `Decimal` exacto (0,1+0,2, redondeos conservadores); AST sin `float`; lados invertidos; ninguna ruta de escritura en la lista blanca (`test_ninguna_ruta_de_escritura_en_lista_blanca`).

## Entrega
Archivos creados/modificados, resultado de `python -m unittest -v` y supuestos que cambiaste. No hagas commit.
