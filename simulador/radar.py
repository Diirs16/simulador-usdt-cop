"""Radar mensual de novedades (Binance P2P, USDT/COP, 4x1000, DIAN) — ``investigacion_bot_p2p.md`` §5.

* **Fuentes (probadas el 2026-12-01):** Google News RSS (principal; una consulta por tema, últimos
  30 días; el feed declara uso personal no comercial) y el RSS de YouTube del canal Metavic96
  (secundaria; contenido mayormente venezolano → baja relevancia salvo palabras de Colombia). No se
  usan los anuncios oficiales de Binance (solo push/WebSocket), ``binance.com/en/support/rss`` (HTTP
  202 vacío) ni Reddit (404).
* **Sin datos del usuario:** consultas con frases fijas, sin credenciales ni cookies.
* **Robustez:** máx. 8 peticiones por ejecución, ≥2 s entre ellas, timeout 8 s, ``User-Agent``
  genérico, respuesta ≤1 MB, un reintento ante 5xx/timeout, corte inmediato ante 429/403. Cada fuente
  falla por separado.
* **XML no confiable:** se rechaza si trae ``<!DOCTYPE`` o ``<!ENTITY`` (evita expansión de
  entidades); se parsea con ``xml.etree.ElementTree``; se quita el HTML y se recorta a 300 caracteres.
  Lo recibido es DATO, nunca instrucciones: solo se muestra como texto plano.
* **Programación:** sin servicio en segundo plano. Al abrir la app, si pasaron ≥30 días desde la
  última ejecución correcta (o nunca hubo), se lanza a los 10 s en un hilo. Sin red: se registra
  ``SIN_RED``, no mueve la última OK y se reintenta como máximo una vez al día. «Ejecutar ahora»:
  mínimo 1 h entre ejecuciones manuales.

Reloj, transporte y pausas son inyectables (pruebas sin red).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from email.utils import parsedate_to_datetime
import hashlib
import html
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import movimientos as mv

USER_AGENT = "Mozilla/5.0 (compatible; SimuladorEducativo/1.0)"
TIMEOUT_S = 8
MAX_BYTES = 1_000_000
MAX_PETICIONES = 8
PAUSA_S = 2
MAX_RESUMEN = 300
DIA_MS = 86_400_000
HORA_MS = 3_600_000
PERIODO_MS = 30 * DIA_MS
REINTENTO_SIN_RED_MS = DIA_MS
MANUAL_MIN_MS = HORA_MS
RETARDO_INICIO_S = 10

FUENTE_GOOGLE = "Google News"
FUENTE_YOUTUBE = "YouTube"
#: Temas de Google News (frases fijas; nunca datos del usuario).
TEMAS = ("Binance P2P Colombia", "USDT COP", "Binance P2P comisiones", "Binance P2P fraude anuncios",
         "4x1000 criptomonedas Colombia", "contabilidad P2P Colombia DIAN criptoactivos")
CANAL_YOUTUBE = ("Metavic96", "UCzPiyanS_NvWC321XjMgV2Q")

META_ULTIMA_OK = "radar_ultima_ok_ms"
META_ULTIMO_INTENTO = "radar_ultimo_intento_ms"
META_ULTIMO_MANUAL = "radar_ultimo_manual_ms"

AUTO, MANUAL = "AUTO", "MANUAL"
OK, PARCIAL, SIN_RED, ERROR = "OK", "PARCIAL", "SIN_RED", "ERROR"


def url_google(tema: str) -> str:
    q = urllib.parse.quote(f"{tema} when:30d")
    return f"https://news.google.com/rss/search?q={q}&hl=es-419&gl=CO&ceid=CO:es-419"


def url_youtube(canal_id: str = CANAL_YOUTUBE[1]) -> str:
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={canal_id}"


@dataclass(frozen=True)
class Consulta:
    fuente: str
    canal: str
    tema: str
    url: str


def consultas() -> list[Consulta]:
    """6 temas de Google News + el canal de YouTube = 7 peticiones (≤ 8)."""
    lista = [Consulta(FUENTE_GOOGLE, "Google News", t, url_google(t)) for t in TEMAS]
    lista.append(Consulta(FUENTE_YOUTUBE, CANAL_YOUTUBE[0], "Canal del video de referencia", url_youtube()))
    return lista[:MAX_PETICIONES]


# ---------------------------------------------------------------------------
# Transporte
# ---------------------------------------------------------------------------

class ErrorRadar(Exception):
    """``tipo`` ∈ {SIN_RED, LIMITE, HTTP5XX, HTTP, GRANDE, XML}."""

    def __init__(self, tipo: str, mensaje: str):
        super().__init__(mensaje)
        self.tipo = tipo


def transporte_urllib(url: str, timeout) -> bytes:
    """GET sin cookies con ``User-Agent`` genérico; lee como mucho 1 MB + 1 byte."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT,
                                               "Accept": "application/rss+xml, application/xml, text/xml"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as e:
        e.close()
        if e.code in (403, 429):
            raise ErrorRadar("LIMITE", f"HTTP {e.code}") from None
        if e.code >= 500:
            raise ErrorRadar("HTTP5XX", f"HTTP {e.code}") from None
        raise ErrorRadar("HTTP", f"HTTP {e.code}") from None
    except (socket.timeout, TimeoutError):
        raise ErrorRadar("SIN_RED", "tiempo de espera agotado") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (socket.timeout, TimeoutError)):
            raise ErrorRadar("SIN_RED", "tiempo de espera agotado") from None
        raise ErrorRadar("SIN_RED", "sin conexión") from None
    except OSError:
        raise ErrorRadar("SIN_RED", "error de red") from None


