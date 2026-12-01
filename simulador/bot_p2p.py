"""Asistente de precios P2P USDT/COP: diagnóstico y SIMULACIÓN (nunca escribe en Binance).

Dado un conjunto de anuncios del mercado y una :class:`ConfigBot`, calcula el precio recomendado,
la posición simulada, los anuncios descartados con su motivo y el bloque «Por qué»
(``investigacion/investigacion_bot_p2p.md``, sección 3).

* **Puro:** sin tkinter y sin red propia. :func:`consultar_mercado` recibe el transporte
  inyectado (la interfaz le pasa el de :mod:`simulador.api`) y respeta ``api.LIMITADOR_P2P``.
* **Decimal de punta a punta:** ningún ``float`` en este módulo (el azar del modo Humano usa
  enteros: segundos y centavos). Precios a 2 decimales con redondeo conservador: pisos hacia
  arriba (``ROUND_CEILING``) y techos hacia abajo (``ROUND_FLOOR``).
* **Lados (trampa conocida):** en modo VENTA (yo vendo USDT) compito contra anuncios con
  ``adv.tradeType == "SELL"``, que se piden con ``tradeType="BUY"``; el mejor es el más BARATO.
  En modo COMPRA al revés y el mejor es el más CARO. Ver :data:`api.LADOS_P2P`.
* **Sin escritura:** :class:`EjecutorAjustes` tiene UNA sola implementación,
  :class:`EjecutorSimulado`, que solo registra la decisión en ``bot_decisiones``.

Herramienta educativa; no es asesoría financiera.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field, replace
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal, InvalidOperation
import json
import os
from pathlib import Path
import random
import re
import statistics
import tempfile
import time

from . import api, comisiones as com, credenciales as cr, movimientos as mv

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

VENTA, COMPRA = "VENTA", "COMPRA"
MODOS = (VENTA, COMPRA)
MAKER, TAKER = "MAKER", "TAKER"
ROLES = (MAKER, TAKER)
REF_ULTIMA, REF_FIJA = "ULTIMA_OPERACION", "FIJA"
REFERENCIAS = (REF_ULTIMA, REF_FIJA)
CAUTELOSO, BALANCEADO, AGRESIVO, PERSONALIZADO = "CAUTELOSO", "BALANCEADO", "AGRESIVO", "PERSONALIZADO"
AGRESIVIDADES = (CAUTELOSO, BALANCEADO, AGRESIVO, PERSONALIZADO)
ACEPTAR_CON_AVISO, DESCARTAR = "ACEPTAR_CON_AVISO", "DESCARTAR"
POLITICAS_DESCONOCIDO = (ACEPTAR_CON_AVISO, DESCARTAR)
MANTENER_PRECIO, SUBIR_AL_PISO, PAUSAR = "MANTENER_PRECIO", "SUBIR_AL_PISO", "PAUSAR"
ACCIONES_EMERGENCIA = (MANTENER_PRECIO, SUBIR_AL_PISO, PAUSAR)
FIJO, HUMANO = "FIJO", "HUMANO"
FRECUENCIAS = (FIJO, HUMANO)
MANTENER, CAMBIAR, FRENO, EMERGENCIA = "MANTENER", "CAMBIAR", "FRENO", "EMERGENCIA"

# Códigos de descarte (en el orden en que se aplican los filtros).
FORMATO = "FORMATO"
PROPIO = "PROPIO"
PRECIO_ANOMALO = "PRECIO_ANOMALO"
RANGO_ESTRECHO = "RANGO_ESTRECHO"
FUERA_DE_RANGO = "FUERA_DE_RANGO"
LIQUIDEZ = "LIQUIDEZ"
CONTRAPARTE = "CONTRAPARTE"
HOLDING_BTC = "HOLDING_BTC"
ANTIGUEDAD_EXIGIDA = "ANTIGUEDAD_EXIGIDA"
CODIGOS = (FORMATO, PROPIO, PRECIO_ANOMALO, RANGO_ESTRECHO, FUERA_DE_RANGO, LIQUIDEZ, CONTRAPARTE,
           HOLDING_BTC, ANTIGUEDAD_EXIGIDA)

#: Petición (``tradeType`` enviado) y tipo de anunciante esperado por modo.
PETICION_POR_MODO = {VENTA: api.LADOS_P2P["compra"], COMPRA: api.LADOS_P2P["venta"]}
ANUNCIANTE_POR_MODO = {VENTA: "SELL", COMPRA: "BUY"}
OPUESTO = {VENTA: COMPRA, COMPRA: VENTA}

CERO = Decimal(0)
UNO = Decimal(1)
CIEN = Decimal(100)
CENTAVO = Decimal("0.01")
DIA_MS = 86_400_000
#: Nunca se consulta más rápido que el limitador de la app; por defecto, cada 60 s.
INTERVALO_MIN_S = int(api.INTERVALO_MIN_P2P_S)
INTERVALO_DEFECTO_S = 60

NOMBRE_AGRESIVIDAD = {CAUTELOSO: "Cauteloso", BALANCEADO: "Balanceado", AGRESIVO: "Agresivo",
                      PERSONALIZADO: "Personalizado"}
#: Presets (🔶 propuestas editables): (posición con 0 órdenes activas, niveles (≥activas, posición)).
PRESETS = {
    CAUTELOSO: (2, ((1, 3), (3, 4), (5, 5))),
    BALANCEADO: (1, ((1, 2), (3, 3), (5, 4))),
    AGRESIVO: (1, ((1, 1), (3, 2), (5, 3))),
}


# ---------------------------------------------------------------------------
# Números
# ---------------------------------------------------------------------------

def _dec_opc(valor) -> Decimal | None:
    """``Decimal(str(valor))`` o ``None`` si falta, es booleano o no es finito."""
    if valor is None or isinstance(valor, bool) or valor == "":
        return None
    try:
        d = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        return None
    return d if d.is_finite() else None


def _int_opc(valor) -> int | None:
    d = _dec_opc(valor)
    if d is None or d != d.to_integral_value():
        return None
    return int(d)


def techo2(d: Decimal) -> Decimal:
    return d.quantize(CENTAVO, rounding=ROUND_CEILING)


def piso2(d: Decimal) -> Decimal:
    return d.quantize(CENTAVO, rounding=ROUND_FLOOR)


def fmt2(d: Decimal | None) -> str:
    """``3.496,03`` (siempre 2 decimales, formato colombiano)."""
    if d is None:
        return "—"
    q = d.quantize(CENTAVO, rounding=ROUND_HALF_UP)
    signo = "−" if q < 0 else ""
    entero, _, frac = format(abs(q), "f").partition(".")
    return f"{signo}{int(entero):,}".replace(",", ".") + f",{frac or '00'}"


def fmt_pct(fraccion: Decimal | None, decimales: int = 2) -> str:
    """Fracción → ``0,25 %``."""
    if fraccion is None:
        return "—"
    q = (fraccion * CIEN).quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)
    return f"{q:f}".replace(".", ",") + " %"


def parsear_precio(texto: str) -> Decimal:
    """Precio escrito a mano: ``3.496,03``, ``3496,03``, ``3496.03`` o ``3496``."""
    s = (texto or "").strip().replace("$", "").replace(" ", "")
    if not s:
        raise ValueError("vacío")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") == 1 and len(s.partition(".")[2]) != 3:
        pass  # punto decimal
    else:
        s = s.replace(".", "")
    d = _dec_opc(s)
    if d is None or d <= 0:
        raise ValueError(f"«{texto}» no es un precio válido")
    return d


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AnuncioMercado:
    """Anuncio rival ya interpretado (``Decimal``). Cualquier dato puede ser ``None``."""

    adv_no: str
    tipo_anunciante: str | None
    precio: Decimal | None
    min_cop: Decimal | None
    max_cop: Decimal | None
    disponible_usdt: Decimal | None
    apodo: str = "?"
    user_type: str | None = None
    finalizacion: Decimal | None = None     # 0..1
    ordenes_mes: int | None = None
    reg_dias: int | None = None             # None = desconocido (la búsqueda pública no lo trae)
    btc_min: Decimal | None = None          # adv.buyerBtcPositionLimit
    reg_dias_min: int | None = None         # adv.buyerRegDaysLimit
    metodos: tuple[str, ...] = ()
    error_formato: str | None = None
    manual: bool = False                    # precio pegado a mano (sin datos de rango ni contraparte)


@dataclass(frozen=True)
class Descarte:
    anuncio: AnuncioMercado
    codigo: str
    texto: str


@dataclass(frozen=True)
class Motivo:
    codigo: str
    texto: str


@dataclass(frozen=True)
class FiltrosBot:
    """Porcentajes en %, p. ej. ``Decimal("0.50")`` = 0,50 %. Valores por defecto 🔶 editables."""

    finalizacion_min_pct: Decimal = Decimal("90")
    ordenes_min: int = 20
    antiguedad_min_dias: int = 100
    desconocido_politica: str = ACEPTAR_CON_AVISO
    desvio_precio_pct: Decimal = Decimal("0.50")
    rango_estrecho_pct: Decimal = Decimal("10")
    rango_min_cop: Decimal = Decimal("50000")
    liquidez_min_usdt: Decimal = Decimal("100")
    btc_holding_max: Decimal = Decimal("0")
    antiguedad_exigida_max_dias: int = 30
    n_mediana: int = 20


@dataclass(frozen=True)
class EmergenciaBot:
    minutos_sin_ordenes: int = 30
    accion: str = MANTENER_PRECIO


@dataclass(frozen=True)
class FrecuenciaBot:
    modo: str = FIJO
    intervalo_s: int = INTERVALO_DEFECTO_S
    min_s: int = 60
    max_s: int = 180
    cambio_min_cop: Decimal = Decimal("0.01")
    cambio_max_cop: Decimal = Decimal("1.00")


@dataclass(frozen=True)
class ConfigBot:
    modo: str = VENTA
    metodo_pago: str = api.METODO_DEFECTO
    monto_objetivo_cop: Decimal = Decimal("500000")
    monto_min_cop: Decimal = Decimal("100000")
    monto_max_cop: Decimal = Decimal("2000000")
    referencia: str = REF_ULTIMA
    precio_ref: Decimal | None = None
    rol: str = MAKER
    #: ``None`` = usar las tarifas vigentes (:mod:`simulador.comisiones`); un valor = tarifa propia.
    comision_maker_pct: Decimal | None = None
    comision_taker_fija_usdt: Decimal | None = None
    gmf_pct: Decimal = Decimal("0")
    margen_min_pct: Decimal = Decimal("0.30")
    margen_proteccion_pct: Decimal = Decimal("0.20")
    diferencia_min_cop: Decimal = Decimal("1.00")
    incremento_cop: Decimal = Decimal("0.01")
    agresividad: str = BALANCEADO
    niveles: tuple[tuple[int, int], ...] = ((1, 2), (3, 3), (5, 4))
    ordenes_activas_manual: int | None = None
    minutos_sin_ordenes_manual: int | None = None
    excluir_apodo: str = ""
    emergencia: EmergenciaBot = field(default_factory=EmergenciaBot)
    frecuencia: FrecuenciaBot = field(default_factory=FrecuenciaBot)
    filtros: FiltrosBot = field(default_factory=FiltrosBot)


@dataclass(frozen=True)
class Decision:
    modo: str
    accion: str
    precio_actual: Decimal | None
    precio_ref: Decimal | None
    precio_rival: Decimal | None
    precio_candidato: Decimal | None
    precio_final: Decimal | None
    posicion_objetivo: int
    posicion_simulada: int | None
    tabla: tuple[AnuncioMercado, ...]
    descartes: tuple[Descarte, ...]
    avisos: tuple[str, ...]
    por_que: tuple[Motivo, ...]
    limite: Decimal | None = None           # piso (VENTA) o techo (COMPRA)
    colchon: Decimal | None = None
    costo: Decimal | None = None            # fracción total (margen + comisiones + 4x1000)
    margen_efectivo: Decimal | None = None  # margen neto del precio final (fracción)
    freno: bool = False
    emergencia: bool = False
    accion_emergencia: str | None = None
    causa_emergencia: str = ""
    mediana: Decimal | None = None
    spread_cop: Decimal | None = None
    spread_pct: Decimal | None = None
    tier: str = ""

    def texto_por_que(self) -> str:
        return "\n".join(m.texto for m in self.por_que)

    def conteo_descartes(self) -> dict[str, int]:
        conteo: dict[str, int] = {}
        for d in self.descartes:
            conteo[d.codigo] = conteo.get(d.codigo, 0) + 1
        return {c: conteo[c] for c in CODIGOS if c in conteo}


# ---------------------------------------------------------------------------
# Parser P2P propio (Decimal)
# ---------------------------------------------------------------------------

def parsear_anuncio(item, ahora_ms: int | None = None) -> AnuncioMercado:
    """Interpreta un elemento de ``data`` con ``Decimal(str(valor))``. No lanza: si falta algo
    esencial devuelve el anuncio con ``error_formato`` (lo descarta el filtro FORMATO)."""
    if not isinstance(item, dict) or not isinstance(item.get("adv"), dict):
        return AnuncioMercado("?", None, None, None, None, None, error_formato="estructura inesperada")
    adv = item["adv"]
    anunciante = item.get("advertiser") if isinstance(item.get("advertiser"), dict) else {}
    precio = _dec_opc(adv.get("price"))
    minimo = _dec_opc(adv.get("minSingleTransAmount"))
    maximo = _dec_opc(adv.get("dynamicMaxSingleTransAmount"))
    if maximo is None or maximo <= 0:
        maximo = _dec_opc(adv.get("maxSingleTransAmount"))
    disponible = _dec_opc(adv.get("tradableQuantity"))
    if disponible is None:
        disponible = _dec_opc(adv.get("surplusAmount"))
    reg = _int_opc(anunciante.get("registrationTime"))
    reg_dias = (ahora_ms - reg) // DIA_MS if (reg is not None and ahora_ms is not None and reg > 0) else None
    metodos = tuple(str(m.get("tradeMethodName") or m.get("identifier") or "?")
                    for m in (adv.get("tradeMethods") or []) if isinstance(m, dict))
    error = None
    if precio is None or precio <= 0:
        error = "precio ausente o no numérico"
    elif minimo is None or maximo is None or minimo < 0 or maximo <= 0:
        error = "montos mínimo/máximo ausentes o no numéricos"
    return AnuncioMercado(
        adv_no=str(adv.get("advNo") or "?"), tipo_anunciante=adv.get("tradeType"), precio=precio,
        min_cop=minimo, max_cop=maximo, disponible_usdt=disponible,
        apodo=str(anunciante.get("nickName") or "?")[:60], user_type=anunciante.get("userType"),
        finalizacion=_dec_opc(anunciante.get("monthFinishRate")),
        ordenes_mes=_int_opc(anunciante.get("monthOrderCount")), reg_dias=reg_dias,
        btc_min=_dec_opc(adv.get("buyerBtcPositionLimit")),
        reg_dias_min=_int_opc(adv.get("buyerRegDaysLimit")), metodos=metodos, error_formato=error)


def parsear_respuesta(datos, ahora_ms: int | None = None) -> list[AnuncioMercado]:
    """Respuesta completa del endpoint de búsqueda. Lanza :class:`api.ErrorConsulta` si no sirve."""
    if not isinstance(datos, dict):
        raise api.ErrorConsulta("Respuesta P2P con formato inesperado (no es un objeto JSON)")
    if datos.get("code") != "000000" or datos.get("success") is False:
        raise api.ErrorConsulta(f"Binance P2P respondió code={datos.get('code')}")
    lista = datos.get("data") or []
    if not isinstance(lista, list):
        raise api.ErrorConsulta("Respuesta P2P sin lista 'data'")
    return [parsear_anuncio(item, ahora_ms) for item in lista]


def anuncios_desde_texto(texto: str, modo: str = VENTA) -> tuple[list[AnuncioMercado], list[str]]:
    """Modo manual: lista de precios pegada a mano (uno por línea o separados por ``;``)."""
    anuncios, errores = [], []
    for i, trozo in enumerate(t for t in re.split(r"[\s;|]+", texto or "") if t):
        try:
            precio = parsear_precio(trozo)
        except ValueError as e:
            errores.append(str(e))
            continue
        anuncios.append(AnuncioMercado(adv_no=f"manual-{i + 1}", tipo_anunciante=ANUNCIANTE_POR_MODO[modo],
                                       precio=precio, min_cop=None, max_cop=None, disponible_usdt=None,
                                       apodo=f"Manual {i + 1}", manual=True))
    return anuncios, errores


# ---------------------------------------------------------------------------
# Configuración: validación y persistencia (sin secretos)
# ---------------------------------------------------------------------------

def ruta_config() -> Path:
    """``%LOCALAPPDATA%\\SimuladorUSDT\\datos\\bot_config.json`` (fuera de OneDrive y de Git)."""
    return mv.carpeta_datos() / "bot_config.json"


def niveles_efectivos(config: ConfigBot) -> tuple[int, tuple[tuple[int, int], ...]]:
    if config.agresividad == PERSONALIZADO:
        return 1, tuple(config.niveles)
    return PRESETS[config.agresividad]


def validar_niveles(niveles) -> list[str]:
    errores = []
    if len(niveles) != 3:
        return ["Debe haber exactamente 3 niveles (Nivel 1, 2 y 3)."]
    activas = [a for a, _ in niveles]
    posiciones = [p for _, p in niveles]
    if any(a < 1 for a in activas):
        errores.append("Las órdenes activas de cada nivel deben ser al menos 1.")
    if not (activas[0] < activas[1] < activas[2]):
        errores.append("Las órdenes activas deben crecer: Nivel 1 < Nivel 2 < Nivel 3.")
    if any(p < 1 for p in posiciones):
        errores.append("Las posiciones deben ser 1 o más.")
    if not (posiciones[0] <= posiciones[1] <= posiciones[2]):
        errores.append("Las posiciones no pueden bajar de un nivel al siguiente (ceder, nunca adelantar).")
    return errores


def validar_config(c: ConfigBot) -> list[str]:
    """Lista de errores en lenguaje sencillo (vacía si todo está bien)."""
    e = []
    if c.modo not in MODOS:
        e.append("Modo debe ser VENTA o COMPRA.")
    if c.metodo_pago not in api.METODOS_PAGO:
        e.append("Método de pago desconocido.")
    if c.monto_min_cop <= 0 or c.monto_max_cop <= 0 or c.monto_objetivo_cop <= 0:
        e.append("Los montos deben ser positivos.")
    elif not (c.monto_min_cop <= c.monto_objetivo_cop <= c.monto_max_cop):
        e.append("El monto objetivo debe estar entre el mínimo y el máximo.")
    if c.referencia not in REFERENCIAS:
        e.append("Referencia no válida.")
    if c.referencia == REF_FIJA and (c.precio_ref is None or c.precio_ref <= 0):
        e.append("Con referencia FIJA escriba el precio de referencia.")
    if c.rol not in ROLES:
        e.append("Rol debe ser MAKER o TAKER.")
    if c.comision_maker_pct is not None and not (CERO <= c.comision_maker_pct < Decimal("5")):
        e.append("Comisión maker fuera de rango (0 a 5 %).")
    if c.comision_taker_fija_usdt is not None and not (CERO <= c.comision_taker_fija_usdt < Decimal("10")):
        e.append("Comisión taker fija fuera de rango (0 a 10 USDT).")
    for nombre, v, maximo in (("4x1000", c.gmf_pct, Decimal("2")), ("margen mínimo", c.margen_min_pct, Decimal("20")),
                              ("margen de protección", c.margen_proteccion_pct, Decimal("20"))):
        if not (CERO <= v <= maximo):
            e.append(f"El {nombre} debe estar entre 0 y {maximo} %.")
    if c.diferencia_min_cop < 0:
        e.append("La diferencia mínima no puede ser negativa.")
    if not (CENTAVO <= c.incremento_cop <= Decimal("100")):
        e.append("La ventaja (incremento) debe estar entre 0,01 y 100 COP.")
    if c.agresividad not in AGRESIVIDADES:
        e.append("Agresividad no válida.")
    elif c.agresividad == PERSONALIZADO:
        e += validar_niveles(c.niveles)
    for nombre, v in (("órdenes activas", c.ordenes_activas_manual),
                      ("minutos sin órdenes", c.minutos_sin_ordenes_manual)):
        if v is not None and v < 0:
            e.append(f"Las {nombre} no pueden ser negativas.")
    if c.emergencia.accion not in ACCIONES_EMERGENCIA:
        e.append("Acción de emergencia no válida.")
    if c.emergencia.minutos_sin_ordenes < 1:
        e.append("Los minutos sin órdenes deben ser 1 o más.")
    f = c.frecuencia
    if f.modo not in FRECUENCIAS:
        e.append("Frecuencia debe ser FIJO o HUMANO.")
    if f.intervalo_s < INTERVALO_MIN_S or f.min_s < INTERVALO_MIN_S:
        e.append(f"El intervalo no puede ser menor a {INTERVALO_MIN_S} s (límite de consultas P2P).")
    if f.min_s > f.max_s:
        e.append("En modo Humano, el intervalo mínimo no puede superar al máximo.")
    if not (CENTAVO <= f.cambio_min_cop <= f.cambio_max_cop):
        e.append("En modo Humano, el cambio mínimo debe ser ≥ 0,01 y ≤ al máximo.")
    fl = c.filtros
    if not (CERO <= fl.finalizacion_min_pct <= CIEN):
        e.append("La finalización mínima debe estar entre 0 y 100 %.")
    if fl.ordenes_min < 0 or fl.antiguedad_min_dias < 0 or fl.antiguedad_exigida_max_dias < 0:
        e.append("Los mínimos de órdenes y de antigüedad no pueden ser negativos.")
    if fl.desconocido_politica not in POLITICAS_DESCONOCIDO:
        e.append("Política para datos desconocidos no válida.")
    if not (CERO < fl.desvio_precio_pct <= Decimal("20")):
        e.append("El desvío de precio permitido debe estar entre 0 y 20 %.")
    if fl.rango_estrecho_pct < 0 or fl.rango_min_cop < 0 or fl.liquidez_min_usdt < 0 or fl.btc_holding_max < 0:
        e.append("Los filtros de rango, liquidez y BTC no pueden ser negativos.")
    if not (3 <= fl.n_mediana <= 20):
        e.append("La mediana usa entre 3 y 20 anuncios.")
    return e


def _a_json(v):
    if isinstance(v, Decimal):
        return mv.dec_txt(v)
    if isinstance(v, (EmergenciaBot, FrecuenciaBot, FiltrosBot, ConfigBot)):
        return {k: _a_json(getattr(v, k)) for k in v.__dataclass_fields__}
    if isinstance(v, tuple):
        return [_a_json(x) for x in v]
    return v


def config_a_dict(c: ConfigBot) -> dict:
    return _a_json(c)


def _desde(tipo_campo, valor, defecto):
    """Convierte ``valor`` al tipo del defecto. Lanza ``ValueError`` si no encaja."""
    if defecto is None or isinstance(defecto, Decimal):
        if valor is None:
            if defecto is None:
                return None
            raise ValueError
        if isinstance(valor, (int, str)) and not isinstance(valor, bool):
            d = _dec_opc(valor)
            if d is not None:
                return d
        raise ValueError
    if isinstance(defecto, bool):
        if isinstance(valor, bool):
            return valor
        raise ValueError
    if isinstance(defecto, int):
        if isinstance(valor, int) and not isinstance(valor, bool):
            return valor
        raise ValueError
    if isinstance(defecto, str):
        if isinstance(valor, str):
            return valor
        raise ValueError
    raise ValueError


_CAMPOS_INT_OPC = ("ordenes_activas_manual", "minutos_sin_ordenes_manual")


def config_desde_dict(d) -> tuple[ConfigBot, list[str]]:
    """Validación estricta: cada campo inválido vuelve a su valor por defecto con un aviso."""
    defecto = ConfigBot()
    avisos: list[str] = []
    if not isinstance(d, dict):
        return defecto, ["La configuración guardada no es válida; se usan los valores por defecto."]

    def sub(clase, datos, prefijo):
        base = clase()
        if datos is None:
            return base
        if not isinstance(datos, dict):
            avisos.append(f"«{prefijo}» no es válido; se usan sus valores por defecto.")
            return base
        valores = {}
        for nombre in base.__dataclass_fields__:
            if nombre not in datos:
                continue
            try:
                valores[nombre] = _desde(None, datos[nombre], getattr(base, nombre))
            except ValueError:
                avisos.append(f"«{prefijo}.{nombre}» no es válido; se usa el valor por defecto.")
        return replace(base, **valores)

    valores = {}
    for nombre in defecto.__dataclass_fields__:
        if nombre not in d or nombre in ("emergencia", "frecuencia", "filtros"):
            continue
        v = d[nombre]
        try:
            if nombre == "niveles":
                if (not isinstance(v, list) or len(v) != 3
                        or not all(isinstance(x, list) and len(x) == 2 and all(isinstance(n, int)
                                   and not isinstance(n, bool) for n in x) for x in v)):
                    raise ValueError
                valores[nombre] = tuple((x[0], x[1]) for x in v)
            elif nombre in _CAMPOS_INT_OPC:
                if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
                    raise ValueError
                valores[nombre] = v
            else:
                valores[nombre] = _desde(None, v, getattr(defecto, nombre))
        except ValueError:
            avisos.append(f"«{nombre}» no es válido; se usa el valor por defecto.")
    valores["emergencia"] = sub(EmergenciaBot, d.get("emergencia"), "emergencia")
    valores["frecuencia"] = sub(FrecuenciaBot, d.get("frecuencia"), "frecuencia")
    valores["filtros"] = sub(FiltrosBot, d.get("filtros"), "filtros")
    config = replace(defecto, **valores)
    errores = validar_config(config)
    if errores:
        avisos.append("La configuración guardada tenía valores fuera de rango (" + " ".join(errores)
                      + "); se usan los valores por defecto.")
        config = defecto
    return config, avisos


def guardar_config(c: ConfigBot, ruta: Path | str | None = None) -> Path:
    errores = validar_config(c)
    if errores:
        raise ValueError(" ".join(errores))
    ruta = Path(ruta) if ruta else ruta_config()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".bot_config.", suffix=".tmp", dir=ruta.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config_a_dict(c), f, ensure_ascii=False, indent=2)
        os.replace(tmp, ruta)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return ruta


def cargar_config(ruta: Path | str | None = None) -> tuple[ConfigBot, list[str]]:
    ruta = Path(ruta) if ruta else ruta_config()
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ConfigBot(), []
    except (OSError, ValueError):
        return ConfigBot(), ["No se pudo leer la configuración guardada; se usan los valores por defecto."]
    return config_desde_dict(datos)


# ---------------------------------------------------------------------------
# Filtros
# ---------------------------------------------------------------------------

def es_mejor_primero(modo: str):
    """Clave de orden: VENTA = más barato primero; COMPRA = más caro primero."""
    return (lambda a: a.precio) if modo == VENTA else (lambda a: -a.precio)


def ordenar(anuncios, modo: str) -> list[AnuncioMercado]:
    return sorted(anuncios, key=es_mejor_primero(modo))  # estable: empate = orden de llegada


def _texto_contraparte(a: AnuncioMercado, fl: FiltrosBot) -> tuple[str | None, list[str]]:
    """(motivo de descarte o None, avisos) según finalización, órdenes y antigüedad."""
    avisos, desconocidos = [], []
    minimo_fin = fl.finalizacion_min_pct / CIEN
    if a.finalizacion is None:
        desconocidos.append("finalización")
    elif a.finalizacion < minimo_fin:
        return f"finalización {fmt_pct(a.finalizacion, 1)} < {fmt_pct(minimo_fin, 1)}", []
    if a.ordenes_mes is None:
        desconocidos.append("órdenes del mes")
    elif a.ordenes_mes < fl.ordenes_min:
        return f"{a.ordenes_mes} órdenes en el mes < {fl.ordenes_min}", []
    if a.reg_dias is None:
        desconocidos.append("antigüedad")
    elif a.reg_dias <= fl.antiguedad_min_dias:
        return f"antigüedad {a.reg_dias} días ≤ {fl.antiguedad_min_dias}", []
    if desconocidos:
        lista = ", ".join(desconocidos)
        if fl.desconocido_politica == DESCARTAR:
            return f"{lista} no verificable (política DESCARTAR)", []
        avisos.append(lista)
    return None, avisos


def filtrar(anuncios, config: ConfigBot):
    """Aplica los filtros en orden fijo. Devuelve ``(tabla, descartes, avisos, mediana)``."""
    fl = config.filtros
    esperado = ANUNCIANTE_POR_MODO[config.modo]
    descartes: list[Descarte] = []
    avisos: list[str] = []
    no_verificables: dict[str, int] = {}
    validos = []
    propio = (config.excluir_apodo or "").strip().lower()
    for a in anuncios:
        if a.error_formato or a.precio is None:
            descartes.append(Descarte(a, FORMATO, a.error_formato or "precio ausente"))
        elif a.tipo_anunciante not in (None, esperado):
            descartes.append(Descarte(a, FORMATO, f"adv.tradeType {a.tipo_anunciante} (se esperaba {esperado}: "
                                                  "el endpoint pudo invertir los lados)"))
        elif propio and a.apodo.strip().lower() == propio:
            descartes.append(Descarte(a, PROPIO, "es su propio anuncio"))
        else:
            validos.append(a)
    ordenados = ordenar(validos, config.modo)
    muestra = [a.precio for a in ordenados[:fl.n_mediana]]
    mediana = statistics.median(muestra) if muestra else None
    desvio_max = fl.desvio_precio_pct / CIEN
    monto = config.monto_objetivo_cop
    tabla = []
    for a in ordenados:
        codigo = texto = None
        if mediana and abs(a.precio - mediana) / mediana > desvio_max:
            codigo, texto = PRECIO_ANOMALO, (f"precio {fmt2(a.precio)} se aleja "
                                             f"{fmt_pct(abs(a.precio - mediana) / mediana)} de la mediana "
                                             f"{fmt2(mediana)} (máx. {fmt_pct(desvio_max)})")
        elif not a.manual and (a.max_cop <= a.min_cop * (UNO + fl.rango_estrecho_pct / CIEN)
                               or a.max_cop - a.min_cop < fl.rango_min_cop):
            codigo, texto = RANGO_ESTRECHO, (f"rango {fmt2(a.min_cop)}–{fmt2(a.max_cop)} COP demasiado "
                                             "estrecho (posible anuncio trampa)")
        elif not a.manual and not (a.min_cop <= monto <= a.max_cop):
            codigo, texto = FUERA_DE_RANGO, f"no admite {fmt2(monto)} COP (rango {fmt2(a.min_cop)}–{fmt2(a.max_cop)})"
        elif not a.manual and (a.max_cop < config.monto_min_cop or a.min_cop > config.monto_max_cop):
            codigo, texto = FUERA_DE_RANGO, "su rango no se cruza con el mío"
        elif not a.manual and (a.disponible_usdt is None or a.disponible_usdt < fl.liquidez_min_usdt):
            codigo, texto = LIQUIDEZ, (f"solo {fmt2(a.disponible_usdt)} USDT disponibles "
                                       f"(mín. {fmt2(fl.liquidez_min_usdt)})")
        elif not a.manual:
            motivo, av = _texto_contraparte(a, fl)
            if motivo:
                codigo, texto = CONTRAPARTE, motivo
            elif a.btc_min is not None and a.btc_min > fl.btc_holding_max:
                codigo, texto = HOLDING_BTC, (f"exige a sus contrapartes tener ≥ {a.btc_min} BTC: no compite "
                                              "por el público general")
            elif a.reg_dias_min is not None and a.reg_dias_min > fl.antiguedad_exigida_max_dias:
                codigo, texto = ANTIGUEDAD_EXIGIDA, (f"exige cuentas con ≥ {a.reg_dias_min} días: no compite "
                                                     "por el público general")
            else:
                for lista in av:
                    no_verificables[lista] = no_verificables.get(lista, 0) + 1
        if codigo:
            descartes.append(Descarte(a, codigo, texto))
        else:
            tabla.append(a)
    for lista, n in no_verificables.items():
        avisos.append(f"{n} anuncio(s) con {lista} no verificable (dato no publicado): se aceptan con aviso "
                      "(política ACEPTAR_CON_AVISO)")
    return tabla, descartes, avisos, mediana


# ---------------------------------------------------------------------------
# Comisiones, límites y agresividad
# ---------------------------------------------------------------------------

def comisiones_efectivas(config: ConfigBot, tarifas: com.TarifasP2P | None,
                         precio_ref: Decimal | None) -> tuple[Decimal, Decimal, str]:
    """(fracción compra, fracción venta, descripción) según el rol. Taker fijo → % con el monto."""
    t = tarifas or com.TARIFAS_RESPALDO
    if config.rol == MAKER:
        if config.comision_maker_pct is not None:
            cc = cv = config.comision_maker_pct / CIEN
            origen = "tarifa propia"
        else:
            cc, cv = t.maker_compra, t.maker_venta
            origen = f"tarifa pública {t.fecha}"
        return cc, cv, f"maker {fmt_pct(cc)} + {fmt_pct(cv)} ({origen})"
    fija_c = config.comision_taker_fija_usdt if config.comision_taker_fija_usdt is not None else t.taker_fija_compra_usdt
    fija_v = config.comision_taker_fija_usdt if config.comision_taker_fija_usdt is not None else t.taker_fija_venta_usdt
    if not precio_ref or precio_ref <= 0:
        return t.taker_compra, t.taker_venta, "taker (sin referencia para convertir el fijo a %)"
    usdt = config.monto_objetivo_cop / precio_ref
    cc = t.taker_compra + fija_c / usdt
    cv = t.taker_venta + fija_v / usdt
    return cc, cv, (f"taker {fmt2(fija_c)} + {fmt2(fija_v)} USDT fijos ≈ {fmt_pct(cc, 3)} + "
                    f"{fmt_pct(cv, 3)} con {fmt2(usdt)} USDT")


def calcular_limites(config: ConfigBot, ref: Decimal, c_compra: Decimal, c_venta: Decimal):
    """(límite duro, colchón, costo). VENTA: piso y colchón por encima; COMPRA: techo y colchón por debajo."""
    costo = config.margen_min_pct / CIEN + c_compra + c_venta + config.gmf_pct / CIEN
    prot = config.margen_proteccion_pct / CIEN
    if config.modo == VENTA:
        limite = techo2(ref * (UNO + costo))
        return limite, techo2(limite * (UNO + prot)), costo
    limite = piso2(ref * (UNO - costo))
    return limite, piso2(limite * (UNO - prot)), costo


def posicion_objetivo(config: ConfigBot, activas: int) -> tuple[int, str]:
    base, niveles = niveles_efectivos(config)
    posicion, nivel = base, None
    for i, (minimo, pos) in enumerate(niveles, start=1):
        if activas >= minimo:
            posicion, nivel = pos, i
    nombre = NOMBRE_AGRESIVIDAD.get(config.agresividad, config.agresividad)
    detalle = f" (Nivel {nivel})" if nivel and config.agresividad == PERSONALIZADO else ""
    return posicion, (f"Tier: {nombre}{detalle}, {activas} orden(es) activa(s) → posición objetivo "
                      f"#{posicion}")


def _posicion_en(tabla, precio: Decimal, modo: str) -> int:
    """Puesto que ocuparía ``precio`` (los rivales con el mismo precio llegaron antes)."""
    if modo == VENTA:
        return 1 + sum(1 for a in tabla if a.precio <= precio)
    return 1 + sum(1 for a in tabla if a.precio >= precio)


def margen_neto(modo: str, ref: Decimal, precio: Decimal, comisiones_y_gmf: Decimal) -> Decimal:
    """Margen después de comisiones y 4x1000 (fracción)."""
    if modo == VENTA:
        return precio / ref - UNO - comisiones_y_gmf
    return UNO - precio / ref - comisiones_y_gmf


# ---------------------------------------------------------------------------
# Decisión
# ---------------------------------------------------------------------------

def calcular_decision(anuncios, config: ConfigBot, *, precio_actual: Decimal | None = None,
                      precio_ref: Decimal | None = None, ordenes_activas: int | None = None,
                      minutos_sin_ordenes: int | None = None, tarifas: com.TarifasP2P | None = None,
                      opuestos=None) -> Decision:
    """Calcula la decisión simulada. No toca la red ni Binance."""
    errores = validar_config(config)
    if errores:
        raise ValueError(" ".join(errores))
    modo = config.modo
    signo = -1 if modo == VENTA else 1        # dirección de la «ventaja» frente al rival
    tabla, descartes, avisos, mediana = filtrar(anuncios, config)
    por_que: list[Motivo] = []

    activas = config.ordenes_activas_manual if config.ordenes_activas_manual is not None else (ordenes_activas or 0)
    pos_obj, tier = posicion_objetivo(config, activas)
    por_que.append(Motivo("TIER", tier))

    ref = config.precio_ref if config.referencia == REF_FIJA else precio_ref
    if config.referencia == REF_ULTIMA and ref is None and config.precio_ref:
        ref = config.precio_ref
        avisos.append("Sin operaciones previas en la base: se usó el precio de referencia escrito.")

    # Rival y candidato
    rival = candidato = None
    if tabla:
        if pos_obj <= len(tabla):
            rival = tabla[pos_obj - 1].precio
            candidato = rival + signo * config.incremento_cop
            por_que.append(Motivo("RIVAL", f"Precio rival en #{pos_obj}: {fmt2(rival)} · ventaja "
                                           f"{'−' if signo < 0 else '+'}{fmt2(config.incremento_cop)} → "
                                           f"candidato {fmt2(candidato)}"))
        else:
            rival = tabla[-1].precio
            candidato = rival - signo * config.incremento_cop
            por_que.append(Motivo("RIVAL", f"Solo hay {len(tabla)} rival(es): para quedar en #{len(tabla) + 1} "
                                           f"se pone detrás del último ({fmt2(rival)}) → candidato {fmt2(candidato)}"))
    else:
        por_que.append(Motivo("RIVAL", "Sin anuncios rivales válidos tras los filtros: no hay referencia de "
                                       "mercado para competir."))

    limite = colchon = costo = None
    cc = cv = CERO
    if ref is not None and ref > 0:
        cc, cv, texto_com = comisiones_efectivas(config, tarifas, ref)
        limite, colchon, costo = calcular_limites(config, ref, cc, cv)
        nombre_lim = "Piso" if modo == VENTA else "Techo"
        gmf = f" + 4x1000 {fmt_pct(config.gmf_pct / CIEN)}" if config.gmf_pct else ""
        por_que.append(Motivo("LIMITES", (
            f"{nombre_lim} (ref {fmt2(ref)} {'+' if modo == VENTA else '−'} margen "
            f"{fmt_pct(config.margen_min_pct / CIEN)} + {texto_com}{gmf}): {fmt2(limite)} · colchón "
            f"protección {fmt_pct(config.margen_proteccion_pct / CIEN)} → {fmt2(colchon)}")))
    else:
        por_que.append(Motivo("LIMITES", "Sin precio de referencia: no se puede calcular el piso/techo. "
                                         "Escriba un precio FIJO o sincronice sus operaciones P2P."))

    accion = MANTENER
    final = None
    freno = emergencia = False
    accion_em = None
    causa_em = ""

    if candidato is not None and limite is not None:
        cruza_limite = candidato < limite if modo == VENTA else candidato > limite
        dentro_colchon = candidato < colchon if modo == VENTA else candidato > colchon
        if cruza_limite:
            emergencia = True
            causa_em = (f"margen insuficiente: el candidato {fmt2(candidato)} cruza el "
                        f"{'piso' if modo == VENTA else 'techo'} {fmt2(limite)}")
            final = colchon
        elif dentro_colchon:
            freno = True
            final = colchon
            por_que.append(Motivo("FRENO", f"FRENO: el candidato {fmt2(candidato)} entra en el colchón de "
                                           f"protección; no se cede más posición → se queda en {fmt2(colchon)}"))
        else:
            final = candidato
    elif candidato is not None:
        final = None  # sin referencia no se recomienda un precio

    minutos = config.minutos_sin_ordenes_manual if config.minutos_sin_ordenes_manual is not None else minutos_sin_ordenes
    if minutos is not None and minutos >= config.emergencia.minutos_sin_ordenes:
        if not emergencia:
            causa_em = f"{minutos} min sin órdenes (umbral {config.emergencia.minutos_sin_ordenes})"
        else:
            causa_em += f"; además {minutos} min sin órdenes"
        emergencia = True

    if emergencia:
        accion = EMERGENCIA
        accion_em = config.emergencia.accion
        if accion_em == PAUSAR:
            final = None
            texto_em = "PAUSAR (no se publica precio)"
        elif accion_em == SUBIR_AL_PISO and limite is not None:
            final = limite
            texto_em = f"ir al {'piso' if modo == VENTA else 'techo'} {fmt2(limite)}"
        else:
            accion_em = MANTENER_PRECIO if accion_em != SUBIR_AL_PISO else accion_em
            final = precio_actual if precio_actual is not None else final
            texto_em = (f"mantener el precio actual {fmt2(precio_actual)}" if precio_actual is not None
                        else f"sin precio actual: se usa {fmt2(final)}")
        por_que.append(Motivo("EMERGENCIA", f"EMERGENCIA: {causa_em} → {texto_em}"))
    elif final is not None:
        if precio_actual is not None and abs(final - precio_actual) < config.diferencia_min_cop:
            accion = FRENO if freno else MANTENER
            por_que.append(Motivo("RESULTADO", (
                f"Resultado: {fmt2(final)} difiere {fmt2(abs(final - precio_actual))} del actual "
                f"{fmt2(precio_actual)} (< diferencia mínima {fmt2(config.diferencia_min_cop)}) → MANTENER")))
            final = precio_actual
        else:
            accion = FRENO if freno else CAMBIAR
            cambio = (f"cambio {fmt2(abs(final - precio_actual))} ≥ diferencia mínima "
                      f"{fmt2(config.diferencia_min_cop)}" if precio_actual is not None else "sin precio actual")
            comparacion = "≥" if modo == VENTA else "≤"
            por_que.append(Motivo("RESULTADO", f"Resultado: {fmt2(final)} {comparacion} colchón {fmt2(colchon)} "
                                               f"→ {accion} ({cambio})"))
    else:
        por_que.append(Motivo("RESULTADO", "Resultado: MANTENER (no hay datos suficientes para recomendar un precio)."))

    margen_ef = None
    if final is not None and ref:
        margen_ef = margen_neto(modo, ref, final, cc + cv + config.gmf_pct / CIEN)
        por_que.append(Motivo("MARGEN", f"Margen neto con {fmt2(final)}: {fmt_pct(margen_ef)} "
                                        f"(mínimo {fmt_pct(config.margen_min_pct / CIEN)})"))

    posicion = _posicion_en(tabla, final, modo) if final is not None else None
    if posicion is not None:
        por_que.append(Motivo("POSICION", f"Posición simulada: #{posicion} de {len(tabla) + 1}"))

    spread_cop = spread_pct = None
    if opuestos:
        tabla_op, _, _, _ = filtrar(opuestos, replace(config, modo=OPUESTO[modo], excluir_apodo=config.excluir_apodo))
        precio_mio = final if final is not None else candidato
        if tabla_op and precio_mio is not None:
            mejor_op = tabla_op[0].precio
            spread_cop = abs(precio_mio - mejor_op)
            spread_pct = spread_cop / min(precio_mio, mejor_op)
            por_que.append(Motivo("SPREAD", f"Distancia con el lado opuesto (mejor {fmt2(mejor_op)}): spread de "
                                            f"ida y vuelta {fmt2(spread_cop)} COP ({fmt_pct(spread_pct)})"))

    conteo: dict[str, int] = {}
    for d in descartes:
        conteo[d.codigo] = conteo.get(d.codigo, 0) + 1
    if descartes:
        detalle = ", ".join(f"{conteo[c]} {c}" for c in CODIGOS if c in conteo)
        por_que.append(Motivo("DESCARTES", f"Descartados: {len(descartes)} ({detalle})"))
    else:
        por_que.append(Motivo("DESCARTES", "Descartados: 0"))
    for av in avisos[:5]:
        por_que.append(Motivo("AVISO", f"Aviso: {av}"))
    if len(avisos) > 5:
        por_que.append(Motivo("AVISO", f"Aviso: +{len(avisos) - 5} anuncio(s) más aceptados con aviso"))

    return Decision(modo=modo, accion=accion, precio_actual=precio_actual, precio_ref=ref, precio_rival=rival,
                    precio_candidato=candidato, precio_final=final, posicion_objetivo=pos_obj,
                    posicion_simulada=posicion, tabla=tuple(tabla), descartes=tuple(descartes),
                    avisos=tuple(avisos), por_que=tuple(por_que), limite=limite, colchon=colchon, costo=costo,
                    margen_efectivo=margen_ef, freno=freno, emergencia=emergencia, accion_emergencia=accion_em,
                    causa_emergencia=causa_em, mediana=mediana, spread_cop=spread_cop, spread_pct=spread_pct,
                    tier=tier)


# ---------------------------------------------------------------------------
# Frecuencia: solo proyección (sin bucle ni escritura)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class AjusteProyectado:
    en_ms: int
    espera_s: int
    cambio_cop: Decimal


def proyectar_agenda(frecuencia: FrecuenciaBot, inicio_ms: int, n: int = 5,
                     rng: random.Random | None = None) -> list[AjusteProyectado]:
    """Siguientes ``n`` ajustes. FIJO: cada ``intervalo_s``. HUMANO: espera y magnitud al azar
    (enteros: segundos y centavos). Nunca más rápido que el limitador P2P."""
    rng = rng or random.Random()
    salida, t = [], int(inicio_ms)
    for _ in range(max(0, n)):
        if frecuencia.modo == HUMANO:
            espera = rng.randint(max(INTERVALO_MIN_S, frecuencia.min_s), max(INTERVALO_MIN_S, frecuencia.max_s))
            centavos = rng.randint(int(frecuencia.cambio_min_cop * CIEN), int(frecuencia.cambio_max_cop * CIEN))
            cambio = Decimal(centavos) / CIEN
        else:
            espera = max(INTERVALO_MIN_S, frecuencia.intervalo_s)
            cambio = CENTAVO
        t += espera * 1000
        salida.append(AjusteProyectado(t, espera, cambio))
    return salida


# ---------------------------------------------------------------------------
# Datos de la base local (movimientos.db)
# ---------------------------------------------------------------------------

def referencia_desde_base(base: mv.BaseMovimientos, modo: str) -> tuple[Decimal | None, int | None]:
    """Precio de la última P2P USDT/COP completada del lado OPUESTO (VENTA usa la última compra)."""
    direccion = mv.ENTRADA if modo == VENTA else mv.SALIDA
    filas = base.leer_sql(
        "SELECT precio, fecha_ms FROM movimientos WHERE fuente = 'p2p' AND estado_final = 1 "
        "AND cuenta_en_totales = 1 AND par = 'USDT/COP' AND direccion = ? AND precio IS NOT NULL "
        "ORDER BY fecha_ms DESC LIMIT 1", (direccion,))
    if not filas:
        return None, None
    return _dec_opc(filas[0]["precio"]), filas[0]["fecha_ms"]


def ordenes_activas_desde_base(base: mv.BaseMovimientos, modo: str) -> int:
    """P2P no finales (``estado_final=0``) del mismo lado del anuncio (VENTA = salidas)."""
    direccion = mv.SALIDA if modo == VENTA else mv.ENTRADA
    filas = base.leer_sql("SELECT COUNT(*) FROM movimientos WHERE fuente = 'p2p' AND estado_final = 0 "
                          "AND direccion = ?", (direccion,))
    return filas[0][0] if filas else 0


def minutos_sin_ordenes_desde_base(base: mv.BaseMovimientos, modo: str, ahora_ms: int) -> int | None:
    direccion = mv.SALIDA if modo == VENTA else mv.ENTRADA
    filas = base.leer_sql("SELECT MAX(fecha_ms) FROM movimientos WHERE fuente = 'p2p' AND direccion = ?",
                          (direccion,))
    ultima = filas[0][0] if filas else None
    return None if ultima is None else max(0, (int(ahora_ms) - ultima) // 60_000)


# ---------------------------------------------------------------------------
# Estado de salud (tabla bot_estado)
# ---------------------------------------------------------------------------

VERDE, AMBAR, ROJO = "VERDE", "AMBAR", "ROJO"


@dataclass(frozen=True)
class SaludBot:
    semaforo: str
    errores_consecutivos: int
    ultima_ok_ms: int | None
    ultimo_error: str
    frecuencia_efectiva_s: int | None
    freno: bool
    emergencia: bool
    texto: str


def registrar_consulta(base: mv.BaseMovimientos, ok: bool, ahora_ms: int, error: str = "",
                       decision: Decision | None = None, frecuencia_s: int | None = None) -> None:
    resumen = None
    if decision is not None:
        resumen = json.dumps({"accion": decision.accion, "precio_final": mv.dec_txt(decision.precio_final),
                              "posicion": decision.posicion_simulada}, ensure_ascii=False)
    with base.transaccion() as con:
        fila = con.execute("SELECT * FROM bot_estado WHERE id = 1").fetchone()
        errores = 0 if ok else ((fila["errores_consecutivos"] if fila else 0) + 1)
        ultima_ok = ahora_ms if ok else (fila["ultima_consulta_ok_ms"] if fila else None)
        con.execute(
            "INSERT INTO bot_estado (id, errores_consecutivos, ultima_consulta_ok_ms, ultimo_error, "
            "ultima_decision, frecuencia_efectiva_s, freno_activo, emergencia_activa, actualizado_ms) "
            "VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "errores_consecutivos = excluded.errores_consecutivos, "
            "ultima_consulta_ok_ms = excluded.ultima_consulta_ok_ms, ultimo_error = excluded.ultimo_error, "
            "ultima_decision = COALESCE(excluded.ultima_decision, bot_estado.ultima_decision), "
            "frecuencia_efectiva_s = COALESCE(excluded.frecuencia_efectiva_s, bot_estado.frecuencia_efectiva_s), "
            "freno_activo = excluded.freno_activo, emergencia_activa = excluded.emergencia_activa, "
            "actualizado_ms = excluded.actualizado_ms",
            (errores, ultima_ok, cr.sanitizar(error)[:300] if error else None, resumen, frecuencia_s,
             int(bool(decision and decision.freno)), int(bool(decision and decision.emergencia)), ahora_ms))


def leer_salud(base: mv.BaseMovimientos, ahora_ms: int) -> SaludBot:
    """Semáforo: VERDE (<2 errores y dato <5 min), ROJO (≥5 errores o sin dato >15 min), ÁMBAR el resto."""
    filas = base.leer_sql("SELECT * FROM bot_estado WHERE id = 1")
    if not filas:
        return SaludBot(ROJO, 0, None, "", None, False, False, "Sin diagnósticos todavía.")
    f = filas[0]
    errores, ultima = f["errores_consecutivos"], f["ultima_consulta_ok_ms"]
    edad_min = None if ultima is None else (int(ahora_ms) - ultima) // 60_000
    if errores >= 5 or edad_min is None or edad_min > 15:
        semaforo = ROJO
    elif errores < 2 and edad_min < 5:
        semaforo = VERDE
    else:
        semaforo = AMBAR
    dato = "sin datos válidos" if edad_min is None else f"último dato hace {edad_min} min"
    texto = f"{semaforo}: {errores} error(es) seguidos, {dato}."
    if f["freno_activo"]:
        texto += " Freno activo."
    if f["emergencia_activa"]:
        texto += " Emergencia activa."
    return SaludBot(semaforo, errores, ultima, f["ultimo_error"] or "", f["frecuencia_efectiva_s"],
                    bool(f["freno_activo"]), bool(f["emergencia_activa"]), texto)


# ---------------------------------------------------------------------------
# Ejecutor: UNA sola implementación (simulación)
# ---------------------------------------------------------------------------

class EjecutorAjustes(abc.ABC):
    """Interfaz de ejecución. Solo existe :class:`EjecutorSimulado`: no se permite otra
    implementación en esta versión (un ejecutor real exigiría otra clave, otro cliente y
    confirmación humana por cada cambio; ver sección 3.9 del informe)."""

    def __init_subclass__(cls, **kw):
        super().__init_subclass__(**kw)
        if cls.__name__ != "EjecutorSimulado" or cls.__module__ != __name__:
            raise TypeError("Solo se permite el ejecutor simulado: este asistente no modifica anuncios.")

    @abc.abstractmethod
    def aplicar(self, decision: Decision, ahora_ms: int) -> str:
        """Registra/aplica la decisión. Devuelve un texto para mostrar."""


class EjecutorSimulado(EjecutorAjustes):
    """Registra la decisión en ``bot_decisiones``. No toca Binance."""

    simulado = True

    def __init__(self, base: mv.BaseMovimientos):
        self.base = base

    def aplicar(self, decision: Decision, ahora_ms: int) -> str:
        resumen = json.dumps({
            "tier": decision.tier, "rival": mv.dec_txt(decision.precio_rival),
            "candidato": mv.dec_txt(decision.precio_candidato), "limite": mv.dec_txt(decision.limite),
            "colchon": mv.dec_txt(decision.colchon), "descartes": decision.conteo_descartes(),
            "emergencia": decision.causa_emergencia or None}, ensure_ascii=False)
        with self.base.transaccion() as con:
            con.execute("INSERT INTO bot_decisiones (decidido_ms, modo, precio_actual, precio_final, accion, "
                        "posicion, resumen, simulado) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
                        (int(ahora_ms), decision.modo, mv.dec_txt(decision.precio_actual),
                         mv.dec_txt(decision.precio_final), decision.accion, decision.posicion_simulada, resumen))
        return (f"Simulación registrada: {decision.accion} a {fmt2(decision.precio_final)} "
                "(no se cambió nada en Binance).")


# ---------------------------------------------------------------------------
# Consulta de mercado (transporte inyectado; la interfaz pasa el de api.py)
# ---------------------------------------------------------------------------

@dataclass
class ResultadoMercado:
    competidores: list[AnuncioMercado] = field(default_factory=list)
    opuestos: list[AnuncioMercado] = field(default_factory=list)
    error: str = ""
    avisos: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.error


def consultar_mercado(config: ConfigBot, transporte, limitador: api.LimitadorConsultas | None = api.LIMITADOR_P2P,
                      ahora_ms: int | None = None, dormir=time.sleep,
                      pausa_s=api.PAUSA_ENTRE_PETICIONES_S) -> ResultadoMercado:
    """Una consulta por lado (competidores y lado opuesto), respetando el limitador (≥10 s).

    ``transporte(cuerpo, timeout) -> dict`` es obligatorio (este módulo no abre conexiones)."""
    res = ResultadoMercado()
    if transporte is None:
        res.error = "Falta el transporte de red."
        return res
    if limitador is not None:
        falta = limitador.reservar()
        if falta > 0:
            res.error = (f"Espere {int(falta) + 1} s: se consulta como máximo una vez cada "
                         f"{INTERVALO_MIN_S} s.")
            return res
    ahora_ms = int(ahora_ms if ahora_ms is not None else time.time() * 1000)
    candidatos = api.METODOS_PAGO.get(config.metodo_pago) or ()
    ident = candidatos[0] if candidatos else None
    for i, modo in enumerate((config.modo, OPUESTO[config.modo])):
        if i and pausa_s:
            dormir(pausa_s)
        cuerpo = api.cuerpo_busqueda_p2p(PETICION_POR_MODO[modo], ident, int(config.monto_objetivo_cop))
        try:
            anuncios = parsear_respuesta(transporte(cuerpo, api.TIMEOUT_P2P_S), ahora_ms)
        except api.ErrorConsulta as e:
            if i == 0:
                res.error = cr.sanitizar(str(e))
                return res
            res.avisos.append(f"Lado opuesto no disponible: {cr.sanitizar(str(e))}")
            continue
        except Exception as e:  # respuesta inesperada
            if i == 0:
                res.error = f"Error inesperado ({e.__class__.__name__})."
                return res
            res.avisos.append("Lado opuesto no disponible (error inesperado).")
            continue
        if i == 0:
            res.competidores = anuncios
        else:
            res.opuestos = anuncios
    return res
