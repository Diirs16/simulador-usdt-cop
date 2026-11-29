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
    "comision_compra_pct": "Comisión al comprar",
    "comision_venta_pct": "Comisión al vender",
    "fijo_compra_cop": "Costo fijo por cada compra",
    "fijo_venta_cop": "Costo fijo por cada venta",
    "fijo_red_usdt": "Costo de red al mover USDT",
    "gmf_tasa_pct": "Tarifa del 4x1000",
    "gmf_entrada_activo": "Cobrar 4x1000 al pagar la compra",
    "gmf_salida_activo": "Cobrar 4x1000 al retirar lo vendido",
    "uvt": "Valor de la UVT (2026)",
    "gmf_exento_uvt": "Cupo mensual libre de 4x1000",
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
    "comision_compra_pct": "Porcentaje que cobra la plataforma cuando usted compra USDT. "
                           "En Binance P2P suele ser 0 %; en el mercado spot es 0,1 %.",
    "comision_venta_pct": "Porcentaje que cobra la plataforma cuando usted vende USDT.",
    "fijo_compra_cop": "Pesos fijos que paga en cada compra, por ejemplo una transferencia entre bancos. "
                       "Bre-B, Transfiya y Nequi suelen ser gratis.",
    "fijo_venta_cop": "Pesos fijos que paga en cada venta (recibir el dinero suele ser gratis).",
    "fijo_red_usdt": "USDT que se pierden si mueve las monedas entre billeteras o plataformas (red TRC20 "
                     "≈ 1 USDT). Ponga 0 si todo pasa dentro de Binance.",
    "gmf_tasa_pct": "El 4x1000 cobra 0,4 %: 4 pesos por cada 1.000 que salen de su cuenta.",
    "gmf_entrada_activo": "Márquelo si al pagar la compra el dinero sale de su cuenta bancaria o billetera "
                          "(lo normal). Solo se cobra sobre lo que pase del cupo libre del mes.",
    "gmf_salida_activo": "Márquelo si, después de vender, saca el dinero hacia otra persona o cuenta. Si lo "
                         "deja en la misma cuenta para volver a comprar, déjelo sin marcar.",
    "uvt": "Unidad de Valor Tributario que fija la DIAN cada año. En 2026 vale 52.374 COP.",
    "gmf_exento_uvt": "Cada mes, los primeros movimientos hasta este cupo no pagan 4x1000 (si la cuenta "
                      "está marcada como exenta). 350 UVT = 18.330.900 COP; Daviplata 65 UVT.",
    "gmf_acumulado_mes_cop": "Cuánto dinero ha salido ya de su cuenta este mes. Sirve para saber cuánto "
                             "cupo libre de 4x1000 le queda.",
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
     "El banco cobra 4 pesos por cada 1.000 que salen de su cuenta, salvo un cupo mensual libre.",
     ["gmf_entrada_activo", "gmf_salida_activo", "gmf_exento_uvt", "gmf_acumulado_mes_cop",
      "gmf_tasa_pct", "uvt"]),
    ("Costos fijos y de red",
     "Cobros que no dependen del monto: transferencias y traslados de USDT.",
     ["fijo_compra_cop", "fijo_venta_cop", "fijo_red_usdt"]),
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
            "COP/USDT": "COP por USDT"}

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
        {}, "Compra y vende con anuncios P2P: sin comisión, 1 USDT de red, 3 COP de sobrecosto y "
            "4x1000 solo al pagar la compra."),
    "Binance Spot (0,1 % por operación)": (
        dict(comision_compra_pct=0.1, comision_venta_pct=0.1, fijo_red_usdt=0.0,
             slippage_compra_cop=1.0, slippage_venta_cop=1.0),
        "Opera en el mercado spot de Binance: 0,1 % por lado, sin costo de red y 1 COP de sobrecosto."),
    "Peor caso: 4x1000 al entrar y al salir": (
        dict(gmf_salida_activo=True, gmf_exento_uvt=0.0),
        "Sin cupo libre y pagando 4x1000 al comprar y al retirar: el escenario más costoso."),
    "Caso ideal: sin 4x1000 ni red": (
        dict(gmf_entrada_activo=False, gmf_salida_activo=False, fijo_red_usdt=0.0),
        "Todo exento y sin mover USDT fuera de la plataforma: el escenario más barato."),
    motor.NOMBRE_PERFIL_DAVIVIENDA: (
        motor.perfil_davivienda(),
        "Paga desde Daviplata (cupo libre 65 UVT, tope mensual 210,5 UVT) y usa Daviplata en P2P."),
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
    ("4x1000 (GMF)", "Impuesto de 4 pesos por cada 1.000 que salen de una cuenta. Hay un cupo mensual "
                     "libre (350 UVT en cuentas marcadas como exentas)."),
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
    ("✓ Verificado / ⚠ Estimado", "Indica qué tan confiable es cada dato según el informe de "
                                  "investigación. Los marcados con ⚠ conviene revisarlos en su banco o "
                                  "plataforma."),
]