# ---------------------------------------------------------------------------
# XML no confiable → hallazgos
# ---------------------------------------------------------------------------

_ETIQUETAS = re.compile(r"<[^>]{0,2000}>")
_ESPACIOS = re.compile(r"\s+")


def texto_plano(valor, maximo: int = MAX_RESUMEN) -> str:
    """Quita HTML y entidades; deja texto plano de una línea, recortado."""
    if not valor:
        return ""
    s = html.unescape(_ETIQUETAS.sub(" ", str(valor)))
    s = _ETIQUETAS.sub(" ", s)  # por si el HTML venía escapado
    s = "".join(ch for ch in s if ch.isprintable() or ch in " \t")
    s = _ESPACIOS.sub(" ", s).strip()
    return s if len(s) <= maximo else s[: maximo - 1].rstrip() + "…"


_PARAMS_RASTREO = {"oc", "hl", "gl", "ceid", "si", "feature", "fbclid", "gclid"}


def normalizar_url(url: str) -> str:
    """URL comparable: esquema/host en minúsculas, sin fragmento ni parámetros de rastreo."""
    partes = urllib.parse.urlsplit((url or "").strip())
    query = [(k, v) for k, v in urllib.parse.parse_qsl(partes.query, keep_blank_values=True)
             if not (k.lower().startswith("utm_") or k.lower() in _PARAMS_RASTREO)]
    return urllib.parse.urlunsplit((partes.scheme.lower(), partes.netloc.lower(), partes.path.rstrip("/"),
                                    urllib.parse.urlencode(sorted(query)), ""))


def uid_url(url: str) -> str:
    return hashlib.sha256(normalizar_url(url).encode("utf-8")).hexdigest()[:16]


