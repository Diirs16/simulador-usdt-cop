"""Libro Contable sobre ``movimientos.db`` y su enriquecimiento (``investigacion_bot_p2p.md`` §4.2–4.3).

* **Libro:** una fila por movimiento (``uid`` es la clave primaria: nunca hay duplicados), unido a la
  tabla aditiva ``libro_enriquecimiento`` (método de pago). Totales por moneda en hoja aparte, sin
  mezclar monedas.
* **Exportación:** CSV (``;`` y coma decimal), XLSX propio (dos hojas) y ZIP con ``libro.csv``,
  ``libro.xlsx``, ``resumen.csv`` y ``LEEME.txt``. Los textos que empiezan con ``= + - @`` se
  prefijan con ``'`` (inyección de fórmulas). Carpeta por defecto
  ``%LOCALAPPDATA%\\SimuladorUSDT\\exportes`` (fuera de OneDrive y de Git).
* **Enriquecimiento seguro:** el historial ya trae a veces el método de pago (se guarda al
  sincronizar). Para el resto, la ruta de detalle de orden NO está documentada (⚠): se prueba con UNA
  orden; si falla (400/404/-1102…) queda «no disponible» y no se reintenta. Si funciona: lotes con
  ≥1,2 s entre llamadas, máx. 200 por ejecución, cancelable y reanudable, error por fila sin abortar,
  429/418 → parar. Solo se guardan método de pago y apodo; nunca correo, teléfono ni nombre real.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
import io
import json
from pathlib import Path
import re
import tempfile
import threading
import time
import zipfile

from . import credenciales as cr, movimientos as mv, reporte as rp
from .api import ErrorConsulta

CERO = Decimal(0)

#: (clave, título) de las columnas exportables, en orden.
COLUMNAS_LIBRO = (
    ("fecha_col", "Fecha (hora Colombia)"), ("uid", "UID"), ("fuente", "Fuente"), ("tipo", "Tipo"),
    ("entrada_salida", "Entrada/Salida"), ("activo", "Activo"), ("par", "Par"),
    ("monto_bruto", "Monto bruto"), ("comision", "Comisión"), ("monto_neto", "Monto neto"),
    ("precio", "Precio"), ("cop_bruto", "COP bruto"), ("contraparte_apodo", "Contraparte (apodo)"),
    ("metodo_pago", "Método de pago"), ("estado", "Estado"), ("enriquecido", "Enriquecido"),
)

ENR_SI, ENR_NO, ENR_ERROR, ENR_NA = "sí", "no", "error", "n/a"

# Estado de la ruta de detalle (``meta.libro_detalle_estado``).
DETALLE_NO_PROBADO, DETALLE_DISPONIBLE, DETALLE_NO_DISPONIBLE = "NO_PROBADO", "DISPONIBLE", "NO_DISPONIBLE"
META_DETALLE_ESTADO = "libro_detalle_estado"
META_DETALLE_MENSAJE = "libro_detalle_mensaje"

PAUSA_MIN_S = 1.2
MAX_POR_EJECUCION = 200
MAX_INTENTOS = 3


def carpeta_exportes() -> Path:
    """``%LOCALAPPDATA%\\SimuladorUSDT\\exportes`` (junto a ``datos``; fuera de OneDrive y de Git)."""
    return mv.carpeta_datos().parent / "exportes"


# ---------------------------------------------------------------------------
# Filas del Libro
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FilaLibro:
    fecha_col: str
    uid: str
    fuente: str
    tipo: str
    entrada_salida: str
    activo: str
    par: str | None
    monto_bruto: Decimal
    comision: Decimal
    moneda_comision: str | None
    monto_neto: Decimal
    precio: Decimal | None
    cop_bruto: Decimal | None
    contraparte_apodo: str | None
    metodo_pago: str | None
    estado: str
    enriquecido: str
    cuenta_en_totales: bool
    direccion: str

    def valores(self) -> list:
        return [getattr(self, c) for c, _ in COLUMNAS_LIBRO]


def _enriquecimientos(base: mv.BaseMovimientos) -> dict[str, dict]:
    filas = base.leer_sql("SELECT uid, metodo_pago, ultimo_error, detalle_json_reducido FROM libro_enriquecimiento")
    return {f["uid"]: dict(f) for f in filas}


def filas_libro(base: mv.BaseMovimientos, desde_ms: int | None = None, hasta_ms: int | None = None,
                solo_p2p: bool = False) -> list[FilaLibro]:
    """Movimientos del rango (más recientes primero) con su enriquecimiento. Un ``uid`` = una fila."""
    movs = base.consultar(mv.Filtro(desde_ms=desde_ms, hasta_ms=hasta_ms))
    enr = _enriquecimientos(base)
    filas, vistos = [], set()
    for m in movs:
        if m.uid in vistos or (solo_p2p and m.fuente != "p2p"):
            continue
        vistos.add(m.uid)
        e = enr.get(m.uid)
        if m.fuente != "p2p":
            enriquecido = ENR_NA
        elif e is None:
            enriquecido = ENR_NO
        elif e.get("metodo_pago"):
            enriquecido = ENR_SI
        elif e.get("ultimo_error"):
            enriquecido = ENR_ERROR
        else:
            enriquecido = ENR_NO
        apodo = m.contraparte
        if e and not apodo and e.get("detalle_json_reducido"):
            try:
                apodo = json.loads(e["detalle_json_reducido"]).get("apodo")
            except ValueError:
                apodo = None
        filas.append(FilaLibro(
            fecha_col=m.fecha_texto, uid=m.uid, fuente=m.fuente, tipo=m.categoria,
            entrada_salida=mv.TEXTO_DIRECCION[m.direccion], activo=m.activo, par=m.par,
            monto_bruto=m.monto_bruto, comision=m.comision, moneda_comision=m.moneda_comision,
            monto_neto=m.monto_neto, precio=m.precio,
            cop_bruto=m.monto_contra if m.moneda_contra == "COP" else None, contraparte_apodo=apodo,
            metodo_pago=(e or {}).get("metodo_pago"), estado=m.estado, enriquecido=enriquecido,
            cuenta_en_totales=m.cuenta_en_totales, direccion=m.direccion))
    return filas


@dataclass(frozen=True)
class TotalMoneda:
    moneda: str
    entradas: Decimal
    salidas: Decimal
    comisiones: Decimal
    n_movimientos: int


def totales_por_moneda(filas: list[FilaLibro]) -> list[TotalMoneda]:
    """Entradas, salidas (netas) y comisiones por moneda, sin mezclar monedas. COP aparte (P2P)."""
    acum: dict[str, list] = {}

    def fila(moneda):
        return acum.setdefault(moneda, [CERO, CERO, CERO, 0])

    for f in filas:
        if not f.cuenta_en_totales:
            continue
        t = fila(f.activo)
        t[3] += 1
        if f.direccion == mv.ENTRADA:
            t[0] += f.monto_neto
        elif f.direccion == mv.SALIDA:
            t[1] += f.monto_neto
        if f.comision:
            fila(f.moneda_comision or f.activo)[2] += f.comision
        if f.cop_bruto is not None:
            cop = fila("COP")
            cop[3] += 1
            # Compra de USDT = salieron COP; venta = entraron COP.
            if f.direccion == mv.ENTRADA:
                cop[1] += f.cop_bruto
            else:
                cop[0] += f.cop_bruto
    return [TotalMoneda(m, *acum[m]) for m in sorted(acum, key=lambda x: (x != "USDT", x != "COP", x))]


ENCABEZADOS_TOTALES = ("Moneda", "Entradas (neto)", "Salidas (neto)", "Comisiones", "Movimientos")


def _filas_totales(totales):
    return [[t.moneda, t.entradas, t.salidas, t.comisiones, t.n_movimientos] for t in totales]


# ---------------------------------------------------------------------------
# Exportación
# ---------------------------------------------------------------------------

def exportar_csv(ruta, filas: list[FilaLibro]) -> Path:
    mv.escribir_csv(ruta, [t for _, t in COLUMNAS_LIBRO], (f.valores() for f in filas))
    return Path(ruta)


def exportar_xlsx(ruta, filas: list[FilaLibro]) -> Path:
    mv.escribir_xlsx(ruta, [("Libro", [t for _, t in COLUMNAS_LIBRO], [f.valores() for f in filas]),
                            ("Totales por moneda", list(ENCABEZADOS_TOTALES),
                             _filas_totales(totales_por_moneda(filas)))])
    return Path(ruta)


def _resumen_csv(reporte: rp.Reporte | None, totales) -> bytes:
    salida = io.StringIO()
    import csv
    w = csv.writer(salida, delimiter=";", lineterminator="\r\n")
    w.writerow(["Métrica", "Valor", "Nota"])
    if reporte is not None:
        for nombre, valor, nota in reporte.filas():
            if isinstance(valor, Decimal) and valor.as_tuple().exponent < -8:
                valor = valor.quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)  # solo al exportar
            w.writerow([nombre, mv.celda_csv(valor), mv.celda_csv(nota)])
    w.writerow([])
    w.writerow(list(ENCABEZADOS_TOTALES))
    for fila in _filas_totales(totales):
        w.writerow([mv.celda_csv(v) for v in fila])
    return ("﻿" + salida.getvalue()).encode("utf-8")


def texto_leeme(desde: str, hasta: str, generado: str, n_filas: int) -> str:
    return (
        "LIBRO CONTABLE P2P USDT/COP (Simulador educativo)\r\n"
        f"Rango: {desde} a {hasta} (hora de Colombia, UTC-5)\r\n"
        f"Generado: {generado}\r\n"
        f"Movimientos: {n_filas}\r\n\r\n"
        "Contenido: libro.csv y libro.xlsx (una fila por movimiento, sin duplicados), resumen.csv\r\n"
        "(métricas del rango y totales por moneda, sin mezclar monedas).\r\n\r\n"
        "AVISO DE DATOS PERSONALES: este paquete contiene apodos de contrapartes y su historial de\r\n"
        "operaciones. Guárdelo en un lugar seguro, no lo comparta sin necesidad y bórrelo cuando ya no\r\n"
        "lo use. No incluye claves, correos, teléfonos ni nombres reales.\r\n\r\n"
        "El balance en COP es flujo de caja, no ganancia. Herramienta educativa; no es asesoría\r\n"
        "financiera, tributaria ni legal: consulte a un contador.\r\n")


def exportar_zip(ruta, filas: list[FilaLibro], reporte: rp.Reporte | None, desde: str, hasta: str,
                 ahora=None) -> Path:
    """ZIP con ``libro.csv``, ``libro.xlsx``, ``resumen.csv`` y ``LEEME.txt``."""
    ruta = Path(ruta)
    generado = (ahora or datetime.now(mv.ZONA_CO)).strftime("%Y-%m-%d %H:%M:%S")
    totales = totales_por_moneda(filas)
    with tempfile.TemporaryDirectory() as tmp:
        csv_tmp, xlsx_tmp = Path(tmp) / "libro.csv", Path(tmp) / "libro.xlsx"
        exportar_csv(csv_tmp, filas)
        exportar_xlsx(xlsx_tmp, filas)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(csv_tmp, "libro.csv")
            z.write(xlsx_tmp, "libro.xlsx")
            z.writestr("resumen.csv", _resumen_csv(reporte, totales))
            z.writestr("LEEME.txt", texto_leeme(desde, hasta, generado, len(filas)).encode("utf-8"))
    return ruta


def nombre_archivo(desde: str, hasta: str, extension: str) -> str:
    limpio = lambda t: re.sub(r"[^0-9-]", "", t)  # noqa: E731
    return f"libro_p2p_{limpio(desde)}_a_{limpio(hasta)}{extension}"


# ---------------------------------------------------------------------------
# Enriquecimiento (descubrimiento seguro)
# ---------------------------------------------------------------------------

#: Claves de datos personales que JAMÁS se guardan (aunque la respuesta las traiga).
_PROHIBIDAS = re.compile(r"(?i)(mail|phone|mobile|tel|realname|real_name|fullname|full_name|"
                         r"^name$|firstname|lastname|idnumber|document|address|kyc)")
_CLAVES_APODO = ("counterPartNickName", "counterpartNickName", "buyerNickname", "sellerNickname",
                 "makerNickname", "takerNickname")


def reducir_detalle(datos: dict, propio: str | None = None) -> dict:
    """Del detalle crudo conserva SOLO método de pago y apodo de la contraparte."""
    metodo = apodo = None
    pendientes = [datos]
    while pendientes and (metodo is None or apodo is None):
        d = pendientes.pop(0)
        if isinstance(d, list):
            pendientes += d
            continue
        if not isinstance(d, dict):
            continue
        if metodo is None:
            metodo = mv.metodo_pago_de(d)
        for clave in _CLAVES_APODO:
            v = d.get(clave)
            if apodo is None and isinstance(v, str) and v.strip() and v != propio:
                apodo = v.strip()[:60]
        # No se entra en secciones con datos personales (kyc, nombre real, teléfono...).
        pendientes += [v for k, v in d.items() if isinstance(v, (dict, list)) and not _PROHIBIDAS.search(str(k))]
    reducido = {}
    if metodo:
        reducido["metodo_pago"] = metodo
    if apodo:
        reducido["apodo"] = apodo
    return reducido


@dataclass
class ResultadoEnriquecimiento:
    estado: str                 # OK / NO_DISPONIBLE / LIMITE / CANCELADO / SIN_PENDIENTES / ERROR
    mensaje: str
    procesadas: int = 0
    enriquecidas: int = 0
    errores: int = 0
    pendientes: int = 0


class Enriquecedor:
    """Enriquecimiento por lotes del Libro. ``cliente`` = :class:`ClienteBinanceSoloLectura`."""

    def __init__(self, base: mv.BaseMovimientos, cliente, progreso=None,
                 cancelar: threading.Event | None = None, dormir=time.sleep, pausa_s=PAUSA_MIN_S,
                 maximo: int = MAX_POR_EJECUCION, reloj=time.time):
        self.base, self.cliente = base, cliente
        self._progreso = progreso or (lambda _t, _f: None)
        self.cancelar = cancelar or threading.Event()
        self._dormir = dormir
        self.pausa_s = max(PAUSA_MIN_S, pausa_s)
        self.maximo = max(1, min(MAX_POR_EJECUCION, int(maximo)))
        self._reloj = reloj

    def estado_detalle(self) -> str:
        return self.base.leer_meta(META_DETALLE_ESTADO) or DETALLE_NO_PROBADO

    def pendientes(self) -> list[str]:
        """``uid`` de órdenes P2P sin método de pago y con menos de 3 intentos (reanudable)."""
        filas = self.base.leer_sql(
            "SELECT m.uid FROM movimientos m LEFT JOIN libro_enriquecimiento e ON e.uid = m.uid "
            "WHERE m.fuente = 'p2p' AND (e.uid IS NULL OR (e.metodo_pago IS NULL AND e.intentos < ?)) "
            "ORDER BY m.fecha_ms DESC", (MAX_INTENTOS,))
        return [f["uid"] for f in filas]

    def _ms(self) -> int:
        return int(self._reloj() * 1000)

    def _guardar(self, uid: str, reducido: dict | None, error: str | None) -> None:
        with self.base.transaccion() as con:
            con.execute(
                "INSERT INTO libro_enriquecimiento (uid, metodo_pago, detalle_json_reducido, intentos, ultimo_error, "
                "actualizado_ms) VALUES (?, ?, ?, 1, ?, ?) ON CONFLICT(uid) DO UPDATE SET "
                "metodo_pago = COALESCE(excluded.metodo_pago, libro_enriquecimiento.metodo_pago), "
                "detalle_json_reducido = COALESCE(excluded.detalle_json_reducido, "
                "libro_enriquecimiento.detalle_json_reducido), intentos = libro_enriquecimiento.intentos + 1, "
                "ultimo_error = excluded.ultimo_error, actualizado_ms = excluded.actualizado_ms",
                (uid, (reducido or {}).get("metodo_pago"),
                 json.dumps(dict(reducido, origen="detalle"), ensure_ascii=False) if reducido else None,
                 cr.sanitizar(error)[:200] if error else None, self._ms()))

    def _consultar(self, uid: str) -> dict:
        return reducir_detalle(self.cliente.detalle_p2p(uid.split(":", 1)[1]))

    def sondear(self) -> ResultadoEnriquecimiento:
        """Prueba la ruta de detalle con UNA orden. Si falla, «no disponible» (sin reintentar)."""
        pendientes = self.pendientes()
        if not pendientes:
            return ResultadoEnriquecimiento("SIN_PENDIENTES", "No hay órdenes P2P pendientes de enriquecer.")
        uid = pendientes[0]
        try:
            reducido = self._consultar(uid)
        except ErrorConsulta as e:
            texto = cr.sanitizar(str(e))
            if any(c in texto for c in ("HTTP 429", "HTTP 418")):
                return ResultadoEnriquecimiento("LIMITE", f"Binance limitó las consultas: {texto} Intente más tarde.")
            self.base.escribir_meta({META_DETALLE_ESTADO: DETALLE_NO_DISPONIBLE,
                                     META_DETALLE_MENSAJE: texto[:200]})
            return ResultadoEnriquecimiento(DETALLE_NO_DISPONIBLE, (
                f"El detalle de orden no está disponible para su clave ({texto}). Se usa solo lo que trae el "
                "historial; no se volverá a intentar."), procesadas=1, errores=1)
        except Exception as e:
            self.base.escribir_meta({META_DETALLE_ESTADO: DETALLE_NO_DISPONIBLE,
                                     META_DETALLE_MENSAJE: e.__class__.__name__})
            return ResultadoEnriquecimiento(DETALLE_NO_DISPONIBLE, "El detalle de orden respondió algo inesperado; "
                                                                  "se marcó «no disponible».", procesadas=1, errores=1)
        self.base.escribir_meta({META_DETALLE_ESTADO: DETALLE_DISPONIBLE, META_DETALLE_MENSAJE: None})
        self._guardar(uid, reducido, None if reducido else "sin método de pago en el detalle")
        return ResultadoEnriquecimiento("OK", "La ruta de detalle respondió; se puede enriquecer por lotes.",
                                        procesadas=1, enriquecidas=1 if reducido.get("metodo_pago") else 0,
                                        pendientes=len(pendientes) - 1)

    def ejecutar(self) -> ResultadoEnriquecimiento:
        """Sondeo (si hace falta) y lote de hasta 200 órdenes. Nunca lanza."""
        estado = self.estado_detalle()
        if estado == DETALLE_NO_DISPONIBLE:
            msg = self.base.leer_meta(META_DETALLE_MENSAJE) or ""
            return ResultadoEnriquecimiento(DETALLE_NO_DISPONIBLE, "El detalle de orden no está disponible para su "
                                                                   f"clave{f' ({msg})' if msg else ''}; no se reintenta.")
        res = ResultadoEnriquecimiento("OK", "")
        if estado == DETALLE_NO_PROBADO:
            sondeo = self.sondear()
            if sondeo.estado != "OK":
                return sondeo
            res.procesadas, res.enriquecidas = sondeo.procesadas, sondeo.enriquecidas
        lote = self.pendientes()[: self.maximo - res.procesadas]
        total = len(lote)
        for i, uid in enumerate(lote):
            if self.cancelar.is_set():
                res.estado = "CANCELADO"
                break
            self._progreso(f"Enriqueciendo {i + 1} de {total}...", i / max(1, total))
            if i or res.procesadas:
                self._dormir(self.pausa_s)
                if self.cancelar.is_set():
                    res.estado = "CANCELADO"
                    break
            try:
                reducido = self._consultar(uid)
            except ErrorConsulta as e:
                texto = cr.sanitizar(str(e))
                if any(c in texto for c in ("HTTP 429", "HTTP 418", "HTTP 401", "code=-2015", "Sin conexión")):
                    res.estado = "LIMITE" if ("429" in texto or "418" in texto) else "ERROR"
                    res.mensaje = f"Se detuvo: {texto}"
                    break
                self._guardar(uid, None, texto)
                res.procesadas += 1
                res.errores += 1
                continue
            except Exception as e:
                self._guardar(uid, None, f"error inesperado ({e.__class__.__name__})")
                res.procesadas += 1
                res.errores += 1
                continue
            self._guardar(uid, reducido, None if reducido.get("metodo_pago") else "sin método de pago en el detalle")
            res.procesadas += 1
            res.enriquecidas += 1 if reducido.get("metodo_pago") else 0
        res.pendientes = len(self.pendientes())
        self._progreso("Listo.", 1.0)
        if not res.mensaje:
            base = (f"{res.enriquecidas} orden(es) enriquecida(s), {res.errores} con error, "
                    f"{res.pendientes} pendiente(s).")
            res.mensaje = ("Cancelado: se conserva lo hecho. " if res.estado == "CANCELADO" else "") + base
        return res


def enriquecer_configuracion(base: mv.BaseMovimientos, ruta_cred=None, almacen=None, transporte=None,
                             **kw) -> ResultadoEnriquecimiento:
    """Carga la clave de solo lectura y ejecuta el enriquecimiento. Nunca lanza."""
    from . import binance_privado as bp
    try:
        cred = cr.cargar_credenciales(ruta_cred, almacen)
    except cr.ErrorCredenciales as e:
        return ResultadoEnriquecimiento("ERROR", f"Credenciales de Binance: {e}")
    try:
        cliente = bp.ClienteBinanceSoloLectura(cred, transporte)
        return Enriquecedor(base, cliente, **kw).ejecutar()
    except Exception as e:
        return ResultadoEnriquecimiento("ERROR", cr.sanitizar(f"Error inesperado ({e.__class__.__name__})."))
    finally:
        del cred
