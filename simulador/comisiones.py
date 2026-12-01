"""Comisiones P2P de Binance (USDT/COP) y su vigilante («tener el enlace guardado y revisarlo»).

Valores verificados el 2026-12-01 en https://www.binance.com/es/fee/p2pFeeRate (Fiat COP, zona
«Sección P2P», sin iniciar sesión): **maker 0,25 % por lado** y **taker 0,07 USDT fijos por orden**
(no un porcentaje; en la zona Exprés el taker es 0,2 %). Son tarifas públicas de nivel 0; las del
usuario pueden tener descuento (se contrasta con el campo ``commission`` de sus órdenes reales).

* **Fuente:** el mismo endpoint que usa esa página, ``POST`` :data:`URL_FUENTE` con cuerpo
  ``{"fiat":"COP"}``, ``User-Agent`` genérico y sin cookies (⚠ endpoint interno no oficial: puede
  cambiar o bloquearse). No se envía ningún dato del usuario.
* **Detección:** se normaliza la respuesta (todos los activos, ambas zonas; tarifas en ``Decimal``),
  se calcula un SHA-256 del contenido canónico y, si cambia, el diff campo a campo. Si faltan campos
  esperados o cambia la estructura → :class:`ErrorFormato` («el formato de la fuente cambió»), nunca
  «sin cambios».
* **Frecuencia:** al abrir la app y cada 6 h mientras esté abierta (1–24 h; piso duro 15 min;
  ±10 % de azar), «Revisar ahora» como mucho cada 5 min, una sola petición por revisión. Sin red →
  intento fallido y espera doble (máx. 24 h); 429/403 → 24 h sin consultar.
* **Aviso:** nunca modal; jamás cambia parámetros del usuario en silencio.

Reloj, azar y transporte son inyectables (pruebas sin red).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
import hashlib
import json
import random
import socket
import time
import urllib.error
import urllib.request

#: Fecha en que se verificaron las tarifas de respaldo.
FECHA_RESPALDO = "2026-12-01"
URL_PAGINA = "https://www.binance.com/es/fee/p2pFeeRate"
URL_FUENTE = "https://www.binance.com/bapi/c2c/v1/friendly/c2c/commission-rate/overview"
FUENTE_RESPALDO = (f"tarifa pública sin sesión verificada el {FECHA_RESPALDO} en {URL_PAGINA} "
                   "(Fiat COP, Sección P2P)")
CUERPO_PETICION = {"fiat": "COP"}
CABECERAS = {"Content-Type": "application/json", "Accept": "application/json",
             "User-Agent": "Mozilla/5.0 (compatible; SimuladorEducativo/1.0)"}
TIMEOUT_S = 8
MAX_BYTES = 1_000_000

AREA_P2P = "p2pZone"
AREA_EXPRES = "express"
NOMBRE_AREA = {AREA_P2P: "Sección P2P", AREA_EXPRES: "Exprés"}
ACTIVO = "USDT"

#: Campos de tarifa por zona (``items[]``). Los cuatro primeros son obligatorios.
CAMPOS_TASA = ("makerBuyCommissionRate", "makerSellCommissionRate", "takerBuyCommissionRate",
               "takerSellCommissionRate")
CAMPOS_FIJOS = ("takerMinBuyFee", "takerMinSellFee")
CAMPO_ESCALONES = "takerTierFeePricing"
NOMBRE_CAMPO = {
    "makerBuyCommissionRate": "maker compra", "makerSellCommissionRate": "maker venta",
    "takerBuyCommissionRate": "taker compra", "takerSellCommissionRate": "taker venta",
    "takerMinBuyFee": "taker compra (fijo)", "takerMinSellFee": "taker venta (fijo)",
    CAMPO_ESCALONES: "escalones taker", "userLevel": "nivel", "descuentoMaker": "descuento maker",
    "descuentoTaker": "descuento taker", "presente": "presencia",
}

DIA_MS = 86_400_000
HORA_MS = 3_600_000
MIN_MS = 60_000
INTERVALO_DEFECTO_H = 6
PISO_MS = 15 * MIN_MS
MANUAL_MIN_MS = 5 * MIN_MS
MAX_ESPERA_MS = DIA_MS
BLOQUEO_MS = DIA_MS
RETARDO_INICIO_S = 5

# Claves en la tabla ``meta``.
META_ULTIMA_OK = "comisiones_ultima_ok_ms"
META_PROXIMA = "comisiones_proxima_ms"
META_FALLOS = "comisiones_fallos"
META_BLOQUEO = "comisiones_bloqueo_hasta_ms"
META_ULTIMO_INTENTO = "comisiones_ultimo_intento_ms"
META_ULTIMO_MANUAL = "comisiones_ultimo_manual_ms"
META_ULTIMO_ESTADO = "comisiones_ultimo_estado"
META_INTERVALO_H = "comisiones_intervalo_h"


# ---------------------------------------------------------------------------
# Tarifas
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class TarifasP2P:
    """Vista USDT/COP de una zona. Porcentajes como fracción (``0.0025`` = 0,25 %)."""

    maker_compra: Decimal
    maker_venta: Decimal
    taker_compra: Decimal
    taker_venta: Decimal
    taker_fija_compra_usdt: Decimal
    taker_fija_venta_usdt: Decimal
    nivel: int = 0
    fecha: str = FECHA_RESPALDO
    fuente: str = FUENTE_RESPALDO
    area: str = AREA_P2P

    @property
    def maker_ciclo_pct(self) -> Decimal:
        """Maker en un ciclo venta + recompra (dos órdenes maker), en %: 0,25 + 0,25 = 0,50."""
        return (self.maker_compra + self.maker_venta) * 100


#: Constantes de respaldo (si nunca se pudo consultar la fuente).
TARIFAS_RESPALDO = TarifasP2P(
    maker_compra=Decimal("0.0025"), maker_venta=Decimal("0.0025"),
    taker_compra=Decimal("0"), taker_venta=Decimal("0"),
    taker_fija_compra_usdt=Decimal("0.07"), taker_fija_venta_usdt=Decimal("0.07"))


class ErrorComisiones(Exception):
    """Fallo al consultar la fuente. ``tipo`` ∈ {SIN_RED, LIMITE, HTTP, FORMATO}."""

    def __init__(self, tipo: str, mensaje: str):
        super().__init__(mensaje)
        self.tipo = tipo


class ErrorFormato(ErrorComisiones):
    def __init__(self, detalle: str):
        super().__init__("FORMATO", f"El formato de la fuente cambió ({detalle}); no se puede saber si "
                                    "cambiaron las comisiones. Revise la página manualmente.")


def _dec(valor, donde: str) -> Decimal:
    if valor is None or isinstance(valor, bool) or isinstance(valor, (list, dict)):
        raise ErrorFormato(f"{donde} ausente")
    try:
        d = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        raise ErrorFormato(f"{donde} no numérico") from None
    if not d.is_finite() or d < 0:
        raise ErrorFormato(f"{donde} fuera de rango")
    return d


def _txt(d: Decimal) -> str:
    if d == 0:
        return "0"
    s = format(d.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


# ---------------------------------------------------------------------------
# Snapshot normalizado
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SnapshotTarifas:
    """Contenido normalizado: ``activos[activo][area][campo] = texto Decimal``."""

    nivel: str
    descuento_maker: str
    descuento_taker: str
    activos: dict

    def canonico(self) -> dict:
        return {"userLevel": self.nivel, "descuentoMaker": self.descuento_maker,
                "descuentoTaker": self.descuento_taker, "activos": self.activos}

    def json(self) -> str:
        return json.dumps(self.canonico(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)

    @property
    def hash(self) -> str:
        return hashlib.sha256(self.json().encode("utf-8")).hexdigest()

    @classmethod
    def desde_json(cls, texto: str) -> "SnapshotTarifas":
        d = json.loads(texto)
        return cls(d["userLevel"], d["descuentoMaker"], d["descuentoTaker"], d["activos"])

    def tarifas(self, activo: str = ACTIVO, area: str = AREA_P2P, fecha: str = "") -> TarifasP2P:
        try:
            z = self.activos[activo][area]
            return TarifasP2P(
                maker_compra=Decimal(z["makerBuyCommissionRate"]), maker_venta=Decimal(z["makerSellCommissionRate"]),
                taker_compra=Decimal(z["takerBuyCommissionRate"]), taker_venta=Decimal(z["takerSellCommissionRate"]),
                taker_fija_compra_usdt=Decimal(z.get("takerMinBuyFee", "0")),
                taker_fija_venta_usdt=Decimal(z.get("takerMinSellFee", "0")),
                nivel=int(Decimal(self.nivel)) if self.nivel not in ("", None) else 0, fecha=fecha,
                fuente=f"Binance ({URL_PAGINA}, revisado {fecha})", area=area)
        except (KeyError, InvalidOperation, ValueError, TypeError):
            raise ErrorFormato(f"falta {activo}/{area}") from None


def normalizar(datos) -> SnapshotTarifas:
    """Convierte la respuesta en :class:`SnapshotTarifas`. Lanza :class:`ErrorFormato`."""
    if not isinstance(datos, dict):
        raise ErrorFormato("la respuesta no es un objeto JSON")
    if datos.get("success") is False or datos.get("code") not in (None, "000000"):
        raise ErrorFormato(f"code={datos.get('code')}")
    d = datos.get("data")
    if not isinstance(d, dict) or not isinstance(d.get("assetRetList"), list):
        raise ErrorFormato("falta data.assetRetList")
    activos: dict = {}
    for entrada in d["assetRetList"]:
        if not isinstance(entrada, dict) or not isinstance(entrada.get("asset"), str):
            raise ErrorFormato("activo sin nombre")
        items = entrada.get("items")
        if not isinstance(items, list):
            raise ErrorFormato(f"{entrada['asset']} sin items")
        zonas: dict = {}
        for it in items:
            if not isinstance(it, dict) or not isinstance(it.get("area"), str):
                raise ErrorFormato(f"{entrada['asset']}: zona sin nombre")
            donde = f"{entrada['asset']}/{it['area']}"
            z = {c: _txt(_dec(it.get(c), f"{donde}.{c}")) for c in CAMPOS_TASA}
            for c in CAMPOS_FIJOS:
                if it.get(c) not in (None, ""):
                    z[c] = _txt(_dec(it.get(c), f"{donde}.{c}"))
            if it.get(CAMPO_ESCALONES) is not None:
                z[CAMPO_ESCALONES] = json.dumps(it[CAMPO_ESCALONES], sort_keys=True, separators=(",", ":"))
            zonas[it["area"]] = z
        activos[entrada["asset"].upper()] = zonas
    if AREA_P2P not in activos.get(ACTIVO, {}):
        raise ErrorFormato("no aparece USDT en la Sección P2P")
    if "takerMinBuyFee" not in activos[ACTIVO][AREA_P2P] or "takerMinSellFee" not in activos[ACTIVO][AREA_P2P]:
        raise ErrorFormato("falta el taker fijo de USDT")
    nivel = d.get("userLevel")
    if nivel is None or isinstance(nivel, bool):
        raise ErrorFormato("falta userLevel")
    return SnapshotTarifas(nivel=_txt(_dec(nivel, "userLevel")),
                           descuento_maker=_txt(_dec(d.get("userDiscountOffRateMaker", 0) or 0, "descuento maker")),
                           descuento_taker=_txt(_dec(d.get("userDiscountOffRateTaker", 0) or 0, "descuento taker")),
                           activos=activos)


# ---------------------------------------------------------------------------
# Transporte y consulta
# ---------------------------------------------------------------------------

def transporte_urllib(url: str, cuerpo: bytes, cabeceras: dict, timeout) -> bytes:
    """POST real (sin cookies). Traduce todo a :class:`ErrorComisiones`."""
    req = urllib.request.Request(url, data=cuerpo, headers=cabeceras, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            datos = resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in (403, 418, 429):
            raise ErrorComisiones("LIMITE", f"HTTP {e.code}: Binance limitó o bloqueó la consulta.") from None
        raise ErrorComisiones("HTTP", f"HTTP {e.code}: error de la fuente.") from None
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
        raise ErrorComisiones("SIN_RED", f"Sin conexión ({e.__class__.__name__}).") from None
    if len(datos) > MAX_BYTES:
        raise ErrorFormato("respuesta demasiado grande")
    return datos


def consultar_tarifas(transporte=None, timeout=TIMEOUT_S) -> SnapshotTarifas:
    """Una petición a la fuente. No lleva ningún dato del usuario."""
    transporte = transporte or transporte_urllib
    cuerpo = json.dumps(CUERPO_PETICION).encode("utf-8")
    try:
        crudo = transporte(URL_FUENTE, cuerpo, dict(CABECERAS), timeout)
    except ErrorComisiones:
        raise
    except Exception as e:
        raise ErrorComisiones("SIN_RED", f"Error de red ({e.__class__.__name__}).") from None
    try:
        datos = json.loads(crudo.decode("utf-8") if isinstance(crudo, (bytes, bytearray)) else crudo)
    except Exception:
        raise ErrorFormato("JSON inválido") from None
    return normalizar(datos)


# ---------------------------------------------------------------------------
# Diferencias
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Cambio:
    activo: str
    area: str
    campo: str
    anterior: str | None
    nuevo: str | None

    @property
    def relevante(self) -> bool:
        """Cambios de USDT o de la Sección P2P (los que afectan a esta app)."""
        return self.activo in (ACTIVO, "*") or self.area == AREA_P2P

    def texto(self) -> str:
        nombre = NOMBRE_CAMPO.get(self.campo, self.campo)
        zona = NOMBRE_AREA.get(self.area, self.area)
        es_tasa = self.campo in CAMPOS_TASA or self.campo in _FUSION_TASA
        es_fijo = self.campo in CAMPOS_FIJOS or self.campo == _FUSION_FIJO

        def v(x):
            if x is None:
                return "—"
            if es_tasa:
                return fmt_pct(Decimal(x))
            if es_fijo:
                return fmt_num(Decimal(x))
            return x
        if self.activo == "*":
            return f"Cambió {nombre}: {v(self.anterior)} → {v(self.nuevo)}"
        if self.campo == "presente":
            return f"{'Apareció' if self.nuevo else 'Desapareció'} {self.activo} en {zona}"
        if self.area != AREA_P2P:
            nombre += f" ({zona})"
        unidad = " USDT" if es_fijo else ""
        return f"Cambió la comisión de {self.activo}: {nombre} {v(self.anterior)} → {v(self.nuevo)}{unidad}"


#: Pares compra/venta que se muestran juntos cuando cambian igual.
_PARES = {("makerBuyCommissionRate", "makerSellCommissionRate"): "maker",
          ("takerBuyCommissionRate", "takerSellCommissionRate"): "taker %",
          ("takerMinBuyFee", "takerMinSellFee"): "taker fijo"}
_FUSION_TASA = ("maker", "taker %")
_FUSION_FIJO = "taker fijo"
NOMBRE_CAMPO.update({"maker": "maker", "taker %": "taker", "taker fijo": "taker"})


def fusionar(cambios: list[Cambio]) -> list[Cambio]:
    """Une compra y venta del mismo campo si cambiaron igual (para mostrar)."""
    salida, usados = [], set()
    indice = {(c.activo, c.area, c.campo): c for c in cambios}
    for c in cambios:
        if id(c) in usados:
            continue
        for (compra, venta), nombre in _PARES.items():
            if c.campo in (compra, venta):
                otro = indice.get((c.activo, c.area, venta if c.campo == compra else compra))
                if otro is not None and (otro.anterior, otro.nuevo) == (c.anterior, c.nuevo):
                    usados |= {id(c), id(otro)}
                    salida.append(Cambio(c.activo, c.area, nombre, c.anterior, c.nuevo))
                break
        if id(c) not in usados:
            salida.append(c)
            usados.add(id(c))
    return salida


def fmt_num(d: Decimal, min_dec: int = 2) -> str:
    """``0,07``, ``0,10``, ``0,25`` (al menos ``min_dec`` decimales, sin ceros de más)."""
    entero, _, frac = _txt(d).partition(".")
    frac = frac.ljust(min_dec, "0")
    return entero + ("," + frac if frac else "")


def fmt_pct(fraccion: Decimal) -> str:
    return f"{fmt_num(fraccion * 100)} %"


def diferencias(anterior: SnapshotTarifas | None, nuevo: SnapshotTarifas) -> list[Cambio]:
    """Diff campo a campo. Relevantes primero (USDT y Sección P2P)."""
    if anterior is None:
        return []
    cambios: list[Cambio] = []
    for campo, a, n in (("userLevel", anterior.nivel, nuevo.nivel),
                        ("descuentoMaker", anterior.descuento_maker, nuevo.descuento_maker),
                        ("descuentoTaker", anterior.descuento_taker, nuevo.descuento_taker)):
        if a != n:
            cambios.append(Cambio("*", "*", campo, a, n))
    for activo in sorted(set(anterior.activos) | set(nuevo.activos)):
        za, zn = anterior.activos.get(activo, {}), nuevo.activos.get(activo, {})
        for area in sorted(set(za) | set(zn)):
            ca, cn = za.get(area), zn.get(area)
            if ca is None or cn is None:
                cambios.append(Cambio(activo, area, "presente", "sí" if ca else None, "sí" if cn else None))
                continue
            for campo in sorted(set(ca) | set(cn)):
                if ca.get(campo) != cn.get(campo):
                    cambios.append(Cambio(activo, area, campo, ca.get(campo), cn.get(campo)))
    return sorted(cambios, key=lambda c: (not c.relevante, c.activo != ACTIVO, c.area != AREA_P2P))


# ---------------------------------------------------------------------------
# Vigilante (almacenamiento en movimientos.db y frecuencia)
# ---------------------------------------------------------------------------

OK, SIN_CAMBIOS, CAMBIOS, PRIMERA = "OK", "SIN_CAMBIOS", "CAMBIOS", "PRIMERA"
SIN_RED, LIMITE, FORMATO, ESPERA = "SIN_RED", "LIMITE", "FORMATO", "ESPERA"


@dataclass
class ResultadoRevision:
    estado: str
    mensaje: str
    cambios: list[Cambio] = field(default_factory=list)
    proxima_ms: int | None = None
    snapshot: SnapshotTarifas | None = None

    @property
    def ok(self) -> bool:
        return self.estado in (SIN_CAMBIOS, CAMBIOS, PRIMERA)


@dataclass(frozen=True)
class CambioGuardado:
    id: int
    detectado_ms: int
    cambio: Cambio
    visto: bool


class VigilanteComisiones:
    """Revisa la fuente y guarda snapshots y cambios en la base local (``movimientos.db``)."""

    def __init__(self, base, transporte=None, reloj=time.time, rng: random.Random | None = None):
        self.base = base
        self.transporte = transporte
        self._reloj = reloj
        self._rng = rng or random.Random()

    def ahora_ms(self) -> int:
        return int(self._reloj() * 1000)

    # ------------------------------------------------------------ configuración y meta
    def _meta_int(self, clave: str) -> int | None:
        v = self.base.leer_meta(clave)
        try:
            return int(v) if v is not None else None
        except ValueError:
            return None

    def intervalo_h(self) -> int:
        v = self._meta_int(META_INTERVALO_H)
        return v if v is not None and 1 <= v <= 24 else INTERVALO_DEFECTO_H

    def fijar_intervalo_h(self, horas: int) -> None:
        if not isinstance(horas, int) or not 1 <= horas <= 24:
            raise ValueError("El intervalo debe estar entre 1 y 24 horas.")
        self.base.escribir_meta({META_INTERVALO_H: horas})

    def intervalo_ms(self) -> int:
        return max(PISO_MS, self.intervalo_h() * HORA_MS)

    def _con_jitter(self, ms: int) -> int:
        delta = ms // 10
        return max(PISO_MS, ms + self._rng.randint(-delta, delta))

    # ------------------------------------------------------------ cuándo revisar
    def bloqueado_hasta(self) -> int | None:
        hasta = self._meta_int(META_BLOQUEO)
        return hasta if hasta and hasta > self.ahora_ms() else None

    def proxima_ms(self) -> int | None:
        return self._meta_int(META_PROXIMA)

    def debe_revisar(self, ahora_ms: int | None = None) -> bool:
        """Revisión periódica: ya llegó la próxima fecha (o nunca se revisó) y no hay bloqueo."""
        ahora = self.ahora_ms() if ahora_ms is None else ahora_ms
        bloqueo = self._meta_int(META_BLOQUEO)
        if bloqueo and ahora < bloqueo:
            return False
        ultimo = self._meta_int(META_ULTIMO_INTENTO)
        if ultimo is not None and ahora - ultimo < PISO_MS:
            return False
        proxima = self._meta_int(META_PROXIMA)
        return proxima is None or ahora >= proxima

    def debe_revisar_al_abrir(self, ahora_ms: int | None = None) -> bool:
        """Al abrir la app se revisa salvo bloqueo (429/403), espera por fallos o revisión < 15 min."""
        ahora = self.ahora_ms() if ahora_ms is None else ahora_ms
        bloqueo = self._meta_int(META_BLOQUEO)
        if bloqueo and ahora < bloqueo:
            return False
        if (self._meta_int(META_FALLOS) or 0) > 0:
            return self.debe_revisar(ahora)  # tras fallos se respeta la espera doble
        ultimo = self._meta_int(META_ULTIMO_INTENTO)
        return ultimo is None or ahora - ultimo >= PISO_MS

    # ------------------------------------------------------------ lectura
    def ultimo_snapshot(self) -> tuple[SnapshotTarifas | None, int | None]:
        filas = self.base.leer_sql("SELECT consulta_ms, contenido_json FROM comisiones_snapshots "
                                   "ORDER BY id DESC LIMIT 1")
        if not filas:
            return None, None
        try:
            return SnapshotTarifas.desde_json(filas[0]["contenido_json"]), filas[0]["consulta_ms"]
        except (ValueError, KeyError):
            return None, None

    def tarifas_vigentes(self) -> TarifasP2P:
        """USDT / Sección P2P del último snapshot válido; si no hay, las de respaldo fechadas."""
        snap, _ = self.ultimo_snapshot()
        if snap is None:
            return TARIFAS_RESPALDO
        ultima = self._meta_int(META_ULTIMA_OK)
        fecha = _fecha(ultima) if ultima else "?"
        try:
            return snap.tarifas(fecha=fecha)
        except ErrorFormato:
            return TARIFAS_RESPALDO

    def cambios(self, solo_no_vistos: bool = False, limite: int = 200) -> list[CambioGuardado]:
        donde = "WHERE visto = 0" if solo_no_vistos else ""
        filas = self.base.leer_sql(f"SELECT * FROM comisiones_cambios {donde} ORDER BY id DESC LIMIT ?",
                                   (int(limite),))
        return [CambioGuardado(f["id"], f["detectado_ms"], Cambio(f["activo"], f["area"], f["campo"],
                                                                   f["anterior"], f["nuevo"]), bool(f["visto"]))
                for f in filas]

    def marcar_vistos(self) -> None:
        if self.base.existe():
            with self.base.transaccion() as con:
                con.execute("UPDATE comisiones_cambios SET visto = 1 WHERE visto = 0")

    def texto_aviso(self) -> str:
        """Una línea para Inicio/barra de estado (vacía si no hay cambios sin ver)."""
        pendientes = fusionar([c.cambio for c in self.cambios(solo_no_vistos=True)])
        if not pendientes:
            return ""
        pendientes.sort(key=lambda c: (not c.relevante, c.activo != ACTIVO, c.area != AREA_P2P))
        texto = pendientes[0].texto()
        if len(pendientes) > 1:
            texto += f" (y {len(pendientes) - 1} cambio(s) más)"
        return texto

    def estado_texto(self) -> str:
        ultima = self._meta_int(META_ULTIMA_OK)
        proxima = self._meta_int(META_PROXIMA)
        bloqueo = self.bloqueado_hasta()
        partes = [f"Última revisión correcta: {_fecha_hora(ultima)}" if ultima else "Aún no se ha revisado"]
        estado = self.base.leer_meta(META_ULTIMO_ESTADO)
        if estado and estado not in (SIN_CAMBIOS, CAMBIOS, PRIMERA):
            partes.append(f"último intento: {estado}")
        if bloqueo:
            partes.append(f"en pausa hasta {_fecha_hora(bloqueo)} (Binance limitó las consultas)")
        elif proxima:
            partes.append(f"próxima: {_fecha_hora(proxima)}")
        return " · ".join(partes) + "."

    # ------------------------------------------------------------ revisión
    def revisar(self, manual: bool = False) -> ResultadoRevision:
        """Una revisión (una sola petición). Nunca lanza."""
        ahora = self.ahora_ms()
        if manual:
            ultimo_manual = self._meta_int(META_ULTIMO_MANUAL)
            if ultimo_manual is not None and ahora - ultimo_manual < MANUAL_MIN_MS:
                falta = (MANUAL_MIN_MS - (ahora - ultimo_manual)) // 1000 + 1
                return ResultadoRevision(ESPERA, f"Espere {falta} s: «Revisar ahora» se permite cada 5 min.",
                                         proxima_ms=self.proxima_ms())
        bloqueo = self._meta_int(META_BLOQUEO)
        if bloqueo and ahora < bloqueo:
            return ResultadoRevision(LIMITE, f"En pausa hasta {_fecha_hora(bloqueo)}: Binance limitó las "
                                             "consultas.", proxima_ms=bloqueo)
        meta = {META_ULTIMO_INTENTO: ahora}
        if manual:
            meta[META_ULTIMO_MANUAL] = ahora
        try:
            snap = consultar_tarifas(self.transporte)
        except ErrorComisiones as e:
            return self._fallo(e, ahora, meta)
        anterior, _ = self.ultimo_snapshot()
        cambios = diferencias(anterior, snap)
        with self.base.transaccion() as con:
            if anterior is None or anterior.hash != snap.hash:
                con.execute("INSERT INTO comisiones_snapshots (consulta_ms, hash, contenido_json) VALUES (?, ?, ?)",
                            (ahora, snap.hash, snap.json()))
            con.executemany("INSERT INTO comisiones_cambios (detectado_ms, activo, area, campo, anterior, nuevo, "
                            "visto) VALUES (?, ?, ?, ?, ?, ?, 0)",
                            [(ahora, c.activo, c.area, c.campo, c.anterior, c.nuevo) for c in cambios])
        proxima = ahora + self._con_jitter(self.intervalo_ms())
        estado = PRIMERA if anterior is None else (CAMBIOS if cambios else SIN_CAMBIOS)
        meta.update({META_ULTIMA_OK: ahora, META_PROXIMA: proxima, META_FALLOS: 0, META_BLOQUEO: None,
                     META_ULTIMO_ESTADO: estado})
        self.base.escribir_meta(meta)
        if estado == CAMBIOS:
            vistos = fusionar(cambios)
            mensaje = vistos[0].texto() + (f" (y {len(vistos) - 1} más)" if len(vistos) > 1 else "")
        elif estado == PRIMERA:
            t = snap.tarifas()
            mensaje = (f"Comisiones guardadas: maker {fmt_pct(t.maker_venta)} por lado, taker "
                       f"{fmt_num(t.taker_fija_venta_usdt)} USDT fijos (USDT, Sección P2P).")
        else:
            mensaje = "Comisiones revisadas: sin cambios."
        return ResultadoRevision(estado, mensaje, cambios, proxima, snap)

    def _fallo(self, e: ErrorComisiones, ahora: int, meta: dict) -> ResultadoRevision:
        fallos = (self._meta_int(META_FALLOS) or 0) + 1
        if e.tipo == "LIMITE":
            hasta = ahora + BLOQUEO_MS
            meta.update({META_BLOQUEO: hasta, META_PROXIMA: hasta, META_FALLOS: fallos,
                         META_ULTIMO_ESTADO: LIMITE})
            self.base.escribir_meta(meta)
            return ResultadoRevision(LIMITE, f"{e} No se volverá a consultar en 24 h.", proxima_ms=hasta)
        espera = min(MAX_ESPERA_MS, self.intervalo_ms() * (2 ** fallos))
        proxima = ahora + espera
        estado = FORMATO if e.tipo == "FORMATO" else SIN_RED
        meta.update({META_PROXIMA: proxima, META_FALLOS: fallos, META_ULTIMO_ESTADO: estado})
        self.base.escribir_meta(meta)
        return ResultadoRevision(estado, f"{e} Próximo intento: {_fecha_hora(proxima)}.", proxima_ms=proxima)

    # ------------------------------------------------------------ comisión observada
    def comision_observada(self, limite: int = 20) -> list[tuple[str, str, Decimal, Decimal]]:
        """Órdenes P2P USDT/COP completadas recientes: (rol, lado, comisión USDT, comisión/monto).

        Solo números (sin contraparte ni ids) para comparar con la tarifa pública."""
        filas = self.base.leer_sql(
            "SELECT rol, direccion, monto_bruto, comision FROM movimientos WHERE fuente = 'p2p' "
            "AND estado_final = 1 AND cuenta_en_totales = 1 AND par = 'USDT/COP' ORDER BY fecha_ms DESC "
            "LIMIT ?", (int(limite),))
        salida = []
        for f in filas:
            bruto, comision = Decimal(f["monto_bruto"]), Decimal(f["comision"])
            if bruto > 0:
                salida.append((f["rol"] or "?", "compra" if f["direccion"] == "ENTRADA" else "venta",
                               comision, comision / bruto))
        return salida

    def texto_comision_observada(self) -> str:
        """«Su comisión observada» frente a la pública (solo números)."""
        obs = self.comision_observada()
        if not obs:
            return "Sin órdenes P2P USDT/COP completadas en la base para comparar."
        t = self.tarifas_vigentes()
        maker = [pct for rol, _, _, pct in obs if rol.upper() == "MAKER"]
        taker = [com for rol, _, com, _ in obs if rol.upper() == "TAKER"]
        partes = []
        if maker:
            prom = sum(maker, Decimal(0)) / len(maker)
            partes.append(f"maker observado {fmt_pct(prom.quantize(Decimal('0.00001')))} "
                          f"(pública {fmt_pct(t.maker_venta)}) en {len(maker)} orden(es)")
        if taker:
            prom = sum(taker, Decimal(0)) / len(taker)
            partes.append(f"taker observado {fmt_num(prom.quantize(Decimal('0.0001')))} USDT "
                          f"(pública {fmt_num(t.taker_fija_venta_usdt)}) en {len(taker)} orden(es)")
        if not partes:
            return "Sus órdenes no indican si fue maker o taker; no se puede comparar."
        return "Su comisión observada: " + "; ".join(partes) + "."


def _fecha(ms: int | None) -> str:
    from datetime import datetime, timedelta, timezone
    if not ms:
        return "?"
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=-5))).strftime("%Y-%m-%d")


def _fecha_hora(ms: int | None) -> str:
    from datetime import datetime, timedelta, timezone
    if not ms:
        return "?"
    return datetime.fromtimestamp(ms / 1000, timezone(timedelta(hours=-5))).strftime("%Y-%m-%d %H:%M")


def respuesta_ejemplo(maker="0.0025", taker_fijo="0.07", nivel=0) -> dict:
    """Respuesta con el formato real (valores del 2026-12-01). Para pruebas y ``--smoke``, sin red."""
    def item(area, mb, ms, tb, ts, fb=None, fs=None):
        d = {"area": area, "makerBuyCommissionRate": mb, "makerSellCommissionRate": ms,
             "takerBuyCommissionRate": tb, "takerSellCommissionRate": ts, "takerTierFeePricing": None}
        if fb is not None:
            d.update(takerMinBuyFee=fb, takerMinSellFee=fs)
        return d
    return {"code": "000000", "message": None, "success": True, "data": {
        "userLevel": nivel, "userDiscountOffRateMaker": 0, "userDiscountOffRateTaker": 0,
        "assetRetList": [
            {"asset": "USDT", "items": [item(AREA_P2P, maker, maker, "0", "0", taker_fijo, taker_fijo),
                                        item(AREA_EXPRES, "0", "0", "0.002", "0.002")]},
            {"asset": "USDC", "items": [item(AREA_P2P, "0", "0", "0", "0", "0", "0")]},
            {"asset": "BTC", "items": [item(AREA_P2P, "0.0025", "0.0025", "0", "0", "0", "0")]},
        ]}}