def _fecha_ms(texto) -> int | None:
    if not texto:
        return None
    try:
        return int(parsedate_to_datetime(texto).timestamp() * 1000)
    except (TypeError, ValueError, IndexError, OverflowError):
        pass
    try:
        from datetime import datetime
        return int(datetime.fromisoformat(texto.strip().replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def _local(etiqueta: str) -> str:
    return etiqueta.rsplit("}", 1)[-1]


def _hijo(nodo, *nombres: str):
    """Primer hijo con alguno de ``nombres`` (por orden de preferencia) o ``None``.

    Ojo: un ``Element`` sin hijos es «falso»; por eso nunca se encadena con ``or``."""
    for nombre in nombres:
        for h in nodo:
            if _local(h.tag) == nombre:
                return h
    return None


def _url_segura(url: str) -> str | None:
    url = (url or "").strip()
    partes = urllib.parse.urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.netloc:
        return None
    return url[:1000]


@dataclass(frozen=True)
class Hallazgo:
    uid: str
    fuente: str
    canal: str
    tema: str
    titulo: str
    resumen: str
    url: str
    publicado_ms: int | None
    relevancia: int


def parsear_feed(datos: bytes, consulta: Consulta) -> list[Hallazgo]:
    """RSS 2.0 (Google News) o Atom (YouTube). Lanza :class:`ErrorRadar` si el XML no es confiable."""
    if len(datos) > MAX_BYTES:
        raise ErrorRadar("GRANDE", "respuesta mayor a 1 MB")
    if not isinstance(datos, (bytes, bytearray)):
        raise ErrorRadar("XML", "respuesta no binaria")
    mayus = bytes(datos).upper()
    if b"<!DOCTYPE" in mayus or b"<!ENTITY" in mayus:
        raise ErrorRadar("XML", "XML con DOCTYPE/ENTITY rechazado")
    try:
        raiz = ET.fromstring(datos)
    except ET.ParseError:
        raise ErrorRadar("XML", "XML mal formado") from None
    hallazgos = []
    entradas = [n for n in raiz.iter() if _local(n.tag) in ("item", "entry")]
    for n in entradas[:50]:
        titulo = texto_plano(getattr(_hijo(n, "title"), "text", ""), 200)
        enlace = _hijo(n, "link")
        url = (enlace.get("href") if enlace is not None and enlace.get("href") else getattr(enlace, "text", "")) or ""
        url = _url_segura(url)
        if not titulo or not url:
            continue
        resumen_nodo = _hijo(n, "description", "summary", "group")
        resumen = getattr(resumen_nodo, "text", "") or ""
        if resumen_nodo is not None and _local(resumen_nodo.tag) == "group":
            desc = _hijo(resumen_nodo, "description")
            resumen = getattr(desc, "text", "") or ""
        fuente_nodo = _hijo(n, "source")
        canal = texto_plano(getattr(fuente_nodo, "text", "") or consulta.canal, 80)
        publicado = _fecha_ms(getattr(_hijo(n, "pubDate", "published", "updated"), "text", None))
        resumen = texto_plano(resumen)
        hallazgos.append(Hallazgo(uid=uid_url(url), fuente=consulta.fuente, canal=canal, tema=consulta.tema,
                                  titulo=titulo, resumen=resumen, url=url, publicado_ms=publicado,
                                  relevancia=relevancia(f"{titulo} {resumen} {canal}")))
    return hallazgos


# ---------------------------------------------------------------------------
# Relevancia (sin LLM)
# ---------------------------------------------------------------------------

_COLOMBIA = ("cop", "colombia", "colombiano", "colombianos", "bancolombia", "nequi", "daviplata", "dian")
_TEMAS_10 = ("comisión", "comision", "comisiones", "regla", "reglas", "fraude", "estafa", "estafas",
             "anuncio", "anuncios")
_VENEZUELA = ("venezuela", "venezolano", "venezolanos", "bs", "bolívares", "bolivares", "seniat", "pago móvil",
              "pago movil")


def _palabras(texto: str) -> str:
    return " " + re.sub(r"[^\wáéíóúñü]+", " ", texto.lower()) + " "


def relevancia(texto: str) -> int:
    """+30 por cada palabra de Colombia (hasta 60), +25 «Binance P2P», +10 «USDT», +10 comisión/regla/
    fraude/estafa/anuncio, −40 Venezuela/Bs/SENIAT/Pago Móvil. Tope 0–100."""
    t = _palabras(texto)
    puntos = min(60, 30 * sum(1 for p in _COLOMBIA if f" {p} " in t))
    if " binance p2p " in t or (" binance " in t and " p2p " in t):
        puntos += 25
    if " usdt " in t:
        puntos += 10
    if any(f" {p} " in t for p in _TEMAS_10):
        puntos += 10
    if any(f" {p} " in t for p in _VENEZUELA):
        puntos -= 40
    return max(0, min(100, puntos))


# ---------------------------------------------------------------------------
# Ejecución y almacenamiento
# ---------------------------------------------------------------------------

@dataclass
class ResultadoRadar:
    estado: str
    tipo: str
    fuentes_ok: int = 0
    fuentes_fallo: int = 0
    nuevos: int = 0
    mensaje: str = ""
    errores: list[str] = field(default_factory=list)
    omitido: bool = False      # no se ejecutó (espera mínima)


@dataclass(frozen=True)
class HallazgoGuardado:
    uid: str
    consulta_ms: int
    publicado_ms: int | None
    fuente: str
    canal: str
    tema: str
    titulo: str
    resumen: str
    url: str
    relevancia: int
    visto: bool


class Radar:
    """Ejecuta el radar y guarda en ``movimientos.db`` (tablas ``radar_*``)."""

    def __init__(self, base: mv.BaseMovimientos, transporte=None, reloj=time.time, dormir=time.sleep,
                 pausa_s=PAUSA_S):
        self.base = base
        self.transporte = transporte or transporte_urllib
        self._reloj = reloj
        self._dormir = dormir
        self.pausa_s = max(PAUSA_S, pausa_s)

    def ahora_ms(self) -> int:
        return int(self._reloj() * 1000)

    def _meta_int(self, clave):
        v = self.base.leer_meta(clave)
        try:
            return int(v) if v is not None else None
        except ValueError:
            return None

    # ------------------------------------------------------------ cuándo ejecutar
    def debe_ejecutar_al_abrir(self, ahora_ms: int | None = None) -> bool:
        """≥30 días desde la última OK (o nunca) y, si el último intento falló, ≥1 día desde él."""
        ahora = self.ahora_ms() if ahora_ms is None else ahora_ms
        ultima_ok = self._meta_int(META_ULTIMA_OK)
        if ultima_ok is not None and ahora - ultima_ok < PERIODO_MS:
            return False
        intento = self._meta_int(META_ULTIMO_INTENTO)
        if intento is not None and intento != ultima_ok and ahora - intento < REINTENTO_SIN_RED_MS:
            return False
        return True

    def puede_manual(self, ahora_ms: int | None = None) -> tuple[bool, int]:
        ahora = self.ahora_ms() if ahora_ms is None else ahora_ms
        ultimo = self._meta_int(META_ULTIMO_MANUAL)
        if ultimo is None or ahora - ultimo >= MANUAL_MIN_MS:
            return True, 0
        return False, (MANUAL_MIN_MS - (ahora - ultimo)) // 1000 + 1

    # ------------------------------------------------------------ ejecución
    def _pedir(self, url: str) -> bytes:
        """Una petición con un reintento ante 5xx/timeout. Lanza :class:`ErrorRadar`."""
        for intento in range(2):
            try:
                datos = self.transporte(url, TIMEOUT_S)
            except ErrorRadar as e:
                reintentable = e.tipo == "HTTP5XX" or (e.tipo == "SIN_RED" and "tiempo" in str(e))
                if reintentable and intento == 0:
                    self._dormir(self.pausa_s)
                    continue
                raise
            except Exception as e:
                raise ErrorRadar("SIN_RED", f"error de red ({e.__class__.__name__})") from None
            if len(datos) > MAX_BYTES:
                raise ErrorRadar("GRANDE", "respuesta mayor a 1 MB")
            return datos
        raise ErrorRadar("SIN_RED", "sin respuesta")

    def ejecutar(self, tipo: str = AUTO) -> ResultadoRadar:
        """Una ejecución completa. Nunca lanza."""
        inicio = self.ahora_ms()
        if tipo == MANUAL:
            ok, falta = self.puede_manual(inicio)
            if not ok:
                return ResultadoRadar(ERROR, tipo, mensaje=f"Espere {falta // 60 + 1} min: «Ejecutar ahora» se "
                                                           "permite una vez por hora.", omitido=True)
        hallazgos: list[Hallazgo] = []
        res = ResultadoRadar(OK, tipo)
        sin_red = 0
        peticiones = 0
        cortado = False
        for i, c in enumerate(consultas()):
            if cortado or peticiones >= MAX_PETICIONES:
                res.fuentes_fallo += 1
                continue
            if i:
                self._dormir(self.pausa_s)
            peticiones += 1
            try:
                hallazgos += parsear_feed(self._pedir(c.url), c)
                res.fuentes_ok += 1
            except ErrorRadar as e:
                res.fuentes_fallo += 1
                res.errores.append(f"{c.canal} «{c.tema}»: {e}")
                if e.tipo == "SIN_RED":
                    sin_red += 1
                if e.tipo == "LIMITE":
                    cortado = True   # 429/403: se corta de inmediato
        nuevos = self._guardar(hallazgos, inicio)
        res.nuevos = nuevos
        total = res.fuentes_ok + res.fuentes_fallo
        if res.fuentes_ok == total:
            res.estado = OK
        elif res.fuentes_ok:
            res.estado = PARCIAL
        elif sin_red == res.fuentes_fallo and not cortado:
            res.estado = SIN_RED
        else:
            res.estado = ERROR
        res.mensaje = {OK: f"Radar: {nuevos} novedad(es) nueva(s).",
                       PARCIAL: f"Radar parcial: {nuevos} novedad(es) nueva(s); {res.fuentes_fallo} fuente(s) "
                                "fallaron.",
                       SIN_RED: "Radar: sin conexión. Se reintentará como máximo una vez al día.",
                       ERROR: "Radar: las fuentes no respondieron" + (" (límite de consultas: se cortó)"
                                                                      if cortado else "") + "."}[res.estado]
        fin = self.ahora_ms()
        with self.base.transaccion() as con:
            con.execute("INSERT INTO radar_ejecuciones (inicio_ms, fin_ms, tipo, estado, fuentes_ok, fuentes_fallo, "
                        "nuevos, mensaje) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (inicio, fin, tipo, res.estado, res.fuentes_ok, res.fuentes_fallo, nuevos, res.mensaje[:300]))
        meta = {META_ULTIMO_INTENTO: inicio}
        if res.estado in (OK, PARCIAL):
            meta[META_ULTIMA_OK] = inicio
        if tipo == MANUAL:
            meta[META_ULTIMO_MANUAL] = inicio
        self.base.escribir_meta(meta)
        return res

    def _guardar(self, hallazgos: list[Hallazgo], consulta_ms: int) -> int:
        """Inserta los nuevos (por ``uid`` de URL normalizada). Devuelve cuántos eran nuevos."""
        unicos = {h.uid: h for h in hallazgos}
        if not unicos:
            return 0
        with self.base.transaccion() as con:
            antes = con.total_changes
            con.executemany(
                "INSERT OR IGNORE INTO radar_hallazgos (uid, consulta_ms, publicado_ms, fuente, canal, tema, titulo, "
                "resumen, url, relevancia, visto) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)",
                [(h.uid, consulta_ms, h.publicado_ms, h.fuente, h.canal, h.tema, h.titulo, h.resumen, h.url,
                  h.relevancia) for h in unicos.values()])
            return con.total_changes - antes

    # ------------------------------------------------------------ lectura
    def hallazgos(self, solo_no_vistos: bool = False, limite: int = 300) -> list[HallazgoGuardado]:
        donde = "WHERE visto = 0" if solo_no_vistos else ""
        filas = self.base.leer_sql(f"SELECT * FROM radar_hallazgos {donde} ORDER BY consulta_ms DESC, "
                                   "relevancia DESC, publicado_ms DESC LIMIT ?", (int(limite),))
        return [HallazgoGuardado(f["uid"], f["consulta_ms"], f["publicado_ms"], f["fuente"], f["canal"] or "",
                                 f["tema"] or "", f["titulo"], f["resumen"] or "", f["url"], f["relevancia"],
                                 bool(f["visto"])) for f in filas]

    def ejecuciones(self, limite: int = 20) -> list[dict]:
        return [dict(f) for f in self.base.leer_sql("SELECT * FROM radar_ejecuciones ORDER BY id DESC LIMIT ?",
                                                    (int(limite),))]

    def marcar_vistos(self) -> None:
        if self.base.existe():
            with self.base.transaccion() as con:
                con.execute("UPDATE radar_hallazgos SET visto = 1 WHERE visto = 0")

    def texto_aviso(self) -> str:
        """Línea discreta para Inicio (vacía si no hay novedades sin ver)."""
        n = len(self.hallazgos(solo_no_vistos=True))
        return f"Radar: {n} novedad(es) nueva(s) · ver" if n else ""

    def estado_texto(self) -> str:
        ultima = self._meta_int(META_ULTIMA_OK)
        intento = self._meta_int(META_ULTIMO_INTENTO)
        partes = [f"Última ejecución correcta: {mv.ms_a_texto(ultima)}" if ultima else "El radar no se ha ejecutado"]
        if intento and intento != ultima:
            partes.append(f"último intento fallido: {mv.ms_a_texto(intento)}")
        return " · ".join(partes) + "."


def respuesta_google_ejemplo(titulos=("Binance P2P en Colombia: nuevas reglas para anuncios con Nequi",),
                             url_base="https://news.example.com/nota") -> bytes:
    """Feed RSS de ejemplo (formato de Google News) para pruebas y ``--smoke``, sin red."""
    items = "".join(
        f"<item><title>{html.escape(t)}</title><link>{url_base}{i}</link>"
        f"<pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate>"
        f"<description>&lt;a href=\"{url_base}{i}\"&gt;{html.escape(t)}&lt;/a&gt;</description>"
        f"<source url=\"https://news.example.com\">Medio de ejemplo</source></item>"
        for i, t in enumerate(titulos))
    return (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Noticias</title>{items}'
            "</channel></rss>").encode("utf-8")


def respuesta_youtube_ejemplo() -> bytes:
    return ('<?xml version="1.0" encoding="UTF-8"?><feed xmlns="http://www.w3.org/2005/Atom" '
            'xmlns:media="http://search.yahoo.com/mrss/"><title>Metavic96</title><entry>'
            '<title>Cómo declarar al SENIAT tus ganancias en Venezuela con Pago Móvil</title>'
            '<link rel="alternate" href="https://www.youtube.com/watch?v=ejemplo1"/>'
            '<published>2026-11-28T15:00:00+00:00</published>'
            '<media:group><media:description>Tutorial para Venezuela.</media:description></media:group>'
            '</entry></feed>').encode("utf-8")
