"""Textos de la interfaz en lenguaje sencillo: nombres de parámetros, ayudas, grupos y glosario.

Las cifras y los estados de confianza vienen de ``motor.PARAM_INFO`` (informe); aquí solo
se explica cada cosa de forma amigable.
"""

from __future__ import annotations

from dataclasses import fields

from .. import motor

AVISO_EDUCATIVO = "Herramienta educativa: no es asesoría financiera, tributaria ni legal."
AVISO_P2P = ("Los precios de referencia (Binance spot, TRM, CoinGecko) NO son el precio P2P. Un anuncio P2P "
             "con Nequi, Bancolombia, Davivienda o Daviplata lo pone cada comerciante, con montos mínimos y "
             "algo de retraso, y puede diferir varios pesos. Verifique siempre el precio en la orden.")

#: Nombre amigable de cada parámetro (si falta, se usa la etiqueta del informe).
ETIQUETAS = {
    "comision_compra_pct": "Comisión de la plataforma al comprar",
    "comision_venta_pct": "Comisión de la plataforma al vender",
    "fijo_compra_cop": "Costo fijo por cada compra",
    "fijo_venta_cop": "Costo fijo por cada venta",
    "usa_red_usdt": "Mover USDT por la blockchain",
    "fijo_red_usdt": "Costo de red (USDT)",
    "gmf_tasa_pct": "Tarifa del 4x1000",
    "gmf_entrada_activo": "4x1000 al pagar la compra",
    "gmf_salida_activo": "4x1000 al retirar lo vendido",
    "uvt": "Valor de la UVT (2026)",
    "gmf_exento_uvt": "Cupo mensual exento de 4x1000",
    "gmf_acumulado_mes_cop": "Dinero que ya salió este mes",
    "slippage_compra_cop": "Sobrecosto real al comprar",
    "slippage_venta_cop": "Descuento real al vender",
    "margen_objetivo_pct": "Ganancia mínima que busca",
    "colchon_cop": "Colchón de seguridad",
    "tolerancia_equilibrio_cop": "Margen para decir «queda igual»",
    "retiros_gratis_mes": "Retiros gratis al mes",
    "costo_retiro_extra_cop": "Costo de cada retiro extra",
    "retiros_hechos_mes": "Retiros que ya hizo este mes",
    "tope_movimientos_uvt": "Tope mensual de la billetera",
    "movimientos_acumulado_mes_cop": "Movimientos que ya hizo este mes",
}

