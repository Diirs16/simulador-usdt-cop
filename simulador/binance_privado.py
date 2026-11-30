"""Cliente firmado de Binance de SOLO LECTURA (usa :mod:`simulador.credenciales`).

* Peticiones ``GET`` firmadas con HMAC-SHA256 (``signature`` sobre la query string), cabecera
  ``X-MBX-APIKEY``, ``timestamp`` y ``recvWindow``.
* Antes de cualquier consulta se verifican los permisos de la clave con
  ``GET /sapi/v1/account/apiRestrictions``. Si la clave puede retirar, operar (spot, margen,
  futuros, opciones) o transferir, **se rechaza** (:class:`ErrorPermisosPeligrosos`) y no se usa.
* Consulta de ejemplo: saldo de USDT con ``GET /api/v3/account``.
* Todos los errores (red, timeout, HTTP, JSON, códigos de Binance) se traducen a
  :class:`simulador.api.ErrorConsulta` con mensajes sanitizados y sin encadenar la excepción
  original. La firma, la query firmada y la clave nunca se registran ni se incluyen en mensajes.

Nada de esto es necesario para el simulador: si no hay credenciales o falla la consulta, los
precios públicos y el ingreso manual siguen funcionando igual.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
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


def firmar(secret: str, query: str) -> str:
    """HMAC-SHA256 en hexadecimal de ``query`` con ``secret`` (esquema de firma de Binance)."""
    return hmac.new(secret.encode("utf-8"), query.encode("utf-8"), hashlib.sha256).hexdigest()


def transporte_urllib(url: str, cabeceras: dict, timeout: float) -> bytes:
    """GET real. Traduce todo a :class:`ErrorConsulta` sanitizado (sin URL ni cabeceras)."""
    req = urllib.request.Request(url, headers=cabeceras, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        try:
            cuerpo = e.read()
        except Exception:
            cuerpo = b""
        finally:
            e.close()
        raise ErrorConsulta(_mensaje_http(e.code, cuerpo)) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ErrorConsulta(f"Tiempo de espera agotado ({timeout:.0f} s)") from None
        raise ErrorConsulta(cr.sanitizar(f"Sin conexión o DNS: {e.reason}")) from None
    except (socket.timeout, TimeoutError):
        raise ErrorConsulta(f"Tiempo de espera agotado ({timeout:.0f} s)") from None
    except OSError as e:
        raise ErrorConsulta(cr.sanitizar(f"Error de red: {e.__class__.__name__}")) from None


def _mensaje_http(codigo: int, cuerpo: bytes) -> str:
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
        base = f"HTTP {codigo}: límite de consultas excedido; espere unos minutos."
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
        try:
            return self._get_firmado_una_vez(ruta, params)
        except ErrorConsulta as e:
            if f"code={CODIGO_DESFASE_HORA}" not in str(e) or isinstance(e, ErrorPermisosPeligrosos):
                raise
            original = e
        # Reloj del equipo desfasado: se sincroniza con Binance y se reintenta una sola vez.
        try:
            self.sincronizar_hora()
        except ErrorConsulta:
            raise original from None  # el error de hora original es más útil para el usuario
        return self._get_firmado_una_vez(ruta, params)

    def _get_firmado_una_vez(self, ruta: str, params: dict | None = None):
        p = dict(params or {})
        p["recvWindow"] = self.recv_window_ms
        p["timestamp"] = int(self._reloj() * 1000) + self.desfase_ms
        query = urllib.parse.urlencode(p)
        url = f"{self._url_base}{ruta}?{query}&signature={firmar(self._cred.api_secret, query)}"
        cabeceras = {"X-MBX-APIKEY": self._cred.api_key, "Accept": "application/json",
                     "User-Agent": "SimuladorUSDT-educativo/1.0"}
        try:
            cuerpo = self._transporte(url, cabeceras, self.timeout)
        except ErrorConsulta as e:
            raise type(e)(cr.sanitizar(str(e), self._cred.api_key, self._cred.api_secret)) from None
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
                                             self._cred.api_key, self._cred.api_secret))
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
