# Fase 2 (Opus) — Pestaña «7 · Mi cuenta y movimientos»

Diseño de la Fase 1 (investigación del proyecto y de la API de Binance). Este documento es el
brief de implementación: archivos, esquema, reglas de clasificación, seguridad, pruebas, .exe y commit.

## 0. Lo que ya existe y se reutiliza

| Pieza | Dónde | Cómo se usa |
|---|---|---|
| Credenciales cifradas (Fernet + Administrador de credenciales de Windows) | `simulador/credenciales.py` | `cargar_credenciales()` descifra en memoria al usarse; `Credenciales` enmascara `repr`, no se serializa. `sanitizar()` borra claves, firmas y cadenas de 64 alfanuméricos de cualquier texto. |
| Cliente firmado de solo lectura | `simulador/binance_privado.py` | `ClienteBinanceSoloLectura`: GET firmado HMAC-SHA256, verifica `apiRestrictions` y **rechaza** claves con retiro/trading/transferencia; re-sincroniza hora ante `-1021`; transporte inyectable (pruebas sin red). |
| Hilos sin bloquear Tk | `interfaz/app.py::_revisar_cola` + `pestana_mercado.py` | hilo `daemon` → `self._cola.put((tipo, datos))` → el hilo principal despacha cada 150 ms. |
| Estilo visual | `interfaz/comun.py` | paleta, `Tarjeta`, `Treeview`, `Accion.TButton`, `Seccion.TLabel`, `Subtitulo.TLabel`, `icono_ayuda`. |
| Exportación | `simulador/exportar.py` | CSV `;` + UTF-8 con BOM + coma decimal (Excel en español). |
| Prueba de punta a punta | `interfaz/smoke.py` (`python -m simulador --smoke`) | sin red ni diálogos; se le agrega un paso. |
| Pruebas | `pruebas/tests_*.py` (`python -m unittest -v`) | se agrega `pruebas/tests_movimientos.py`. |
| .exe | `herramientas/compilar_exe.ps1` (PyInstaller `--onefile --windowed`) | sale en `ejecutable\SimuladorUSDT.exe`. **`ejecutable/` está en `.gitignore`: el .exe NO se versiona**; se recompila y verifica, pero el commit lleva solo código. |

Entorno: Python 3.14, `cryptography` + `keyring` instalados; **`openpyxl` no está instalado** → el
XLSX se escribe con la biblioteca estándar (`zipfile` + XML mínimo), sin dependencias nuevas.

## 1. Endpoints de Binance (todos de lectura, permiso «Habilitar lectura»)

| Dato | Endpoint | Ventana / paginación | Peso | Campos que se usan |
|---|---|---|---|---|
| Permisos (antes de todo) | `GET /sapi/v1/account/apiRestrictions` | — | 1 | ya implementado |
| Saldos Spot | `GET /api/v3/account?omitZeroBalances=true` | — | 20 | `balances[].asset/free/locked` |
| Saldos Fondos (P2P/Pay) | `POST /sapi/v1/asset/get-funding-asset` | — | 1 | `asset, free, locked, freeze, withdrawing` |
| Depósitos cripto | `GET /sapi/v1/capital/deposit/hisrec` | `startTime`/`endTime` < 90 días; `limit` ≤ 1000, `offset` | 1 | `id, txId, coin, amount, network, status, insertTime, completeTime, transferType` |
| Retiros cripto | `GET /sapi/v1/capital/withdraw/history` | < 90 días; `limit` ≤ 1000, `offset` | 18000 UID (límite propio por segundo; máx. ~10 consultas/s) | `id, txId, coin, amount, transactionFee, network, status, applyTime, completeTime, transferType` |
| P2P (C2C) | `GET /sapi/v1/c2c/orderMatch/listUserOrderHistory` | `tradeType=BUY|SELL` (obligatorio); `startTimestamp`/`endTimestamp` ≤ 30 días; `page`, `rows` ≤ 100 | 1 | `orderNumber, tradeType, asset, fiat, amount, totalPrice, unitPrice, orderStatus, createTime, commission, takerCommission, advertisementRole, counterPartNickName` |
| Spot (operaciones) | `GET /api/v3/myTrades` | **por símbolo**; paginar con `fromId` (sin fechas) `limit` ≤ 1000 | 20 | `id, orderId, symbol, price, qty, quoteQty, commission, commissionAsset, time, isBuyer, isMaker` |
| Convert | `GET /sapi/v1/convert/tradeFlow` | `startTime`/`endTime` obligatorios ≤ 30 días; `limit` ≤ 1000 | 3000 UID | `orderId, orderStatus, fromAsset, fromAmount, toAsset, toAmount, ratio, createTime` |
| Binance Pay (envíos entre usuarios) | `GET /sapi/v1/pay/transactions` | `startTime`/`endTime`; `limit` ≤ 100 | 3000 UID | `transactionId, orderType, transactionTime, amount (con signo), currency, payerInfo, receiverInfo, fundsDetail` |
| Transferencias internas | `GET /sapi/v1/asset/transfer?type=…` | solo últimos 6 meses; `current`, `size` ≤ 100; un `type` por consulta (`MAIN_FUNDING`, `FUNDING_MAIN`) | 1 | `tranId, asset, amount, type, status, timestamp` |

