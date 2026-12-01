"""Cliente firmado de Binance de SOLO LECTURA (usa :mod:`simulador.credenciales`).

* Peticiones ``GET`` firmadas (``signature`` sobre la query string), cabecera ``X-MBX-APIKEY``,
  ``timestamp`` y ``recvWindow``. Tres tipos de clave (ver :func:`firmar`): HMAC-SHA256 (hex),
  Ed25519 (firma «pura» del payload, base64 percent-encoded) y RSA (PKCS#1 v1.5 + SHA-256,
  base64 percent-encoded).
* :func:`probar_credenciales` hace una prueba segura paso a paso (solo lectura) para el botón
  «Probar credenciales».
* Antes de cualquier consulta se verifican los permisos de la clave con
  ``GET /sapi/v1/account/apiRestrictions``. Si la clave puede retirar, operar (spot, margen,
  futuros, opciones) o transferir, **se rechaza** (:class:`ErrorPermisosPeligrosos`) y no se usa.
* Consultas: saldos Spot (``GET /api/v3/account``) y de Fondos
  (``POST /sapi/v1/asset/get-funding-asset``, el único POST y es de lectura) y los historiales que
  usa :mod:`simulador.movimientos` (depósitos, retiros, P2P, Spot, Convert, Pay, transferencias).
* **Lista blanca de rutas:** solo se firman peticiones a las rutas de :data:`RUTAS_GET_LECTURA` y
  :data:`RUTAS_POST_LECTURA`; cualquier otra se rechaza antes de firmar (``ValueError``).
* Todos los errores (red, timeout, HTTP, JSON, códigos de Binance) se traducen a
  :class:`simulador.api.ErrorConsulta` con mensajes sanitizados y sin encadenar la excepción
  original. La firma, la query firmada y la clave nunca se registran ni se incluyen en mensajes.

Nada de esto es necesario para el simulador: si no hay credenciales o falla la consulta, los
precios públicos y el ingreso manual siguen funcionando igual.
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request

from . import credenciales as cr
from .api import ErrorConsulta

URL_BASE = "https://api.binance.com"
RUTA_RESTRICCIONES = "/sapi/v1/account/apiRestrictions"
RUTA_CUENTA = "/api/v3/account"
RUTA_HORA = "/api/v3/time"
RUTA_FONDOS = "/sapi/v1/asset/get-funding-asset"
RUTA_DEPOSITOS = "/sapi/v1/capital/deposit/hisrec"
RUTA_RETIROS = "/sapi/v1/capital/withdraw/history"
RUTA_P2P = "/sapi/v1/c2c/orderMatch/listUserOrderHistory"
RUTA_MIS_TRADES = "/api/v3/myTrades"
RUTA_CONVERT = "/sapi/v1/convert/tradeFlow"
RUTA_PAY = "/sapi/v1/pay/transactions"
RUTA_TRANSFERENCIAS = "/sapi/v1/asset/transfer"
#: Únicas rutas que este cliente firma con GET. Todas son de consulta (no mueven fondos).
RUTAS_GET_LECTURA = frozenset({RUTA_RESTRICCIONES, RUTA_CUENTA, RUTA_DEPOSITOS, RUTA_RETIROS,
                               RUTA_P2P, RUTA_MIS_TRADES, RUTA_CONVERT, RUTA_PAY,
                               RUTA_TRANSFERENCIAS})
#: ``get-funding-asset`` es POST en Binance pero solo lee saldos de la billetera de Fondos.
RUTAS_POST_LECTURA = frozenset({RUTA_FONDOS})
#: Detalle de una orden P2P (⚠ NO documentada: solo aparece en un foro). Es una CONSULTA, pero va
#: aparte de :data:`RUTAS_GET_LECTURA` porque no está verificada: solo la usa :meth:`detalle_p2p`
#: (enriquecimiento del Libro), que se prueba primero con UNA orden y se desactiva si falla.
RUTA_DETALLE_P2P = "/sapi/v1/c2c/orderMatch/getUserOrderDetail"
RUTAS_GET_DETALLE = frozenset({RUTA_DETALLE_P2P})
#: Binance rechaza con este código si el reloj del equipo va >1 s adelantado o fuera de recvWindow.
CODIGO_DESFASE_HORA = -1021
RECV_WINDOW_MS = 5000
TIMEOUT_S = 8.0

#: Permisos que hacen la clave inaceptable (cualquiera en ``true``). Los dos primeros son los
#: exigidos; el resto también permite mover o arriesgar fondos.
PERMISOS_PROHIBIDOS = (
    "enableWithdrawals", "enableSpotAndMarginTrading", "enableMargin", "enableFutures",
    "enableVanillaOptions", "enableOptions", "enablePortfolioMarginTrading",
    "enableInternalTransfer", "permitsUniversalTransfer", "enableFixApiTrade",
)
#: Permisos que sí pueden estar activos. Cualquier otro ``enable*``/``permits*`` en ``true``
#: (p. ej. uno nuevo que Binance agregue) también rechaza la clave: falla cerrada.
PERMISOS_PERMITIDOS = ("enableReading", "enableFixReadOnly")
#: Deben venir en la respuesta; si faltan, no se puede asegurar que la clave sea de lectura.
PERMISOS_OBLIGATORIOS = ("enableWithdrawals", "enableSpotAndMarginTrading")

_NOMBRES_PERMISO = {
    "enableWithdrawals": "retiros", "enableSpotAndMarginTrading": "trading spot/margen",
    "enableMargin": "margen", "enableFutures": "futuros", "enableVanillaOptions": "opciones",
    "enableOptions": "opciones", "enablePortfolioMarginTrading": "portfolio margin",
    "enableInternalTransfer": "transferencias internas",
    "permitsUniversalTransfer": "transferencia universal", "enableFixApiTrade": "FIX trade",
}


class ErrorPermisosPeligrosos(ErrorConsulta):
    """La clave tiene permisos de retiro/trading/transferencia: no se usa."""


def firmar(cred, query: str) -> str:
    """Firma ``query`` como la pide Binance, lista para ir en ``&signature=``.

    * ``cred`` texto (Secret) o :class:`Credenciales` HMAC: HMAC-SHA256 en hexadecimal.
    * Ed25519: ``Ed25519PrivateKey.sign(payload)`` («puro», sin pre-hash), base64 y
      percent-encode (``urllib.parse.quote(b64, safe="")``).
    * RSA: RSASSA-PKCS1-v1_5 con SHA-256, base64 y percent-encode.
    """
    if isinstance(cred, str):
        return _hmac_hex(cred, query)
    if not isinstance(cred, cr.Credenciales):
        raise TypeError("se esperaba un Secret o un objeto Credenciales")
    if cred.tipo == cr.TIPO_HMAC:
        return _hmac_hex(cred.api_secret, query)
    payload = query.encode("utf-8")
    if cred.tipo == cr.TIPO_ED25519:
        firma = cred._clave_privada.sign(payload)
    else:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import padding
        firma = cred._clave_privada.sign(payload, padding.PKCS1v15(), hashes.SHA256())
    return urllib.parse.quote(base64.b64encode(firma).decode("ascii"), safe="")


def _hmac_hex(secret: str, query: str) -> str:
    return hmac.new(secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()


def transporte_urllib(url: str, cabeceras: dict, timeout: float, metodo: str = "GET") -> bytes:
    """GET (o POST de lectura) real. Traduce todo a :class:`ErrorConsulta` sanitizado."""
    if metodo not in ("GET", "POST"):
        raise ValueError("método no permitido")
    req = urllib.request.Request(url, headers=cabeceras, method=metodo,
                                 data=b"" if metodo == "POST" else None)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        try:
            cuerpo = e.read()
            espera = e.headers.get("Retry-After") if e.headers is not None else None
        except Exception:
            cuerpo, espera = b"", None
        finally:
            e.close()
        raise ErrorConsulta(_mensaje_http(e.code, cuerpo, espera)) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ErrorConsulta(f"Tiempo de espera agotado ({timeout:.0f} s)") from None
        raise ErrorConsulta(cr.sanitizar(f"Sin conexión o DNS: {e.reason}")) from None
    except (socket.timeout, TimeoutError):
        raise ErrorConsulta(f"Tiempo de espera agotado ({timeout:.0f} s)") from None
    except OSError as e:
        raise ErrorConsulta(cr.sanitizar(f"Error de red: {e.__class__.__name__}")) from None


def _mensaje_http(codigo: int, cuerpo: bytes, espera=None) -> str:
    detalle = ""
    try:
        d = json.loads(cuerpo.decode("utf-8"))
        if isinstance(d, dict):
            detalle = f" (Binance code={d.get('code')}: {str(d.get('msg', ''))[:160]})"
    except Exception:
        pass
    if codigo == 401:
        base = "HTTP 401: Binance rechazó la clave (inválida, revocada o sin permiso de lectura)."
    elif codigo in (418, 429):
        segundos = str(espera).strip() if espera is not None else ""
        cuanto = f"espere {segundos} s" if segundos.isdigit() else "espere unos minutos"
        base = (f"HTTP {codigo}: límite de consultas excedido"
                f"{' (IP bloqueada temporalmente)' if codigo == 418 else ''}; {cuanto}.")
    elif codigo == 403:
        base = "HTTP 403: acceso bloqueado (restricción de IP, regional o anti-bot)."
    elif codigo == 400:
        base = "HTTP 400: petición rechazada (revise la hora del equipo o los permisos)."
    else:
        base = f"HTTP {codigo}: error de Binance."
    return cr.sanitizar(base + detalle)


@dataclass(frozen=True)
class PermisosClave:
    """Resultado de ``apiRestrictions`` (solo los indicadores, sin datos de la clave)."""

    lectura: bool
    peligrosos: tuple[str, ...]          # nombres de permisos prohibidos activos
    restringida_ip: bool

    @property
    def solo_lectura(self) -> bool:
        return self.lectura and not self.peligrosos


@dataclass(frozen=True)
class SaldoActivo:
    activo: str
    libre: float
    bloqueado: float

    @property
    def total(self) -> float:
        return self.libre + self.bloqueado


def interpretar_permisos(d) -> PermisosClave:
    """Valida la respuesta de ``apiRestrictions``. Lanza si la clave no es de solo lectura."""
    if not isinstance(d, dict):
        raise ErrorConsulta("Respuesta de permisos con formato inesperado.")
    faltan = [k for k in PERMISOS_OBLIGATORIOS if not isinstance(d.get(k), bool)]
    if faltan:
        raise ErrorPermisosPeligrosos(
            "No se pudo confirmar que la clave sea de solo lectura (faltan indicadores de permisos); "
            "por seguridad no se usa.")
    peligrosos = tuple(k for k in PERMISOS_PROHIBIDOS if d.get(k) is True)
    peligrosos += tuple(k for k, v in d.items()
                        if isinstance(k, str) and k.startswith(("enable", "permits"))
                        and k not in PERMISOS_PERMITIDOS and k not in PERMISOS_PROHIBIDOS
                        and v is True)
    permisos = PermisosClave(lectura=d.get("enableReading") is True, peligrosos=peligrosos,
                             restringida_ip=d.get("ipRestrict") is True)
    if peligrosos:
        nombres = ", ".join(dict.fromkeys(_NOMBRES_PERMISO.get(k, k) for k in peligrosos))
        raise ErrorPermisosPeligrosos(
            f"Clave RECHAZADA: tiene permisos de {nombres}. Este simulador solo acepta claves de "
            "SOLO LECTURA. Revóquela en Binance (Gestión de API), cree una nueva solo con «Habilitar "
            "lectura» y vuelva a guardarla.")
    if not permisos.lectura:
        raise ErrorConsulta("La clave no tiene habilitada la lectura (enableReading).")
    return permisos


class ClienteBinanceSoloLectura:
    """Cliente firmado. ``transporte(url, cabeceras, timeout) -> bytes`` permite simular sin red."""

    def __init__(self, credenciales: cr.Credenciales, transporte=None, url_base: str = URL_BASE,
                 timeout: float = TIMEOUT_S, recv_window_ms: int = RECV_WINDOW_MS, reloj=time.time):
        if not isinstance(credenciales, cr.Credenciales):
            raise TypeError("se esperaba un objeto Credenciales")
        self._cred = credenciales
        self._transporte = transporte or transporte_urllib
        self._url_base = url_base.rstrip("/")
        self.timeout = timeout
        self.recv_window_ms = int(recv_window_ms)
        self._reloj = reloj
        self.desfase_ms = 0  # hora de Binance - hora local; se ajusta si Binance responde -1021
        self.permisos: PermisosClave | None = None

    def __repr__(self):
        return f"ClienteBinanceSoloLectura({self._cred!r}, verificada={self.permisos is not None})"

    def sincronizar_hora(self) -> int:
        """Pide la hora a Binance (consulta pública, sin clave) y guarda el desfase en ms."""
        cabeceras = {"Accept": "application/json", "User-Agent": "SimuladorUSDT-educativo/1.0"}
        antes = self._reloj()
        try:
            cuerpo = self._transporte(f"{self._url_base}{RUTA_HORA}", cabeceras, self.timeout)
            hora = json.loads(cuerpo.decode("utf-8"))["serverTime"]
        except ErrorConsulta:
            raise
        except Exception:
            raise ErrorConsulta("No se pudo obtener la hora de Binance para sincronizar el reloj.") from None
        if not isinstance(hora, int) or isinstance(hora, bool):
            raise ErrorConsulta("Hora de Binance con formato inesperado.")
        despues = self._reloj()
        self.desfase_ms = hora - int((antes + despues) / 2 * 1000)
        return self.desfase_ms

    def _get_firmado(self, ruta: str, params: dict | None = None):
        return self._firmado("GET", ruta, params)

    def _post_firmado(self, ruta: str, params: dict | None = None):
        return self._firmado("POST", ruta, params)

    def _firmado(self, metodo: str, ruta: str, params: dict | None):
        permitidas = {"GET": RUTAS_GET_LECTURA | RUTAS_GET_DETALLE,
                      "POST": RUTAS_POST_LECTURA}.get(metodo, frozenset())
        if ruta not in permitidas:  # nunca se firma nada fuera de la lista blanca de lectura
            raise ValueError(f"Ruta no permitida para {metodo}: {ruta}")
        try:
            return self._firmado_una_vez(metodo, ruta, params)
        except ErrorConsulta as e:
            if f"code={CODIGO_DESFASE_HORA}" not in str(e) or isinstance(e, ErrorPermisosPeligrosos):
                raise
            original = e
        # Reloj del equipo desfasado: se sincroniza con Binance y se reintenta una sola vez.
        try:
            self.sincronizar_hora()
        except ErrorConsulta:
            raise original from None  # el error de hora original es más útil para el usuario
        return self._firmado_una_vez(metodo, ruta, params)

    def _firmado_una_vez(self, metodo: str, ruta: str, params: dict | None = None):
        p = dict(params or {})
        p["recvWindow"] = self.recv_window_ms
        p["timestamp"] = int(self._reloj() * 1000) + self.desfase_ms
        query = urllib.parse.urlencode(p)
        url = f"{self._url_base}{ruta}?{query}&signature={firmar(self._cred, query)}"
        cabeceras = {"X-MBX-APIKEY": self._cred.api_key, "Accept": "application/json",
                     "User-Agent": "SimuladorUSDT-educativo/1.0"}
        try:
            if metodo == "GET":
                cuerpo = self._transporte(url, cabeceras, self.timeout)
            else:
                cuerpo = self._transporte(url, cabeceras, self.timeout, metodo=metodo)
        except ErrorConsulta as e:
            raise type(e)(cr.sanitizar(str(e), *self._cred._sensibles())) from None
        except Exception as e:  # transporte inesperado: no se arrastra la excepción original
            raise ErrorConsulta(cr.sanitizar(f"Error inesperado ({e.__class__.__name__})")) from None
        finally:
            del url, cabeceras
        try:
            datos = json.loads(cuerpo.decode("utf-8"))
        except Exception:
            raise ErrorConsulta("Respuesta no es JSON válido (posible bloqueo o página de verificación)") from None
        if isinstance(datos, dict) and isinstance(datos.get("code"), int) and datos["code"] < 0:
            raise ErrorConsulta(cr.sanitizar(f"Binance code={datos['code']}: {str(datos.get('msg', ''))[:160]}",
                                             *self._cred._sensibles()))
        return datos

    def verificar_permisos(self) -> PermisosClave:
        """Consulta ``apiRestrictions``; lanza :class:`ErrorPermisosPeligrosos` si no es de lectura."""
        self.permisos = None
        self.permisos = interpretar_permisos(self._get_firmado(RUTA_RESTRICCIONES))
        return self.permisos

    def saldo(self, activo: str = "USDT") -> SaldoActivo:
        """Saldo spot de ``activo`` (verifica permisos primero si aún no se hizo)."""
        if self.permisos is None or not self.permisos.solo_lectura:
            self.verificar_permisos()
        d = self._get_firmado(RUTA_CUENTA, {"omitZeroBalances": "true"})
        balances = d.get("balances") if isinstance(d, dict) else None
        if not isinstance(balances, list):
            raise ErrorConsulta("Respuesta de cuenta sin lista 'balances'.")
        for b in balances:
            if isinstance(b, dict) and b.get("asset") == activo:
                try:
                    return SaldoActivo(activo, float(b.get("free", 0)), float(b.get("locked", 0)))
                except (TypeError, ValueError):
                    raise ErrorConsulta(f"Saldo de {activo} no numérico.") from None
        return SaldoActivo(activo, 0.0, 0.0)

    # ------------------------------------------------- consultas para «Mi cuenta y movimientos»
    # Todas devuelven los registros crudos (dicts) de Binance; la normalización está en
    # :mod:`simulador.movimientos`. Verifican antes que la clave sea de solo lectura.
    def _exigir_lectura(self):
        if self.permisos is None or not self.permisos.solo_lectura:
            self.verificar_permisos()

    def saldos_spot(self) -> list[dict]:
        """``balances`` de la cuenta Spot con saldo (``asset``, ``free``, ``locked``)."""
        self._exigir_lectura()
        d = self._get_firmado(RUTA_CUENTA, {"omitZeroBalances": "true"})
        if not isinstance(d, dict) or not isinstance(d.get("balances"), list):
            raise ErrorConsulta("Respuesta de cuenta sin lista 'balances'.")
        return _lista(d["balances"], "saldos Spot")

    def saldos_fondos(self) -> list[dict]:
        """Saldos de la billetera de Fondos (donde queda el USDT de P2P y Pay)."""
        self._exigir_lectura()
        return _lista(self._post_firmado(RUTA_FONDOS), "saldos de Fondos")

    def depositos(self, inicio_ms: int, fin_ms: int) -> list[dict]:
        """Depósitos cripto en ``[inicio, fin]`` (ventana < 90 días), todas las páginas."""
        return self._paginar_offset(RUTA_DEPOSITOS, inicio_ms, fin_ms, "depósitos")

    def retiros(self, inicio_ms: int, fin_ms: int) -> list[dict]:
        """Retiros cripto en ``[inicio, fin]`` (ventana < 90 días), todas las páginas."""
        return self._paginar_offset(RUTA_RETIROS, inicio_ms, fin_ms, "retiros")

    def _paginar_offset(self, ruta, inicio_ms, fin_ms, nombre, limite=1000, max_paginas=50):
        self._exigir_lectura()
        filas: list[dict] = []
        for pagina in range(max_paginas):
            d = self._get_firmado(ruta, {"startTime": int(inicio_ms), "endTime": int(fin_ms),
                                         "limit": limite, "offset": pagina * limite})
            lote = _lista(d, nombre)
            filas += lote
            if len(lote) < limite:
                break
        return filas

    def p2p(self, tipo: str, inicio_ms: int, fin_ms: int, filas_pagina: int = 100,
            max_paginas: int = 100) -> list[dict]:
        """Órdenes P2P (``tipo`` BUY o SELL) en ``[inicio, fin]`` (ventana ≤ 30 días)."""
        if tipo not in ("BUY", "SELL"):
            raise ValueError("tipo debe ser BUY o SELL")
        self._exigir_lectura()
        filas: list[dict] = []
        for pagina in range(1, max_paginas + 1):
            d = self._get_firmado(RUTA_P2P, {"tradeType": tipo, "startTimestamp": int(inicio_ms),
                                             "endTimestamp": int(fin_ms), "page": pagina,
                                             "rows": filas_pagina})
            if not isinstance(d, dict) or d.get("success") is False:
                raise ErrorConsulta("Respuesta P2P con error o formato inesperado.")
            lote = _lista(d.get("data"), "órdenes P2P")
            filas += lote
            total = d.get("total")
            if len(lote) < filas_pagina or (isinstance(total, int) and len(filas) >= total):
                break
        return filas

    def detalle_p2p(self, numero_orden: str) -> dict:
        """Detalle de UNA orden P2P (⚠ ruta no documentada). Devuelve el objeto ``data`` crudo; quien lo
        use debe reducirlo (ver :func:`simulador.libro.reducir_detalle`) y no guardar datos personales."""
        numero = str(numero_orden)
        if not numero.isalnum() or not numero.isascii() or len(numero) > 40:
            raise ValueError("número de orden inválido")
        self._exigir_lectura()
        d = self._get_firmado(RUTA_DETALLE_P2P, {"adOrderNo": numero})
        if not isinstance(d, dict) or d.get("success") is False:
            raise ErrorConsulta("Detalle de orden P2P con error o formato inesperado.")
        datos = d.get("data", d)
        if not isinstance(datos, dict):
            raise ErrorConsulta("Detalle de orden P2P con formato inesperado.")
        return datos

    def mis_trades(self, simbolo: str, desde_id: int = 0, limite: int = 1000) -> list[dict]:
        """Operaciones Spot de ``simbolo`` desde el id ``desde_id`` (paginación por ``fromId``)."""
        if not simbolo.isalnum():
            raise ValueError("símbolo inválido")
        self._exigir_lectura()
        return _lista(self._get_firmado(RUTA_MIS_TRADES, {"symbol": simbolo, "fromId": int(desde_id),
                                                           "limit": limite}), "operaciones Spot")

    def convert(self, inicio_ms: int, fin_ms: int, limite: int = 1000, max_paginas: int = 20) -> list[dict]:
        """Conversiones (Convert) en ``[inicio, fin]`` (ventana ≤ 30 días)."""
        self._exigir_lectura()
        filas: list[dict] = []
        desde = int(inicio_ms)
        for _ in range(max_paginas):
            d = self._get_firmado(RUTA_CONVERT, {"startTime": desde, "endTime": int(fin_ms),
                                                 "limit": limite})
            if not isinstance(d, dict):
                raise ErrorConsulta("Respuesta de Convert con formato inesperado.")
            lote = _lista(d.get("list"), "conversiones")
            filas += lote
            tiempos = [x["createTime"] for x in lote if isinstance(x.get("createTime"), int)]
            if not d.get("moreData") or not tiempos or max(tiempos) + 1 <= desde:
                break
            desde = max(tiempos) + 1
        return filas

    def pay(self, inicio_ms: int, fin_ms: int, limite: int = 100, _profundidad: int = 0) -> list[dict]:
        """Transacciones de Binance Pay en ``[inicio, fin]``.

        La API no pagina: si llega el máximo (``limite``) la ventana se parte en dos y se consulta
        cada mitad (los duplicados se descartan al guardar por su id)."""
        self._exigir_lectura()
        d = self._get_firmado(RUTA_PAY, {"startTime": int(inicio_ms), "endTime": int(fin_ms),
                                         "limit": limite})
        if not isinstance(d, dict) or d.get("success") is False:
            raise ErrorConsulta("Respuesta de Binance Pay con error o formato inesperado.")
        lote = _lista(d.get("data"), "transacciones Pay")
        if len(lote) < limite or _profundidad >= 12 or fin_ms - inicio_ms < 2:
            return lote
        medio = (int(inicio_ms) + int(fin_ms)) // 2
        return (self.pay(inicio_ms, medio, limite, _profundidad + 1)
                + self.pay(medio + 1, fin_ms, limite, _profundidad + 1))

    def transferencias(self, tipo: str, inicio_ms: int, fin_ms: int, tamano: int = 100,
                       max_paginas: int = 100) -> list[dict]:
        """Transferencias internas de un ``tipo`` (``MAIN_FUNDING``, ``FUNDING_MAIN``...)."""
        if not tipo.replace("_", "").isalpha():
            raise ValueError("tipo de transferencia inválido")
        self._exigir_lectura()
        filas: list[dict] = []
        for pagina in range(1, max_paginas + 1):
            d = self._get_firmado(RUTA_TRANSFERENCIAS, {"type": tipo, "startTime": int(inicio_ms),
                                                        "endTime": int(fin_ms), "current": pagina,
                                                        "size": tamano})
            if not isinstance(d, dict):
                raise ErrorConsulta("Respuesta de transferencias con formato inesperado.")
            lote = _lista(d.get("rows"), "transferencias")
            filas += lote
            total = d.get("total")
            if len(lote) < tamano or (isinstance(total, int) and len(filas) >= total):
                break
        return filas


def _lista(valor, nombre: str) -> list[dict]:
    """Valida que la respuesta sea una lista de objetos (``None`` = lista vacía)."""
    if valor is None:
        return []
    if not isinstance(valor, list) or not all(isinstance(x, dict) for x in valor):
        raise ErrorConsulta(f"Respuesta de {nombre} con formato inesperado.")
    return valor


@dataclass(frozen=True)
class EstadoCredenciales:
    """Resumen apto para la interfaz (nunca contiene valores de la clave)."""

    configuradas: bool
    solo_lectura: bool
    texto: str


def estado_local(ruta=None) -> EstadoCredenciales:
    """Estado sin descifrar ni usar la red (solo mira si existe el archivo cifrado)."""
    if cr.hay_archivo(ruta):
        return EstadoCredenciales(True, False, "Credenciales de Binance: configuradas "
                                  "(permisos sin verificar; pulse «Verificar clave»).")
    return EstadoCredenciales(False, False, "Credenciales de Binance: no configuradas (opcional; "
                              "los precios públicos y manuales funcionan igual).")


def verificar_configuracion(ruta=None, almacen=None, transporte=None, url_base: str = URL_BASE,
                            timeout: float = TIMEOUT_S, consultar_saldo: bool = True) -> EstadoCredenciales:
    """Carga, verifica permisos y (opcional) consulta el saldo USDT. Nunca lanza."""
    try:
        cred = cr.cargar_credenciales(ruta, almacen)
    except cr.ErrorCredenciales as e:
        configuradas = cr.hay_archivo(ruta)
        return EstadoCredenciales(configuradas, False, f"Credenciales de Binance: {e}")
    except Exception as e:
        return EstadoCredenciales(False, False, cr.sanitizar(f"Credenciales de Binance: error ({e.__class__.__name__})."))
    try:
        cliente = ClienteBinanceSoloLectura(cred, transporte, url_base, timeout)
        cliente.verificar_permisos()
        texto = f"Credenciales de Binance: configuradas, solo lectura (key {cred.key_enmascarada})."
        if consultar_saldo:
            s = cliente.saldo("USDT")
            texto += f" Saldo USDT spot: {s.libre:,.2f} libre / {s.bloqueado:,.2f} bloqueado."
        return EstadoCredenciales(True, True, texto)
    except ErrorPermisosPeligrosos as e:
        return EstadoCredenciales(True, False, cr.sanitizar(str(e)))
    except ErrorConsulta as e:
        return EstadoCredenciales(True, False, cr.sanitizar(f"Credenciales de Binance: no se pudo verificar: {e}"))
    except Exception as e:
        return EstadoCredenciales(True, False, cr.sanitizar(f"Credenciales de Binance: error inesperado ({e.__class__.__name__})."))


# ---------------------------------------------------------------------------
# «Probar credenciales»: prueba segura paso a paso (solo lectura)
# ---------------------------------------------------------------------------

PASO_DESCIFRAR = "Descifrar en memoria"
PASO_HORA = "Hora de Binance (desfase del reloj)"
PASO_PERMISOS = "Permisos (apiRestrictions)"
PASO_CUENTA = "Lectura mínima (/api/v3/account)"
PASOS_PRUEBA = (PASO_DESCIFRAR, PASO_HORA, PASO_PERMISOS, PASO_CUENTA)
#: Desfase a partir del cual se avisa (Binance rechaza si el reloj va >1 s adelantado).
DESFASE_AVISO_MS = 1000

_RE_CODIGO = re.compile(r"code=(-?\d+)")
_RE_HTTP = re.compile(r"HTTP (\d{3})")


@dataclass(frozen=True)
class PasoPrueba:
    nombre: str
    ok: bool | None          # None = no se ejecutó (falló un paso anterior)
    detalle: str


@dataclass(frozen=True)
class ResultadoPrueba:
    """Resultado de :func:`probar_credenciales`. Nunca contiene firma, query firmada, PEM ni
    la respuesta de Binance: solo indicadores, la key enmascarada y una causa legible."""

    tipo: str | None
    key_enmascarada: str
    pasos: tuple[PasoPrueba, ...]
    desfase_ms: int | None
    causa: str
    solo_lectura: bool = False
    restringida_ip: bool | None = None
    activos_con_saldo: int | None = None
    codigos: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return bool(self.pasos) and all(p.ok for p in self.pasos)

    def texto(self) -> str:
        """Resumen multilínea apto para mostrar (ya sanitizado)."""
        tipo = cr.NOMBRES_TIPO.get(self.tipo, "desconocido") if self.tipo else "—"
        lineas = [f"Prueba de credenciales: {'✓ todo correcto' if self.ok else '✗ con problemas'} · "
                  f"tipo {tipo} · key {self.key_enmascarada}"]
        for p in self.pasos:
            marca = "✓" if p.ok else ("✗" if p.ok is False else "·")
            lineas.append(f"  {marca} {p.nombre}: {p.detalle}")
        if self.causa:
            lineas.append(f"Causa: {self.causa}")
        return cr.sanitizar("\n".join(lineas))


def causa_legible(error) -> str:
    """Traduce un error de Binance (texto o excepción) a una causa entendible."""
    texto = str(error)
    if isinstance(error, ErrorPermisosPeligrosos):
        return cr.sanitizar(texto)
    codigo = _RE_CODIGO.search(texto)
    http = _RE_HTTP.search(texto)
    c = codigo.group(1) if codigo else None
    h = http.group(1) if http else None
    if c == "-1022":
        return ("Firma rechazada (-1022): la clave privada no corresponde a la API Key registrada en "
                "Binance, o eligió un tipo de clave distinto (HMAC / Ed25519 / RSA).")
    if c == str(CODIGO_DESFASE_HORA):
        return ("Hora del equipo desfasada (-1021): sincronice el reloj de Windows (Configuración → Hora "
                "→ Sincronizar ahora); la app ya intentó corregirlo una vez.")
    if c == "-2015":
        return ("Clave inválida, IP no autorizada o sin permiso de lectura (-2015): revise en Binance "
                "(Gestión de API) que la clave exista, tenga «Habilitar lectura» y, si la restringió "
                "por IP, que incluya la IP de este equipo.")
    if c == "-2014":
        return "Formato de la API Key inválido (-2014): vuelva a guardarla."
    if h == "401":
        return "HTTP 401: Binance no reconoce la clave (inválida, revocada o sin permiso de lectura)."
    if h in ("418", "429"):
        return (f"HTTP {h}: demasiadas consultas; Binance bloqueó temporalmente. Espere unos minutos "
                "antes de volver a probar.")
    if h == "403":
        return "HTTP 403: acceso bloqueado (restricción de IP, regional o anti-bot)."
    if "Tiempo de espera" in texto:
        return "Binance no respondió a tiempo (red lenta o caída). Intente de nuevo."
    if "Sin conexión" in texto or "Error de red" in texto:
        return "Sin conexión a internet o DNS caído."
    return cr.sanitizar(texto)[:300]


def probar_credenciales(ruta=None, almacen=None, transporte=None, url_base: str = URL_BASE,
                        timeout: float = TIMEOUT_S, reloj=time.time) -> ResultadoPrueba:
    """Prueba la clave guardada paso a paso, solo con consultas de lectura. Nunca lanza.

    1. Descifra en memoria. 2. ``GET /api/v3/time`` (público) y desfase del reloj.
    3. ``apiRestrictions`` (solo lectura / IP). 4. ``GET /api/v3/account`` con
    ``omitZeroBalances``. Si un paso falla, los siguientes quedan «no ejecutado».
    """
    pasos: list[PasoPrueba] = []
    codigos: list[str] = []

    def resultado(cred, causa, desfase=None, permisos=None, activos=None):
        nombres_hechos = {p.nombre for p in pasos}
        resto = tuple(PasoPrueba(n, None, "no ejecutado") for n in PASOS_PRUEBA if n not in nombres_hechos)
        return ResultadoPrueba(
            tipo=getattr(cred, "tipo", None), key_enmascarada=getattr(cred, "key_enmascarada", cr.MASCARA),
            pasos=tuple(pasos) + resto, desfase_ms=desfase, causa=cr.sanitizar(causa),
            solo_lectura=bool(permisos and permisos.solo_lectura),
            restringida_ip=None if permisos is None else permisos.restringida_ip,
            activos_con_saldo=activos, codigos=tuple(codigos))

    def anotar_error(e):
        m = _RE_CODIGO.search(str(e)) or _RE_HTTP.search(str(e))
        if m:
            codigos.append(m.group(0))

    # 1. Descifrar
    try:
        cred = cr.cargar_credenciales(ruta, almacen)
    except cr.ErrorCredenciales as e:
        pasos.append(PasoPrueba(PASO_DESCIFRAR, False, "no se pudo"))
        return resultado(None, str(e))
    except Exception as e:
        pasos.append(PasoPrueba(PASO_DESCIFRAR, False, "error inesperado"))
        return resultado(None, f"Error inesperado ({e.__class__.__name__}).")
    pasos.append(PasoPrueba(PASO_DESCIFRAR, True, f"{cred.nombre_tipo}, key {cred.key_enmascarada}"))
    cliente = ClienteBinanceSoloLectura(cred, transporte, url_base, timeout, reloj=reloj)

    # 2. Hora
    try:
        desfase = cliente.sincronizar_hora()
    except Exception as e:
        anotar_error(e)
        pasos.append(PasoPrueba(PASO_HORA, False, "sin respuesta"))
        return resultado(cred, causa_legible(e))
    aviso = (" (el reloj del equipo está desfasado; la app lo compensa, pero conviene sincronizarlo)"
             if abs(desfase) > DESFASE_AVISO_MS else "")
    pasos.append(PasoPrueba(PASO_HORA, True, f"desfase {desfase:+d} ms{aviso}"))

    # 3. Permisos
    try:
        permisos = cliente.verificar_permisos()
    except Exception as e:
        anotar_error(e)
        pasos.append(PasoPrueba(PASO_PERMISOS, False, "rechazado" if isinstance(e, ErrorPermisosPeligrosos)
                                else "falló"))
        return resultado(cred, causa_legible(e), desfase)
    ip = "restringida por IP" if permisos.restringida_ip else "SIN restricción de IP (recomendado restringirla)"
    pasos.append(PasoPrueba(PASO_PERMISOS, True, f"solo lectura, {ip}"))

    # 4. Lectura mínima
    try:
        balances = cliente.saldos_spot()
    except Exception as e:
        anotar_error(e)
        pasos.append(PasoPrueba(PASO_CUENTA, False, "falló"))
        return resultado(cred, causa_legible(e), desfase, permisos)
    pasos.append(PasoPrueba(PASO_CUENTA, True, f"ok ({len(balances)} activo(s) con saldo en Spot)"))
    return resultado(cred, "", desfase, permisos, len(balances))