#: Explicación corta de cada parámetro (se muestra en el «?»).
AYUDAS = {
    "comision_compra_pct": "Comisión de la plataforma cuando usted compra USDT, en %. En Binance P2P, "
                           "tomando un anuncio (taker), es 0 % más 0,07 USDT fijos por orden (ese fijo no "
                           "entra en este campo); publicando su anuncio (maker) es 0,25 %. En spot, 0,1 %.",
    "comision_venta_pct": "Comisión de la plataforma cuando usted vende USDT, en %. Binance P2P taker: 0 % + "
                          "0,07 USDT fijos; maker: 0,25 % (verificado el 2026-12-01).",
    "fijo_compra_cop": "Pesos fijos que paga en cada compra, por ejemplo una transferencia entre bancos. "
                       "Bre-B, Transfiya y Nequi suelen ser gratis.",
    "fijo_venta_cop": "Pesos fijos que paga en cada venta (recibir el dinero suele ser gratis).",
    "usa_red_usdt": "Márquelo solo si retira o envía USDT a otra billetera o plataforma (eso cobra el "
                    "costo de red). Si compra y vende dentro de Binance P2P es una operación interna: "
                    "costo de red = 0.",
    "fijo_red_usdt": "Costo de red (USDT) que se pierde al mover las monedas por la blockchain (red TRC20 "
                     "≈ 1 USDT). Solo se cobra si marca «Mover USDT por la blockchain».",
    "gmf_tasa_pct": "El 4x1000 cobra 0,4 %: 4 pesos por cada 1.000 que SALEN de su cuenta (débitos). "
                    "Recibir dinero no paga.",
    "gmf_entrada_activo": "Pagar la compra es un DÉBITO: el dinero sale de su cuenta bancaria o billetera "
                          "hacia el vendedor (lo normal: márquelo). Solo paga 4x1000 lo que pase del cupo "
                          "exento del mes.",
    "gmf_salida_activo": "Recibir el pago de la venta es un crédito y NO paga 4x1000. Márquelo solo si "
                         "después saca ese dinero hacia otra persona o cuenta: ese retiro es otro DÉBITO. "
                         "Si lo deja en la misma cuenta para volver a comprar, déjelo sin marcar.",
    "uvt": "Unidad de Valor Tributario que fija la DIAN cada año. En 2026 vale 52.374 COP.",
    "gmf_exento_uvt": "Cupo exento de 4x1000: cada mes, los primeros débitos hasta este cupo no pagan "
                      "4x1000. Cuenta de ahorros marcada como exenta: 350 UVT = 18.330.900 COP; Daviplata "
                      "(depósito de bajo monto): 65 UVT = 3.404.310 COP; cuenta no marcada: 0.",
    "gmf_acumulado_mes_cop": "Cuánto dinero ha salido ya de su cuenta este mes (débitos). Sirve para saber "
                             "cuánto cupo exento de 4x1000 le queda.",
    "slippage_compra_cop": "En la vida real casi siempre compra un poco más caro de lo anunciado (el precio "
                           "cambia mientras paga). Se suma a cada precio de compra.",
    "slippage_venta_cop": "Igual que el anterior, pero al vender: casi siempre recibe un poco menos. Se resta "
                          "a cada precio de venta.",
    "margen_objetivo_pct": "Ganancia neta que usted quiere como mínimo. La app calcula a qué precio debería "
                           "vender para lograrla.",
    "colchon_cop": "Pesos extra por USDT que la app exige por encima del punto de equilibrio para dar "
                   "una operación por buena, porque el precio se mueve mientras se ejecuta la orden.",
    "tolerancia_equilibrio_cop": "Si el precio de venta queda a esta distancia (o menos) del punto de "
                                 "equilibrio, la operación se marca como «queda igual».",
    "retiros_gratis_mes": "Cuántos retiros o traslados al mes no cobra su billetera. Cada venta cuenta como "
                          "un retiro.",
    "costo_retiro_extra_cop": "Lo que cobra cada retiro después de agotar los gratis. 0 = no cobra.",
    "retiros_hechos_mes": "Retiros que ya hizo este mes antes de estas operaciones.",
    "tope_movimientos_uvt": "Algunas billeteras (Daviplata) tienen un límite mensual de movimientos. "
                            "0 = sin tope. La app solo avisa si lo supera; no bloquea el cálculo.",
    "movimientos_acumulado_mes_cop": "Compras + ventas que ya pasaron por la billetera este mes.",
}

#: Grupos de la pestaña de configuración: (título, explicación, campos).
GRUPOS = [
    ("Comisiones de la plataforma",
     "Lo que cobra Binance (u otra plataforma) por comprar y vender.",
     ["comision_compra_pct", "comision_venta_pct"]),
    ("4x1000 (impuesto a los movimientos)",
     "Solo pagan 4x1000 los débitos (dinero que sale). Recibir dinero no paga. El banco cobra 4 pesos "
     "por cada 1.000 que salen de su cuenta, salvo el cupo exento del mes.",
     ["gmf_entrada_activo", "gmf_salida_activo", "gmf_exento_uvt", "gmf_acumulado_mes_cop",
      "gmf_tasa_pct", "uvt"]),
    ("Costos fijos y de red",
     "Cobros que no dependen del monto: transferencias y traslados de USDT.",
     ["fijo_compra_cop", "fijo_venta_cop", "usa_red_usdt", "fijo_red_usdt"]),
    ("Precio real frente al anunciado",
     "Ajuste por la diferencia entre el precio que ve y el que realmente consigue (slippage).",
     ["slippage_compra_cop", "slippage_venta_cop"]),
    ("Retiros y topes de su billetera",
     "Límites y cobros de la billetera o banco (por ejemplo, Daviplata).",
     ["retiros_gratis_mes", "costo_retiro_extra_cop", "retiros_hechos_mes", "tope_movimientos_uvt",
      "movimientos_acumulado_mes_cop"]),
    ("Cómo decide la app",
     "Criterios para decir si una operación vale la pena.",
     ["margen_objetivo_pct", "colchon_cop", "tolerancia_equilibrio_cop"]),
]
_agrupados = {c for _, _, campos in GRUPOS for c in campos}
_sueltos = [f.name for f in fields(motor.Parametros) if f.name not in _agrupados]
if _sueltos:  # si el motor gana parámetros nuevos, igual aparecen en la interfaz
    GRUPOS.append(("Otros parámetros", "Parámetros adicionales del modelo.", _sueltos))
