"""Movimientos de la cuenta de Binance (solo lectura) guardados en una base SQLite local.

* **Fuentes:** depósitos y retiros cripto, órdenes P2P, operaciones Spot, Convert, Binance Pay y
  transferencias internas Spot ↔ Fondos (endpoints en :mod:`simulador.binance_privado`).
* **Clasificación:** cada registro se convierte en uno o más :class:`Movimiento` con dirección
  ``ENTRADA``, ``SALIDA`` o ``INTERNO``. Convención de montos (``Decimal``, guardados como texto):

  - ``monto_bruto``: el monto de la operación como lo reporta Binance.
  - ``comision`` / ``moneda_comision``: lo que cobró Binance o la red.
  - ``monto_neto``: efecto real en el saldo del activo. ENTRADA = bruto − comisión y
    SALIDA = bruto + comisión cuando la comisión es del mismo activo; si es de otro (p. ej. BNB)
    el neto es el bruto y la comisión queda aparte en su moneda.
  - Las transferencias Spot ↔ Fondos son ``INTERNO`` y no suman a los totales (si sumaran, el
    USDT de P2P se contaría dos veces). Cancelados y fallidos se guardan pero no suman.

* **Sin duplicados:** la clave ``uid`` sale del id de Binance (p. ej. ``p2p:{orderNumber}``);
  volver a sincronizar actualiza el estado de los pendientes y nunca crea filas repetidas.
* **Ubicación:** ``%LOCALAPPDATA%/SimuladorUSDT/datos/movimientos.db`` (fuera del proyecto y de
  OneDrive; variable :data:`VAR_DIR_DATOS` para moverla), con respaldo antes de cada sincronización.
* **Seguridad:** la base y las exportaciones no guardan nada de la clave; todo mensaje pasa por
  :func:`simulador.credenciales.sanitizar`. Este módulo no imprime ni registra nada.
"""

from __future__ import annotations

import csv
from contextlib import closing, contextmanager
import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
import os
from pathlib import Path
import sqlite3
import threading
import time
import zipfile
from xml.sax.saxutils import escape

from . import credenciales as cr
from .api import ErrorConsulta

VAR_DIR_DATOS = "SIMULADOR_DIR_DATOS"
#: Versión del esquema. «2» agrega (solo con CREATE ... IF NOT EXISTS, nunca altera lo existente)
#: las tablas del asistente P2P, del vigilante de comisiones, del Libro Contable y del radar.
VERSION_ESQUEMA = "2"
#: Hora de Colombia (UTC−5, sin horario de verano). Sin ``zoneinfo``: en Windows necesita ``tzdata``.
ZONA_CO = timezone(timedelta(hours=-5), "COT")

ENTRADA, SALIDA, INTERNO = "ENTRADA", "SALIDA", "INTERNO"
DIRECCIONES = (ENTRADA, SALIDA, INTERNO)
TEXTO_DIRECCION = {ENTRADA: "Entrada", SALIDA: "Salida", INTERNO: "Interno"}
FUENTES = ("deposito", "retiro", "p2p", "spot", "convert", "pay", "transferencia")

DIA_MS = 86_400_000
#: Al re-sincronizar se repasan los últimos días para capturar pendientes que cambiaron de estado.
SOLAPE_MS = 3 * DIA_MS
MESES_DEFECTO = 12
RESPALDOS_A_CONSERVAR = 5
#: Activos que no se buscan como par ``{activo}USDT`` en Spot.
_SIN_PAR_SPOT = {"USDT", "COP"}
CERO = Decimal(0)


def carpeta_datos() -> Path:
    """``%SIMULADOR_DIR_DATOS%`` o ``%LOCALAPPDATA%/SimuladorUSDT/datos`` (por usuario, fuera de OneDrive)."""
    carpeta = os.environ.get(VAR_DIR_DATOS)
    if carpeta:
        return Path(carpeta)
    return cr.carpeta_defecto().parent / "datos"


def ruta_defecto() -> Path:
    return carpeta_datos() / "movimientos.db"


# ---------------------------------------------------------------------------
# Números y fechas
# ---------------------------------------------------------------------------

def dec(valor, nombre: str = "monto") -> Decimal:
    """``Decimal`` exacto desde texto/número de Binance. Lanza ``ValueError`` si no es finito."""
    if isinstance(valor, bool) or valor is None:
        raise ValueError(f"{nombre} ausente")
    try:
        d = Decimal(str(valor).strip())
    except (InvalidOperation, ValueError):
        raise ValueError(f"{nombre} no numérico") from None
    if not d.is_finite():
        raise ValueError(f"{nombre} no finito")
    return d


