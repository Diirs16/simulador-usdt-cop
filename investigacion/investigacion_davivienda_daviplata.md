# Operar USDT/COP en Binance P2P con Davivienda + Daviplata (Colombia)

Fecha de consulta: 2026-11-29. UVT 2026 = $52.374 (verificado también en la página oficial de Daviplata).

> **Aviso:** informe educativo. No es asesoría financiera ni tributaria. Confirme todo en la app/tarifario de Davivienda y Daviplata y con la DIAN antes de operar.

**Etiquetas:** VERIFICADO (fuente oficial leída directamente) · FUENTE SECUNDARIA (prensa/blog) · ESTIMACIÓN (cálculo o inferencia propia) · NO VERIFICADO.

**Limitaciones (leer primero)**
- La tabla oficial de Daviplata se leyó como texto aplanado; las columnas (mín./máx. por operación, por día, por mes) se mapearon con cuidado pero conviene confirmarlas a simple vista en la página.
- El PDF oficial de Davivienda mezcla varias tablas por plan de cuenta y fechas de vigencia distintas (secciones con "última modificación 01/06/2023", otras con vigencia de oct./nov. de 2026). Los importes en pesos no se pueden asignar con seguridad a cada plan; por eso no se usan para el simulador.
- Los precios de Binance son una sola observación puntual (2026-11-29, ~13:11 hora local del equipo) en un endpoint público no documentado oficialmente.
- Un borrador anterior de este archivo (hecho sin acceso a fuentes oficiales ni a Binance) se reemplazó; contenía datos que las fuentes oficiales contradicen (p. ej. "4 retiros gratis y luego $2.000 + IVA").

---

## 1. Costos para el usuario

