# Opus · Prompt 1 de 6 — Credenciales Ed25519/RSA y «Probar credenciales»

Eres Opus. Proyecto: simulador USDT/COP (Python 3.14, tkinter, `unittest`; solo biblioteca estándar + `cryptography` + `keyring`). Lee primero `investigacion/investigacion_bot_p2p.md` (secciones 0, 2 y 6); es la especificación. No re-investigues lo marcado ✅; lo marcado ⚠ confírmalo con una prueba, no lo des por hecho.

**Reglas comunes:** solo lectura (no agregues rutas de escritura a `RUTAS_GET_LECTURA`/`RUTAS_POST_LECTURA`); nunca descifres, imprimas ni registres las credenciales guardadas del usuario; las pruebas usan claves generadas al vuelo; ningún secreto en logs, mensajes, archivos planos ni commits; pruebas sin red (transportes falsos); esquema SQLite solo aditivo; si algo del informe no cuadra con el código real, dilo en vez de adaptarlo en silencio.

## Objetivo
Que el cliente de Binance firme con **Ed25519 y RSA** (además de HMAC) y que exista un botón/función segura «Probar credenciales».

## Qué hacer
1. `simulador/credenciales.py`: blob Fernet versión `SIMULADOR-BINANCE-v2` con campo `tipo` ∈ {`hmac`,`ed25519`,`rsa`}; para ed25519/rsa guarda `api_key` + `clave_privada_pem` (sin `api_secret`). **Sigue leyendo el formato v1 (HMAC)**. `Credenciales` sigue inmutable, enmascarada, no serializable; el PEM solo accesible por una propiedad interna. Amplía `sanitizar` y `FiltroSecretos` a: bloques `-----BEGIN … PRIVATE KEY-----…-----END …-----`, firmas base64 (Ed25519 = 88 caracteres con `=`, RSA-2048 = 344) y secuencias percent-encoded de firma.
2. `simulador/binance_privado.py`: `firmar(cred, query)` según tipo. HMAC: hex (igual que hoy). **Ed25519:** `Ed25519PrivateKey.sign(payload)` («puro», sin pre-hash), salida base64 y **percent-encode** (`urllib.parse.quote(b64, safe="")`). **RSA:** PKCS#8, RSASSA-PKCS1-v1_5 con SHA-256, base64 + percent-encode. Lista blanca de rutas y `interpretar_permisos` **no cambian**. El doc oficial es ambiguo con Ed25519 (un ejemplo usa `-sha256`): implementa puro y confírmalo con una prueba que verifique la firma con la clave pública (`public_key.verify`).
3. `herramientas/guardar_credenciales.py`: flags `--tipo {hmac,ed25519,rsa}` y `--pem RUTA` (clave privada PEM; valida que cargue, admite PEM cifrado pidiendo la contraseña con `getpass`, **nunca imprime nada del PEM**, recomienda borrar o mover fuera de OneDrive el PEM original). HMAC conserva el flujo actual.
4. «Probar credenciales» (función en `binance_privado.py` + botón en la pestaña 2): pasos de solo lectura en hilo aparte: descifrar en memoria → `GET /api/v3/time` (desfase) → `apiRestrictions` (solo lectura / IP) → `GET /api/v3/account` con `omitZeroBalances`. Resultado: tipo de clave, `****1234`, ✓/✗ por paso, desfase en ms, causa legible (`-1022` firma, `-1021` hora, `-2015`, 401, 429/418). No muestra ni registra firma, query firmada, PEM ni respuesta completa.
5. `.gitignore`: añade `*.pem`, `*.p8`, `*.pfx`, `*.der`, `*ed25519*`, `*_rsa*`, `bot_config*.json`.

## Pruebas (`pruebas/tests_firmas.py`, ampliar `tests_credenciales.py`)
Firma Ed25519 y RSA verificadas con la clave pública; v1 sigue cargando; error de firma (-1022), de hora (-1021, con resync), 401, red, 429/418; que ningún texto de salida/log/traza contenga clave, PEM ni firma (incluye `repr`, `str`, `format`, `pickle`, `copy`); PEM cifrado con contraseña errónea; `guardar_credenciales.py` con terminal falsa.

## Entrega
Archivos tocados, resultado de `python -m unittest -v` (conteo y fallos), y confirmación de que no se imprimió ningún secreto. No hagas commit (lo hace el prompt 6).
