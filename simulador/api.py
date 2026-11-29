"""Consulta de precios de referencia USDT/COP y USD/COP con endpoints públicos.

Solo se usan los endpoints sin autenticación probados en la sección 2 de
``investigacion/investigacion_dolar.md``:

1. Binance ``/api/v3/ticker/bookTicker?symbol=USDTCOP`` (mejor bid/ask, en vivo).
2. Binance ``/api/v3/ticker/price?symbol=USDTCOP`` (último precio, respaldo).
3. datos.gov.co (Socrata) TRM oficial (dato rezagado, solo informativo).
4. CoinGecko ``/simple/price`` (USDT en COP, agregado con desfase; respaldo).
5. open.er-api.com (USD/COP fiat, una vez al día; respaldo).
6. jsDelivr ``@fawazahmed0/currency-api`` (USD/COP diario; respaldo).

Además, :func:`consultar_p2p` consulta el endpoint **interno y no oficial** de
anuncios de Binance P2P (sección 2.6 del informe) para obtener precios P2P
reales USDT/COP por método de pago (Nequi, Bancolombia, Daviplata, Davivienda o todos).
Ese endpoint no está documentado ni garantizado: puede cambiar, limitar o
bloquear sin aviso, por eso se consulta con baja frecuencia (mínimo
:data:`INTERVALO_MIN_P2P_S` segundos entre consultas) y todo fallo se reporta
sin romper la aplicación.

No se usa ninguna clave. Si todo falla, la interfaz permite ingresar los
precios a mano (modo offline). El spot y la TRM quedan como referencia: el
precio real de un anuncio P2P depende de cada comerciante (sección 2.7).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
import json
import math
import socket
import statistics
import threading
import time
import urllib.error
import urllib.request

TIMEOUT_S = 6.0
_CABECERAS = {"User-Agent": "SimuladorUSDT-educativo/1.0", "Accept": "application/json"}

URL_BINANCE_BOOK = "https://api.binance.com/api/v3/ticker/bookTicker?symbol=USDTCOP"
URL_BINANCE_PRECIO = "https://api.binance.com/api/v3/ticker/price?symbol=USDTCOP"
URL_TRM = ("https://www.datos.gov.co/resource/32sa-8pi3.json"
           "?$order=vigenciadesde%20DESC&$limit=1")
URL_COINGECKO = ("https://api.coingecko.com/api/v3/simple/price"
                 "?ids=tether&vs_currencies=cop")
URL_ER_API = "https://open.er-api.com/v6/latest/USD"
URL_CURRENCY_API = "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json"


class ErrorConsulta(Exception):
    """Error al consultar o interpretar un endpoint."""


@dataclass
class Cotizacion:
    """Resultado de consultar una fuente."""

    fuente: str
    ok: bool
    valor: float | None = None          # precio principal (COP)
    bid: float | None = None
    ask: float | None = None
    detalle: str = ""
    error: str = ""
    hora: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))


def _leer(req: urllib.request.Request, timeout: float) -> bytes:
    """Ejecuta ``req`` y devuelve el cuerpo. Traduce los errores de red a :class:`ErrorConsulta`."""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as e:
        if e.code in (418, 429):
            raise ErrorConsulta(f"HTTP {e.code}: límite de consultas excedido; espere unos minutos.") from e
        if e.code == 403:
            raise ErrorConsulta("HTTP 403: acceso bloqueado (posible bloqueo regional o anti-bot).") from e
        raise ErrorConsulta(f"HTTP {e.code} {e.reason}") from e
    except urllib.error.URLError as e:
        raise ErrorConsulta(f"Sin conexión o DNS: {e.reason}") from e
    except (socket.timeout, TimeoutError) as e:
        raise ErrorConsulta(f"Tiempo de espera agotado ({timeout:.0f} s)") from e
    except OSError as e:
        raise ErrorConsulta(f"Error de red: {e}") from e


def decodificar_json(datos: bytes):
    """Decodifica bytes UTF-8 como JSON. Lanza :class:`ErrorConsulta` si no es JSON válido.

    Una página HTML (verificación anti-bot, bloqueo) también cae aquí.
    """
    try:
        return json.loads(datos.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ErrorConsulta("Respuesta no es JSON válido (posible bloqueo o página de verificación)") from e


def obtener_json(url: str, timeout: float = TIMEOUT_S):
    """GET a ``url`` y decodifica JSON. Lanza :class:`ErrorConsulta` con un mensaje claro."""
    req = urllib.request.Request(url, headers=_CABECERAS)
    return decodificar_json(_leer(req, timeout))


def _como_float(valor, nombre: str) -> float:
    try:
        v = float(valor)
    except (TypeError, ValueError) as e:
        raise ErrorConsulta(f"Campo '{nombre}' ausente o no numérico") from e
    if v <= 0:
        raise ErrorConsulta(f"Campo '{nombre}' no positivo")
    return v


def binance_book(timeout: float = TIMEOUT_S) -> Cotizacion:
    """Mejor bid/ask del libro USDT/COP de Binance spot."""
    d = obtener_json(URL_BINANCE_BOOK, timeout)
    bid = _como_float(d.get("bidPrice"), "bidPrice")
    ask = _como_float(d.get("askPrice"), "askPrice")
    return Cotizacion("Binance bookTicker USDT/COP", True, valor=(bid + ask) / 2, bid=bid, ask=ask,
                      detalle=f"cant. bid {d.get('bidQty', '?')} / ask {d.get('askQty', '?')} USDT")


def binance_ultimo(timeout: float = TIMEOUT_S) -> Cotizacion:
    """Último precio negociado USDT/COP en Binance spot."""
    d = obtener_json(URL_BINANCE_PRECIO, timeout)
    return Cotizacion("Binance último USDT/COP", True, valor=_como_float(d.get("price"), "price"))


def trm_oficial(timeout: float = TIMEOUT_S) -> Cotizacion:
    """TRM vigente certificada (datos.gov.co). Es un promedio del día hábil anterior."""
    d = obtener_json(URL_TRM, timeout)
    if not isinstance(d, list) or not d:
        raise ErrorConsulta("La TRM vino vacía")
    fila = d[0]
    desde = str(fila.get("vigenciadesde", ""))[:10]
    hasta = str(fila.get("vigenciahasta", ""))[:10]
    return Cotizacion("TRM (datos.gov.co)", True, valor=_como_float(fila.get("valor"), "valor"),
                      detalle=f"vigente {desde} a {hasta}")


def coingecko_usdt(timeout: float = TIMEOUT_S) -> Cotizacion:
    """USDT en COP según CoinGecko (precio agregado, con minutos de desfase)."""
    d = obtener_json(URL_COINGECKO, timeout)
    return Cotizacion("CoinGecko USDT/COP", True,
                      valor=_como_float((d.get("tether") or {}).get("cop"), "tether.cop"),
                      detalle="agregado, minutos de desfase")


def er_api_usd(timeout: float = TIMEOUT_S) -> Cotizacion:
    """USD/COP fiat de open.er-api.com (se actualiza una vez al día; exige atribución)."""
    d = obtener_json(URL_ER_API, timeout)
    if d.get("result") != "success":
        raise ErrorConsulta(f"result = {d.get('result')}")
    return Cotizacion("open.er-api.com USD/COP", True,
                      valor=_como_float((d.get("rates") or {}).get("COP"), "rates.COP"),
                      detalle=f"actualizado {d.get('time_last_update_utc', '?')} "
                              "(Rates by https://www.exchangerate-api.com)")


def currency_api_usd(timeout: float = TIMEOUT_S) -> Cotizacion:
    """USD/COP diario de currency-api (jsDelivr)."""
    d = obtener_json(URL_CURRENCY_API, timeout)
    return Cotizacion("currency-api USD/COP", True,
                      valor=_como_float((d.get("usd") or {}).get("cop"), "usd.cop"),
                      detalle=f"fecha {d.get('date', '?')} (diario)")


#: Fuentes en orden de prioridad para el precio operable de referencia.
FUENTES = (
    ("binance_book", binance_book),
    ("binance_ultimo", binance_ultimo),
    ("trm", trm_oficial),
    ("coingecko", coingecko_usdt),
    ("er_api", er_api_usd),
    ("currency_api", currency_api_usd),
)

#: Nombre legible de cada fuente (se usa también cuando la consulta falla).
NOMBRES_FUENTE = {
    "binance_book": "Binance bookTicker USDT/COP",
    "binance_ultimo": "Binance último USDT/COP",
    "trm": "TRM (datos.gov.co)",
    "coingecko": "CoinGecko USDT/COP",
    "er_api": "open.er-api.com USD/COP",
    "currency_api": "currency-api USD/COP",
}


def consultar_todo(timeout: float = TIMEOUT_S) -> dict[str, Cotizacion]:
    """Consulta todas las fuentes en paralelo (el peor caso tarda ~``timeout``).

    Nunca lanza: los fallos quedan en ``Cotizacion.error``. El diccionario
    conserva el orden de prioridad de :data:`FUENTES`.
    """
    def una(item):
        clave, funcion = item
        try:
            return clave, funcion(timeout)
        except ErrorConsulta as e:
            return clave, Cotizacion(NOMBRES_FUENTE[clave], False, error=str(e))
        except Exception as e:  # defensa ante respuestas inesperadas
            return clave, Cotizacion(NOMBRES_FUENTE[clave], False, error=f"Error inesperado: {e}")

    with ThreadPoolExecutor(max_workers=len(FUENTES)) as ejecutor:
        return dict(ejecutor.map(una, FUENTES))


def referencia_operable(resultados: dict[str, Cotizacion]) -> tuple[float | None, float | None, str]:
    """Elige (bid, ask, fuente) para precargar operaciones.

    Prioridad: libro de Binance; último de Binance; CoinGecko; currency-api; er-api.
    La TRM no se usa como precio operable porque es un promedio rezagado.
    Devuelve ``(None, None, "")`` si nada respondió: modo manual.
    """
    b = resultados.get("binance_book")
    if b and b.ok:
        return b.bid, b.ask, b.fuente
    for clave in ("binance_ultimo", "coingecko", "currency_api", "er_api"):
        c = resultados.get(clave)
        if c and c.ok:
            return c.valor, c.valor, c.fuente
    return None, None, ""


# ---------------------------------------------------------------------------
# Binance P2P (endpoint interno, NO oficial)
# ---------------------------------------------------------------------------

#: Endpoint de búsqueda de anuncios que usa la web de Binance P2P (sección 2.6 del informe).
#: No está documentado ni garantizado; puede cambiar o bloquearse sin aviso.
URL_P2P_BUSQUEDA = "https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search"
#: Endpoint (también interno) con los métodos de pago válidos por moneda; se usó para
#: hallar el identificador de Bancolombia. No se consulta en tiempo de ejecución.
URL_P2P_FILTROS = "https://p2p.binance.com/bapi/c2c/v2/public/c2c/adv/filter-conditions"

TIMEOUT_P2P_S = 8.0
#: Mínimo de segundos entre dos consultas P2P (cada consulta = lado compra + lado venta).
INTERVALO_MIN_P2P_S = 10.0
#: Pausa entre las peticiones HTTP de una misma consulta (compra, venta, reintentos).
PAUSA_ENTRE_PETICIONES_S = 0.4
#: Anuncios que se piden por lado (20 es el máximo que acepta el endpoint).
FILAS_POR_LADO = 20
#: Anuncios que se conservan por lado después de filtrar (los mejores N).
N_MEJORES = 10
#: Anuncios usados para el precio mediano.
N_MEDIANA = 5

_CABECERAS_P2P = {
    "User-Agent": "Mozilla/5.0 (compatible; SimuladorEducativo/1.0)",
    "Accept": "application/json",
    "Content-Type": "application/json",
}

#: Método de pago -> identificadores ``payTypes`` candidatos, en orden de preferencia.
#: Verificado el 29-nov-2026 con ``filter-conditions`` (fiat COP) y con búsquedas reales:
#: ``"BancolombiaSA"`` (nombre visible «Bancolombia S.A») devolvió 147 anuncios; ``"Bancolombia"``,
#: ``"BancolombiaSAS"`` y ``"Bancolombia S.A."`` devolvieron 0. Los demás quedan como respaldo
#: por si Binance renombra el identificador. ``"Todos"`` no filtra por método.
#: Davivienda/Daviplata (29-nov-2026, ``filter-conditions`` COP + búsquedas con 500.000 COP):
#: ``"Daviplata"`` (BUY 67 / SELL 93 anuncios) y ``"DaviviendaSA"`` («Davivienda S.A», BUY 64 /
#: SELL 79) funcionan; ``"Davivienda"``, ``"BancoDavivienda"``, ``"DaviviendaS.A"`` y
#: ``"Davivienda S.A"`` devolvieron 0 y quedan solo como respaldo.
METODOS_PAGO: dict[str, tuple[str, ...]] = {
    "Todos": (),
    "Nequi": ("Nequi",),
    "Bancolombia": ("BancolombiaSA", "Bancolombia", "BancolombiaSAS", "Bancolombia S.A."),
    "Daviplata": ("Daviplata",),
    "Davivienda": ("DaviviendaSA", "Davivienda", "BancoDavivienda", "DaviviendaS.A", "Davivienda S.A"),
}
METODO_DEFECTO = "Nequi"
MONTO_DEFECTO_COP = 500_000.0

#: ``tradeType`` que se ENVÍA en la petición, visto desde el usuario que toma el anuncio.
#: Verificado con datos reales (29-nov-2026, spot bid 3.463 / ask 3.464): la petición ``BUY``
#: devuelve anuncios cuyo ``adv.tradeType`` es ``SELL`` (el anunciante vende), ordenados de menor
#: a mayor precio (3.463,84; 3.466,80; 3.470...), es decir, en torno o por encima del ask spot:
#: es el lado «yo compro USDT». La petición ``SELL`` devuelve ``adv.tradeType = BUY`` (el
#: anunciante compra), ordenados de mayor a menor (3.469; 3.455; 3.448,50...), mayormente bajo el
#: bid spot: es el lado «yo vendo USDT». Ojo: el campo ``adv.tradeType`` de la RESPUESTA está
#: definido desde el anunciante y es el opuesto.
LADOS_P2P = {"compra": "BUY", "venta": "SELL"}
_TIPO_ANUNCIANTE_ESPERADO = {"BUY": "SELL", "SELL": "BUY"}

AVISO_ENDPOINT_P2P = (
    "Binance P2P: endpoint interno NO oficial (sin clave). Puede fallar, limitarse o cambiar sin "
    "aviso. El precio real depende del comerciante, del monto y de cuándo se toma la orden; "
    "verifique siempre en la orden antes de pagar.")


@dataclass
class AnuncioP2P:
    """Un anuncio P2P ya interpretado (precios en COP por USDT)."""

    precio: float
    minimo_cop: float
    maximo_cop: float                 # máximo dinámico si el endpoint lo da (saldo real)
    disponible_usdt: float
    comerciante: str
    finalizacion: float | None = None  # fracción 0..1 (tasa de finalización del mes)
    ordenes_mes: int | None = None
    es_comerciante: bool = False       # userType == "merchant"
    metodos: tuple[str, ...] = ()
    tipo_anunciante: str | None = None  # adv.tradeType (perspectiva del anunciante)

    def admite_monto(self, monto_cop: float) -> bool:
        """``True`` si ``monto_cop`` está entre el mínimo y el máximo del anuncio."""
        if monto_cop < self.minimo_cop:
            return False
        return self.maximo_cop <= 0 or monto_cop <= self.maximo_cop


@dataclass
class LadoP2P:
    """Resultado de un lado (compra o venta) de la consulta P2P."""

    lado: str                                  # "compra" o "venta" (desde el usuario)
    trade_type: str                            # "BUY" o "SELL" enviado al endpoint
    total: int = 0                             # anuncios que reporta el endpoint
    anuncios: list[AnuncioP2P] = field(default_factory=list)  # mejores N tras filtrar
    descartados: int = 0                       # anuncios con formato inválido
    error: str = ""
    fallo: bool = False                        # True si falló la red o el formato (no "0 anuncios")

    @property
    def ok(self) -> bool:
        """``True`` si hubo al menos un anuncio utilizable."""
        return not self.error and bool(self.anuncios)


@dataclass
class ConsultaP2P:
    """Resultado completo de :func:`consultar_p2p` (nunca se lanza excepción)."""

    metodo: str
    monto_cop: float | None
    identificador: str | None = None
    compra: LadoP2P | None = None
    venta: LadoP2P | None = None
    avisos: list[str] = field(default_factory=list)
    error: str = ""
    hora: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    @property
    def ok(self) -> bool:
        """``True`` si al menos un lado tiene anuncios utilizables."""
        return not self.error and any(l is not None and l.ok for l in (self.compra, self.venta))


class LimitadorConsultas:
    """Impone un intervalo mínimo entre consultas (seguro entre hilos)."""

    def __init__(self, intervalo_s: float = INTERVALO_MIN_P2P_S, reloj=time.monotonic):
        self.intervalo_s = intervalo_s
        self._reloj = reloj
        self._ultima: float | None = None
        self._lock = threading.Lock()

    def reservar(self) -> float:
        """Si ya pasó el intervalo, registra la consulta y devuelve 0; si no, los segundos que faltan."""
        with self._lock:
            ahora = self._reloj()
            if self._ultima is not None:
                falta = self.intervalo_s - (ahora - self._ultima)
                if falta > 0:
                    return falta
            self._ultima = ahora
            return 0.0


#: Limitador compartido por la aplicación.
LIMITADOR_P2P = LimitadorConsultas()


def _post_p2p(cuerpo: dict, timeout: float = TIMEOUT_P2P_S):
    """POST JSON al endpoint de anuncios P2P y devuelve el JSON decodificado."""
    req = urllib.request.Request(URL_P2P_BUSQUEDA, data=json.dumps(cuerpo).encode("utf-8"),
                                 headers=_CABECERAS_P2P, method="POST")
    return decodificar_json(_leer(req, timeout))


def cuerpo_busqueda_p2p(trade_type: str, identificador: str | None = None,
                        monto_cop: float | None = None, solo_comerciantes: bool = False,
                        filas: int = FILAS_POR_LADO) -> dict:
    """Arma el cuerpo de la búsqueda P2P (USDT contra COP), igual al que usa la web de Binance."""
    cuerpo = {
        "fiat": "COP", "asset": "USDT", "tradeType": trade_type, "page": 1, "rows": filas,
        "countries": [], "proMerchantAds": False, "shieldMerchantAds": False,
        "publisherType": "merchant" if solo_comerciantes else None,
        "payTypes": [identificador] if identificador else [],
        "classifies": ["mass", "profession"],
    }
    if monto_cop:
        cuerpo["transAmount"] = f"{monto_cop:.0f}"
    return cuerpo


def _float_opcional(valor) -> float | None:
    try:
        v = float(valor)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def parsear_anuncio(item: dict) -> AnuncioP2P:
    """Convierte un elemento de ``data`` en :class:`AnuncioP2P`. Lanza si falta el precio."""
    adv = item["adv"]
    anunciante = item.get("advertiser") or {}
    maximo = (_float_opcional(adv.get("dynamicMaxSingleTransAmount"))
              or _float_opcional(adv.get("maxSingleTransAmount")) or 0.0)
    disponible = (_float_opcional(adv.get("tradableQuantity"))
                  or _float_opcional(adv.get("surplusAmount")) or 0.0)
    ordenes = _float_opcional(anunciante.get("monthOrderCount"))
    metodos = tuple(str(m.get("tradeMethodName") or m.get("identifier") or "?")
                    for m in (adv.get("tradeMethods") or []) if isinstance(m, dict))
    return AnuncioP2P(
        precio=_como_float(adv.get("price"), "price"),
        minimo_cop=_float_opcional(adv.get("minSingleTransAmount")) or 0.0,
        maximo_cop=maximo,
        disponible_usdt=disponible,
        comerciante=str(anunciante.get("nickName") or "?"),
        finalizacion=_float_opcional(anunciante.get("monthFinishRate")),
        ordenes_mes=int(ordenes) if ordenes is not None else None,
        es_comerciante=anunciante.get("userType") == "merchant",
        metodos=metodos,
        tipo_anunciante=adv.get("tradeType"),
    )


def parsear_respuesta_p2p(datos, trade_type: str | None = None) -> tuple[list[AnuncioP2P], int, int, list[str]]:
    """Interpreta la respuesta JSON del endpoint de anuncios.

    Formato real (sección 2.6): ``{"code": "000000", "total": 193, "success": true,
    "data": [{"adv": {"price": "3463.00", "minSingleTransAmount": ..., ...},
    "advertiser": {"nickName": ..., "monthFinishRate": 0.99, ...}}, ...]}``.

    Devuelve ``(anuncios, total, descartados, avisos)``. Lanza :class:`ErrorConsulta` si el
    formato no es el esperado o ``code`` indica error. Los anuncios mal formados se descartan.
    """
    if not isinstance(datos, dict):
        raise ErrorConsulta("Respuesta P2P con formato inesperado (no es un objeto JSON)")
    codigo = datos.get("code")
    if codigo != "000000" or datos.get("success") is False:
        msg = datos.get("message") or datos.get("messageDetail") or "sin detalle"
        raise ErrorConsulta(f"Binance P2P respondió code={codigo}: {msg}")
    lista = datos.get("data")
    if lista is None:
        lista = []
    if not isinstance(lista, list):
        raise ErrorConsulta("Respuesta P2P sin lista 'data'")
    anuncios, descartados = [], 0
    for item in lista:
        try:
            anuncios.append(parsear_anuncio(item))
        except (KeyError, TypeError, ValueError, AttributeError, ErrorConsulta):
            descartados += 1
    avisos = []
    if descartados:
        avisos.append(f"{descartados} anuncio(s) con formato inválido se descartaron.")
    esperado = _TIPO_ANUNCIANTE_ESPERADO.get(trade_type or "")
    if esperado and any(a.tipo_anunciante not in (None, esperado) for a in anuncios):
        avisos.append(f"Atención: anuncios con adv.tradeType distinto de {esperado}; "
                      "el endpoint pudo cambiar la semántica de compra/venta.")
    try:
        total = int(datos.get("total") if datos.get("total") is not None else len(anuncios))
    except (TypeError, ValueError):
        total = len(anuncios)
    return anuncios, total, descartados, avisos


def filtrar_anuncios(anuncios: list[AnuncioP2P], monto_cop: float | None = None,
                     finalizacion_min_pct: float | None = None) -> list[AnuncioP2P]:
    """Conserva los anuncios que admiten ``monto_cop`` y cuyo comerciante tiene una tasa de
    finalización del mes ≥ ``finalizacion_min_pct`` (en %, p. ej. 95)."""
    salida = []
    for a in anuncios:
        if monto_cop and not a.admite_monto(monto_cop):
            continue
        if finalizacion_min_pct:
            if a.finalizacion is None or a.finalizacion * 100 + 1e-9 < finalizacion_min_pct:
                continue
        salida.append(a)
    return salida


def ordenar_anuncios(anuncios: list[AnuncioP2P], lado: str) -> list[AnuncioP2P]:
    """Mejor precio primero: el más barato si usted compra, el más alto si usted vende."""
    return sorted(anuncios, key=lambda a: a.precio, reverse=(lado == "venta"))


def _consultar_lado(lado: str, identificador: str | None, monto_cop: float | None,
                    finalizacion_min_pct: float | None, solo_comerciantes: bool, n: int,
                    timeout: float, transporte) -> tuple[LadoP2P, list[str]]:
    trade_type = LADOS_P2P[lado]
    res = LadoP2P(lado=lado, trade_type=trade_type)
    cuerpo = cuerpo_busqueda_p2p(trade_type, identificador, monto_cop, solo_comerciantes)
    try:
        anuncios, res.total, res.descartados, avisos = parsear_respuesta_p2p(
            transporte(cuerpo, timeout), trade_type)
    except ErrorConsulta as e:
        res.error, res.fallo = str(e), True
        return res, []
    except Exception as e:  # defensa ante respuestas inesperadas
        res.error, res.fallo = f"Error inesperado: {e}", True
        return res, []
    utiles = ordenar_anuncios(filtrar_anuncios(anuncios, monto_cop, finalizacion_min_pct), lado)
    res.anuncios = utiles[:n]
    if not anuncios:
        res.error = "0 anuncios para este filtro."
    elif not utiles:
        res.error = (f"Ninguno de los {len(anuncios)} anuncios recibidos cumple el monto o la "
                     "finalización mínima.")
    return res, [f"{lado}: {a}" for a in avisos]


def consultar_p2p(metodo: str = METODO_DEFECTO, monto_cop: float | None = MONTO_DEFECTO_COP,
                  finalizacion_min_pct: float | None = None, solo_comerciantes: bool = False,
                  n: int = N_MEJORES, timeout: float = TIMEOUT_P2P_S, transporte=None,
                  limitador: LimitadorConsultas | None = LIMITADOR_P2P,
                  pausa_s: float = PAUSA_ENTRE_PETICIONES_S) -> ConsultaP2P:
    """Consulta los anuncios P2P USDT/COP de Binance para ambos lados.

    ENDPOINT INTERNO, NO OFICIAL Y SIN GARANTÍAS (``URL_P2P_BUSQUEDA``): lo usa la web de
    Binance P2P, no requiere clave y puede cambiar, limitarse o bloquearse sin aviso; su uso
    automatizado podría contravenir los términos de Binance. Por eso:

    * se exige un mínimo de :data:`INTERVALO_MIN_P2P_S` s entre consultas (``limitador``),
    * cada petición tiene timeout y User-Agent genérico,
    * los errores (HTTP, red, JSON inválido, bloqueo, 0 anuncios) se devuelven en el
      resultado: esta función nunca lanza.

    Lados (ver :data:`LADOS_P2P`): ``compra`` = usted compra USDT (petición ``BUY``);
    ``venta`` = usted vende USDT (petición ``SELL``).

    Si el primer identificador de ``metodo`` da 0 anuncios en ambos lados, se reintenta con
    los candidatos siguientes de :data:`METODOS_PAGO` y se avisa cuál se usó.

    ``transporte(cuerpo, timeout) -> dict`` permite simular respuestas en pruebas (sin red).
    """
    consulta = ConsultaP2P(metodo=metodo, monto_cop=monto_cop)
    if metodo not in METODOS_PAGO:
        consulta.error = f"Método de pago desconocido: {metodo}"
        return consulta
    if monto_cop is not None and (not math.isfinite(monto_cop) or monto_cop < 0):
        consulta.error = "El monto debe ser un número positivo."
        return consulta
    if limitador is not None:
        falta = limitador.reservar()
        if falta > 0:
            consulta.error = (f"Espere {math.ceil(falta)} s: se consulta como máximo una vez cada "
                              f"{INTERVALO_MIN_P2P_S:.0f} s para no saturar el endpoint.")
            return consulta
    transporte = transporte or _post_p2p
    candidatos = METODOS_PAGO[metodo] or (None,)
    peticiones = 0

    def pausa():
        nonlocal peticiones
        if peticiones and pausa_s > 0:
            time.sleep(pausa_s)
        peticiones += 1

    for i, ident in enumerate(candidatos):
        avisos = []
        pausa()
        compra, av = _consultar_lado("compra", ident, monto_cop, finalizacion_min_pct,
                                     solo_comerciantes, n, timeout, transporte)
        avisos += av
        pausa()
        venta, av = _consultar_lado("venta", ident, monto_cop, finalizacion_min_pct,
                                    solo_comerciantes, n, timeout, transporte)
        avisos += av
        consulta.identificador, consulta.compra, consulta.venta = ident, compra, venta
        consulta.avisos += avisos
        sin_anuncios = all(l.total == 0 and not l.anuncios and not l.fallo for l in (compra, venta))
        if not sin_anuncios or i == len(candidatos) - 1:
            break
        consulta.avisos.append(f"El identificador «{ident}» devolvió 0 anuncios; se reintenta con "
                               f"«{candidatos[i + 1]}».")
    if consulta.identificador != candidatos[0]:
        consulta.avisos.append(f"Se usó el identificador «{consulta.identificador}» porque "
                               f"«{candidatos[0]}» no devolvió anuncios.")
    if not consulta.ok:
        errores = {e for e in (consulta.compra.error, consulta.venta.error) if e}
        consulta.error = "Sin anuncios utilizables. " + " / ".join(sorted(errores))
    return consulta


def respuesta_p2p_ejemplo(trade_type: str, precios: list[float] | None = None,
                          minimo_cop: float = 100_000, maximo_cop: float = 5_000_000,
                          disponible_usdt: float = 1_000) -> dict:
    """Respuesta simulada con el formato real del endpoint (para pruebas y ``--smoke``, sin red).

    Precios por defecto inspirados en la sección 2.6 del informe (Nequi, 29-nov-2026).
    """
    if precios is None:
        precios = ([3463.0, 3464.0, 3464.73, 3466.0, 3468.19, 3470.0] if trade_type == "BUY"
                   else [3460.0, 3456.0, 3455.0, 3450.0, 3448.0, 3446.0])
    tipo_anunciante = _TIPO_ANUNCIANTE_ESPERADO.get(trade_type, "SELL")
    data = [{
        "adv": {"advNo": str(i), "tradeType": tipo_anunciante, "asset": "USDT", "fiatUnit": "COP",
                "price": f"{p:.2f}", "minSingleTransAmount": f"{minimo_cop:.0f}",
                "maxSingleTransAmount": f"{maximo_cop:.0f}",
                "dynamicMaxSingleTransAmount": f"{maximo_cop:.0f}",
                "tradableQuantity": f"{disponible_usdt:.2f}", "surplusAmount": f"{disponible_usdt:.2f}",
                "tradeMethods": [{"identifier": "Nequi", "tradeMethodName": "Nequi"}]},
        "advertiser": {"nickName": f"Comerciante{i + 1}", "monthOrderCount": 500 + i,
                       "monthFinishRate": 0.99 - 0.01 * i, "userType": "merchant" if i % 2 == 0 else "user"},
    } for i, p in enumerate(precios)]
    return {"code": "000000", "message": None, "messageDetail": None, "data": data,
            "total": len(data), "success": True}


# ---------------------------------------------------------------------------
# Cálculos P2P
# ---------------------------------------------------------------------------

@dataclass
class ResumenLado:
    """Estadísticas de los mejores anuncios de un lado."""

    mejor: float
    mediana: float               # mediana de los primeros N_MEDIANA
    n_mediana: int
    n: int
    profundidad_usdt: float
    profundidad_cop: float


@dataclass
class ResumenP2P:
    """Mejor precio, mediana, profundidad, spread de ida y vuelta y comparación con spot/TRM."""

    compra: ResumenLado | None
    venta: ResumenLado | None
    spread_cop: float | None = None          # mejor venta - mejor compra
    spread_pct: float | None = None          # fracción sobre la mejor compra
    spread_mediana_cop: float | None = None
    #: (concepto, diferencia COP, diferencia como fracción de la referencia)
    comparaciones: list[tuple[str, float, float]] = field(default_factory=list)


def resumir_lado(anuncios: list[AnuncioP2P], n_mediana: int = N_MEDIANA) -> ResumenLado | None:
    """Resume una lista ya ordenada (mejor primero). Devuelve ``None`` si está vacía."""
    if not anuncios:
        return None
    top = anuncios[:n_mediana]
    return ResumenLado(
        mejor=anuncios[0].precio,
        mediana=statistics.median(a.precio for a in top),
        n_mediana=len(top),
        n=len(anuncios),
        profundidad_usdt=sum(a.disponible_usdt for a in anuncios),
        profundidad_cop=sum(a.disponible_usdt * a.precio for a in anuncios),
    )


def calcular_resumen_p2p(compra: list[AnuncioP2P], venta: list[AnuncioP2P],
                         spot_bid: float | None = None, spot_ask: float | None = None,
                         trm: float | None = None, n_mediana: int = N_MEDIANA) -> ResumenP2P:
    """Calcula el resumen P2P a partir de los anuncios ordenados de cada lado.

    Spread de ida y vuelta = mejor precio al que usted vende − mejor precio al que usted
    compra (normalmente negativo: comprar y vender al mismo tiempo pierde). Se compara la
    compra P2P contra el ask spot y la venta P2P contra el bid spot, y ambas contra la TRM.
    """
    rc, rv = resumir_lado(compra, n_mediana), resumir_lado(venta, n_mediana)
    res = ResumenP2P(compra=rc, venta=rv)
    if rc and rv:
        res.spread_cop = rv.mejor - rc.mejor
        res.spread_pct = res.spread_cop / rc.mejor
        res.spread_mediana_cop = rv.mediana - rc.mediana

    def comparar(concepto, valor, ref):
        if valor is not None and ref:
            res.comparaciones.append((concepto, valor - ref, (valor - ref) / ref))

    comparar("Compra P2P (mejor) − ask spot", rc and rc.mejor, spot_ask)
    comparar("Venta P2P (mejor) − bid spot", rv and rv.mejor, spot_bid)
    comparar("Compra P2P (mejor) − TRM", rc and rc.mejor, trm)
    comparar("Venta P2P (mejor) − TRM", rv and rv.mejor, trm)
    return res


if __name__ == "__main__":
    for k, c in consultar_todo().items():
        print(f"{k:15s} ok={c.ok} valor={c.valor} bid={c.bid} ask={c.ask} {c.detalle} {c.error}")
    c = consultar_p2p(limitador=None)
    print(f"\nP2P {c.metodo} ({c.identificador}) ok={c.ok} {c.error}")
    for lado in (c.compra, c.venta):
        if lado:
            print(f"  {lado.lado}: total={lado.total} mejores="
                  f"{[a.precio for a in lado.anuncios[:5]]} {lado.error}")