Fuentes oficiales: [Daviplata – Tarifas y límites](https://www.daviplata.com/tarifas-y-limites) (página con "última modificación 22/06/2026") y [Tarifario Davivienda](https://www.davivienda.com/documents/d/guest/tarifas-davivienda-vigentes-desde-marzo-2026) (PDF).

| Operación | Costo para el usuario | Etiqueta |
|---|---|---|
| Davivienda → Daviplata (desde davivienda.com y Banca Móvil) | $0 ilimitadas, mín. $1 | VERIFICADO (Daviplata) |
| Daviplata → Davivienda | Sin cobro mostrado; la FAQ de Daviplata dice "envía y recibe plata gratis". No hay fila propia | VERIFICADO (parcial, sin fila específica) |
| Daviplata → otros bancos, transferencia a cuenta ("productos de otro Banco") | $0; la lectura de columnas indica mín. $10.000 y máx. $3.000.000 por operación (confirmar) | VERIFICADO (lectura de tabla aplanada) |
| Daviplata → otros bancos vía Transfiya | $0; 15 transacciones permitidas; mín. $1, máx. $5.000.000 por operación | VERIFICADO |
| Daviplata → otros bancos vía llaves Bre-B | $0; ilimitadas; mín. $1, máx. $3.000.000 por operación | VERIFICADO |
| Daviplata: recibir de otros bancos por PSE ("Meter plata") | $0; mín. $1.000, máx. $5.000.000 | VERIFICADO |
| Daviplata: recibir QR de Perfil Negocio | $0; mín. $1.000, máx. $1.250.000 | VERIFICADO |
| Daviplata: retiro en cajero/centros de recaudo | $0, ilimitados; mín. $20.000, máx. $2.000.000/op., $8.000.000/día | VERIFICADO |
| Daviplata: retiro en corresponsal Davivienda | $0, ilimitados; mín. $10.000, máx. $1.000.000/op., $8.000.000/día | VERIFICADO |
| Daviplata: recarga de celular | $0; mín. $1.000, máx. $100.000 | VERIFICADO |
| Daviplata: depósitos en oficinas/corresponsales/cajeros | "gratis" según la FAQ | VERIFICADO (FAQ) |
| Daviplata: mantenimiento de plataforma | Hasta $7.357 + IVA en junio y diciembre; no se cobra si hubo transacciones en los últimos 12 meses | VERIFICADO (leído por subagente en la página oficial) |
| Daviplata: aumento de topes | $15.000 IVA incl., una vez (se exonera en campañas) | VERIFICADO (leído por subagente) |
| Davivienda → otros bancos por ACH | **El costo depende del plan de la cuenta**: el PDF oficial muestra planes con ACH enviadas con costo, un plan con "3 transferencias ACH" incluidas y una cuenta con ACH "sin costo". El importe exacto no se pudo asignar a un plan | NO VERIFICADO (importe). Referencias de otros bancos, no de Davivienda: BBVA $6.800 + IVA ([BBVA](https://www.bbva.com.co/personas/informacion-practica/tasas-y-tarifas1.html)), Bancolombia $7.090 sin IVA ([Portafolio](https://www.portafolio.co/economia/finanzas/cual-es-la-comision-por-una-transferencia-bancaria-en-bancolombia-586770)) |
| Davivienda → otros bancos por Bre-B | Hay límites propios en el PDF; el precio para personas no se pudo extraer. Prensa: el costo de $6/tx (a partir del 3.er año del sistema) lo asumen las entidades, no el usuario | NO VERIFICADO (Davivienda); FUENTE SECUNDARIA ([Noticias Caracol](https://www.noticiascaracol.com/economia/informan-a-usuarios-de-bancolombia-y-davivienda-lo-que-costaran-transferencias-inmediatas-con-bre-b-so35)) |
| Davivienda → otros bancos por PSE | No se encontró tarifa para personas | NO VERIFICADO |
| Davivienda: recibir transferencias ACH | Fila del PDF sin importe legible | NO VERIFICADO |
| Davivienda: retiros y recargas de celular | El PDF lista retiros en cajeros propios/otras redes (con importes del orden de $3.300–$6.000 sin IVA según la fila, plan no determinado) y cuenta las recargas dentro de "pago de servicios públicos" | NO VERIFICADO (mapeo a plan incierto) |
| Davivienda: "depósito o consignación a Daviplata propio" | $3.300 en una fila del PDF; parece una consignación por ventanilla, no la transferencia digital (que sí es $0) | ESTIMACIÓN (interpretación) |

**Qué cobra quién:** lo anterior es lo que cobra Davivienda/Daviplata a su cliente. El banco que recibe normalmente no cobra al receptor por una transferencia entrante, pero no se verificó banco por banco: NO VERIFICADO. El IVA (19 %) se suma en los cobros que el tarifario expresa "sin IVA".

Nota sobre Transfiya/Bre-B: la página oficial de Daviplata aún lista ambos servicios; una nota de prensa indica que Transfiya fue reemplazado por Bre-B en un cambio de octubre, sin fecha clara (FUENTE SECUNDARIA, contradictoria). Prefiera Bre-B si la contraparte tiene llave.

## 2. Límites de Daviplata (depósito de bajo monto) vs. cuenta Davivienda

| Límite | Daviplata | Etiqueta |
|---|---|---|
| Valor máximo por mes para administrar (saldo, débitos y créditos) | $11.024.727 = 210,50 UVT | VERIFICADO ([Daviplata](https://www.daviplata.com/tarifas-y-limites)) |
| Saldo máximo separado | No figura una fila de saldo distinto; la página agrupa "Saldo, Débitos y Créditos" bajo el mismo tope | VERIFICADO (ausencia en la página) |
| Tope legal del producto | Saldo y débitos mensuales ≤ 8 SMMLV (Decreto 222 de 2020, art. 2.1.15.1.2, citado por la DIAN). Daviplata aplica un tope operativo menor (210,5 UVT) | VERIFICADO ([DIAN Concepto 3242/2024](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_3242_2024.htm)) |
| Tope diario | Mayoría de operaciones: $11.024.727/día; retiros en efectivo $8.000.000/día | VERIFICADO (lectura de tabla) |
| N.º de operaciones | Mayoría "ilimitadas"; Transfiya 15; QR 15 diarias (FAQ); compras PSE 99 | VERIFICADO |
| Ver el estado de topes | App: Perfil > Preferencias > Topes | VERIFICADO (FAQ) |
| Alta rotación | **No hay regla pública de umbrales ni bloqueos automáticos** en las páginas oficiales. Canal de atención: botón "¿Necesitas ayuda?" de la app, 24/7. La página advierte que no llaman para devolver IVA ni 4x1000 | VERIFICADO (ausencia de regla); mecanismos de bloqueo: NO VERIFICADO |

**Cuenta Davivienda de ahorros (límites del PDF oficial):**
- ACH a otras entidades: $5.000.000 diarios por app y $10.000.000 por web; acumulado diario ≤ $30.000.000. VERIFICADO (el PDF muestra montos por canal; leer con la advertencia de tablas mezcladas).
- Transferencias entre cuentas Davivienda: $50.000.000 por canal, acumulado diario ≤ $30.000.000 (según la nota del PDF). VERIFICADO (idem).
- Máximo 20 transacciones diarias por cuenta y por canal (nota *** del PDF). VERIFICADO.
- Existen límites diarios para Bre-B por app; el valor no se pudo extraer. NO VERIFICADO.
- No se halló un tope mensual de débitos equivalente al de Daviplata en una cuenta de ahorros normal. NO VERIFICADO (ausencia).

Comparación: Daviplata permite hasta $11 M/mes de movimiento; una cuenta Davivienda no tiene ese tope mensual en lo leído, pero sí topes diarios por canal. Un depósito de bajo monto puede "romper topes" convirtiéndose en cuenta de ahorros (FUENTE SECUNDARIA: [La FM](https://www.lafm.com.co/economia/nequi-daviplata-nuevos-topes-4x1000-2026-390551)).

## 3. Impuesto 4x1000 (GMF)

**Norma (texto del Estatuto Tributario leído en [Función Pública](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=6533)):**
- **Art. 879 num. 1:** exentos los *retiros* de cuentas de ahorro, depósitos electrónicos o tarjetas prepago que no excedan **350 UVT al mes** (350 × 52.374 = $18.330.900, ESTIMACIÓN aritmética); el titular debe indicar a la entidad que esa es la única cuenta beneficiada: **una por titular, entre todas las entidades**. VERIFICADO.
- **Art. 879 num. 25 y 27 + parágrafo 4:** retiros de depósitos electrónicos/cuentas de ahorro de trámite simplificado exentos; para persona natural de único titular, **hasta 65 UVT al mes** (65 × 52.374 = $3.404.310). El parágrafo aclara que usar el num. 1 con un depósito electrónico no excluye el beneficio de los num. 25 y 27. VERIFICADO.
- **Art. 881-1 (Ley 2277/2022, art. 65):** las entidades deben adoptar un sistema que aplique los 350 UVT sin marcar cuenta, en un plazo transitorio de 2 años desde la entrada en vigencia de la ley; mientras no exista, rige el num. 1. VERIFICADO (texto). Si Davivienda ya lo implementó: NO VERIFICADO.
- **DIAN, [Concepto 3242/2024](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_3242_2024.htm):** el depósito de bajo monto no es "depósito electrónico" del num. 1; el art. 881-1 no le aplica; su exención es la del num. 25 (65 UVT). VERIFICADO.
- **Daviplata (oficial):** "exento del cobro de GMF hasta las 65 UVT $3.404.310". VERIFICADO.
- **Davivienda (oficial):** los cobros de servicios financieros están sujetos al 4x1000 salvo cuando la cuenta está exenta según el num. 1 del art. 879. VERIFICADO.

**Lectura clave (ESTIMACIÓN):** las exenciones del texto legal hablan de *retiros* (salidas de dinero). El GMF se causa al disponer de recursos (débitos); recibir/abonar dinero no lo causa (art. 871 ET, no releído en esta investigación). Algunas notas de prensa dicen "débitos o créditos" de forma imprecisa.

**¿Cómo se marca la cuenta Davivienda?** Por solicitud al banco; una guía secundaria indica Sucursal virtual > Mis cuentas > Exención 4x1000, con efecto al día hábil siguiente (FUENTE SECUNDARIA: [Colombia Tramita](https://colombiatramita.co/?p=1342); NO VERIFICADO en la app). Alternativa: oficina con cédula. Si ya hay otra cuenta marcada en otra entidad, hay que desmarcarla.

**Mover plata entre ambos productos del mismo titular (ESTIMACIÓN a partir del texto):**
- Davivienda → Daviplata: es un débito en Davivienda. Gravado al 0,4 % salvo que esa cuenta sea la marcada (hasta 350 UVT/mes). El num. 2 solo exime traslados entre *cuentas corrientes* del mismo titular, no entre ahorros.
- Daviplata → Davivienda o a un banco: débito en Daviplata, exento hasta 65 UVT/mes y gravado en el exceso.
- Cada salida (compra de USDT, traslado entre productos, retiro) cuenta contra el tope correspondiente; hacer varios saltos entre productos consume cupo exento varias veces.
- Escenario viable: marcar la cuenta Davivienda (350 UVT) y dejar Daviplata con sus 65 UVT, según lo que permite el parágrafo 4 (interpretación propia, confirmar con la entidad o la DIAN).

## 4. Binance P2P: selector y precios observados

**Prueba con curl** a `https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search` (POST JSON: asset USDT, fiat COP, `transAmount` 500000, `payTypes` por identificador). Observado el 2026-11-29 ~13:11.

| Identificador en `payTypes` | Nombre mostrado en el selector | ¿Devuelve anuncios? |
|---|---|---|
| `Daviplata` | Daviplata | **Sí** (BUY: 70 anuncios; SELL: 94) |
| `DaviviendaSA` | Davivienda S.A | **Sí** (BUY: 69; SELL: 80) |
| `Davivienda`, `DaviviendaS.A`, `DaviviendaS.A.`, `Davivienda S.A`, `Davivienda S.A.`, `DAVIVIENDA`, `Bancodavivienda` | — | No (0 anuncios, sin error) |
| `BreBKeys` (referencia) | Bre-B Keys | Sí (BUY: 143; SELL: 192) |

Los identificadores que funcionan son **`Daviplata`** y **`DaviviendaSA`** (nombre visible "Davivienda S.A", sin punto final). Un mismo anuncio puede aceptar varios métodos a la vez (p. ej. Nequi, BreBKeys, DaviviendaSA y Daviplata).

**Precios con ~500.000 COP** (COP por USDT; "comprar USDT" = `tradeType` BUY; "vender USDT" = SELL; 10 primeros anuncios; el endpoint ordena por mejor precio):

| Método | Mejor precio al comprar USDT | Rango (10 primeros) | Mejor precio al vender USDT | Rango (10 primeros) | Brecha mejor compra–venta |
|---|---|---|---|---|---|
| Daviplata | 3.462,84 | 3.462,84 – 3.492,54 | 3.448,00 | 3.423,00 – 3.448,00 | 14,84 (≈0,43 %) |
| Davivienda S.A | 3.462,26 | 3.462,26 – 3.495,00 | 3.447,00 | 3.411,00 – 3.447,00 | 15,26 (≈0,44 %) |
| Bre-B Keys (ref.) | 3.462,26 | 3.462,26 – 3.474,77 | 3.448,50 | 3.437,50 – 3.448,50 | 13,76 (≈0,40 %) |

Etiqueta: VERIFICADO como observación puntual (endpoint público no documentado); la brecha es ESTIMACIÓN y cambia durante el día. Los límites por anuncio observados fueron de ~$75.000–$346.000 de mínimo y de ~$560.000–$10.000.000 de máximo. Con ~500.000 COP se compran ≈144,7 USDT (ESTIMACIÓN con el mejor precio de compra).

## 5. Riesgos y recomendaciones

1. **Titular = su nombre.** La [política de transacciones de Binance P2P](https://www.binance.com/en/support/faq/360041066751) exige que la cuenta de pago esté a nombre del titular verificado y prohíbe pagos de terceros; el incumplimiento puede suspender P2P al menos 7 días (FUENTE: soporte de Binance, leído vía búsqueda). Un pago de un tercero puede obligar a devolverlo.
2. **Su cuenta y la de la contraparte:** pague solo a la cuenta/llave que aparece en la orden y confirme que el nombre del titular coincide con el del anunciante verificado. No acepte "paga a mi primo/otro nombre".
3. **Alertas en la app del banco:** revise Perfil > Preferencias > Topes en Daviplata y el acumulado del mes frente a $11.024.727 (movimiento) y $3.404.310 (GMF); en Davivienda revise límites diarios por canal, el máximo de 20 transacciones diarias y si la cuenta está marcada como exenta.
4. **Alta rotación:** no hay umbral público; mantenga el flujo coherente con su perfil (ingresos declarados) y evite fraccionar en muchas operaciones pequeñas. NO VERIFICADO el criterio exacto de bloqueo; si ocurre, use el chat 24/7 de la app (Daviplata) o la línea del banco y pida el motivo por escrito.
5. **Evidencia de origen de fondos:** capturas del historial de órdenes P2P, comprobantes de transferencia, historial de KYC, extractos mensuales, soporte del origen del dinero invertido; guárdelos por varios años.
6. **Costos ocultos:** el 4x1000 sobre el exceso, el IVA en cobros "sin IVA", ACH desde Davivienda según plan, y el cobro de mantenimiento en Daviplata si la cuenta queda inactiva 12 meses.
7. **Seguridad:** Daviplata advierte que no llama para devolver IVA o 4x1000; desconfíe de contrapartes que piden "pago por otro medio" o salir del chat de Binance.

## 6. Parámetros para el simulador (Davivienda + Daviplata)

| Parámetro | Valor por defecto | Rango | Confianza |
|---|---|---|---|
| `fijo_cop_por_operacion_compra` (pagar COP, comprar USDT: Daviplata→banco del vendedor por Bre-B/Transfiya) | 0 | 0 – 8.700 (ACH de Davivienda según plan: referencia de otros bancos ≈$7.300 + IVA) | **Alta** para 0 en Daviplata (oficial); **Baja** para el rango alto (ESTIMACIÓN) |
| `fijo_cop_por_operacion_venta` (recibir COP: abono de transferencia entrante + mover a Davivienda) | 0 | 0 – 3.300 (consignación por ventanilla a Daviplata propio; solo si se usa) | **Alta** para 0 (recibir PSE/QR/Bre-B y Davivienda→Daviplata $0, oficial); baja para el rango |
| `gmf_entrada` | no | no | **Media-alta** (ESTIMACIÓN a partir del texto legal: el GMF se causa en retiros/débitos) |
| `gmf_salida` | sí, 0,4 % sobre lo que supere la exención (65 UVT en Daviplata; 350 UVT si Davivienda está marcada) | sí/no según marcación y acumulado mensual | **Alta** para las reglas (norma + Daviplata oficial); **Media** para la combinación Davivienda marcada + Daviplata |
| Tope mensual de movimientos | 11.024.727 (210,5 UVT, Daviplata) | 3.404.310 (exento de GMF) – 11.024.727 en Daviplata; hasta 18.330.900 de salidas exentas en Davivienda marcada | **Alta** (oficial) para 11.024.727 y 3.404.310; 18.330.900 es ESTIMACIÓN aritmética |
| Tope diario Daviplata / retiros efectivo | 11.024.727 / 8.000.000 | — | Alta (oficial, lectura de tabla) |
| N.º de operaciones diarias (Davivienda por canal) | 20 | — | Media (nota del PDF oficial) |
| Spread observado mejor compra–venta (Daviplata) | ≈0,43 % (14,84 COP) | 0,3 – 0,6 % | Media (una observación) |

Fuentes principales: [Daviplata – Tarifas y límites](https://www.daviplata.com/tarifas-y-limites) · [Tarifario Davivienda (PDF)](https://www.davivienda.com/documents/d/guest/tarifas-davivienda-vigentes-desde-marzo-2026) · [Estatuto Tributario (Función Pública)](https://www.funcionpublica.gov.co/eva/gestornormativo/norma.php?i=6533) · [DIAN Concepto 3242/2024](https://normograma.dian.gov.co/dian/compilacion/docs/oficio_dian_3242_2024.htm) · [Infobae, 2026-01-08](https://www.infobae.com/colombia/2026/01/08/nequi-y-daviplata-tienen-nuevos-topes-y-reglas-en-2026-asi-cobran-ahora-por-el-impuesto-del-4x1000-en-las-transferencias/) · [Binance P2P policy](https://www.binance.com/en/support/faq/360041066751).
