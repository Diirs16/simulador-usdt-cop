NOTA: este archivo es la versión general (todo en uno). Para trabajar por etapas usa los 6 prompts `opus_1_…` a `opus_6_…` de esta misma carpeta, en ese orden.

Eres Opus. Implementa la Fase 2 del asistente de precios P2P USDT/COP en este proyecto (Python 3.14, tkinter, `unittest`, solo biblioteca estándar más `cryptography` y `keyring`).

Lee PRIMERO, completo, `investigacion/investigacion_bot_p2p.md` (diseño de Sonnet, 2026-12-01). Es la especificación: no re-investigues lo ya verificado (✅) y no conviertas lo marcado ⚠ en hecho; donde el informe dice «probar con 1 registro» o «imprimir solo las claves», hazlo así.

Reglas no negociables
- Todo lo nuevo en `Decimal` (ningún `float` en `bot_p2p.py`, con prueba AST). Redondeo conservador en pisos/techos.
- Solo lectura: no agregues ninguna ruta de escritura a `RUTAS_GET_LECTURA`/`RUTAS_POST_LECTURA`. El «bot» es diagnóstico y simulación (`EjecutorSimulado`); nada cambia anuncios en Binance.
- Secretos: nunca en logs, mensajes, archivos planos ni commits. No descifres ni imprimas las credenciales guardadas del usuario; las pruebas usan claves generadas al vuelo. Amplía `sanitizar` a bloques PEM y firmas base64.
- Sin red en las pruebas (transportes falsos). Consultas P2P ≥10 s (`LIMITADOR_P2P`).
- Conserva compatibilidad: blob de credenciales v1 (HMAC) sigue funcionando; esquema SQLite solo aditivo.

Comisiones (sección 0.8 del informe, verificadas en la página oficial): USDT/COP en Sección P2P = maker 0,25 % por lado; taker 0,07 USDT FIJOS por orden. Reconcilia con esto los valores por defecto del README y de la pestaña Maker (hoy 0,4 % y «P2P sin comisión»), sin romper las pruebas del motor (actualiza solo las que dependan de esos valores y explícalo).

Orden: (1) credenciales Ed25519/RSA + «Probar credenciales» → (2) `simulador/bot_p2p.py` + `pruebas/tests_bot.py` → (3) reporte + Libro + enriquecimiento (`reporte.py`, `libro.py`) → (4) `radar.py` → (5) pestañas «8 · Bot P2P» y «9 · Reporte y Libro» y aviso del radar en Inicio → (6) ampliar `--smoke` y `binance_simulado.py` → (7) README y `.gitignore` (+ `*.pem`, `*.p8`, `*.pfx`, `*.der`, `*ed25519*`, `*_rsa*`, `bot_config*.json`) → (8) `python -m unittest -v` y `python -m simulador --smoke` en verde → (9) `herramientas/compilar_exe.ps1`, abrir el `.exe` y confirmar que arranca → (10) `git status`, `git diff --stat`, `git check-ignore -v`, barrido de secretos, commit con mensaje en español.

Los escenarios de prueba obligatorios están en la sección 7 del informe. Al terminar entrega: archivos creados/modificados, resultados de las pruebas (conteo y fallos), estado del `.exe` (ruta y tamaño; recuerda que `ejecutable/` no se versiona) y hash + mensaje del commit. Si algo del informe no se puede cumplir o resulta distinto en el código real, dilo en lugar de adaptarlo en silencio.