GRUPOS = [(t, d, [c for c in campos if c in motor.PARAM_INFO]) for t, d, campos in GRUPOS]

UNIDADES = {"%": "%", "COP": "COP", "USDT": "USDT", "sí/no": "", "UVT": "UVT", "n.º": "veces",
            "COP/USDT": "COP/USDT"}

#: Texto corto del estado de confianza de cada dato del informe.
ESTADOS_CORTOS = {
    "VERIFICADO": "✓ Verificado",
    "ESTIMACIÓN": "⚠ Estimado",
    "NO VERIFICADO": "⚠ Sin verificar",
    "CONTRADICTORIO": "⚠ Fuentes no coinciden",
    "FUENTE SECUNDARIA": "⚠ Fuente secundaria",
    "SUPUESTO DE LA APP": "⚠ Supuesto de la app",
}


def etiqueta(nombre: str) -> str:
    """Nombre amigable de un parámetro."""
    return ETIQUETAS.get(nombre) or motor.PARAM_INFO[nombre]["etiqueta"]


def estado_corto(estado: str) -> str:
    """Texto corto con ✓ o ⚠ para un estado de confianza."""
    return ESTADOS_CORTOS.get(estado, ("✓ " if estado == "VERIFICADO" else "⚠ ") + estado.capitalize())


#: Configuraciones rápidas: nombre visible -> (cambios sobre los valores por defecto, descripción).
PRESETS: dict[str, tuple[dict, str]] = {
    "Binance P2P (valores del informe)": (
        {}, "Compra y vende tomando anuncios P2P dentro de Binance (taker): 0 % de comisión más 0,07 USDT "
            "fijos por orden que este perfil no suma, sin costo de red (operación interna), 3 COP de "
            "sobrecosto y 4x1000 solo al pagar la compra."),
    "Binance Spot (0,1 % por operación)": (
        dict(comision_compra_pct=0.1, comision_venta_pct=0.1, usa_red_usdt=False, fijo_red_usdt=0.0,
             slippage_compra_cop=1.0, slippage_venta_cop=1.0),
        "Opera en el mercado spot de Binance: 0,1 % por lado, sin costo de red y 1 COP de sobrecosto."),
    "Peor caso: 4x1000 al entrar y al salir": (
        dict(gmf_salida_activo=True, gmf_exento_uvt=0.0, usa_red_usdt=True),
        "Sin cupo exento, 4x1000 al pagar la compra y al retirar lo vendido, y 1 USDT de red por "
        "mover los USDT por la blockchain: el escenario más costoso."),
    "Caso ideal: sin 4x1000 ni red": (
        dict(gmf_entrada_activo=False, gmf_salida_activo=False, usa_red_usdt=False, fijo_red_usdt=0.0),
        "Todo exento y sin mover USDT fuera de la plataforma: el escenario más barato."),
    motor.NOMBRE_PERFIL_DAVIVIENDA: (
        motor.perfil_davivienda(),
        "Paga desde Daviplata (cupo exento de 4x1000: 65 UVT; tope mensual 210,5 UVT) y usa Daviplata en "
        "P2P, sin costo de red (todo dentro de Binance)."),
}