def dec_txt(d: Decimal | None) -> str | None:
    """Texto sin exponente ni ceros sobrantes (``'12.5'``, ``'0'``)."""
    if d is None:
        return None
    if d == 0:
        return "0"
    s = format(d.normalize(), "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def fmt_monto(d: Decimal | None, max_dec: int = 8) -> str:
    """Formato colombiano con hasta ``max_dec`` decimales: ``1.234,5``."""
    if d is None:
        return ""
    q = d.quantize(Decimal(1).scaleb(-max_dec), rounding=ROUND_HALF_UP)
    signo = "-" if q < 0 else ""
    entero, _, frac = format(abs(q), "f").partition(".")
    frac = frac.rstrip("0")
    entero = f"{int(entero):,}".replace(",", ".")
    return f"{signo}{entero}{',' + frac if frac else ''}"


def ms_a_texto(ms: int) -> str:
    """Milisegundos UTC → ``AAAA-MM-DD HH:MM:SS`` en hora de Colombia."""
    return datetime.fromtimestamp(ms / 1000, ZONA_CO).strftime("%Y-%m-%d %H:%M:%S")


def fecha_a_ms(texto: str, fin_del_dia: bool = False) -> int:
    """``AAAA-MM-DD`` (hora de Colombia) → ms UTC del inicio (o fin) de ese día."""
    try:
        d = datetime.strptime((texto or "").strip(), "%Y-%m-%d").replace(tzinfo=ZONA_CO)
    except ValueError:
        raise ValueError(f"Fecha «{texto}» no válida (use AAAA-MM-DD, p. ej. 2026-11-30).") from None
    if fin_del_dia:
        d += timedelta(days=1)
        return int(d.timestamp() * 1000) - 1
    return int(d.timestamp() * 1000)


def _utc_texto_a_ms(texto) -> int:
    """``'2026-11-29 16:08:00'`` (UTC, formato de retiros) → ms."""
    d = datetime.strptime(str(texto).strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def _ms(valor, nombre: str = "fecha") -> int:
    if isinstance(valor, bool) or not isinstance(valor, (int, float, str)):
        raise ValueError(f"{nombre} ausente")
    try:
        return int(valor)
    except ValueError:
        raise ValueError(f"{nombre} no válida") from None


def _activo(valor) -> str:
    """Símbolo de activo en mayúsculas (``USDT``); lanza ``ValueError`` si falta o es raro."""
    if not isinstance(valor, str) or not valor.strip().isalnum() or len(valor.strip()) > 20:
        raise ValueError("activo inválido")
    return valor.strip().upper()


def _texto(valor, largo: int = 120) -> str | None:
    """Texto corto y limpio (sin saltos de línea) o ``None``."""
    if valor is None or valor == "":
        return None
    s = " ".join(str(valor).split())
    return s[:largo] or None


# ---------------------------------------------------------------------------
# Modelo
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Movimiento:
    uid: str
    fuente: str
    id_ref: str
    fecha_ms: int
    direccion: str
    categoria: str
    activo: str
    monto_bruto: Decimal
    comision: Decimal
    moneda_comision: str | None
    monto_neto: Decimal
    estado: str
    estado_final: bool
    cuenta_en_totales: bool
    par: str | None = None
    precio: Decimal | None = None
    monto_contra: Decimal | None = None
    moneda_contra: str | None = None
    contraparte: str | None = None
    red: str | None = None
    txid: str | None = None
    rol: str | None = None

    @property
    def fecha_texto(self) -> str:
        return ms_a_texto(self.fecha_ms)


def _neto(direccion: str, bruto: Decimal, comision: Decimal, moneda_com: str | None, activo: str) -> Decimal:
    if moneda_com != activo or not comision:
        return bruto
    return bruto - comision if direccion == ENTRADA else bruto + comision


def _mov(*, fuente, id_ref, uid=None, fecha_ms, direccion, categoria, activo, bruto, comision=CERO,
         moneda_comision=None, estado, final, cuenta, **extra) -> Movimiento:
    activo = _activo(activo)
    if bruto < 0 or comision < 0:
        raise ValueError("monto negativo")
    moneda_comision = moneda_comision if comision else None
    return Movimiento(
        uid=uid or f"{fuente}:{id_ref}", fuente=fuente, id_ref=str(id_ref), fecha_ms=int(fecha_ms),
        direccion=direccion, categoria=categoria, activo=activo, monto_bruto=bruto, comision=comision,
        moneda_comision=moneda_comision,
        monto_neto=_neto(direccion, bruto, comision, moneda_comision, activo), estado=estado,
        estado_final=bool(final), cuenta_en_totales=bool(cuenta) and direccion != INTERNO, **extra)


# ---------------------------------------------------------------------------
# Normalización por fuente (funciones puras; lanzan ValueError si el registro no sirve)
# ---------------------------------------------------------------------------

#: código → (texto, final, suma a totales)
ESTADOS_DEPOSITO = {0: ("Pendiente", False, False), 1: ("Completado", True, True),
                    2: ("Rechazado", True, False), 6: ("Acreditado", False, True),
                    7: ("Depósito erróneo", True, False), 8: ("Esperando confirmación", False, False)}
ESTADOS_RETIRO = {0: ("Correo enviado", False, False), 1: ("Cancelado", True, False),
                  2: ("Esperando aprobación", False, False), 3: ("Rechazado", True, False),
                  4: ("Procesando", False, False), 5: ("Falló", True, False),
                  6: ("Completado", True, True)}
ESTADOS_P2P = {"COMPLETED": ("Completado", True, True), "CANCELLED": ("Cancelado", True, False),
               "CANCELLED_BY_SYSTEM": ("Cancelado por el sistema", True, False),
               "PENDING": ("Pendiente", False, False), "TRADING": ("En curso", False, False),
               "BUYER_PAYED": ("Comprador pagó", False, False),
               "DISTRIBUTING": ("Liberando", False, False), "IN_APPEAL": ("En apelación", False, False)}
ESTADOS_CONVERT = {"SUCCESS": ("Completado", True, True), "FAIL": ("Falló", True, False),
                   "PROCESS": ("Procesando", False, False), "ACCEPT_SUCCESS": ("Aceptado", False, False)}
ESTADOS_TRANSFERENCIA = {"CONFIRMED": ("Confirmada", True, False), "FAILED": ("Falló", True, False),
                         "PENDING": ("Pendiente", False, False)}


def _estado(tabla: dict, codigo) -> tuple[str, bool, bool]:
    if codigo in tabla:
        return tabla[codigo]
    return (_texto(codigo, 40) or "Desconocido", False, False)


def normalizar_deposito(d: dict) -> list[Movimiento]:
    estado, final, cuenta = _estado(ESTADOS_DEPOSITO, d.get("status"))
    ident = d.get("id") or f"{d.get('txId')}:{d.get('coin')}:{d.get('network')}"
    interno = d.get("transferType") == 1
    return [_mov(fuente="deposito", id_ref=ident, fecha_ms=_ms(d.get("insertTime")), direccion=ENTRADA,
                 categoria="Depósito interno" if interno else "Depósito", activo=d.get("coin"),
                 bruto=dec(d.get("amount")), estado=estado, final=final, cuenta=cuenta,
                 red=_texto(d.get("network"), 20), txid=_texto(d.get("txId"), 120))]


def normalizar_retiro(d: dict) -> list[Movimiento]:
    estado, final, cuenta = _estado(ESTADOS_RETIRO, d.get("status"))
    moneda = _activo(d.get("coin"))
    interno = d.get("transferType") == 1
    return [_mov(fuente="retiro", id_ref=d["id"], fecha_ms=_utc_texto_a_ms(d.get("applyTime")),
                 direccion=SALIDA, categoria="Retiro interno" if interno else "Retiro", activo=moneda,
                 bruto=dec(d.get("amount")), comision=dec(d.get("transactionFee", "0"), "comisión"),
                 moneda_comision=moneda, estado=estado, final=final, cuenta=cuenta,
                 red=_texto(d.get("network"), 20), txid=_texto(d.get("txId"), 120))]


def normalizar_p2p(d: dict) -> list[Movimiento]:
    tipo = d.get("tradeType")
    if tipo not in ("BUY", "SELL"):
        raise ValueError("tradeType desconocido")
    estado, final, cuenta = _estado(ESTADOS_P2P, d.get("orderStatus"))
    activo = _activo(d.get("asset"))
    fiat = _texto(d.get("fiat"), 10)
    # «commission» es la comisión en cripto; si viene en 0 y hay comisión de taker, se usa esa.
    comision = dec(d.get("commission", "0") or "0", "comisión")
    if not comision and d.get("takerCommission") not in (None, ""):
        comision = dec(d.get("takerCommission"), "comisión taker")
    compra = tipo == "BUY"
    return [_mov(fuente="p2p", id_ref=d["orderNumber"], fecha_ms=_ms(d.get("createTime")),
                 direccion=ENTRADA if compra else SALIDA, categoria="P2P Compra" if compra else "P2P Venta",
                 activo=activo, bruto=dec(d.get("amount")), comision=comision, moneda_comision=activo,
                 estado=estado, final=final, cuenta=cuenta, par=f"{activo}/{fiat}" if fiat else None,
                 precio=dec(d["unitPrice"], "precio") if d.get("unitPrice") not in (None, "") else None,
                 monto_contra=dec(d["totalPrice"], "total") if d.get("totalPrice") not in (None, "") else None,
                 moneda_contra=fiat, contraparte=_texto(d.get("counterPartNickName"), 60),
                 rol=_texto(d.get("advertisementRole"), 10))]


#: Campos donde Binance puede traer el método de pago de una orden P2P (⚠ no documentado).
CLAVES_METODO_PAGO = ("payMethodName", "tradeMethodName", "payType", "payMethod")


def metodo_pago_de(d) -> str | None:
    """Método de pago de un registro P2P (historial o detalle) si viene; si no, ``None``."""
    if not isinstance(d, dict):
        return None
    for clave in CLAVES_METODO_PAGO:
        v = d.get(clave)
        if isinstance(v, str) and v.strip():
            return _texto(v, 60)
    for clave in ("payMethods", "tradeMethods"):
        lista = d.get(clave)
        if isinstance(lista, list):
            nombres = [metodo_pago_de(x) or (x.get("identifier") if isinstance(x, dict) else None) for x in lista]
            nombres = [n for n in nombres if isinstance(n, str) and n]
            if nombres:
                return _texto(", ".join(dict.fromkeys(nombres)), 60)
    return None


def normalizar_trade(d: dict, simbolo: str, base: str, cotizada: str) -> list[Movimiento]:
    """Una operación Spot = dos piernas (base y cotizada); la comisión va en la pierna de su moneda."""
    compra = d.get("isBuyer")
    if not isinstance(compra, bool):
        raise ValueError("isBuyer ausente")
    ident = d["id"]
    qty, quote = dec(d.get("qty"), "cantidad"), dec(d.get("quoteQty"), "total")
    comision = dec(d.get("commission", "0"), "comisión")
    moneda_com = _texto(d.get("commissionAsset"), 20)
    moneda_com = moneda_com.upper() if moneda_com else None
    pierna_base = ENTRADA if compra else SALIDA
    pierna_quote = SALIDA if compra else ENTRADA
    # Comisión en la pierna de su moneda; si es otra (BNB), en la pierna que entra.
    if moneda_com == base:
        en_base = True
    elif moneda_com == cotizada:
        en_base = False
    else:
        en_base = pierna_base == ENTRADA
    comun = dict(fuente="spot", id_ref=ident, fecha_ms=_ms(d.get("time")),
                 categoria="Spot Compra" if compra else "Spot Venta", estado="Ejecutada", final=True,
                 cuenta=True, par=f"{base}/{cotizada}", precio=dec(d.get("price"), "precio"),
                 rol="MAKER" if d.get("isMaker") else "TAKER")
    return [
        _mov(uid=f"spot:{simbolo}:{ident}:base", direccion=pierna_base, activo=base, bruto=qty,
             comision=comision if en_base else CERO, moneda_comision=moneda_com if en_base else None,
             monto_contra=quote, moneda_contra=cotizada, **comun),
        _mov(uid=f"spot:{simbolo}:{ident}:quote", direccion=pierna_quote, activo=cotizada, bruto=quote,
             comision=CERO if en_base else comision, moneda_comision=None if en_base else moneda_com,
             monto_contra=qty, moneda_contra=base, **comun),
    ]


def normalizar_convert(d: dict) -> list[Movimiento]:
    estado, final, cuenta = _estado(ESTADOS_CONVERT, d.get("orderStatus"))
    ident = d["orderId"]
    desde, hacia = _activo(d.get("fromAsset")), _activo(d.get("toAsset"))
    monto_desde, monto_hacia = dec(d.get("fromAmount")), dec(d.get("toAmount"))
    ratio = dec(d["ratio"], "tasa") if d.get("ratio") not in (None, "") else None
    comun = dict(fuente="convert", id_ref=ident, fecha_ms=_ms(d.get("createTime")), categoria="Convert",
                 estado=estado, final=final, cuenta=cuenta, par=f"{desde}/{hacia}", precio=ratio)
    return [_mov(uid=f"convert:{ident}:from", direccion=SALIDA, activo=desde, bruto=monto_desde,
                 monto_contra=monto_hacia, moneda_contra=hacia, **comun),
            _mov(uid=f"convert:{ident}:to", direccion=ENTRADA, activo=hacia, bruto=monto_hacia,
                 monto_contra=monto_desde, moneda_contra=desde, **comun)]


def normalizar_pay(d: dict) -> list[Movimiento]:
    monto = dec(d.get("amount"))
    entra = monto >= 0
    otro = d.get("payerInfo") if entra else d.get("receiverInfo")
    nombre = otro.get("name") if isinstance(otro, dict) else None  # solo el nombre visible, sin ids
    return [_mov(fuente="pay", id_ref=d["transactionId"], fecha_ms=_ms(d.get("transactionTime")),
                 direccion=ENTRADA if entra else SALIDA, categoria="Pay recibido" if entra else "Pay enviado",
                 activo=d.get("currency"), bruto=abs(monto), estado="Completado", final=True, cuenta=True,
                 contraparte=_texto(nombre, 60), rol=_texto(d.get("orderType"), 20))]


NOMBRE_TRANSFERENCIA = {"MAIN_FUNDING": "Spot → Fondos", "FUNDING_MAIN": "Fondos → Spot"}


def normalizar_transferencia(d: dict) -> list[Movimiento]:
    estado, final, _ = _estado(ESTADOS_TRANSFERENCIA, d.get("status"))
    tipo = str(d.get("type"))
    return [_mov(fuente="transferencia", id_ref=d["tranId"], fecha_ms=_ms(d.get("timestamp")),
                 direccion=INTERNO, categoria="Transferencia interna", activo=d.get("asset"),
                 bruto=dec(d.get("amount")), estado=estado, final=final, cuenta=False,
                 par=NOMBRE_TRANSFERENCIA.get(tipo, _texto(tipo, 30)))]


def normalizar_lista(registros, funcion, *args) -> tuple[list[Movimiento], int]:
    """Normaliza todos; devuelve (movimientos, cantidad de registros con formato inesperado)."""
    movs: list[Movimiento] = []
    omitidos = 0
    for r in registros:
        try:
            movs += funcion(r, *args)
        except (KeyError, TypeError, ValueError, AttributeError):
            omitidos += 1
    return movs, omitidos


# ---------------------------------------------------------------------------
# Totales
# ---------------------------------------------------------------------------

@dataclass
class Totales:
    entradas: dict[str, Decimal] = field(default_factory=dict)      # activo → neto que entró
    salidas: dict[str, Decimal] = field(default_factory=dict)       # activo → neto que salió
    comisiones: dict[str, Decimal] = field(default_factory=dict)    # moneda → comisiones pagadas
    cop_pagados_p2p: Decimal = CERO
    cop_recibidos_p2p: Decimal = CERO
    n_movimientos: int = 0
    n_en_totales: int = 0


def calcular_totales(movs) -> Totales:
    """Suma solo los movimientos completados que cuentan (nunca mezcla monedas)."""
    t = Totales()
    for m in movs:
        t.n_movimientos += 1
        if not m.cuenta_en_totales:
            continue
        t.n_en_totales += 1
        destino = t.entradas if m.direccion == ENTRADA else t.salidas
        destino[m.activo] = destino.get(m.activo, CERO) + m.monto_neto
        if m.comision and m.moneda_comision:
            t.comisiones[m.moneda_comision] = t.comisiones.get(m.moneda_comision, CERO) + m.comision
        if m.fuente == "p2p" and m.monto_contra is not None:
            if m.direccion == ENTRADA:
                t.cop_pagados_p2p += m.monto_contra
            else:
                t.cop_recibidos_p2p += m.monto_contra
    return t


# ---------------------------------------------------------------------------
# Base SQLite
# ---------------------------------------------------------------------------

ESQUEMA = """
CREATE TABLE IF NOT EXISTS meta (
    clave TEXT PRIMARY KEY,
    valor TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS movimientos (
    uid               TEXT PRIMARY KEY,
    fuente            TEXT NOT NULL CHECK (fuente IN
                        ('deposito','retiro','p2p','spot','convert','pay','transferencia')),
    id_ref            TEXT NOT NULL,
    fecha_ms          INTEGER NOT NULL,
    direccion         TEXT NOT NULL CHECK (direccion IN ('ENTRADA','SALIDA','INTERNO')),
    categoria         TEXT NOT NULL,
    activo            TEXT NOT NULL,
    par               TEXT,
    monto_bruto       TEXT NOT NULL,
    comision          TEXT NOT NULL DEFAULT '0',
    moneda_comision   TEXT,
    monto_neto        TEXT NOT NULL,
    precio            TEXT,
    monto_contra      TEXT,
    moneda_contra     TEXT,
    contraparte       TEXT,
    red               TEXT,
    txid              TEXT,
    rol               TEXT,
    estado            TEXT NOT NULL,
    estado_final      INTEGER NOT NULL CHECK (estado_final IN (0,1)),
    cuenta_en_totales INTEGER NOT NULL CHECK (cuenta_en_totales IN (0,1)),
    creado_ms         INTEGER NOT NULL,
    actualizado_ms    INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mov_fecha   ON movimientos(fecha_ms);
CREATE INDEX IF NOT EXISTS ix_mov_dir_cat ON movimientos(direccion, categoria);
CREATE INDEX IF NOT EXISTS ix_mov_activo  ON movimientos(activo);
CREATE TABLE IF NOT EXISTS cursores (
    fuente          TEXT PRIMARY KEY,
    hasta_ms        INTEGER,
    ultimo_id       TEXT,
    actualizado_ms  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS saldos (
    billetera       TEXT NOT NULL CHECK (billetera IN ('SPOT','FONDOS')),
    activo          TEXT NOT NULL,
    libre           TEXT NOT NULL,
    bloqueado       TEXT NOT NULL,
    actualizado_ms  INTEGER NOT NULL,
    PRIMARY KEY (billetera, activo)
);
"""

#: Esquema 2 (aditivo). Ninguna tabla guarda secretos; montos como texto ``Decimal``.
ESQUEMA_V2 = """
CREATE TABLE IF NOT EXISTS bot_estado (
    id                    INTEGER PRIMARY KEY CHECK (id = 1),
    errores_consecutivos  INTEGER NOT NULL DEFAULT 0,
    ultima_consulta_ok_ms INTEGER,
    ultimo_error          TEXT,
    ultima_decision       TEXT,
    frecuencia_efectiva_s INTEGER,
    freno_activo          INTEGER NOT NULL DEFAULT 0,
    emergencia_activa     INTEGER NOT NULL DEFAULT 0,
    actualizado_ms        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS bot_decisiones (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    decidido_ms     INTEGER NOT NULL,
    modo            TEXT NOT NULL,
    precio_actual   TEXT,
    precio_final    TEXT,
    accion          TEXT NOT NULL,
    posicion        INTEGER,
    resumen         TEXT NOT NULL,
    simulado        INTEGER NOT NULL DEFAULT 1 CHECK (simulado = 1)
);
CREATE TABLE IF NOT EXISTS comisiones_snapshots (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    consulta_ms     INTEGER NOT NULL,
    hash            TEXT NOT NULL,
    contenido_json  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comisiones_cambios (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    detectado_ms    INTEGER NOT NULL,
    activo          TEXT NOT NULL,
    area            TEXT NOT NULL,
    campo           TEXT NOT NULL,
    anterior        TEXT,
    nuevo           TEXT,
    visto           INTEGER NOT NULL DEFAULT 0 CHECK (visto IN (0,1))
);
CREATE TABLE IF NOT EXISTS libro_enriquecimiento (
    uid                   TEXT PRIMARY KEY,
    metodo_pago           TEXT,
    detalle_json_reducido TEXT,
    intentos              INTEGER NOT NULL DEFAULT 0,
    ultimo_error          TEXT,
    actualizado_ms        INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS radar_ejecuciones (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    inicio_ms       INTEGER NOT NULL,
    fin_ms          INTEGER,
    tipo            TEXT NOT NULL CHECK (tipo IN ('AUTO','MANUAL')),
    estado          TEXT NOT NULL CHECK (estado IN ('OK','PARCIAL','SIN_RED','ERROR')),
    fuentes_ok      INTEGER NOT NULL DEFAULT 0,
    fuentes_fallo   INTEGER NOT NULL DEFAULT 0,
    nuevos          INTEGER NOT NULL DEFAULT 0,
    mensaje         TEXT
);
CREATE TABLE IF NOT EXISTS radar_hallazgos (
    uid             TEXT PRIMARY KEY,
    consulta_ms     INTEGER NOT NULL,
    publicado_ms    INTEGER,
    fuente          TEXT NOT NULL,
    canal           TEXT,
    tema            TEXT,
    titulo          TEXT NOT NULL,
    resumen         TEXT,
    url             TEXT NOT NULL,
    relevancia      INTEGER NOT NULL CHECK (relevancia BETWEEN 0 AND 100),
    visto           INTEGER NOT NULL DEFAULT 0 CHECK (visto IN (0,1))
);
"""

_COLUMNAS = ("uid", "fuente", "id_ref", "fecha_ms", "direccion", "categoria", "activo", "par",
             "monto_bruto", "comision", "moneda_comision", "monto_neto", "precio", "monto_contra",
             "moneda_contra", "contraparte", "red", "txid", "rol", "estado", "estado_final",
             "cuenta_en_totales")
_ACTUALIZABLES = ("estado", "estado_final", "cuenta_en_totales", "monto_bruto", "comision",
                  "moneda_comision", "monto_neto", "precio", "monto_contra", "txid")
_SQL_UPSERT = (
    f"INSERT INTO movimientos ({', '.join(_COLUMNAS)}, creado_ms, actualizado_ms) "
    f"VALUES ({', '.join('?' * (len(_COLUMNAS) + 2))}) "
    "ON CONFLICT(uid) DO UPDATE SET "
    + ", ".join(f"{c}=excluded.{c}" for c in _ACTUALIZABLES) + ", actualizado_ms=excluded.actualizado_ms "
    "WHERE " + " OR ".join(f"movimientos.{c} IS NOT excluded.{c}" for c in _ACTUALIZABLES))


@dataclass(frozen=True)
class Saldo:
    billetera: str          # 'SPOT' o 'FONDOS'
    activo: str
    libre: Decimal
    bloqueado: Decimal

    @property
    def total(self) -> Decimal:
        return self.libre + self.bloqueado


@dataclass(frozen=True)
class Filtro:
    direccion: str | None = None     # ENTRADA / SALIDA / INTERNO
    categoria: str | None = None
    activo: str | None = None
    desde_ms: int | None = None
    hasta_ms: int | None = None


def _fila_a_mov(f: sqlite3.Row) -> Movimiento:
    opc = lambda v: Decimal(v) if v is not None else None  # noqa: E731
    return Movimiento(
        uid=f["uid"], fuente=f["fuente"], id_ref=f["id_ref"], fecha_ms=f["fecha_ms"],
        direccion=f["direccion"], categoria=f["categoria"], activo=f["activo"],
        monto_bruto=Decimal(f["monto_bruto"]), comision=Decimal(f["comision"]),
        moneda_comision=f["moneda_comision"], monto_neto=Decimal(f["monto_neto"]), estado=f["estado"],
        estado_final=bool(f["estado_final"]), cuenta_en_totales=bool(f["cuenta_en_totales"]),
        par=f["par"], precio=opc(f["precio"]), monto_contra=opc(f["monto_contra"]),
        moneda_contra=f["moneda_contra"], contraparte=f["contraparte"], red=f["red"], txid=f["txid"],
        rol=f["rol"])


def _mov_a_fila(m: Movimiento, ahora: int) -> tuple:
    valores = []
    for c in _COLUMNAS:
        v = getattr(m, c)
        if isinstance(v, Decimal):
            v = dec_txt(v)
        elif isinstance(v, bool):
            v = int(v)
        valores.append(v)
    return (*valores, ahora, ahora)


class BaseMovimientos:
    """Base local. Cada operación abre su propia conexión (se puede usar desde cualquier hilo).

    Leer una base que no existe devuelve vacío sin crear archivos; solo escribir la crea."""

    def __init__(self, ruta: Path | str | None = None, reloj=time.time):
        self.ruta = Path(ruta) if ruta else ruta_defecto()
        self._reloj = reloj
        self._lock = threading.Lock()

    def __repr__(self):
        return f"BaseMovimientos({str(self.ruta)!r})"

    def existe(self) -> bool:
        return self.ruta.is_file()

    def _ahora(self) -> int:
        return int(self._reloj() * 1000)

    def _conectar(self) -> sqlite3.Connection:
        nueva = not self.ruta.parent.exists()
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        if nueva:
            cr.restringir_permisos(self.ruta.parent)  # solo el usuario actual
        con = sqlite3.connect(str(self.ruta), timeout=15)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA journal_mode=WAL")
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript(ESQUEMA)
        con.executescript(ESQUEMA_V2)
        # Esquema 2: se sube la versión (nunca se baja) y se deja la marca «esquema».
        for clave in ("version_esquema", "esquema"):
            con.execute("INSERT INTO meta (clave, valor) VALUES (?, ?) ON CONFLICT(clave) DO UPDATE "
                        "SET valor = excluded.valor WHERE CAST(meta.valor AS INTEGER) < "
                        "CAST(excluded.valor AS INTEGER)", (clave, VERSION_ESQUEMA))
        con.commit()
        return con

    # ------------------------------------------------------------- acceso para otros módulos
    @contextmanager
    def transaccion(self):
        """Conexión en una transacción (commit al salir, rollback si hay error). Crea la base."""
        with self._lock, closing(self._conectar()) as con, con:
            yield con

    def leer_sql(self, sql: str, params=()) -> list[sqlite3.Row]:
        """Lectura parametrizada; si la base no existe devuelve vacío sin crearla."""
        return self._leer(sql, params)

    def leer_meta(self, clave: str) -> str | None:
        filas = self._leer("SELECT valor FROM meta WHERE clave = ?", (clave,))
        return filas[0][0] if filas else None

    def escribir_meta(self, valores: dict[str, str | int | None]) -> None:
        with self.transaccion() as con:
            for clave, valor in valores.items():
                if valor is None:
                    con.execute("DELETE FROM meta WHERE clave = ?", (clave,))
                else:
                    con.execute("INSERT INTO meta (clave, valor) VALUES (?, ?) ON CONFLICT(clave) "
                                "DO UPDATE SET valor = excluded.valor", (clave, str(valor)))

    # ------------------------------------------------------------- escritura
    def guardar(self, movs: list[Movimiento], cursor: tuple[str, int | None, str | None] | None = None
                ) -> tuple[int, int]:
        """Inserta o actualiza en una sola transacción (con el cursor, si se da).

        Devuelve ``(nuevos, actualizados)``. Repetir los mismos movimientos no cambia nada."""
        ahora = self._ahora()
        unicos = {m.uid: m for m in movs}
        with self._lock, closing(self._conectar()) as con, con:
            existentes: set[str] = set()
            uids = list(unicos)
            for i in range(0, len(uids), 500):
                trozo = uids[i:i + 500]
                existentes |= {r[0] for r in con.execute(
                    f"SELECT uid FROM movimientos WHERE uid IN ({','.join('?' * len(trozo))})", trozo)}
            antes = con.total_changes
            con.executemany(_SQL_UPSERT, [_mov_a_fila(m, ahora) for m in unicos.values()])
            cambios = con.total_changes - antes
            if cursor is not None:
                fuente, hasta, ultimo = cursor
                con.execute("INSERT INTO cursores (fuente, hasta_ms, ultimo_id, actualizado_ms) "
                            "VALUES (?, ?, ?, ?) ON CONFLICT(fuente) DO UPDATE SET "
                            "hasta_ms=COALESCE(excluded.hasta_ms, cursores.hasta_ms), "
                            "ultimo_id=COALESCE(excluded.ultimo_id, cursores.ultimo_id), "
                            "actualizado_ms=excluded.actualizado_ms", (fuente, hasta, ultimo, ahora))
        nuevos = len(unicos) - len(existentes)
        return nuevos, max(0, cambios - nuevos)

    def guardar_saldos(self, saldos: list[Saldo]) -> None:
        """Reemplaza la foto de saldos de las billeteras incluidas."""
        ahora = self._ahora()
        billeteras = sorted({s.billetera for s in saldos})
        with self._lock, closing(self._conectar()) as con, con:
            for b in billeteras:
                con.execute("DELETE FROM saldos WHERE billetera = ?", (b,))
            con.executemany("INSERT INTO saldos VALUES (?, ?, ?, ?, ?)",
                            [(s.billetera, s.activo, dec_txt(s.libre), dec_txt(s.bloqueado), ahora)
                             for s in saldos])

    def respaldar(self, maximo: int = RESPALDOS_A_CONSERVAR) -> Path | None:
        """Copia consistente (API de respaldo de SQLite) en ``respaldos/``; conserva las ``maximo`` últimas."""
        if not self.existe():
            return None
        carpeta = self.ruta.parent / "respaldos"
        carpeta.mkdir(exist_ok=True)
        marca = datetime.fromtimestamp(self._reloj(), ZONA_CO).strftime("%Y%m%d_%H%M%S")
        destino = carpeta / f"{self.ruta.stem}_{marca}.db"
        with self._lock, closing(sqlite3.connect(str(self.ruta))) as origen, \
                closing(sqlite3.connect(str(destino))) as copia:
            origen.backup(copia)
        for viejo in sorted(carpeta.glob(f"{self.ruta.stem}_*.db"))[:-maximo or None]:
            try:
                viejo.unlink()
            except OSError:
                pass
        return destino

    # ------------------------------------------------------------- lectura
    def _leer(self, sql: str, params=()) -> list[sqlite3.Row]:
        if not self.existe():
            return []
        with closing(self._conectar()) as con:
            return con.execute(sql, params).fetchall()

    def consultar(self, filtro: Filtro | None = None) -> list[Movimiento]:
        """Movimientos que cumplen ``filtro``, del más reciente al más antiguo."""
        f = filtro or Filtro()
        condiciones, params = [], []
        for col, valor in (("direccion", f.direccion), ("categoria", f.categoria), ("activo", f.activo)):
            if valor:
                condiciones.append(f"{col} = ?")
                params.append(valor)
        if f.desde_ms is not None:
            condiciones.append("fecha_ms >= ?")
            params.append(int(f.desde_ms))
        if f.hasta_ms is not None:
            condiciones.append("fecha_ms <= ?")
            params.append(int(f.hasta_ms))
        donde = f"WHERE {' AND '.join(condiciones)}" if condiciones else ""
        return [_fila_a_mov(r) for r in self._leer(
            f"SELECT * FROM movimientos {donde} ORDER BY fecha_ms DESC, uid", params)]

    def contar(self) -> int:
        filas = self._leer("SELECT COUNT(*) FROM movimientos")
        return filas[0][0] if filas else 0

    def opciones(self) -> tuple[list[str], list[str]]:
        """(categorías, activos) presentes, para los filtros."""
        cats = [r[0] for r in self._leer("SELECT DISTINCT categoria FROM movimientos ORDER BY 1")]
        activos = [r[0] for r in self._leer("SELECT DISTINCT activo FROM movimientos ORDER BY 1")]
        return cats, activos

    def leer_saldos(self) -> tuple[list[Saldo], int | None]:
        """(saldos, fecha de la consulta en ms) de la última sincronización."""
        filas = self._leer("SELECT * FROM saldos ORDER BY billetera DESC, activo")
        saldos = [Saldo(r["billetera"], r["activo"], Decimal(r["libre"]), Decimal(r["bloqueado"]))
                  for r in filas]
        return saldos, max((r["actualizado_ms"] for r in filas), default=None)

    def cursor(self, fuente: str) -> tuple[int | None, str | None] | None:
        filas = self._leer("SELECT hasta_ms, ultimo_id FROM cursores WHERE fuente = ?", (fuente,))
        return (filas[0]["hasta_ms"], filas[0]["ultimo_id"]) if filas else None

    def guardar_info_historial_p2p(self, claves, metodos: dict[str, str]) -> None:
        """Une los nombres de campos vistos en el historial P2P (``meta.p2p_claves_historial``) y
        guarda el método de pago que trae el propio historial en ``libro_enriquecimiento``."""
        if not claves and not metodos:
            return
        ahora = self._ahora()
        with self.transaccion() as con:
            fila = con.execute("SELECT valor FROM meta WHERE clave = 'p2p_claves_historial'").fetchone()
            try:
                previas = set(json.loads(fila[0])) if fila else set()
            except ValueError:
                previas = set()
            con.execute("INSERT INTO meta (clave, valor) VALUES ('p2p_claves_historial', ?) ON CONFLICT(clave) "
                        "DO UPDATE SET valor = excluded.valor",
                        (json.dumps(sorted(previas | set(claves)), ensure_ascii=False),))
            con.executemany(
                "INSERT INTO libro_enriquecimiento (uid, metodo_pago, detalle_json_reducido, intentos, "
                "ultimo_error, actualizado_ms) VALUES (?, ?, ?, 0, NULL, ?) ON CONFLICT(uid) DO UPDATE SET "
                "metodo_pago = COALESCE(libro_enriquecimiento.metodo_pago, excluded.metodo_pago), "
                "actualizado_ms = excluded.actualizado_ms",
                [(uid, m[:60], json.dumps({"origen": "historial", "metodo_pago": m[:60]}, ensure_ascii=False),
                  ahora) for uid, m in metodos.items()])

    def claves_historial_p2p(self) -> list[str]:
        """Nombres (no valores) de los campos que trajo el historial P2P en las sincronizaciones."""
        valor = self.leer_meta("p2p_claves_historial")
        try:
            return sorted(json.loads(valor)) if valor else []
        except ValueError:
            return []

    def ultima_sincronizacion(self) -> int | None:
        filas = self._leer("SELECT MAX(actualizado_ms) FROM cursores")
        return filas[0][0] if filas else None


# ---------------------------------------------------------------------------
# Sincronización
# ---------------------------------------------------------------------------

@dataclass
class ResultadoSync:
    ok: bool
    mensaje: str
    nuevos: int = 0
    actualizados: int = 0
    omitidos: int = 0
    avisos: list[str] = field(default_factory=list)
    cancelado: bool = False


class _Detener(Exception):
    """Error que obliga a parar toda la sincronización (límite, clave, sin conexión)."""


class _Cancelado(Exception):
    pass


#: Fragmentos de error que hacen inútil seguir con las demás fuentes.
_ERRORES_FATALES = ("HTTP 429", "HTTP 418", "HTTP 401", "HTTP 403", "code=-2014", "code=-2015",
                    "code=-1022", "Sin conexión", "Error de red")
_SIMBOLO_INVALIDO = "code=-1121"


def _ventanas(inicio_ms: int, fin_ms: int, dias: int):
    """Tramos ``[a, b]`` consecutivos de como máximo ``dias`` (del más antiguo al más reciente)."""
    paso = dias * DIA_MS - 1000  # un poco menos del máximo para no rozar el límite de Binance
    a = int(inicio_ms)
    while a <= fin_ms:
        b = min(a + paso, int(fin_ms))
        yield a, b
        a = b + 1


def _saldos_spot(filas: list[dict]) -> list[Saldo]:
    salida = []
    for b in filas:
        try:
            s = Saldo("SPOT", str(b["asset"]).upper(), dec(b.get("free", "0")), dec(b.get("locked", "0")))
        except (KeyError, ValueError):
            continue
        if s.total:
            salida.append(s)
    return salida


def _saldos_fondos(filas: list[dict]) -> list[Saldo]:
    salida = []
    for b in filas:
        try:
            bloqueado = sum((dec(b.get(k, "0") or "0") for k in ("locked", "freeze", "withdrawing")), CERO)
            s = Saldo("FONDOS", str(b["asset"]).upper(), dec(b.get("free", "0")), bloqueado)
        except (KeyError, ValueError):
            continue
        if s.total:
            salida.append(s)
    return salida


class Sincronizador:
    """Descarga y guarda los movimientos. Pensado para correr en un hilo aparte."""

    def __init__(self, cliente, base: BaseMovimientos, progreso=None, cancelar: threading.Event | None = None,
                 meses: int = MESES_DEFECTO, ahora_ms: int | None = None, pausa: float = 0.25,
                 pausa_pesada: float = 1.0, dormir=time.sleep, simbolos_extra=()):
        self.cliente, self.base = cliente, base
        self._progreso = progreso or (lambda _t, _f: None)
        self.cancelar = cancelar or threading.Event()
        self.ahora = int(ahora_ms if ahora_ms is not None else time.time() * 1000)
        self.inicio_historial = self.ahora - int(meses) * 30 * DIA_MS
        self.pausa, self.pausa_pesada, self._dormir = pausa, pausa_pesada, dormir
        self.simbolos_extra = tuple(simbolos_extra)
        self.res = ResultadoSync(True, "")
        self._activos: set[str] = set()
        self._claves_p2p: set[str] = set()
        self._metodos_p2p: dict[str, str] = {}

    # ------------------------------------------------------------- utilidades
    def _avisar(self, texto: str, fraccion: float):
        self._progreso(cr.sanitizar(texto), max(0.0, min(1.0, fraccion)))

    def _esperar(self, segundos: float):
        if self.cancelar.is_set():
            raise _Cancelado
        if segundos > 0:
            self._dormir(segundos)
        if self.cancelar.is_set():
            raise _Cancelado

    def _llamar(self, fn, *args, pesada: bool = False, **kw):
        """Llama al cliente con pausa previa y hasta 2 reintentos ante tiempo de espera agotado."""
        for intento in range(3):
            self._esperar(self.pausa_pesada if pesada else self.pausa)
            try:
                return fn(*args, **kw)
            except ErrorConsulta as e:
                texto = str(e)
                if any(f in texto for f in _ERRORES_FATALES):
                    raise _Detener(texto) from None
                if "Tiempo de espera" in texto and intento < 2:
                    self._esperar((1, 3)[intento])
                    continue
                raise

    def _capturar_p2p(self, registros) -> None:
        """Del historial P2P crudo guarda SOLO los nombres de los campos y, si viene, el método de pago
        (nunca otros valores) para el Libro Contable."""
        for r in registros:
            if not isinstance(r, dict):
                continue
            self._claves_p2p |= {str(k)[:60] for k in r}
            metodo = metodo_pago_de(r)
            if metodo and r.get("orderNumber") not in (None, ""):
                self._metodos_p2p[f"p2p:{r['orderNumber']}"] = metodo

    def _guardar(self, movs, omitidos, cursor):
        nuevos, act = self.base.guardar(movs, cursor)
        self.res.nuevos += nuevos
        self.res.actualizados += act
        self.res.omitidos += omitidos
        self._activos |= {m.activo for m in movs}

    def _inicio(self, fuente: str, maximo_atras_ms: int | None = None) -> int:
        c = self.base.cursor(fuente)
        inicio = self.inicio_historial
        if c and c[0] is not None:
            inicio = max(inicio, c[0] - SOLAPE_MS)
        if maximo_atras_ms is not None:
            inicio = max(inicio, self.ahora - maximo_atras_ms)
        return inicio

    # ------------------------------------------------------------- fuentes
    def _fuente_por_ventanas(self, fuente, nombre, consulta, normalizador, dias, fraccion,
                             pesada=False, maximo_atras_ms=None):
        try:
            for a, b in _ventanas(self._inicio(fuente, maximo_atras_ms), self.ahora, dias):
                self._avisar(f"{nombre}: {ms_a_texto(a)[:10]} a {ms_a_texto(b)[:10]}", fraccion)
                registros = self._llamar(consulta, a, b, pesada=pesada)
                if fuente.startswith("p2p"):
                    self._capturar_p2p(registros)
                movs, omitidos = normalizar_lista(registros, normalizador)
                self._guardar(movs, omitidos, (fuente, b, None))
        except ErrorConsulta as e:
            self.res.avisos.append(cr.sanitizar(f"{nombre}: se omitió ({e})"))

    def _spot(self, fraccion):
        candidatos = {a for a in self._activos if a.isalnum() and a not in _SIN_PAR_SPOT
                      and not a.startswith("LD")}
        simbolos = {f"{a}USDT": (a, "USDT") for a in sorted(candidatos)}
        for extra in self.simbolos_extra:
            base_, _, cot = str(extra).upper().partition("/")
            if base_.isalnum() and cot.isalnum():
                simbolos[base_ + cot] = (base_, cot)
        for simbolo, (base_, cot) in sorted(simbolos.items()):
            fuente = f"spot:{simbolo}"
            c = self.base.cursor(fuente)
            desde = int(c[1]) + 1 if c and c[1] and str(c[1]).isdigit() else 0
            self._avisar(f"Spot: operaciones de {base_}/{cot}", fraccion)
            try:
                for _ in range(200):
                    trades = self._llamar(self.cliente.mis_trades, simbolo, desde)
                    movs, omitidos = normalizar_lista(trades, normalizar_trade, simbolo, base_, cot)
                    ids = [int(t["id"]) for t in trades if str(t.get("id", "")).isdigit()]
                    ultimo = str(max(ids)) if ids else None
                    self._guardar(movs, omitidos, (fuente, self.ahora, ultimo))
                    if len(trades) < 1000 or not ids:
                        break
                    desde = max(ids) + 1
            except ErrorConsulta as e:
                if _SIMBOLO_INVALIDO in str(e):
                    continue  # el par no existe en Binance: no es un error del usuario
                self.res.avisos.append(cr.sanitizar(f"Spot {base_}/{cot}: se omitió ({e})"))

    def ejecutar(self) -> ResultadoSync:
        c = self.cliente
        try:
            self._avisar("Verificando que la clave sea de solo lectura...", 0.0)
            try:
                c.verificar_permisos()
            except ErrorConsulta as e:
                return ResultadoSync(False, cr.sanitizar(str(e)))
            self.base.respaldar()

            self._avisar("Consultando saldos de Spot y Fondos...", 0.03)
            saldos = _saldos_spot(self._llamar(c.saldos_spot))
            try:
                saldos += _saldos_fondos(self._llamar(c.saldos_fondos))
            except ErrorConsulta as e:
                self.res.avisos.append(cr.sanitizar(f"Saldos de Fondos: no disponibles ({e})"))
            self.base.guardar_saldos(saldos)
            self._activos |= {s.activo for s in saldos}
            self._activos |= set(self.base.opciones()[1])

            pasos = [
                ("deposito", "Depósitos", c.depositos, normalizar_deposito, 89, False, None),
                ("retiro", "Retiros", c.retiros, normalizar_retiro, 89, False, None),
                ("p2p:BUY", "P2P compras", lambda a, b: c.p2p("BUY", a, b), normalizar_p2p, 30, False, None),
                ("p2p:SELL", "P2P ventas", lambda a, b: c.p2p("SELL", a, b), normalizar_p2p, 30, False, None),
                ("convert", "Convert", c.convert, normalizar_convert, 30, True, None),
                ("pay", "Binance Pay", c.pay, normalizar_pay, 30, True, None),
                ("transferencia:MAIN_FUNDING", "Transferencias Spot → Fondos",
                 lambda a, b: c.transferencias("MAIN_FUNDING", a, b), normalizar_transferencia, 30, False,
                 179 * DIA_MS),
                ("transferencia:FUNDING_MAIN", "Transferencias Fondos → Spot",
                 lambda a, b: c.transferencias("FUNDING_MAIN", a, b), normalizar_transferencia, 30, False,
                 179 * DIA_MS),
            ]
            try:
                for i, (fuente, nombre, consulta, norm, dias, pesada, maximo) in enumerate(pasos):
                    self._fuente_por_ventanas(fuente, nombre, consulta, norm, dias,
                                              0.05 + 0.8 * i / len(pasos), pesada, maximo)
            finally:
                self.base.guardar_info_historial_p2p(self._claves_p2p, self._metodos_p2p)
            self._spot(0.88)
        except _Cancelado:
            self.res.ok, self.res.cancelado = False, True
            self.res.mensaje = (f"Sincronización cancelada. Se conservó lo descargado: {self.res.nuevos} "
                                f"nuevos, {self.res.actualizados} actualizados.")
            return self.res
        except _Detener as e:
            self.res.ok = False
            self.res.mensaje = cr.sanitizar(
                f"Sincronización detenida: {e} Lo ya descargado quedó guardado ({self.res.nuevos} nuevos); "
                "la próxima vez continúa desde ahí.")
            return self.res
        except ErrorConsulta as e:  # saldos Spot u otro error no recuperable
            self.res.ok = False
            self.res.mensaje = cr.sanitizar(f"No se pudo sincronizar: {e}")
            return self.res
        except (sqlite3.Error, OSError) as e:
            self.res.ok = False
            self.res.mensaje = cr.sanitizar(f"No se pudo escribir la base local ({e.__class__.__name__}).")
            return self.res
        self._avisar("Listo.", 1.0)
        partes = [f"Sincronizado: {self.res.nuevos} movimientos nuevos, {self.res.actualizados} actualizados"]
        if self.res.omitidos:
            partes.append(f"{self.res.omitidos} registros con formato inesperado omitidos")
        if self.res.avisos:
            partes.append(f"{len(self.res.avisos)} avisos")
        self.res.mensaje = "; ".join(partes) + "."
        return self.res


def sincronizar_configuracion(base: BaseMovimientos | None = None, ruta_cred=None, almacen=None,
                              transporte=None, url_base: str | None = None, **kw) -> ResultadoSync:
    """Carga las credenciales cifradas, crea el cliente de solo lectura y sincroniza. Nunca lanza."""
    from . import binance_privado as bp
    try:
        cred = cr.cargar_credenciales(ruta_cred, almacen)
    except cr.ErrorCredenciales as e:
        return ResultadoSync(False, f"Credenciales de Binance: {e}")
    except Exception as e:
        return ResultadoSync(False, cr.sanitizar(f"Credenciales de Binance: error ({e.__class__.__name__})."))
    try:
        cliente = bp.ClienteBinanceSoloLectura(cred, transporte, url_base or bp.URL_BASE)
        return Sincronizador(cliente, base or BaseMovimientos(), **kw).ejecutar()
    except Exception as e:
        return ResultadoSync(False, cr.sanitizar(f"Error inesperado al sincronizar ({e.__class__.__name__})."))
    finally:
        del cred


# ---------------------------------------------------------------------------
# Exportación
# ---------------------------------------------------------------------------

COLUMNAS_EXPORTAR = (
    ("Fecha (hora Colombia)", lambda m: m.fecha_texto),
    ("Dirección", lambda m: TEXTO_DIRECCION[m.direccion]),
    ("Tipo", lambda m: m.categoria),
    ("Activo", lambda m: m.activo),
    ("Par", lambda m: m.par),
    ("Monto bruto", lambda m: m.monto_bruto),
    ("Comisión", lambda m: m.comision),
    ("Moneda comisión", lambda m: m.moneda_comision),
    ("Monto neto", lambda m: m.monto_neto),
    ("Precio", lambda m: m.precio),
    ("Contrapartida", lambda m: m.monto_contra),
    ("Moneda contrapartida", lambda m: m.moneda_contra),
    ("Contraparte", lambda m: m.contraparte),
    ("Red", lambda m: m.red),
    ("Estado", lambda m: m.estado),
    ("Suma a totales", lambda m: "sí" if m.cuenta_en_totales else "no"),
    ("Rol / tipo", lambda m: m.rol),
    ("ID Binance", lambda m: m.id_ref),
    ("TxID", lambda m: m.txid),
    ("Fuente", lambda m: m.fuente),
    ("UID", lambda m: m.uid),
)


#: Caracteres con los que Excel/LibreOffice empiezan una fórmula.
_INICIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")


def neutralizar_formula(valor):
    """Texto que empieza con ``= + - @`` (o tabulador) → se antepone ``'`` para que la hoja de
    cálculo lo muestre como texto y no lo ejecute (inyección de fórmulas). Números: sin cambios."""
    if isinstance(valor, str) and valor.startswith(_INICIO_FORMULA):
        return "'" + valor
    return valor


def celda_csv(v) -> str:
    """Valor para CSV en español: ``Decimal`` con coma decimal; texto neutralizado."""
    if isinstance(v, Decimal):
        return dec_txt(v).replace(".", ",")
    if v is None:
        return ""
    return neutralizar_formula(str(v))


def escribir_csv(ruta, encabezados, filas) -> None:
    """CSV con ``;`` y coma decimal (Excel en español), UTF-8 con BOM."""
    with open(ruta, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(encabezados)
        for fila in filas:
            w.writerow([celda_csv(v) for v in fila])


def exportar_csv(ruta, movs) -> None:
    """CSV con ``;`` y coma decimal (Excel en español), UTF-8 con BOM."""
    escribir_csv(ruta, [c for c, _ in COLUMNAS_EXPORTAR],
                 ([fn(m) for _, fn in COLUMNAS_EXPORTAR] for m in movs))


def _col(n: int) -> str:
    letras = ""
    n += 1
    while n:
        n, r = divmod(n - 1, 26)
        letras = chr(65 + r) + letras
    return letras


def _xml_texto(v) -> str:
    s = "".join(ch for ch in str(v) if ch in "\t\n\r" or ord(ch) >= 32)
    return escape(s)


def exportar_xlsx(ruta, movs, hoja: str = "Movimientos") -> None:
    """XLSX mínimo con la biblioteca estándar (sin openpyxl): números como números, encabezado en negrita."""
    escribir_xlsx(ruta, [(hoja, [c for c, _ in COLUMNAS_EXPORTAR],
                          [[fn(m) for _, fn in COLUMNAS_EXPORTAR] for m in movs])])


def _hoja_xml(encabezados, filas_datos) -> tuple[str, str]:
    """(xml de la hoja, rango A1:…)."""
    filas = [list(encabezados)] + [list(f) for f in filas_datos]
    n_cols = max(1, len(encabezados))
    xml_filas = []
    for i, fila in enumerate(filas, start=1):
        celdas = []
        for j, v in enumerate(fila):
            ref = f"{_col(j)}{i}"
            if isinstance(v, Decimal):
                celdas.append(f'<c r="{ref}"><v>{dec_txt(v)}</v></c>')
            elif isinstance(v, int) and not isinstance(v, bool):
                celdas.append(f'<c r="{ref}"><v>{v}</v></c>')
            elif v not in (None, ""):
                estilo = ' s="1"' if i == 1 else ""
                texto = v if i == 1 else neutralizar_formula(str(v))
                celdas.append(f'<c r="{ref}" t="inlineStr"{estilo}><is><t xml:space="preserve">'
                              f'{_xml_texto(texto)}</t></is></c>')
        xml_filas.append(f'<row r="{i}">{"".join(celdas)}</row>')
    ultima = f"{_col(n_cols - 1)}{len(filas)}"
    hoja_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<dimension ref="A1:{ultima}"/>'
        '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" state="frozen"/>'
        '</sheetView></sheetViews><cols><col min="1" max="1" width="20" customWidth="1"/>'
        f'<col min="2" max="{n_cols}" width="15" customWidth="1"/></cols>'
        f'<sheetData>{"".join(xml_filas)}</sheetData>'
        f'<autoFilter ref="A1:{ultima}"/></worksheet>')
    return hoja_xml, ultima


def escribir_xlsx(ruta, hojas) -> None:
    """XLSX con una o varias hojas: ``hojas = [(nombre, encabezados, filas), ...]``.

    ``Decimal`` e ``int`` van como números; el texto como texto plano (con :func:`neutralizar_formula`)."""
    if not hojas:
        raise ValueError("Se necesita al menos una hoja.")
    nombres, xmls, rangos = [], [], []
    for nombre, encabezados, filas in hojas:
        xml, rango = _hoja_xml(encabezados, filas)
        base = "".join(ch for ch in str(nombre) if ch not in '[]:*?/\\')[:31] or f"Hoja{len(nombres) + 1}"
        while base in nombres:
            base = (base[:28] + f"_{len(nombres) + 1}")[:31]
        nombres.append(base)
        xmls.append(xml)
        rangos.append(rango)
    tipos_hojas = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(xmls) + 1))
    hojas_wb = "".join(f'<sheet name="{_xml_texto(n)}" sheetId="{i}" r:id="rId{i}"/>'
                       for i, n in enumerate(nombres, start=1))
    filtros = "".join(
        f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
        f"'{_xml_texto(n)}'!$A$1:${rango.rstrip('0123456789')}${rango.lstrip('ABCDEFGHIJKLMNOPQRSTUVWXYZ')}"
        "</definedName>" for i, (n, rango) in enumerate(zip(nombres, rangos)))
    rels_hojas = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(xmls) + 1))
    id_estilos = len(xmls) + 1
    partes = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            + tipos_hojas +
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            '</Types>'),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{hojas_wb}</sheets>'
            f'<definedNames>{filtros}</definedNames></workbook>'),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + rels_hojas +
            f'<Relationship Id="rId{id_estilos}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/styles" Target="styles.xml"/></Relationships>'),
        "xl/styles.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
            '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="2"><fill><patternFill patternType="none"/></fill>'
            '<fill><patternFill patternType="gray125"/></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
            '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
            '</styleSheet>'),
    }
    for i, xml in enumerate(xmls, start=1):
        partes[f"xl/worksheets/sheet{i}.xml"] = xml
    with zipfile.ZipFile(ruta, "w", zipfile.ZIP_DEFLATED) as z:
        for nombre, contenido in partes.items():
            z.writestr(nombre, contenido)
