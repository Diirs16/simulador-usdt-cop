# Opus · Prompt 6 de 6 — Interfaz, smoke, README, `.exe` y commit

Eres Opus. Ejecuta esto **solo después** de los prompts 1 a 5. Lee `investigacion/investigacion_bot_p2p.md` (secciones 3.8, 3.10, 5.4, 6 y 7) y comprueba qué módulos existen realmente antes de empezar; si falta alguno, dilo y detente.

**Reglas comunes:** solo lectura; sin red en las pruebas; ningún secreto ni dato personal en logs/commits; si algo no cuadra con el código real, dilo en vez de adaptarlo en silencio.

## Qué hacer
1. **Interfaz (tkinter, mixins por pestaña, patrón de `pestana_cuenta.py`; red solo en hilos con `self._cola`):**
   - Pestaña «8 · Bot P2P»: configuración (modo Venta/Compra, método de pago, monto objetivo y rango, referencia, márgenes, diferencia mínima, agresividad con Nivel 1/2/3, emergencia, frecuencia Fijo/Humano, filtros de contraparte y de anuncios maliciosos), botón «Diagnosticar ahora» (respeta ≥10 s), tabla filtrada con posición simulada, descartes con motivo, bloque «Por qué», semáforo de salud y agenda proyectada. Aviso permanente: «Modo simulación: no cambia anuncios en Binance». Entrada manual de lista de precios como respaldo. Botón «Probar credenciales» (prompt 1) y panel «Comisiones vigentes» con maker y taker (prompt 3).
   - Pestaña «9 · Reporte y Libro»: rango de fechas, tarjetas del reporte, tabla del Libro, enriquecimiento con progreso/cancelar, exportar CSV/XLSX/ZIP.
   - Inicio: líneas discretas de Radar (prompt 5) y de cambios de comisión (prompt 3); nunca modales.
   - `textos.py`: ayudas «?» en lenguaje sencillo para cada parámetro.
2. **`--smoke` ampliado** y `binance_simulado.py` con anuncios P2P de ejemplo (incluidos los casos trampa), historial con comisiones maker/taker, respuesta de comisiones y feeds falsos; sin red.
3. **README:** documenta las pestañas nuevas, el vigilante de comisiones (con el enlace y el endpoint), el radar, credenciales Ed25519/RSA, y corrige los defaults de comisión citando la fuente y fecha (2026-12-01).
4. **Verificación:** `python -m unittest -v` y `python -m simulador --smoke` en verde; barrido de secretos en el árbol (patrones: 64 alfanuméricos, `BEGIN .* PRIVATE KEY`, base64 de 88 y 344 caracteres, `signature=`) sobre archivos de trabajo y de prueba.
5. **`.exe`:** `powershell -ExecutionPolicy Bypass -File herramientas\compilar_exe.ps1`; abre `ejecutable\SimuladorUSDT.exe` y confirma que arranca sin errores y que `cryptography`/`keyring` siguen empaquetados (el exe pesaba 19 MB). Recuerda: `ejecutable/` **no se versiona** (se distribuye en Releases).
6. **Git:** `git status`, `git diff --stat`, `git check-ignore -v` sobre `*.pem`, `datos/`, `exportes/`, `*.db`, `bot_config.json`; revisa `git diff --cached` en busca de secretos; commit en español con mensaje descriptivo.

## Entrega
Resumen de archivos creados/modificados, resultado de pruebas y smoke (conteos), estado del `.exe` (ruta, tamaño, si abrió) y **hash + mensaje del commit**.