#: Ayudas «?» de la pestaña Maker (las mismas frases que usan las ayudas de «Mi configuración»).
AYUDAS_MAKER = {
    "gmf": "4x1000 del DÉBITO de la recompra: los pesos que paga al vendedor salen de su cuenta. "
           "Recibir los COP de su venta es un crédito y no paga. Solo paga 0,4 % lo que pase del cupo "
           "exento de 4x1000 que le queda (si usa los datos de «Mi configuración»).",
    "comision": "Comisión de la plataforma (Binance) del ciclo, aplicada sobre los USDT recomprados: "
                "0,5 % por defecto = maker 0,25 % al vender + 0,25 % al recomprar (tarifa pública "
                "verificada el 2026-12-01; se actualiza con el vigilante de comisiones). Es propia de esta "
                "pestaña; cámbiela si su nivel tiene descuento.",
    "red": "Costo de red (USDT): se resta al final solo si mueve los USDT por la blockchain (retiro o "
           "envío externo). Dentro de Binance P2P es 0.",
}
#: Ayudas «?» de la pestaña «7 · Mi cuenta y movimientos».
AYUDAS_CUENTA = {
    "sincronizar": "Descarga de Binance, con su clave de SOLO LECTURA, los saldos y los movimientos de los "
                   "últimos 12 meses (la primera vez) o lo nuevo (después), y los guarda en este equipo sin "
                   "duplicar. Si la clave puede retirar u operar, se rechaza y no se consulta nada. La clave "
                   "nunca se muestra ni se guarda en la base.",
    "spot": "USDT en la billetera Spot: libre (disponible) + bloqueado (en órdenes abiertas).",
    "fondos": "USDT en la billetera de Fondos, donde quedan los USDT de P2P y Pay. Bloqueado incluye lo "
              "congelado en órdenes P2P y lo que se está retirando.",
    "total": "Spot + Fondos. No incluye Earn, Futuros ni Margen.",
    "otros": "Otros activos con saldo en Spot o Fondos (cantidades, sin convertir a pesos).",
    "fechas": "Escriba las fechas como AAAA-MM-DD (p. ej. 2026-11-01), en hora de Colombia. Puede dejar "
              "una o las dos vacías.",
    "entradas": "Suma del monto NETO que entró (bruto − comisión) de los movimientos completados, por "
                "moneda; nunca se suman monedas distintas. En P2P se muestran además los pesos.",
    "salidas": "Suma del monto NETO que salió (bruto + comisión, p. ej. retiro + costo de red) de los "
               "movimientos completados, por moneda.",
    "comisiones": "Comisiones pagadas por moneda: costo de red de los retiros, comisión de trading Spot "
                  "(puede ser en BNB) y comisión P2P de maker/taker. Convert no muestra comisión: va "
                  "incluida en la tasa.",
}
PRESET_DEFECTO = next(iter(PRESETS))
PERFIL_DAVI = motor.NOMBRE_PERFIL_DAVIVIENDA
CUENTA_MANUAL = "La que configure abajo (manual)"

#: Glosario de la pestaña Ayuda: (término, explicación).
GLOSARIO = [
    ("USDT", "Moneda digital que vale casi siempre 1 dólar. Aquí se compra y se vende con pesos (COP)."),
    ("P2P (persona a persona)", "Usted compra o vende USDT directamente a otra persona en Binance, pagando "
                                "por Nequi, Daviplata, Bancolombia, etc. Cada anunciante pone su precio."),
    ("Precio de compra (ask)", "Lo más barato a lo que alguien le vende USDT en este momento."),
    ("Precio de venta (bid)", "Lo más caro que alguien le paga por sus USDT en este momento."),
    ("Spread", "Diferencia entre el precio de compra y el de venta. Si compra y vende en el mismo "
               "momento, pierde el spread."),
    ("Sobrecosto / descuento real (slippage)", "Diferencia entre el precio que ve y el que consigue de "
                                               "verdad, porque el precio cambia mientras se hace la orden."),
    ("4x1000 (GMF)", "Impuesto de 4 pesos por cada 1.000 que SALEN de una cuenta: solo grava los débitos "
                     "(pagar la compra, retirar o transferir). Recibir dinero (el pago de una venta, un "
                     "abono) nunca paga 4x1000. Se cobra 0,4 % sobre lo transferido que exceda el cupo "
                     "exento que le queda."),
    ("Cupo exento de 4x1000", "Lo que puede sacar cada mes sin pagar 4x1000: 350 UVT = 18.330.900 COP en "
                              "una cuenta de ahorros marcada como exenta; 65 UVT = 3.404.310 COP en un "
                              "depósito de bajo monto como Daviplata; 0 en una cuenta no marcada."),
    ("Margen mínimo con el cupo agotado", "Cuánto debe subir el precio entre la compra y la venta para no "
                                          "perder cuando cada débito ya paga el 4x1000 completo: ≈ 0,4 % si "
                                          "solo paga al comprar, ≈ 0,8 % si también paga al retirar, más "
                                          "slippage, comisiones y fijos."),
    ("Red interna vs blockchain", "Comprar y vender dentro de Binance P2P es una operación interna: no hay "
                                  "costo de red. Solo si retira o envía USDT a otra billetera o plataforma "
                                  "se cobra el costo de red (≈ 1 USDT en TRC20)."),
    ("UVT", "Unidad que usa la DIAN para fijar topes. En 2026, 1 UVT = 52.374 COP."),
    ("Punto de equilibrio", "Precio mínimo al que debe vender para no perder plata después de pagar todos "
                            "los costos."),
    ("Margen sobre el equilibrio", "Cuántos pesos por USDT quedó su venta por encima (gana) o por debajo "
                                   "(pierde) del punto de equilibrio."),
    ("Colchón de seguridad", "Margen extra que conviene exigir porque el precio se mueve mientras opera."),
    ("TRM", "Tasa oficial del dólar que publica el Banco de la República. Es un promedio del día anterior: "
            "solo sirve como referencia."),
    ("Red (TRC20, BEP20…)", "Camino por el que viajan los USDT entre billeteras; cada envío cobra una "
                            "pequeña tarifa en USDT."),
    ("Gana / Pierde / Queda igual", "Veredicto de cada operación: verde si deja ganancia, rojo si deja "
                                    "pérdida y ámbar si queda prácticamente en el punto de equilibrio."),
    ("Mi cuenta y movimientos (pestaña 7)", "Lee su cuenta de Binance con una clave de SOLO LECTURA "
                                            "(guárdela con herramientas/guardar_credenciales.py) y guarda en "
                                            "este equipo cada entrada y salida con su comisión: depósitos, "
                                            "retiros, P2P, Spot, Convert, Pay y transferencias."),
    ("Monto bruto / neto", "Bruto: el monto de la operación según Binance. Neto: lo que realmente cambió su "
                           "saldo; en una entrada es bruto − comisión y en una salida bruto + comisión."),
    ("✓ Verificado / ⚠ Estimado", "Indica qué tan confiable es cada dato según el informe de "
                                  "investigación. Los marcados con ⚠ conviene revisarlos en su banco o "
                                  "plataforma."),
]