Notas:

* **POST de lectura:** `get-funding-asset` es de solo lectura aunque sea POST (es donde vive el USDT
  de P2P). Se agrega un `_post_firmado` que **solo acepta rutas de una lista blanca**
  (`RUTAS_POST_LECTURA = {"/sapi/v1/asset/get-funding-asset"}`); cualquier otra ruta lanza
  `ValueError` antes de firmar. Igualmente `_get_firmado` pasa a validar contra `RUTAS_GET_LECTURA`.
* **Spot sin par COP:** en Spot no existe USDT/COP (el COP solo está en P2P). Los símbolos a
  consultar se deducen de los activos con saldo o con movimientos (`{activo}USDT`, `USDT{activo}`
  si existe en `exchangeInfo`, consulta pública ya cacheable) + una lista editable en la pestaña.
  Con `fromId` se recorre todo el historial de cada símbolo una vez y luego solo lo nuevo
  (cursor = último `id`).
* **Pesos y límites:** `/api/*` cuenta por IP (6000/min); `/sapi/*` por IP y por UID (180000/min).
  Convert y Pay pesan 3000 UID: se consultan con pausas. Se leen las cabeceras
  `X-MBX-USED-WEIGHT-1M`, `X-SAPI-USED-IP-WEIGHT-1M`, `X-SAPI-USED-UID-WEIGHT-1M` y `Retry-After`.
* **Estados finales:** depósito `1` (éxito) / `6` (acreditado, sin poder retirar aún) / `7` (error);
  retiro `6` completado, `1` cancelado, `3` rechazado, `5` falló (resto: en curso);
  P2P `COMPLETED`, `CANCELLED`, `CANCELLED_BY_SYSTEM` (resto: en curso, p. ej. `IN_APPEAL`);
  Convert `SUCCESS`/`FAIL`; transferencia `CONFIRMED`/`FAILED`. Solo los **completados** suman a los
  totales; cancelados/fallidos se guardan pero se marcan `cuenta_en_totales = 0`.

## 2. Reglas de dirección, comisión y neto

Convención única (todo en `Decimal`, guardado como texto):

* `monto_bruto` = monto de la operación como lo reporta Binance.
* `comision` + `moneda_comision` = lo que cobró Binance o la red.
* `monto_neto` = **efecto real en el saldo** del activo del movimiento:
  ENTRADA → `bruto − comisión`; SALIDA → `bruto + comisión` (si la comisión es del mismo activo;
  si es de otro, p. ej. BNB, el neto = bruto y la comisión queda aparte en su moneda).

