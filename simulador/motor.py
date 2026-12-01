"""Motor de cálculo del simulador de compra y venta de USDT con COP.

Lógica pura, sin interfaz gráfica, para poder probarla con unittest.

Todas las fórmulas siguen la sección 5 de ``investigacion/investigacion_dolar.md``:

    C_neto = C / (1 + g_in) - Fb
    Q      = C_neto / (Pb * (1 + cb)) - Fn
    R      = Q * Ps * (1 - cs) - Fs
    N      = R * (1 - g_out)
    Ganancia = N - C ;  Retorno = N / C - 1

    Ps_min = (C*(1+m)/(1-g_out) + Fs) / ((1-cs) * Q)
    Pb_max = Ps*(1-cs)*(1-g_out) / ((1+cb)*(1+g_in)*(1+m))      (sin fijos)

``Pb`` y ``Ps`` son precios *efectivos*: cotización de compra + slippage de
compra y cotización de venta - slippage de venta. El 4x1000 (GMF) solo grava
los DÉBITOS (dinero que sale de la cuenta); recibir dinero nunca lo paga. Sobre
un débito de ``X`` COP transferidos a la contraparte, con un cupo exento
restante ``r``, se cobra exactamente ``GMF = 0,004 * max(0, X - r)``; de la
cuenta salen ``X + GMF`` y el cupo consume ``X`` (no el GMF). Ver
:func:`debito_con_gmf` y :func:`monto_desde_debito`.

Aviso: herramienta educativa. No es asesoría financiera, tributaria ni legal.
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
import math

# ---------------------------------------------------------------------------
# Parámetros
# ---------------------------------------------------------------------------

#: Estados de confianza que obligan a mostrar una advertencia en la interfaz.
ESTADOS_CON_ADVERTENCIA = (
    "ESTIMACIÓN",
    "NO VERIFICADO",
    "CONTRADICTORIO",
    "FUENTE SECUNDARIA",
    "SUPUESTO DE LA APP",
)


@dataclass
class Parametros:
    """Parámetros del simulador (valores por defecto de la sección 6 del informe).

    Los campos terminados en ``_pct`` se expresan en porcentaje (0,1 = 0,1 %).
    Los montos fijos están en COP salvo ``fijo_red_usdt`` (en USDT).
    """

    comision_compra_pct: float = 0.0
    comision_venta_pct: float = 0.0
    fijo_compra_cop: float = 0.0
    fijo_venta_cop: float = 0.0
    # False = operación interna (compra y venta dentro del mismo exchange/P2P): red = 0.
    usa_red_usdt: bool = False
    fijo_red_usdt: float = 1.0
    gmf_tasa_pct: float = 0.4
    gmf_entrada_activo: bool = True
    gmf_salida_activo: bool = False
    uvt: float = 52_374.0
    gmf_exento_uvt: float = 350.0
    gmf_acumulado_mes_cop: float = 0.0
    slippage_compra_cop: float = 3.0
    slippage_venta_cop: float = 3.0
    margen_objetivo_pct: float = 0.30
    colchon_cop: float = 12.0
    tolerancia_equilibrio_cop: float = 2.0
    # Cobro por retiro/traslado después de N gratis al mes (se suma al fijo de venta).
    retiros_gratis_mes: float = 0.0
    costo_retiro_extra_cop: float = 0.0
    retiros_hechos_mes: float = 0.0
    # Tope mensual de movimientos de un depósito de bajo monto (0 = sin tope).
    tope_movimientos_uvt: float = 0.0
    movimientos_acumulado_mes_cop: float = 0.0

    # --- valores derivados -------------------------------------------------
    @property
    def cb(self) -> float:
        """Comisión de compra como fracción."""
        return self.comision_compra_pct / 100.0

    @property
    def cs(self) -> float:
        """Comisión de venta como fracción."""
        return self.comision_venta_pct / 100.0

    @property
    def gmf_tasa(self) -> float:
        """Tasa del 4x1000 como fracción (0,004)."""
        return self.gmf_tasa_pct / 100.0

    @property
    def m(self) -> float:
        """Margen neto objetivo como fracción."""
        return self.margen_objetivo_pct / 100.0

    @property
    def red_usdt_efectiva(self) -> float:
        """Costo de red en USDT que se cobra: ``fijo_red_usdt`` solo si se mueve por la blockchain."""
        return self.fijo_red_usdt if self.usa_red_usdt else 0.0

    @property
    def tope_exento_cop(self) -> float:
        """Tope mensual exento del 4x1000 en COP (350 UVT = 18.330.900 en 2026)."""
        return self.uvt * self.gmf_exento_uvt

    @property
    def tope_movimientos_cop(self) -> float:
        """Tope mensual de movimientos en COP (210,5 UVT = 11.024.727 en Daviplata); 0 = sin tope."""
        return self.uvt * self.tope_movimientos_uvt

    def costo_retiro(self, numero_retiro: float) -> float:
        """Cobro del retiro número ``numero_retiro`` del mes (1 = el primero)."""
        return self.costo_retiro_extra_cop if numero_retiro > self.retiros_gratis_mes else 0.0

    def validar(self) -> list[str]:
        """Devuelve una lista de errores de validación (vacía si todo está bien)."""
        errores = []
        for nombre in ("comision_compra_pct", "comision_venta_pct"):
            v = getattr(self, nombre)
            if not 0 <= v < 100:
                errores.append(f"{nombre} debe estar entre 0 y 100 %.")
        for f in fields(self):
            v = getattr(self, f.name)
            if isinstance(v, bool):
                continue
            if not isinstance(v, (int, float)) or math.isnan(v) or math.isinf(v):
                errores.append(f"{f.name} no es un número válido.")
            elif v < 0:
                errores.append(f"{f.name} no puede ser negativo.")
        if self.gmf_tasa_pct >= 100:
            errores.append("gmf_tasa_pct debe ser menor que 100 %.")
        return errores


#: Metadatos de cada parámetro para la interfaz: etiqueta, unidad, estado y nota.
PARAM_INFO: dict[str, dict] = {
    "comision_compra_pct": dict(
        etiqueta="Comisión de la plataforma al comprar", unidad="%", estado="VERIFICADO",
        nota="P2P Binance USDT/COP tomando anuncios (taker): 0 % + 0,07 USDT fijos por orden, que este "
             "campo en % no incluye (≈0,05 % en 500.000 COP). Publicando (maker): 0,25 %. Spot: 0,10 %. "
             "Verificado 2026-12-01 en binance.com/es/fee/p2pFeeRate."),
    "comision_venta_pct": dict(
        etiqueta="Comisión de la plataforma al vender", unidad="%", estado="VERIFICADO",
        nota="P2P Binance USDT/COP taker: 0 % + 0,07 USDT fijos por orden (no incluido aquí); maker: "
             "0,25 %. Spot: 0,10 % (0,075 % con BNB). Verificado 2026-12-01."),
    "fijo_compra_cop": dict(
        etiqueta="Fijo por operación de compra (Fb)", unidad="COP", estado="NO VERIFICADO",
        nota="Transferencia/recarga: 0 a 3.500 COP."),
    "fijo_venta_cop": dict(
        etiqueta="Fijo por operación de venta (Fs)", unidad="COP", estado="NO VERIFICADO",
        nota="Transferencia/recarga: 0 a 3.500 COP."),
    "usa_red_usdt": dict(
        etiqueta="Mover USDT por la blockchain", unidad="sí/no", estado="SUPUESTO DE LA APP",
        nota="Actívelo solo si retira/envía USDT a otra billetera o plataforma; si compra y vende "
             "dentro de Binance P2P, el costo de red es 0."),
    "fijo_red_usdt": dict(
        etiqueta="Costo de red (USDT) (Fn)", unidad="USDT", estado="FUENTE SECUNDARIA",
        nota="TRC20 ~1 (0,5 a 2). Solo se cobra si «Mover USDT por la blockchain» está activo."),
    "gmf_tasa_pct": dict(
        etiqueta="Tasa 4x1000 (GMF)", unidad="%", estado="VERIFICADO",
        nota="0,4 % solo sobre débitos (dinero que sale). Recibir dinero no paga."),
    "gmf_entrada_activo": dict(
        etiqueta="4x1000 al pagar la compra (débito)", unidad="sí/no", estado="VERIFICADO",
        nota="Pagar la compra es un débito a un tercero; paga 0,4 % sobre lo que exceda el cupo exento."),
    "gmf_salida_activo": dict(
        etiqueta="4x1000 al retirar lo vendido (débito)", unidad="sí/no", estado="ESTIMACIÓN",
        nota="Recibir el pago de la venta es un crédito y no paga. Solo si luego retira/traslada ese "
             "dinero a un tercero hay un débito; no en ciclos reinvertidos. Interpretación del informe."),
    "uvt": dict(
        etiqueta="UVT 2026", unidad="COP", estado="VERIFICADO",
        nota="Resolución DIAN 000238 de 2025."),
    "gmf_exento_uvt": dict(
        etiqueta="Cupo mensual exento de 4x1000", unidad="UVT", estado="VERIFICADO",
        nota="Cuenta de ahorros marcada 350 UVT = 18.330.900 COP; Daviplata 65 UVT = 3.404.310. "
             "0 si la cuenta no está marcada exenta; la aplicación automática es incierta."),
    "gmf_acumulado_mes_cop": dict(
        etiqueta="Débitos ya acumulados en el mes", unidad="COP", estado="VERIFICADO",
        nota="Estado inicial del cupo exento consumido (0 a 18.330.900)."),
    "slippage_compra_cop": dict(
        etiqueta="Slippage de compra", unidad="COP/USDT", estado="ESTIMACIÓN",
        nota="P2P: 0 a 10 COP (por defecto 3). Spot <= 3.000 USDT: ~1 COP."),
    "slippage_venta_cop": dict(
        etiqueta="Slippage de venta", unidad="COP/USDT", estado="ESTIMACIÓN",
        nota="P2P: 0 a 10 COP (por defecto 3). Spot 10.000 USDT: ~12 COP."),
    "margen_objetivo_pct": dict(
        etiqueta="Margen neto objetivo (m)", unidad="%", estado="SUPUESTO DE LA APP",
        nota="Parámetro del usuario (0 a 1 %). Se usa para el precio objetivo, no para el equilibrio."),
    "colchon_cop": dict(
        etiqueta="Colchón de decisión", unidad="COP/USDT", estado="ESTIMACIÓN",
        nota="5 a 30 COP; ~ rango típico de 15 min en horario hábil."),
    "tolerancia_equilibrio_cop": dict(
        etiqueta="Tolerancia para 'EQUILIBRIO'", unidad="COP/USDT", estado="SUPUESTO DE LA APP",
        nota="Si |venta - equilibrio| <= tolerancia, el veredicto es EQUILIBRIO. No está en el informe."),
    "retiros_gratis_mes": dict(
        etiqueta="Retiros/traslados gratis al mes", unidad="n.º", estado="NO VERIFICADO",
        nota="Cada venta cuenta como un retiro; después de este número se cobra el costo siguiente."),
    "costo_retiro_extra_cop": dict(
        etiqueta="Costo por retiro tras los gratis", unidad="COP", estado="NO VERIFICADO",
        nota="Se suma al fijo de venta (Fs) desde el retiro N+1 del mes. 0 = sin cobro."),
    "retiros_hechos_mes": dict(
        etiqueta="Retiros ya hechos en el mes", unidad="n.º", estado="VERIFICADO",
        nota="Estado inicial del conteo de retiros (dato del usuario)."),
    "tope_movimientos_uvt": dict(
        etiqueta="Tope mensual de movimientos (bajo monto)", unidad="UVT", estado="VERIFICADO",
        nota="0 = sin tope. Daviplata: 210,5 UVT = 11.024.727 COP/mes (saldo, débitos y créditos). "
             "Solo advierte; no bloquea la simulación."),
    "movimientos_acumulado_mes_cop": dict(
        etiqueta="Movimientos ya acumulados en el mes", unidad="COP", estado="VERIFICADO",
        nota="Compras + ventas que ya pasaron por la billetera este mes (dato del usuario)."),
}


def parametros_con_advertencia(p: Parametros | None = None,
                               estados: dict[str, dict] | None = None) -> list[str]:
    """Etiquetas de los parámetros cuyo estado no está verificado.

    ``estados`` (opcional) reemplaza el estado/nota de algunos parámetros, p. ej. los de un
    perfil (:func:`estados_perfil_davivienda`).
    """
    salida = []
    for nombre, info in PARAM_INFO.items():
        estado = (estados or {}).get(nombre, {}).get("estado", info["estado"])
        if estado in ESTADOS_CON_ADVERTENCIA:
            salida.append(info["etiqueta"] + f" [{estado}]")
    return salida


# ---------------------------------------------------------------------------
# Perfil Davivienda + Daviplata (investigacion/investigacion_davivienda_daviplata.md)
# ---------------------------------------------------------------------------

NOMBRE_PERFIL_DAVIVIENDA = "Davivienda + Daviplata (P2P Binance)"
#: Método P2P por defecto al aplicar el perfil (clave de ``api.METODOS_PAGO``).
METODO_P2P_PERFIL_DAVIVIENDA = "Daviplata"
#: Tope de movimientos mensual de Daviplata (saldo, débitos y créditos), sección 2 del informe.
TOPE_MOVIMIENTOS_DAVIPLATA_UVT = 210.5

CUENTA_DAVIPLATA = "Daviplata (65 UVT)"
CUENTA_DAVIVIENDA_MARCADA = "Davivienda marcada (350 UVT)"
CUENTA_DAVIVIENDA_NO_MARCADA = "Davivienda no marcada (0 UVT)"
#: Cuenta desde la que sale el dinero -> UVT exentos del 4x1000 al mes (sección 3 del informe).
CUENTAS_GMF: dict[str, float] = {
    CUENTA_DAVIPLATA: 65.0,                  # art. 879 num. 25 y 27 + par. 4 ET
    CUENTA_DAVIVIENDA_MARCADA: 350.0,        # art. 879 num. 1 ET (una cuenta por titular)
    CUENTA_DAVIVIENDA_NO_MARCADA: 0.0,       # todo débito paga 0,4 %
}


def cupo_exento_cuenta(cuenta: str, uvt: float = 52_374.0) -> float:
    """Cupo mensual exento del 4x1000 en COP según la cuenta que se debita.

    Daviplata 65 UVT (3.404.310 en 2026), Davivienda marcada 350 UVT (18.330.900),
    Davivienda no marcada 0. Lanza ``KeyError`` si la cuenta no existe.
    """
    return CUENTAS_GMF[cuenta] * uvt


def perfil_davivienda(cuenta: str = CUENTA_DAVIPLATA) -> dict:
    """Campos de :class:`Parametros` del perfil Davivienda + Daviplata (sección 6 del informe).

    Compra: débito (Daviplata/Davivienda -> banco del vendedor por Bre-B/Transfiya) con 4x1000
    sobre el exceso del cupo de la cuenta elegida. Venta: el abono (crédito) no genera 4x1000.
    """
    return dict(
        fijo_compra_cop=0.0, fijo_venta_cop=0.0,
        usa_red_usdt=False,  # compra y venta dentro de Binance P2P: sin costo de red
        gmf_entrada_activo=True, gmf_salida_activo=False,
        gmf_exento_uvt=CUENTAS_GMF[cuenta],
        retiros_gratis_mes=4.0, costo_retiro_extra_cop=0.0,
        tope_movimientos_uvt=TOPE_MOVIMIENTOS_DAVIPLATA_UVT,
    )


def estados_perfil_davivienda(cuenta: str = CUENTA_DAVIPLATA) -> dict[str, dict]:
    """Estado de confianza y nota de cada parámetro del perfil, según las etiquetas del informe."""
    est = {
        "fijo_compra_cop": dict(
            estado="VERIFICADO" if cuenta == CUENTA_DAVIPLATA else "NO VERIFICADO",
            nota="0: Daviplata -> otros bancos por Bre-B/Transfiya $0 [VERIFICADO]. Desde Davivienda por "
                 "ACH depende del plan: 0 a 8.700 [NO VERIFICADO / ESTIMACIÓN]."),
        "fijo_venta_cop": dict(
            estado="VERIFICADO",
            nota="0: recibir PSE/QR/Bre-B y Davivienda <-> Daviplata $0 [VERIFICADO]. "
                 "3.300 solo si consigna por ventanilla [ESTIMACIÓN]."),
        "gmf_entrada_activo": dict(
            estado="VERIFICADO",
            nota="El pago de la compra es un débito: 0,4 % sobre lo que exceda el cupo de la cuenta."),
        "gmf_salida_activo": dict(
            estado="ESTIMACIÓN",
            nota="No: recibir el pago de la venta es un crédito y no causa 4x1000 (lectura del art. 871 "
                 "ET, no releído). Active si luego retira/traslada ese dinero."),
        "gmf_exento_uvt": dict(
            estado={CUENTA_DAVIPLATA: "VERIFICADO", CUENTA_DAVIVIENDA_MARCADA: "ESTIMACIÓN",
                    CUENTA_DAVIVIENDA_NO_MARCADA: "VERIFICADO"}.get(cuenta, "ESTIMACIÓN"),
            nota="Daviplata 65 UVT = 3.404.310 [VERIFICADO]; Davivienda marcada 350 UVT = 18.330.900 "
                 "(combinación con Daviplata: ESTIMACIÓN); no marcada 0. Cada salto entre productos "
                 "consume cupo otra vez."),
        "retiros_gratis_mes": dict(
            estado="CONTRADICTORIO",
            nota="«4 gratis y luego 2.000 + IVA» venía de un borrador; la tarifa oficial de Daviplata "
                 "muestra retiros $0 ilimitados."),
        "costo_retiro_extra_cop": dict(
            estado="CONTRADICTORIO",
            nota="0 por defecto (oficial: $0). Rango 0 a 2.380 (2.000 + IVA) por retiro tras 4 gratis "
                 "si su plan lo cobra [NO VERIFICADO]."),
        "tope_movimientos_uvt": dict(
            estado="VERIFICADO",
            nota="Daviplata: 210,5 UVT = 11.024.727 COP/mes de saldo, débitos y créditos. La simulación "
                 "advierte si compras + ventas lo superan. Ponga 0 si nada pasa por Daviplata."),
    }
    return est


# ---------------------------------------------------------------------------
# Fórmulas del informe (sección 5), con fracciones
# ---------------------------------------------------------------------------

def resultado_ida_y_vuelta(C, Pb, Ps, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0,
                           Fb=0.0, Fs=0.0, Fn=0.0):
    """Ganancia neta en COP y USDT recibidos de una ida y vuelta (fórmulas 1 a 5).

    Devuelve la tupla ``(ganancia, Q)``, igual que el esquema del informe.
    """
    C_neto = C / (1 + g_in) - Fb
    Q = C_neto / (Pb * (1 + cb)) - Fn
    R = Q * Ps * (1 - cs) - Fs
    N = R * (1 - g_out)
    return N - C, Q


def usdt_recibidos(C, Pb, cb=0.0, g_in=0.004, Fb=0.0, Fn=0.0):
    """USDT netos recibidos ``Q`` (fórmula 2)."""
    C_neto = C / (1 + g_in) - Fb
    return C_neto / (Pb * (1 + cb)) - Fn


def precio_minimo_venta(C, Pb, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0,
                        Fb=0.0, Fs=0.0, Fn=0.0, m=0.0):
    """Precio efectivo mínimo de venta ``Ps_min`` para obtener el margen ``m``.

    Con ``m = 0`` es el punto de equilibrio puro.
    """
    Q = usdt_recibidos(C, Pb, cb, g_in, Fb, Fn)
    if Q <= 0:
        raise ValueError("Los costos fijos consumen todo el monto: Q <= 0.")
    return (C * (1 + m) / (1 - g_out) + Fs) / ((1 - cs) * Q)


def precio_maximo_compra(C, Ps, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0,
                         Fb=0.0, Fs=0.0, Fn=0.0, m=0.0):
    """Precio efectivo máximo de compra ``Pb_max`` dado el precio de venta ``Ps``.

    Despeja ``Pb`` de ``N = C(1+m)`` con las fórmulas 1 a 4. Sin fijos se reduce
    exactamente a la fórmula del informe (ver :func:`precio_maximo_compra_simple`).
    """
    C_neto = C / (1 + g_in) - Fb
    Q_req = (C * (1 + m) / (1 - g_out) + Fs) / (Ps * (1 - cs))
    if C_neto <= 0:
        raise ValueError("El fijo de compra consume todo el capital.")
    return C_neto / ((1 + cb) * (Q_req + Fn))


def precio_maximo_compra_simple(Ps, cb=0.0, cs=0.0, g_in=0.004, g_out=0.0, m=0.0):
    """Fórmula simplificada del informe (sin fijos):
    ``Pb_max = Ps(1-cs)(1-g_out) / ((1+cb)(1+g_in)(1+m))``."""
    return Ps * (1 - cs) * (1 - g_out) / ((1 + cb) * (1 + g_in) * (1 + m))


def factor_equilibrio(cb=0.0, cs=0.0, g_in=0.004, g_out=0.0):
    """Factor ``k = (1+cb)(1+g_in) / ((1-cs)(1-g_out))`` que debe subir el precio."""
    return (1 + cb) * (1 + g_in) / ((1 - cs) * (1 - g_out))


def gmf_efectivo(monto, exento_restante, tasa=0.004):
    """Tasa de 4x1000 efectiva sobre ``monto`` según el cupo exento restante.

    ``g = tasa * max(0, monto - exento_restante) / monto`` (sección 5.2). Se conserva por
    compatibilidad; el motor usa :func:`debito_con_gmf` y :func:`monto_desde_debito`, que
    distinguen el monto transferido (base del impuesto y del cupo) del total debitado.
    """
    if monto <= 0:
        return 0.0
    return tasa * max(0.0, monto - max(0.0, exento_restante)) / monto


def debito_con_gmf(X, restante, tasa=0.004):
    """Débito de ``X`` COP transferidos a un tercero: devuelve ``(C, gmf)``.

    ``gmf = tasa * max(0, X - max(0, restante))`` y ``C = X + gmf`` es lo que sale de la cuenta.
    El cupo exento consumido por el débito es ``X`` (el GMF no consume cupo).
    """
    gmf = tasa * max(0.0, X - max(0.0, restante))
    return X + gmf, gmf


def monto_desde_debito(C, restante, tasa=0.004):
    """Inversa cerrada de :func:`debito_con_gmf`: de ``C`` COP que salen, devuelve ``(X, gmf)``.

    Si ``C <= restante`` todo es exento (``X = C``, ``gmf = 0``); si no,
    ``X = (C + tasa * restante) / (1 + tasa)`` y ``gmf = C - X``.
    """
    r = max(0.0, restante)
    if C <= r:
        return C, 0.0
    X = (C + tasa * r) / (1 + tasa)
    return X, C - X


def _retiro_para_neto(N, restante, tasa):
    """Retiro ``R`` tal que ``R - tasa*max(0, R - restante) = N`` (inversa de la salida)."""
    r = max(0.0, restante)
    if N <= r:
        return N
    return (N - tasa * r) / (1 - tasa)


def _gmf_salida_en_objetivo(C, m, restante, tasa):
    """GMF de salida efectivo (fracción de ``R``) cuando el neto es ``N = C(1+m)``.

    Cerrado: ``R = N`` si cabe en el cupo; si no, ``R = (N - tasa*restante)/(1 - tasa)``.
    """
    N = C * (1 + m)
    R = _retiro_para_neto(N, restante, tasa)
    return (R - N) / R if R > 0 else 0.0


# ---------------------------------------------------------------------------
# Operaciones y simulación secuencial
# ---------------------------------------------------------------------------

@dataclass
class Operacion:
    """Una operación simulada compra -> venta con precios cotizados (COP/USDT)."""

    precio_compra: float
    precio_venta: float
    monto: float
    unidad: str = "COP"  # "COP" o "USDT"

    def capital_cop(self) -> float:
        """Capital ``C`` en COP. Si el monto es en USDT se valora al precio de compra cotizado."""
        if self.unidad.upper() == "USDT":
            return self.monto * self.precio_compra
        return self.monto


#: Nombres de cada costo en :meth:`ResultadoOperacion.costos` (tablas, gráficos, exportación).
COSTO_COMISION_COMPRA = "Comisión compra"
COSTO_GMF_COMPRA = "4x1000 al pagar la compra"
COSTO_RED = "Costo de red (USDT)"
COSTO_SLIPPAGE_COMPRA = "Slippage compra"
COSTO_SLIPPAGE_VENTA = "Slippage venta"
COSTO_COMISION_VENTA = "Comisión venta"
COSTO_GMF_RETIRO = "4x1000 al retirar lo vendido"
COSTO_FIJOS = "Fijos COP"


@dataclass
class ResultadoOperacion:
    """Desglose completo de una operación. Montos en COP salvo que se indique."""

    indice: int
    operacion: Operacion
    capital: float              # C: sale de la cuenta (incluye el GMF de entrada)
    precio_compra_ef: float     # Pb
    precio_venta_ef: float      # Ps
    g_in: float                 # fracción efectiva
    g_out: float
    usdt_brutos: float          # antes de la red
    usdt_netos: float           # Q
    costo_bruto: float          # USDT brutos * precio de compra cotizado
    comision_compra: float
    gmf_entrada: float
    red: float                  # Fn valorado al precio de venta cotizado
    slippage_compra: float
    slippage_venta: float
    ingreso_bruto: float        # Q * precio de venta cotizado
    comision_venta: float
    gmf_salida: float
    fijos: float                # Fb + Fs
    neto_final: float           # N
    neto_cop: float             # N - C
    neto_pct: float             # N/C - 1 (fracción)
    movimiento_precio: float    # USDT brutos * (venta - compra) cotizados
    ps_min: float               # equilibrio, precio de venta COTIZADO
    ps_objetivo: float          # con margen m, cotizado
    pb_max: float               # precio máximo de compra cotizado
    margen_equilibrio: float    # venta cotizada - ps_min (COP/USDT)
    spread_minimo: float        # ps_min - compra cotizada
    acumulado_antes: float
    acumulado_despues: float
    veredicto: str
    costo_retiro: float = 0.0           # parte de ``fijos`` cobrada por retiro tras los gratis
    tope_movimientos: float = 0.0       # tope mensual de movimientos (COP); 0 = sin tope
    movimientos_antes: float = 0.0      # compras + ventas acumuladas en la billetera
    movimientos_despues: float = 0.0
    pago_compra: float = 0.0            # X de la compra: transferido (base del 4x1000 y del cupo)
    ingreso_venta: float = 0.0          # R: pago de la venta que entra a la cuenta (crédito)
    retiro: float = 0.0                 # R retirado a un tercero si gmf_salida_activo, si no 0
    dinero_sale: float = 0.0            # débitos de la operación (pagan 4x1000): C + retiro + GMF
    dinero_entra: float = 0.0           # créditos de la operación (no pagan 4x1000): R
    ps_min_sin_cupo: float = 0.0        # equilibrio cotizado si el 4x1000 se cobrara completo
    spread_min_sin_cupo: float = 0.0    # ps_min_sin_cupo - compra cotizada (COP/USDT)
    margen_min_sin_cupo_pct: float = 0.0  # spread_min_sin_cupo / compra cotizada (fracción)

    @property
    def supera_tope_movimientos(self) -> bool:
        """``True`` si tras esta operación el acumulado de movimientos supera el tope mensual."""
        return self.tope_movimientos > 0 and self.movimientos_despues > self.tope_movimientos + 1e-6

    @property
    def cupo_consumido(self) -> float:
        """Débitos de esta operación que cuentan para el cupo exento (los ``X``, sin el GMF)."""
        return self.acumulado_despues - self.acumulado_antes

    def costos(self) -> dict[str, float]:
        """Costos por concepto (todos positivos), en COP."""
        return {
            COSTO_COMISION_COMPRA: self.comision_compra,
            COSTO_GMF_COMPRA: self.gmf_entrada,
            COSTO_RED: self.red,
            COSTO_SLIPPAGE_COMPRA: self.slippage_compra,
            COSTO_SLIPPAGE_VENTA: self.slippage_venta,
            COSTO_COMISION_VENTA: self.comision_venta,
            COSTO_GMF_RETIRO: self.gmf_salida,
            COSTO_FIJOS: self.fijos,
        }

    @property
    def costo_total(self) -> float:
        """Suma de todos los costos de la operación."""
        return sum(self.costos().values())


def analizar_operacion(op: Operacion, p: Parametros, acumulado_mes: float = 0.0,
                       indice: int = 1, movimientos_mes: float | None = None,
                       numero_retiro: float | None = None) -> ResultadoOperacion:
    """Calcula el resultado neto de una operación compra -> venta.

    ``acumulado_mes`` son los débitos ya hechos en el mes (para el cupo exento
    del 4x1000). El resultado incluye ``acumulado_despues``. ``movimientos_mes``
    (por defecto ``p.movimientos_acumulado_mes_cop``) lleva el acumulado de compras +
    ventas para el tope de un depósito de bajo monto, y ``numero_retiro`` (por defecto
    ``p.retiros_hechos_mes + 1``) decide si la venta paga el costo de retiro.

    4x1000 exacto (solo débitos):

    * **Pagar la compra** (``gmf_entrada_activo``): ``C`` es todo lo que sale de la cuenta e
      incluye el GMF. Con :func:`monto_desde_debito` se obtiene ``X`` (lo transferido) y el
      GMF; ``g_in = GMF / X`` para que ``C/(1+g_in) = X`` y las fórmulas del informe sigan iguales.
    * **Recibir la venta** (``R``) es un crédito: nunca paga 4x1000.
    * **Retirar lo vendido** (``gmf_salida_activo``): se transfieren los ``R`` COP a un tercero
      (``X = R``) y el banco debita además ``GMF = tasa*max(0, R - restante)``
      (:func:`debito_con_gmf`); el neto es ``N = R - GMF = R(1 - g_out)``. Con el cupo agotado
      es exactamente la fórmula del informe ``N = R(1 - 0,004)``.

    El cupo exento se consume con los ``X`` (no con el GMF).
    """
    if op.precio_compra <= 0 or op.precio_venta <= 0 or op.monto <= 0:
        raise ValueError(f"Operación {indice}: precios y monto deben ser mayores que 0.")
    if movimientos_mes is None:
        movimientos_mes = p.movimientos_acumulado_mes_cop
    if numero_retiro is None:
        numero_retiro = p.retiros_hechos_mes + 1
    cb, cs, tasa = p.cb, p.cs, p.gmf_tasa
    costo_retiro = p.costo_retiro(numero_retiro)
    Fb, Fs, Fn = p.fijo_compra_cop, p.fijo_venta_cop + costo_retiro, p.red_usdt_efectiva
    Pb_q, Ps_q = op.precio_compra, op.precio_venta
    Pb = Pb_q + p.slippage_compra_cop
    Ps = Ps_q - p.slippage_venta_cop
    if Ps <= 0:
        raise ValueError(f"Operación {indice}: el slippage de venta supera el precio.")
    C = op.capital_cop()
    tope = p.tope_exento_cop
    acum = acumulado_antes = acumulado_mes

    # Entrada: pagar la compra es un débito (C ya incluye el GMF).
    if p.gmf_entrada_activo:
        X_in, gmf_in = monto_desde_debito(C, tope - acum, tasa)
        acum += X_in
    else:
        X_in, gmf_in = C, 0.0
    g_in = gmf_in / X_in
    C_neto = X_in - Fb                     # = C/(1+g_in) - Fb
    if C_neto <= 0:
        raise ValueError(f"Operación {indice}: el fijo de compra supera el capital.")
    Qb = C_neto / (Pb * (1 + cb))
    Q = Qb - Fn
    if Q <= 0:
        raise ValueError(f"Operación {indice}: el fijo de red supera los USDT comprados.")

    # Salida: el pago de la venta entra (crédito, sin 4x1000); retirarlo es otro débito.
    R = Q * Ps * (1 - cs) - Fs
    restante_salida = tope - acum
    if p.gmf_salida_activo and R > 0:
        _, gmf_out = debito_con_gmf(R, restante_salida, tasa)
        acum += R
        g_out = gmf_out / R
    else:
        gmf_out = g_out = 0.0
    N = R - gmf_out                        # = R(1 - g_out)

    # Equilibrio y objetivos (con las tasas de GMF que regirían en ese punto)
    if p.gmf_salida_activo:
        g_out_eq = _gmf_salida_en_objetivo(C, 0.0, restante_salida, tasa)
        g_out_obj = _gmf_salida_en_objetivo(C, p.m, restante_salida, tasa)
    else:
        g_out_eq = g_out_obj = 0.0
    ps_min_ef = precio_minimo_venta(C, Pb, cb, cs, g_in, g_out_eq, Fb, Fs, Fn, 0.0)
    ps_obj_ef = precio_minimo_venta(C, Pb, cb, cs, g_in, g_out_obj, Fb, Fs, Fn, p.m)
    pb_max_ef = precio_maximo_compra(C, Ps, cb, cs, g_in, g_out_eq, Fb, Fs, Fn, 0.0)
    ps_min = ps_min_ef + p.slippage_venta_cop
    margen = Ps_q - ps_min
    # Mismo equilibrio si el cupo ya estuviera agotado (4x1000 completo en cada débito activo).
    ps_min_sin_cupo = precio_minimo_venta(
        C, Pb, cb, cs, tasa if p.gmf_entrada_activo else 0.0, tasa if p.gmf_salida_activo else 0.0,
        Fb, Fs, Fn, 0.0) + p.slippage_venta_cop

    neto = N - C
    if abs(margen) <= p.tolerancia_equilibrio_cop:
        veredicto = "EQUILIBRIO"
    elif neto > 0:
        veredicto = "GANA"
    else:
        veredicto = "PIERDE"

    return ResultadoOperacion(
        indice=indice, operacion=op, capital=C,
        precio_compra_ef=Pb, precio_venta_ef=Ps, g_in=g_in, g_out=g_out,
        usdt_brutos=Qb, usdt_netos=Q,
        costo_bruto=Qb * Pb_q,
        comision_compra=C_neto - C_neto / (1 + cb),
        gmf_entrada=gmf_in,
        red=Fn * Ps_q,
        slippage_compra=Qb * p.slippage_compra_cop,
        slippage_venta=Q * p.slippage_venta_cop,
        ingreso_bruto=Q * Ps_q,
        comision_venta=Q * Ps * cs,
        gmf_salida=gmf_out,
        fijos=Fb + Fs,
        neto_final=N, neto_cop=neto, neto_pct=N / C - 1,
        movimiento_precio=Qb * (Ps_q - Pb_q),
        ps_min=ps_min, ps_objetivo=ps_obj_ef + p.slippage_venta_cop,
        pb_max=pb_max_ef - p.slippage_compra_cop,
        margen_equilibrio=margen, spread_minimo=ps_min - Pb_q,
        acumulado_antes=acumulado_antes, acumulado_despues=acum,
        veredicto=veredicto,
        costo_retiro=costo_retiro,
        tope_movimientos=p.tope_movimientos_cop,
        movimientos_antes=movimientos_mes,
        # Débito de la compra (C) + crédito de la venta (R) pasan por la billetera.
        movimientos_despues=movimientos_mes + C + max(R, 0.0),
        pago_compra=X_in,
        ingreso_venta=R,
        retiro=R if p.gmf_salida_activo and R > 0 else 0.0,
        dinero_sale=C + (R + gmf_out if p.gmf_salida_activo and R > 0 else 0.0),
        dinero_entra=max(R, 0.0),
        ps_min_sin_cupo=ps_min_sin_cupo,
        spread_min_sin_cupo=ps_min_sin_cupo - Pb_q,
        margen_min_sin_cupo_pct=(ps_min_sin_cupo - Pb_q) / Pb_q,
    )


@dataclass
class Resumen:
    """Totales y estadísticas de una simulación."""

    capital_total: float
    neto_total: float
    neto_pct_total: float
    costos_totales: dict[str, float]
    movimiento_total: float
    mejor: ResultadoOperacion
    peor: ResultadoOperacion
    n_gana: int
    n_pierde: int
    n_equilibrio: int
    n_con_colchon: int
    acumulado_final: float
    cupo_agotado_en: int | None      # índice de la operación donde se agotó el cupo
    cobro_dominante: str
    spread_min_min: float
    spread_min_max: float
    spread_min_prom: float
    resultados: list[ResultadoOperacion] = field(repr=False, default_factory=list)
    tope_movimientos: float = 0.0               # COP; 0 = sin tope
    tope_movimientos_uvt: float = 0.0
    movimientos_final: float = 0.0
    tope_movimientos_superado_en: int | None = None  # 0 = ya superado al iniciar
    # Subida mínima para no perder si el cupo exento del 4x1000 estuviera agotado.
    spread_min_sin_cupo_prom: float = 0.0       # COP/USDT
    spread_min_sin_cupo_max: float = 0.0
    margen_min_sin_cupo_pct_prom: float = 0.0   # fracción sobre el precio de compra cotizado
    margen_min_sin_cupo_pct_max: float = 0.0
    tope_exento: float = 0.0                    # cupo exento mensual en COP
    acumulado_inicial: float = 0.0              # débitos del mes antes de estas operaciones


def margen_minimo_sin_cupo(p: Parametros, precio_compra: float,
                           capital: float = 1_000_000.0) -> tuple[float, float, float]:
    """Subida mínima para no perder si el 4x1000 se cobra completo (cupo exento agotado).

    Devuelve ``(ps_min, spread_cop, pct)``: precio de venta cotizado mínimo, diferencia con el
    precio de compra cotizado (COP/USDT) y esa diferencia como fracción del precio de compra.
    Usa las mismas comisiones, fijos, red y slippage de ``p``. Sin fijos ni slippage ``pct`` es
    ``factor_equilibrio(cb, cs, tasa, g_out) - 1`` (≈ 0,40 % con solo la compra gravada,
    ≈ 0,80 % con compra y retiro).
    """
    r = analizar_operacion(Operacion(precio_compra, precio_compra, capital), p,
                           acumulado_mes=p.tope_exento_cop)
    return r.ps_min_sin_cupo, r.spread_min_sin_cupo, r.margen_min_sin_cupo_pct


def margen_minimo_sin_cupo_simple(p: Parametros) -> float:
    """Fracción mínima de subida con el cupo agotado, sin fijos, red ni slippage."""
    return factor_equilibrio(p.cb, p.cs, p.gmf_tasa if p.gmf_entrada_activo else 0.0,
                             p.gmf_tasa if p.gmf_salida_activo else 0.0) - 1


def aviso_cupo_gmf(resumen: Resumen, p: Parametros) -> str:
    """Advertencia cuando se agota el cupo mensual exento del 4x1000 (vacía si no aplica).

    Aplica si algún débito paga 4x1000 y el cupo ya estaba agotado al iniciar, se agota en una
    operación o el acumulado final lo supera. Incluye la subida mínima con el cupo agotado.
    """
    if not (p.gmf_entrada_activo or p.gmf_salida_activo) or p.gmf_tasa <= 0:
        return ""
    tope = resumen.tope_exento
    en = resumen.cupo_agotado_en
    if en is None and resumen.acumulado_final <= tope + 1e-6:
        return ""
    cupo = f"{fmt_num(p.gmf_exento_uvt, 0)} UVT = {fmt_cop(tope)}"
    tasa = f"{fmt_num(p.gmf_tasa_pct, 2)} %"
    if tope <= 0:
        donde = f"⚠ Su cuenta no tiene cupo mensual exento de 4x1000 ({cupo}): cada débito paga {tasa}."
    elif en == 0:
        donde = (f"⚠ El cupo mensual exento de 4x1000 ({cupo}) ya estaba agotado al iniciar: desde la "
                 f"operación #1 cada débito paga {tasa}.")
    else:
        donde = (f"⚠ Superó el cupo mensual exento de 4x1000 ({cupo}) en la operación #{en or 1}: desde "
                 f"ahí cada débito paga {tasa}.")
    return (f"{donde} Para no perder necesita vender al menos "
            f"{fmt_pct(resumen.margen_min_sin_cupo_pct_prom, 2)} (≈ {fmt_cop(resumen.spread_min_sin_cupo_prom, 2)} "
            f"por USDT) por encima de lo que compró.")


def aviso_tope_movimientos(resumen: Resumen) -> str:
    """Advertencia si el acumulado de movimientos supera el tope mensual (vacía si no aplica)."""
    tope = resumen.tope_movimientos
    if tope <= 0 or resumen.tope_movimientos_superado_en is None:
        return ""
    donde = ("ya estaba superado al iniciar"
             if resumen.tope_movimientos_superado_en == 0
             else f"se supera en la operación #{resumen.tope_movimientos_superado_en}")
    return (f"⚠ Tope mensual de movimientos de la billetera (Daviplata: "
            f"{fmt_num(resumen.tope_movimientos_uvt, 1)} UVT = {fmt_cop(tope)}): {donde}; acumulado de "
            f"compras + ventas {fmt_cop(resumen.movimientos_final)}. Daviplata no permitiría completar esas "
            f"operaciones en el mes: reparta el flujo con la cuenta Davivienda o reduzca montos.")


def simular(operaciones: list[Operacion], p: Parametros) -> tuple[list[ResultadoOperacion], Resumen]:
    """Simula las operaciones en orden, llevando el acumulado mensual del 4x1000."""
    if not operaciones:
        raise ValueError("No hay operaciones para simular.")
    resultados = []
    acum = p.gmf_acumulado_mes_cop
    cupo_agotado_en = None if acum < p.tope_exento_cop else 0
    movs = p.movimientos_acumulado_mes_cop
    tope_movs = p.tope_movimientos_cop
    tope_superado_en = 0 if tope_movs > 0 and movs > tope_movs else None
    for i, op in enumerate(operaciones, start=1):
        r = analizar_operacion(op, p, acum, i, movimientos_mes=movs,
                               numero_retiro=p.retiros_hechos_mes + i)
        resultados.append(r)
        if cupo_agotado_en is None and r.acumulado_despues >= p.tope_exento_cop and (
                p.gmf_entrada_activo or p.gmf_salida_activo):
            cupo_agotado_en = i
        if tope_superado_en is None and r.supera_tope_movimientos:
            tope_superado_en = i
        acum = r.acumulado_despues
        movs = r.movimientos_despues

    capital = sum(r.capital for r in resultados)
    neto = sum(r.neto_cop for r in resultados)
    costos: dict[str, float] = {}
    for r in resultados:
        for k, v in r.costos().items():
            costos[k] = costos.get(k, 0.0) + v
    spreads = [r.spread_minimo for r in resultados]
    sin_cupo = [r.spread_min_sin_cupo for r in resultados]
    sin_cupo_pct = [r.margen_min_sin_cupo_pct for r in resultados]
    resumen = Resumen(
        capital_total=capital,
        neto_total=neto,
        neto_pct_total=neto / capital if capital else 0.0,
        costos_totales=costos,
        movimiento_total=sum(r.movimiento_precio for r in resultados),
        mejor=max(resultados, key=lambda r: r.neto_cop),
        peor=min(resultados, key=lambda r: r.neto_cop),
        n_gana=sum(r.veredicto == "GANA" for r in resultados),
        n_pierde=sum(r.veredicto == "PIERDE" for r in resultados),
        n_equilibrio=sum(r.veredicto == "EQUILIBRIO" for r in resultados),
        n_con_colchon=sum(r.margen_equilibrio >= p.colchon_cop for r in resultados),
        acumulado_final=acum,
        cupo_agotado_en=cupo_agotado_en,
        cobro_dominante=max(costos, key=costos.get),
        spread_min_min=min(spreads),
        spread_min_max=max(spreads),
        spread_min_prom=sum(spreads) / len(spreads),
        resultados=resultados,
        tope_movimientos=tope_movs,
        tope_movimientos_uvt=p.tope_movimientos_uvt,
        movimientos_final=movs,
        tope_movimientos_superado_en=tope_superado_en,
        spread_min_sin_cupo_prom=sum(sin_cupo) / len(sin_cupo),
        spread_min_sin_cupo_max=max(sin_cupo),
        margen_min_sin_cupo_pct_prom=sum(sin_cupo_pct) / len(sin_cupo_pct),
        margen_min_sin_cupo_pct_max=max(sin_cupo_pct),
        tope_exento=p.tope_exento_cop,
        acumulado_inicial=p.gmf_acumulado_mes_cop,
    )
    return resultados, resumen


# ---------------------------------------------------------------------------
# Ciclo como maker: vender USDT primero por COP y recomprarlos más barato
# ---------------------------------------------------------------------------

@dataclass
class ResultadoMaker:
    """Resultado del ciclo vender -> recomprar. Los montos de capital están en USDT."""

    capital_inicial: float       # USDT que se ponen a la venta
    tasa_venta: float            # COP por USDT al que se vende
    cop_recibidos: float         # COP recibidos (crédito, sin 4x1000): capital_inicial * tasa_venta
    gmf_pct: float               # 4x1000 en porcentaje (0,4)
    gmf_cop: float               # 4x1000 del débito de la recompra (sobre lo que excede el cupo)
    tasa_compra: float           # COP por USDT al que se recompra
    usdt_recomprados: float      # cop_pagados / tasa_compra
    comision_pct: float          # comisión de la plataforma en porcentaje (0,5 = 2 × maker 0,25)
    comision: float              # usdt_recomprados * comision_pct / 100
    capital_final: float         # usdt_recomprados - comision - red_usdt
    ganancia_neta: float         # capital_final - capital_inicial
    ganancia_pct: float          # fracción sobre el capital inicial
    tasa_compra_max: float       # recompra más cara con la que no se pierde
    tasa_venta_min: float        # venta más barata con la que no se pierde
    veredicto: str               # GANA / PIERDE / EQUILIBRIO
    cop_pagados: float = 0.0     # X: pesos que recibe el vendedor (cop_recibidos - gmf_cop)
    cupo_restante_cop: float = 0.0   # cupo exento disponible antes de la recompra
    cupo_consumido: float = 0.0  # parte del cupo exento usada por la recompra: min(X, cupo)
    red_usdt: float = 0.0        # costo de red restado al final (0 = operación interna)
    margen_minimo_pct: float = 0.0           # 1 - tasa_compra_max / tasa_venta
    margen_minimo_sin_cupo_pct: float = 0.0  # lo mismo con el cupo exento agotado

    def montos_mostrados(self) -> tuple[int, int, int]:
        """``(COP recibidos, COP pagados, 4x1000)`` redondeados a pesos y que cuadran.

        Se redondean recibidos y pagados; el 4x1000 mostrado es su diferencia (difiere del
        valor exacto en menos de 1 COP), así «recibidos = pagados + 4x1000» siempre cuadra.
        """
        recibidos, pagados = round(self.cop_recibidos), round(self.cop_pagados)
        return recibidos, pagados, recibidos - pagados


#: Comisión de plataforma por defecto del ciclo maker (%): dos órdenes maker (venta y recompra) de
#: 0,25 % cada una = 0,50 %. Tarifa pública de Binance P2P para USDT/COP verificada el 2026-12-01 en
#: https://www.binance.com/es/fee/p2pFeeRate (antes la app usaba 0,4 %). Ver :mod:`simulador.comisiones`.
COMISION_MAKER_CICLO_PCT = 0.5


def calcular_maker(capital_usdt: float, tasa_venta: float, tasa_compra: float,
                   comision_pct: float = COMISION_MAKER_CICLO_PCT, gmf_pct: float = 0.4,
                   cupo_restante_cop: float = 0.0, red_usdt: float = 0.0) -> ResultadoMaker:
    """Ciclo como maker: se venden USDT por COP y se recompran más barato.

        COP recibidos    = Capital * Tasa venta               (crédito: no paga 4x1000)
        X, 4x1000        = monto_desde_debito(COP recibidos, cupo_restante, h)
                           (recomprar es el débito: sale todo el saldo; el vendedor recibe X)
        USDT recomprados = X / Tasa compra
        Comisión         = USDT recomprados * comisión de la plataforma (0,5 % = maker 0,25 % × 2)
        Capital final    = USDT recomprados - Comisión - red_usdt
        Ganancia neta    = Capital final - Capital inicial

    Con plataforma ``g`` y 4x1000 ``h`` (``X`` depende solo de los COP recibidos):
    ``Tasa compra máx = X(1-g)/(Capital + red)``; para la venta mínima,
    ``Xreq = Tasa compra*(Capital + red)/(1-g)``, ``COP mín = Xreq`` si cabe en el cupo y si no
    ``Xreq(1+h) - h*cupo``, y ``Tasa venta mín = COP mín / Capital``. Con cupo 0 y red 0 son
    ``Tasa venta*(1-g)/(1+h)`` y ``Tasa compra*(1+h)/(1-g)``.
    """
    if capital_usdt <= 0 or tasa_venta <= 0 or tasa_compra <= 0:
        raise ValueError("Capital y tasas deben ser mayores que 0.")
    if not 0 <= comision_pct < 100 or not 0 <= gmf_pct < 100:
        raise ValueError("Las comisiones deben estar entre 0 y 100 %.")
    if red_usdt < 0 or cupo_restante_cop < 0:
        raise ValueError("El costo de red y el cupo restante no pueden ser negativos.")
    g, h = comision_pct / 100.0, gmf_pct / 100.0
    cupo = cupo_restante_cop
    cop = capital_usdt * tasa_venta
    X, gmf = monto_desde_debito(cop, cupo, h)
    recomprados = X / tasa_compra
    comision = recomprados * g
    final = recomprados - comision - red_usdt
    ganancia = final - capital_usdt
    if abs(ganancia) < 5e-9 * capital_usdt:
        veredicto = "EQUILIBRIO"
    else:
        veredicto = "GANA" if ganancia > 0 else "PIERDE"
    necesario = capital_usdt + red_usdt          # USDT que deben quedar tras la comisión
    tasa_compra_max = X * (1 - g) / necesario
    x_req = tasa_compra * necesario / (1 - g)
    cop_min = x_req if x_req <= cupo else x_req * (1 + h) - h * cupo
    tasa_compra_max_sin_cupo = cop / (1 + h) * (1 - g) / necesario
    return ResultadoMaker(
        capital_inicial=capital_usdt, tasa_venta=tasa_venta, cop_recibidos=cop,
        gmf_pct=gmf_pct, gmf_cop=gmf,
        tasa_compra=tasa_compra, usdt_recomprados=recomprados, comision_pct=comision_pct,
        comision=comision, capital_final=final, ganancia_neta=ganancia,
        ganancia_pct=ganancia / capital_usdt,
        tasa_compra_max=tasa_compra_max,
        tasa_venta_min=cop_min / capital_usdt,
        veredicto=veredicto,
        cop_pagados=X, cupo_restante_cop=cupo, cupo_consumido=min(X, cupo), red_usdt=red_usdt,
        margen_minimo_pct=1 - tasa_compra_max / tasa_venta,
        margen_minimo_sin_cupo_pct=1 - tasa_compra_max_sin_cupo / tasa_venta,
    )


# ---------------------------------------------------------------------------
# Formato y conclusiones
# ---------------------------------------------------------------------------

def fmt_num(x: float, dec: int = 0) -> str:
    """Formatea un número al estilo colombiano: 1.234.567,89."""
    s = f"{x:,.{dec}f}"
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def fmt_cop(x: float, dec: int = 0, signo: bool = False) -> str:
    """Formatea pesos: ``$ 1.234.567`` (con signo opcional)."""
    texto = fmt_num(abs(x), dec)
    if x < 0 and round(abs(x), dec) != 0:
        return f"-$ {texto}"
    return f"{'+' if signo else ''}$ {texto}"


def fmt_pct(frac: float, dec: int = 3, signo: bool = False) -> str:
    """Formatea una fracción como porcentaje: 0,00803 -> ``0,803 %``."""
    pre = "+" if signo and frac > 0 else ""
    return f"{pre}{fmt_num(frac * 100, dec)} %"


def fmt_compacto(x: float) -> str:
    """Formato corto para ejes y etiquetas: ``$ 13,2 mil``, ``$ 1,25 M``."""
    a = abs(x)
    s = "-" if x < 0 else ""
    if a >= 1_000_000:
        return f"{s}$ {fmt_num(a / 1_000_000, 2)} M"
    if a >= 1_000:
        return f"{s}$ {fmt_num(a / 1_000, 1)} mil"
    return f"{s}$ {fmt_num(a, 0)}"


def lineas_desglose(r: ResultadoOperacion) -> list[tuple[str, str]]:
    """Desglose línea por línea de una operación como pares (concepto, valor)."""
    op = r.operacion
    monto = (f"{fmt_num(op.monto, 2)} USDT (≈ {fmt_cop(r.capital)})"
             if op.unidad.upper() == "USDT" else fmt_cop(r.capital))
    extra = []
    if r.costo_retiro:
        extra.append(("Costo de retiro incluido en los fijos", fmt_cop(r.costo_retiro)))
    if r.tope_movimientos > 0:
        extra.append(("Movimientos en la billetera (antes -> después)",
                      f"{fmt_cop(r.movimientos_antes)} -> {fmt_cop(r.movimientos_despues)} de "
                      f"{fmt_cop(r.tope_movimientos)}" + ("  ⚠ SUPERA EL TOPE" if r.supera_tope_movimientos else "")))
    lineas = [
        ("Precio compra / venta cotizados", f"{fmt_num(op.precio_compra, 2)} / {fmt_num(op.precio_venta, 2)} COP"),
        ("Precio compra / venta efectivos", f"{fmt_num(r.precio_compra_ef, 2)} / {fmt_num(r.precio_venta_ef, 2)} COP"),
        ("Capital que sale de la cuenta (C)", monto),
        ("Dinero que sale de la cuenta (paga 4x1000)", fmt_cop(r.dinero_sale) + (
            "  (compra + retiro)" if r.retiro else "  (pago de la compra)")),
        ("Dinero que entra (no paga 4x1000)", fmt_cop(r.dinero_entra) + "  (pago de la venta)"),
        ("USDT comprados (antes de red) / netos (Q)", f"{fmt_num(r.usdt_brutos, 4)} / {fmt_num(r.usdt_netos, 4)}"),
        ("Costo bruto (USDT x precio compra)", fmt_cop(r.costo_bruto)),
        ("Comisión de la plataforma al comprar", fmt_cop(r.comision_compra)),
        (COSTO_GMF_COMPRA, f"{fmt_cop(r.gmf_entrada)}  (tasa efectiva {fmt_pct(r.g_in, 4)})"),
        (COSTO_RED, fmt_cop(r.red)),
        ("Slippage compra + venta", f"{fmt_cop(r.slippage_compra)} + {fmt_cop(r.slippage_venta)}"),
        ("Ingreso bruto (Q x precio venta)", fmt_cop(r.ingreso_bruto)),
        ("Comisión de la plataforma al vender", fmt_cop(r.comision_venta)),
        (COSTO_GMF_RETIRO, f"{fmt_cop(r.gmf_salida)}  (tasa efectiva {fmt_pct(r.g_out, 4)})"),
        ("Fijos COP (compra + venta)", fmt_cop(r.fijos)),
        ("Costos totales", fmt_cop(r.costo_total)),
        ("Neto final en la cuenta (N)", fmt_cop(r.neto_final)),
        ("Neto COP (N - C)", fmt_cop(r.neto_cop, signo=True)),
        ("Neto %", fmt_pct(r.neto_pct, 3, signo=True)),
        ("Punto de equilibrio (venta mínima)", f"{fmt_num(r.ps_min, 2)} COP/USDT"),
        ("Precio de venta con margen objetivo", f"{fmt_num(r.ps_objetivo, 2)} COP/USDT"),
        ("Precio máximo de compra (para esta venta)", f"{fmt_num(r.pb_max, 2)} COP/USDT"),
        ("Spread mínimo requerido", f"{fmt_num(r.spread_minimo, 2)} COP"),
        ("Margen sobre el equilibrio", f"{'+' if r.margen_equilibrio > 0 else ''}{fmt_num(r.margen_equilibrio, 2)} COP/USDT"),
        ("Subida mínima con el cupo agotado", f"{fmt_num(r.spread_min_sin_cupo, 2)} COP/USDT "
                                              f"({fmt_pct(r.margen_min_sin_cupo_pct, 2)})"),
        ("Cupo exento de 4x1000 usado (antes -> después)",
         f"{fmt_cop(r.acumulado_antes)} -> {fmt_cop(r.acumulado_despues)}"),
        ("Veredicto", r.veredicto),
    ]
    return lineas[:-1] + extra + lineas[-1:]


def generar_conclusiones(resultados: list[ResultadoOperacion], resumen: Resumen,
                         p: Parametros) -> str:
    """Texto de conclusiones generado automáticamente a partir de la simulación."""
    n = len(resultados)
    precio_medio = sum(r.operacion.precio_compra for r in resultados) / n
    t = []
    t.append(f"De las {n} operaciones, {resumen.n_gana} superan el punto de equilibrio (GANA), "
             f"{resumen.n_equilibrio} {'queda' if resumen.n_equilibrio == 1 else 'quedan'} en equilibrio "
             f"(±{fmt_num(p.tolerancia_equilibrio_cop, 1)} COP) "
             f"y {resumen.n_pierde} pierden.")
    t.append(f"Solo {resumen.n_con_colchon} de {n} superan el equilibrio con el colchón de "
             f"{fmt_num(p.colchon_cop, 0)} COP/USDT [ESTIMACIÓN] que el informe recomienda para "
             f"cubrir la incertidumbre de ejecución.")
    t.append(f"Resultado total: {fmt_cop(resumen.neto_total, signo=True)} sobre un capital rotado de "
             f"{fmt_cop(resumen.capital_total)} ({fmt_pct(resumen.neto_pct_total, 3, signo=True)}). "
             f"El movimiento de precio aportó {fmt_cop(resumen.movimiento_total, signo=True)} y los costos "
             f"restaron {fmt_cop(sum(resumen.costos_totales.values()))}.")
    t.append(f"Mejor operación: #{resumen.mejor.indice} ({fmt_cop(resumen.mejor.neto_cop, signo=True)}, "
             f"{fmt_pct(resumen.mejor.neto_pct, 3, signo=True)}). Peor: #{resumen.peor.indice} "
             f"({fmt_cop(resumen.peor.neto_cop, signo=True)}, {fmt_pct(resumen.peor.neto_pct, 3, signo=True)}).")
    total_costos = sum(resumen.costos_totales.values())
    ranking = sorted(((k, v) for k, v in resumen.costos_totales.items() if v > 0.005),
                     key=lambda kv: kv[1], reverse=True)
    if ranking and total_costos > 0:
        partes = ", ".join(f"{k} {fmt_cop(v)} ({fmt_num(100 * v / total_costos, 1)} %)" for k, v in ranking[:4])
        t.append(f"El cobro que más pesa es «{ranking[0][0]}». Ranking de costos: {partes}.")
    t.append(f"Spread mínimo (venta - compra cotizadas) necesario para no perder: entre "
             f"{fmt_num(resumen.spread_min_min, 2)} y {fmt_num(resumen.spread_min_max, 2)} COP por USDT "
             f"(promedio {fmt_num(resumen.spread_min_prom, 2)} COP), es decir ~"
             f"{fmt_num(100 * resumen.spread_min_prom / precio_medio, 2)} % de movimiento a favor "
             f"sobre el precio medio de compra ({fmt_num(precio_medio, 0)} COP).")
    tope = p.tope_exento_cop
    if (p.gmf_entrada_activo or p.gmf_salida_activo) and p.gmf_tasa > 0:
        aviso = aviso_cupo_gmf(resumen, p)
        if aviso:
            t.append(aviso.lstrip("⚠ "))
        else:
            t.append(f"El cupo exento de 4x1000 ({fmt_num(p.gmf_exento_uvt, 0)} UVT = {fmt_cop(tope)}) no se "
                     f"agotó: quedan {fmt_cop(max(0.0, tope - resumen.acumulado_final))} del mes. Si se "
                     f"agota, para no perder necesitaría vender al menos "
                     f"{fmt_pct(resumen.margen_min_sin_cupo_pct_prom, 2)} (≈ "
                     f"{fmt_cop(resumen.spread_min_sin_cupo_prom, 2)} por USDT) por encima de lo que compró. "
                     "Solo pagan 4x1000 los débitos; recibir el pago de la venta no paga.")
    if resumen.tope_movimientos > 0:
        aviso = aviso_tope_movimientos(resumen)
        if aviso:
            t.append(aviso.lstrip("⚠ "))
        else:
            t.append(f"Movimientos acumulados en la billetera: {fmt_cop(resumen.movimientos_final)} de "
                     f"{fmt_cop(resumen.tope_movimientos)} ({fmt_num(p.tope_movimientos_uvt, 1)} UVT): "
                     "no se supera el tope mensual.")
    n_retiros_cobrados = sum(1 for r in resultados if r.costo_retiro > 0)
    if n_retiros_cobrados:
        t.append(f"{n_retiros_cobrados} venta(s) pagaron el costo de retiro de "
                 f"{fmt_cop(p.costo_retiro_extra_cop)} por superar los {fmt_num(p.retiros_gratis_mes, 0)} "
                 "retiros gratis del mes.")
    red = p.red_usdt_efectiva
    if red > 0:
        pesadas = [r.indice for r in resultados if r.capital and r.red / r.capital > 0.001]
        if pesadas:
            t.append(f"El costo de red ({fmt_num(red, 2)} USDT por mover USDT por la blockchain) pesa más "
                     f"de 0,1 % en las operaciones {', '.join('#' + str(i) for i in pesadas)}; el informe "
                     f"sugiere al menos {fmt_num(red / 0.001, 0)} USDT por operación para diluirlo.")
    elif p.fijo_red_usdt > 0:
        t.append("Operación interna (sin mover USDT por la blockchain): el costo de red es 0.")
    t.append("Recuerde: el P2P real (Nequi, Bancolombia, Daviplata) cotiza por anuncio y puede diferir de "
             "las referencias; varios parámetros son estimaciones. Esto es educativo, no asesoría financiera.")
    return "\n".join("- " + x for x in t)


def operaciones_ejemplo() -> list[Operacion]:
    """Diez operaciones de ejemplo con precios dentro de los rangos del informe
    (Binance/P2P entre ~3.450 y ~3.650 COP en nov-2026): ganadoras, perdedoras
    y una cercana al equilibrio con los parámetros por defecto."""
    return [
        Operacion(3463, 3500, 5_000_000, "COP"),   # rebote moderado: gana
        Operacion(3520, 3505, 3_000_000, "COP"),   # compra en pico: pierde
        Operacion(3470, 3530, 1_000, "USDT"),      # día volátil: gana
        Operacion(3586, 3612, 5_000_000, "COP"),   # consume casi todo el cupo exento: gana
        Operacion(3610, 3560, 2_000_000, "COP"),   # reversión; aquí se agota el cupo exento: pierde
        Operacion(3505, 3519, 5_000_000, "COP"),   # ya paga 4x1000: spread chico, pierde
        Operacion(3467, 3460, 1_500, "USDT"),      # ida y vuelta instantánea: pierde
        Operacion(3454, 3524, 4_000_000, "COP"),   # captura de oscilación: gana
        Operacion(3540, 3549, 800, "USDT"),        # spread insuficiente: pierde
        # Cercana al equilibrio (fin de semana). Era 3.479 con red de 1 USDT siempre activa; con la
        # red apagada por defecto (operación interna) 3.475 queda a ~0,2 COP del equilibrio.
        Operacion(3455, 3475, 3_000_000, "COP"),
    ]