# ---------------------------------------------------------------------------
# Pestaña «8 · Bot P2P» (asistente de precios: SOLO diagnóstico y simulación)
# ---------------------------------------------------------------------------

AVISO_SIMULACION = ("Modo simulación: no cambia anuncios en Binance. Solo calcula qué precio pondría y por qué; "
                    "usted decide y lo cambia a mano.")

#: Ayudas «?» de cada parámetro del asistente P2P (valores por defecto = propuestas editables).
AYUDAS_BOT = {
    "modo": "VENTA: usted vende USDT con su anuncio y compite con los demás vendedores (gana el precio más "
            "BAJO). COMPRA: usted compra USDT y compite con los compradores (gana el más ALTO).",
    "metodo": "Método de pago de su anuncio. Solo se compara con anuncios que aceptan ese método.",
    "monto": "Monto típico de una orden (COP). Se descartan anuncios que no admiten ese monto.",
    "monto_min": "Mínimo de su anuncio (COP). Anuncios cuyo rango no se cruza con el suyo no compiten.",
    "monto_max": "Máximo de su anuncio (COP).",
    "referencia": "Precio contra el que se mide su ganancia. «Última operación» toma su última compra P2P "
                  "(si vende) o su última venta (si compra) guardada en «Mi cuenta». «Fija»: usted lo escribe.",
    "precio_ref": "Precio de referencia escrito a mano (COP por USDT). Se usa con «Fija» o si no hay operaciones.",
    "precio_actual": "Precio que tiene hoy su anuncio. Sirve para no hacer cambios diminutos (diferencia mínima).",
    "rol": "MAKER: usted publica el anuncio (comisión 0,25 % por lado). TAKER: usted toma anuncios ajenos "
           "(0,07 USDT fijos por orden). Tarifas públicas verificadas el 2026-12-01.",
    "comision_maker": "Comisión maker propia en % (déjela vacía para usar la vigente del vigilante de comisiones). "
                      "Úsela si su nivel en Binance tiene descuento.",
    "comision_taker": "Comisión taker fija propia en USDT por orden (vacía = la vigente, 0,07).",
    "gmf": "4x1000 que quiere sumar al costo (%). 0 si su cuenta está exenta o el cupo le alcanza.",
    "margen_min": "Ganancia mínima que exige por encima de su referencia, después de comisiones (%). "
                  "Define el PISO (si vende) o el TECHO (si compra): nunca se recomienda cruzarlo.",
    "margen_proteccion": "Colchón extra sobre el piso/techo (%). Si el precio para ganar posición cae dentro del "
                         "colchón, se activa el FRENO: no se cede más posición.",
    "diferencia_min": "Si el precio nuevo difiere del actual menos que esto (COP), se recomienda MANTENER.",
    "incremento": "Ventaja frente al rival: cuántos COP se pone por delante (0,01 = un centavo).",
    "agresividad": "Qué posición buscar según cuántas órdenes tiene abiertas. Con más órdenes cede puestos para "
                   "no saturarse. Cauteloso / Balanceado / Agresivo son propuestas; «Personalizado» usa los "
                   "Niveles 1, 2 y 3.",
    "niveles": "Personalizado: desde N órdenes activas → buscar la posición P. Las órdenes deben crecer "
               "(N1 < N2 < N3) y las posiciones no pueden bajar. Con menos de N1 órdenes busca el #1.",
    "activas": "Órdenes abiertas o por pagar. Vacío = se cuentan las P2P no terminadas de «Mi cuenta».",
    "minutos": "Minutos desde su última orden. Vacío = se calcula con «Mi cuenta».",
    "emergencia": "Si pasan estos minutos sin órdenes, o el precio para competir rompe su piso, es una EMERGENCIA. "
                  "Acción: mantener el precio (avisar), ir al piso/techo, o pausar (no publicar).",
    "frecuencia": "Solo proyección (no hay bucle automático). Fijo: cada N segundos. Humano: esperas y cambios al "
                  "azar entre un mínimo y un máximo. Nunca más rápido que 10 s (límite de consultas).",
    "finalizacion": "Tasa de finalización mínima del rival en el mes (%). Debajo se descarta (CONTRAPARTE).",
    "ordenes_min": "Órdenes mínimas del rival en el mes.",
    "antiguedad": "Antigüedad mínima de la cuenta del rival (días). Binance casi nunca publica este dato: "
                  "ver «Si el dato falta».",
    "politica": "Qué hacer si el dato del rival no viene: aceptarlo con aviso (por defecto) o descartarlo.",
    "desvio": "Precio anómalo: se descarta si se aleja de la mediana más que este %. Atrapa precios gancho.",
    "rango_pct": "Rango estrecho: se descarta si el máximo no supera al mínimo en este % (p. ej. 409.000–409.001).",
    "rango_min": "Rango estrecho: también si máximo − mínimo es menor que estos COP.",
    "liquidez": "USDT mínimos disponibles en el anuncio rival para que cuente como competencia real.",
    "btc": "Si el rival exige a sus contrapartes tener más BTC que esto, no compite por el público general.",
    "antiguedad_exigida": "Si el rival exige cuentas con más días que esto, no compite por el público general.",
    "excluir": "Su apodo en P2P, para no compararse con su propio anuncio (opcional).",
    "manual": "Si la consulta a Binance falla, pegue aquí los precios de los rivales (uno por línea o separados "
              "por «;»). Se calcula igual, sin filtros de rango ni de contraparte.",
    "salud": "Verde: menos de 2 errores seguidos y datos de hace menos de 5 min. Rojo: 5 errores o más, o datos de "
             "hace más de 15 min. Ámbar: lo demás.",
    "comisiones": "Tarifas P2P USDT/COP vigentes (Sección P2P). Se revisan solas al abrir la app y cada 6 h; nunca "
                  "cambian sus valores sin preguntarle.",
}

#: Ayudas de la pestaña «9 · Reporte y Libro».
AYUDAS_LIBRO = {
    "rango": "Fechas en hora de Colombia (AAAA-MM-DD). Incluye desde las 00:00 del primer día hasta las "
             "23:59:59 del último.",
    "balance": "COP recibidos − COP pagados. Es FLUJO DE CAJA: si le quedan USDT sin vender, no es ganancia.",
    "ganancia": "Ganancia realizada en USDT con la fórmula del informe (se muestra debajo).",
    "gmf": "4x1000 estimado sobre lo pagado en compras. Es un dato del banco: se muestra aparte.",
    "enriquecer": "Intenta añadir el método de pago de cada orden. Primero prueba con UNA orden; si Binance no lo "
                  "permite, queda «no disponible» y no insiste. Pausa de 1,2 s entre consultas, máx. 200 por vez.",
    "exportar": "CSV y XLSX del Libro, o un ZIP con libro.csv, libro.xlsx, resumen.csv y LEEME.txt. Contiene "
                "apodos de contrapartes: guárdelo en un lugar seguro.",
}