| Fuente | Dirección | Categoría | Bruto | Comisión | Neto |
|---|---|---|---|---|---|
| Depósito | ENTRADA | `Depósito` (o `Depósito interno` si `transferType=1`) | `amount` | 0 (Binance no cobra depósitos) | `amount` |
| Retiro | SALIDA | `Retiro` (o `Retiro interno`) | `amount` (lo que llega al destino) | `transactionFee` en `coin` (red) | `amount + transactionFee` (lo debitado) ⚠ |
| P2P BUY | ENTRADA | `P2P Compra` | `amount` (USDT) | `commission` (+ `takerCommission` si viene ≠ 0) en `asset` | `amount − comisión` ⚠ |
| P2P SELL | SALIDA | `P2P Venta` | `amount` | ídem | `amount + comisión` ⚠ |
| Spot compra (`isBuyer`) | 2 piernas: ENTRADA base (`qty`) y SALIDA quote (`quoteQty`) | `Spot Compra` | qty / quoteQty | `commission` en `commissionAsset`, se pega a la pierna de ese activo (o a la de entrada si es BNB) | según convención |
| Spot venta | SALIDA base, ENTRADA quote | `Spot Venta` | ídem | ídem | ídem |
| Convert | SALIDA `fromAsset`, ENTRADA `toAsset` | `Convert` | from/to | 0, nota «implícita en la tasa» | = bruto |
| Pay | `amount > 0` ENTRADA, `< 0` SALIDA | `Pay recibido` / `Pay enviado` | `abs(amount)` | 0 | = bruto |
| Transferencia Spot↔Fondos | `INTERNO` | `Transferencia interna` | `amount` | 0 | = bruto; **no suma a totales** (si no, el USDT de P2P se contaría dos veces) |

⚠ = supuesto a confirmar con un registro real (si el usuario autoriza consultar su cuenta en la
Fase 2): que `amount` del retiro excluye la comisión y que `commission` de P2P no viene ya restada
de `amount`. Si la comprobación lo contradice, se ajusta solo la función de normalización de esa
fuente y su prueba.

Para P2P además se guarda la contrapartida en pesos: `precio = unitPrice`, `monto_contra = totalPrice`,
`moneda_contra = fiat` (COP), `par = "USDT/COP"`, `rol = advertisementRole` (MAKER/TAKER).

## 3. Almacenamiento local (SQLite, biblioteca estándar)

Ubicación: `%LOCALAPPDATA%\SimuladorUSDT\datos\movimientos.db` (junto a `secretos\`, **fuera del
proyecto y de OneDrive**; permisos restringidos con `credenciales.restringir_permisos`). Variable
opcional `SIMULADOR_DIR_DATOS` para moverla (las pruebas usan una carpeta temporal).
Respaldo: antes de cada sincronización `sqlite3.Connection.backup()` →
`datos\respaldos\movimientos_AAAAMMDD_HHMMSS.db`, se conservan los 5 más recientes.
Modo `journal_mode=WAL`; una conexión por hilo.

```sql
CREATE TABLE IF NOT EXISTS meta (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);  -- ('version_esquema', '1')

CREATE TABLE IF NOT EXISTS movimientos (
    uid               TEXT PRIMARY KEY,          -- clave idempotente, ver abajo
    fuente            TEXT NOT NULL CHECK (fuente IN
                        ('deposito','retiro','p2p','spot','convert','pay','transferencia')),
    id_ref            TEXT NOT NULL,             -- id de Binance (orderNumber, id, tranId, ...)
    fecha_ms          INTEGER NOT NULL,          -- UTC en milisegundos
    direccion         TEXT NOT NULL CHECK (direccion IN ('ENTRADA','SALIDA','INTERNO')),
    categoria         TEXT NOT NULL,             -- 'P2P Compra', 'Retiro', ...
    activo            TEXT NOT NULL,             -- 'USDT'
    par               TEXT,                      -- 'USDT/COP', 'BTCUSDT'
    monto_bruto       TEXT NOT NULL,             -- Decimal como texto
    comision          TEXT NOT NULL DEFAULT '0',
    moneda_comision   TEXT,
    monto_neto        TEXT NOT NULL,
    precio            TEXT,
    monto_contra      TEXT,
    moneda_contra     TEXT,
    contraparte       TEXT,                      -- apodo P2P / Pay (sin correos ni teléfonos)
    red               TEXT,                      -- 'TRX', 'BSC', ...
    txid              TEXT,
    rol               TEXT,                      -- 'MAKER' / 'TAKER'
    estado            TEXT NOT NULL,             -- estado de Binance tal cual
    estado_final      INTEGER NOT NULL CHECK (estado_final IN (0,1)),
    cuenta_en_totales INTEGER NOT NULL CHECK (cuenta_en_totales IN (0,1)),
    creado_ms         INTEGER NOT NULL,
    actualizado_ms    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mov_fecha     ON movimientos(fecha_ms);
CREATE INDEX IF NOT EXISTS ix_mov_dir_cat   ON movimientos(direccion, categoria);
CREATE INDEX IF NOT EXISTS ix_mov_activo    ON movimientos(activo);

CREATE TABLE IF NOT EXISTS cursores (
    fuente          TEXT PRIMARY KEY,            -- 'deposito', 'p2p:BUY', 'spot:BTCUSDT', 'transferencia:MAIN_FUNDING'
    hasta_ms        INTEGER,                     -- fin de la última ventana guardada
    ultimo_id       TEXT,                        -- para myTrades (fromId)
    actualizado_ms  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS saldos (
    billetera       TEXT NOT NULL CHECK (billetera IN ('SPOT','FONDOS')),
    activo          TEXT NOT NULL,
    libre           TEXT NOT NULL,
    bloqueado       TEXT NOT NULL,               -- Spot: locked; Fondos: locked + freeze + withdrawing
    actualizado_ms  INTEGER NOT NULL,
    PRIMARY KEY (billetera, activo)
);
```

`uid` (sin duplicados al re-sincronizar):

| Fuente | uid |
|---|---|
| depósito | `deposito:{id}` (si falta `id`: `deposito:{txId}:{coin}:{network}`) |
| retiro | `retiro:{id}` |
| P2P | `p2p:{orderNumber}` |
| Spot | `spot:{symbol}:{id}:base` y `spot:{symbol}:{id}:quote` |
| Convert | `convert:{orderId}:from` y `convert:{orderId}:to` |
| Pay | `pay:{transactionId}` |
| transferencia | `transferencia:{tranId}` |

Escritura: `INSERT … ON CONFLICT(uid) DO UPDATE SET estado=…, estado_final=…, cuenta_en_totales=…,
comision=…, monto_neto=…, actualizado_ms=… WHERE movimientos.estado IS NOT excluded.estado` (un
pendiente que pasa a completado se actualiza; repetir no crea filas). Cada ventana se guarda en una
transacción junto con su cursor: si la sincronización se corta, se reanuda desde la última ventana
completa.

Sincronización incremental: primera vez retrocede **12 meses** (configurable) ventana por ventana
(90 d depósitos/retiros, 30 d P2P/Convert, 30 d Pay, 6 meses máximo transferencias). Después,
desde `hasta_ms − 3 días` (solape para capturar cambios de estado de pendientes).

Fechas: se guardan en UTC; se muestran en hora de Colombia con `timezone(timedelta(hours=-5))`
(sin `zoneinfo`, que en Windows necesita el paquete `tzdata`).

## 4. Módulos y UI

Archivos nuevos:

* `simulador/movimientos.py` — `Movimiento` (dataclass), normalizadores puros por fuente
  (`normalizar_deposito(d) -> list[Movimiento]`, …), `BaseMovimientos` (abrir/migrar, `guardar`,
  `consultar(filtros)`, `totales(filtros)`, `respaldar`), `sincronizar(cliente, base, progreso,
  cancelar: threading.Event) -> ResultadoSync`, `exportar_csv`, `exportar_xlsx` (stdlib).
* `simulador/interfaz/pestana_cuenta.py` — `CuentaMixin._tab_cuenta()`:
  * arriba: tarjetas de saldo (USDT Spot libre/bloqueado, USDT Fondos libre/bloqueado, otros activos
    en una tabla pequeña), indicador de la clave (reutiliza el texto de `verificar_configuracion`),
    botones **«Sincronizar movimientos»** (`Accion.TButton`, se desactiva mientras corre) y
    «Cancelar», barra de progreso + texto de etapa;
  * filtros: Dirección (Todos/Entradas/Salidas/Internos), Tipo (categorías), Moneda, Desde/Hasta
    (`AAAA-MM-DD`), botón «Aplicar»;
  * `Treeview` con columnas Fecha, Dirección, Tipo, Activo/Par, Monto bruto, Comisión, Monto neto,
    Estado, ID (verde ENTRADA, rojo SALIDA, gris INTERNO/no final), barra de desplazamiento;
  * totales: Total entradas, Total salidas, Total comisiones (por moneda; si el filtro es «Todas»
    se muestra una línea por moneda, nunca se suman USDT con BTC) + equivalente en COP de P2P;
  * «Exportar CSV» y «Exportar XLSX» de lo filtrado.
  * Al abrir la app solo lee la base local (no hay red hasta que el usuario pulsa sincronizar).

Archivos modificados: `binance_privado.py` (listas blancas, `_post_firmado`, métodos
`saldos_spot`, `saldos_fondos`, `depositos`, `retiros`, `p2p`, `mis_trades`, `convert`, `pay`,
`transferencias`; transporte devuelve también cabeceras de peso/`Retry-After`), `interfaz/app.py`
(mixin, `_tab_cuenta()` antes de Ayuda, tipos `cuenta_progreso`/`cuenta_fin` en `_revisar_cola`),
`interfaz/smoke.py` (paso con transporte falso), `interfaz/textos.py` (ayudas),
`README.md` (sección nueva), `.gitignore`.

## 5. Seguridad y errores

* Nunca imprimir/registrar API Key, Secret, firma, query firmada ni clave maestra: todo mensaje
  pasa por `cr.sanitizar`; excepciones sin encadenar (`from None`); la base y los CSV/XLSX no
  guardan nada de la clave (prueba que lo verifica buscando los valores de prueba en los bytes).
* La sincronización **exige** `verificar_permisos()` OK (clave de solo lectura) antes de la primera
  consulta; si la clave tiene permisos peligrosos no se consulta nada.
* Contraparte: solo apodo; no se guardan correos/teléfonos de `payerInfo`/`receiverInfo`; de las
  direcciones de depósito/retiro no se guarda nada (el `txid` basta).
* Límites: pausa ≥ 0,25 s entre peticiones (≥ 1 s en Convert/Pay); si el peso usado pasa del 80 %
  se espera al minuto siguiente; `429` → se detiene, se guarda lo hecho, se informa cuánto esperar
  (`Retry-After`); `418` → se detiene y se avisa del bloqueo temporal; timeouts → 2 reintentos
  (1 s, 3 s) y luego se omite esa fuente con aviso, sin perder las demás.
* Sin conexión / clave inválida (`401`, `-2014`, `-2015`) / respuesta vacía: mensaje claro en la
  pestaña, la app sigue usable y los datos locales siguen visibles.
* Todo el trabajo de red y escritura en un hilo; la UI solo recibe mensajes por `self._cola`.
* `.gitignore` agrega: `*.db`, `*.db-journal`, `*.db-wal`, `*.db-shm`, `*.sqlite`, `*.sqlite3`,
  `datos/`, `exportes/`, `movimientos*.csv`, `movimientos*.xlsx`.

## 6. Pruebas (sin red)

`pruebas/tests_movimientos.py`:

1. Normalización de cada fuente con respuestas de ejemplo (dirección, categoría, bruto, comisión,
   neto con `Decimal`, comisión en BNB aparte, Convert de dos piernas, Pay con signo, transferencia
   INTERNO fuera de totales).
2. Idempotencia: sincronizar dos veces el mismo transporte falso → mismo número de filas; un
   pendiente que pasa a completado se actualiza.
3. Ventanas y paginación: rangos de 90/30 días, `page`/`offset`/`fromId`, cursores reanudan tras corte.
4. Errores: sin conexión, `401`, `-2015`, respuesta vacía, JSON inválido, `429` con `Retry-After`
   → `ResultadoSync` con mensaje sanitizado, sin excepción hacia la UI y sin perder lo guardado.
5. Clave con permiso de retiro → no se hace ninguna consulta de movimientos.
6. Secretos: ni la base, ni CSV/XLSX, ni los mensajes contienen key/secret de prueba; ruta POST
   fuera de la lista blanca se rechaza antes de firmar.
7. Totales y filtros (dirección, tipo, moneda, fechas en hora de Colombia).
8. XLSX abre como zip válido con `[Content_Types].xml` y la hoja con las filas esperadas.

Además: `python -m unittest -v` (todas), `python -m simulador --smoke`.

## 7. .exe y commit

1. `powershell -ExecutionPolicy Bypass -File herramientas\compilar_exe.ps1` (sqlite3 entra solo con
   PyInstaller).
2. Verificar el .exe: `Start-Process ejecutable\SimuladorUSDT.exe -ArgumentList --smoke -Wait
   -PassThru` → `ExitCode 0`; y abrirlo normal para ver la pestaña 7.
3. `git status`: confirmar que no aparecen `.db`, `.enc`, exportaciones ni `ejecutable/`.
   **El .exe está ignorado (`ejecutable/`)**: se informa y se versiona solo el código.
4. Commit (estilo del repo, en español), p. ej.:
   `Pestaña Mi cuenta y movimientos: saldos y movimientos de Binance (solo lectura) en SQLite local con comisiones`
