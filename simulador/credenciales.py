"""Credenciales de Binance (API Key + Secret Key, SOLO LECTURA) cifradas en disco.

Diseño (ver README, «Credenciales de Binance (solo lectura)»):

* **Cifrado:** Fernet (AES-128-CBC + HMAC-SHA256, librería ``cryptography``). El archivo
  ``%LOCALAPPDATA%/SimuladorUSDT/secretos/binance.enc`` (fuera de Git y de OneDrive) guarda
  solo el texto cifrado.
* **Clave maestra:** una clave Fernet aleatoria que vive en el **Administrador de credenciales
  de Windows** vía ``keyring`` (servicio :data:`SERVICIO_KEYRING`). Si ``keyring`` no está
  instalado o no tiene un backend utilizable, se lee de la variable de entorno
  :data:`VAR_CLAVE_MAESTRA`. Nunca se guarda en el repositorio ni junto al archivo cifrado:
  quien copie la carpeta del proyecto (o OneDrive) no puede descifrarlo sin la cuenta de Windows.
* **Uso:** :func:`cargar_credenciales` descifra en memoria al momento de usarse y devuelve
  :class:`Credenciales`, cuyo ``repr``/``str`` enmascaran los valores y que no se puede
  serializar (``pickle``, ``copy``, ``json``) por error.
* **Errores:** todo fallo se traduce a :class:`ErrorCredenciales` con un mensaje genérico
  (nunca incluye valores) y sin encadenar la excepción original (``from None``).
* **Sanitización:** :func:`sanitizar` borra de cualquier texto los secretos cargados en este
  proceso, firmas ``signature=...``, cabeceras ``X-MBX-APIKEY`` y cadenas con forma de clave de
  Binance (64 caracteres alfanuméricos). :class:`FiltroSecretos` aplica lo mismo al ``logging``.

Este módulo no registra (``logging``) ni imprime nada.
"""

from __future__ import annotations

import hmac
import json
import os
import re
import subprocess
import tempfile
import threading
import traceback
from pathlib import Path
import logging

SERVICIO_KEYRING = "SimuladorUSDT-Binance"
USUARIO_KEYRING = "clave_maestra"
VAR_CLAVE_MAESTRA = "SIMULADOR_CLAVE_MAESTRA"
#: Permite mover la carpeta de secretos (p. ej. fuera de OneDrive). Opcional.
VAR_DIR_SECRETOS = "SIMULADOR_DIR_SECRETOS"
_CABECERA = b"SIMULADOR-BINANCE-v1\n"
MASCARA = "****"


def carpeta_defecto() -> Path:
    """``%LOCALAPPDATA%/SimuladorUSDT/secretos``: por usuario, fuera del proyecto y de OneDrive."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "SimuladorUSDT" / "secretos"


def ruta_defecto() -> Path:
    """``%SIMULADOR_DIR_SECRETOS%/binance.enc`` si la variable existe; si no, :func:`carpeta_defecto`."""
    carpeta = os.environ.get(VAR_DIR_SECRETOS)
    return (Path(carpeta) if carpeta else carpeta_defecto()) / "binance.enc"


# ---------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------

class ErrorCredenciales(Exception):
    """Credenciales ausentes, corruptas o imposibles de descifrar. El mensaje nunca trae valores."""


NO_CONFIGURADAS = ("Credenciales de Binance no configuradas. Ejecute "
                   "«python herramientas/guardar_credenciales.py» en su terminal.")
NO_DESCIFRABLES = ("No se pudieron descifrar las credenciales (archivo dañado o clave maestra "
                   "distinta). Vuelva a guardarlas con herramientas/guardar_credenciales.py.")
SIN_CLAVE_MAESTRA = ("No se encontró la clave maestra (Administrador de credenciales de Windows "
                     f"o variable {VAR_CLAVE_MAESTRA}). Vuelva a guardar las credenciales.")
CLAVE_MAESTRA_INVALIDA = f"La clave maestra no tiene formato Fernet válido ({VAR_CLAVE_MAESTRA})."
SIN_ALMACEN = ("No hay dónde guardar la clave maestra: instale «keyring» (pip install keyring) "
               f"o defina la variable de entorno {VAR_CLAVE_MAESTRA} con una clave Fernet.")
SIN_CRYPTOGRAPHY = "Falta la librería «cryptography» (pip install -r requirements.txt)."
VALOR_INVALIDO = "API Key o Secret Key vacía o con espacios; revise lo que pegó."
NO_ESCRIBIBLE = "No se pudo escribir el archivo cifrado de credenciales."


def _fernet_mod():
    try:
        from cryptography import fernet
    except ImportError:
        raise ErrorCredenciales(SIN_CRYPTOGRAPHY) from None
    return fernet


def generar_clave_maestra() -> bytes:
    """Clave Fernet aleatoria (32 bytes en base64 url-safe)."""
    return _fernet_mod().Fernet.generate_key()


# ---------------------------------------------------------------------------
# Sanitización
# ---------------------------------------------------------------------------

_SECRETOS: set[str] = set()
_LOCK = threading.Lock()
_MIN_LARGO_SECRETO = 6

_PATRONES = (
    (re.compile(r"(?i)(signature=)[^&\s'\"]+"), r"\1" + MASCARA),
    (re.compile(r"(?i)(x-mbx-apikey['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]+"), r"\1" + MASCARA),
    (re.compile(r"(?i)((?:api[_-]?key|api[_-]?secret|secret[_-]?key|secret)['\"]?\s*[:=]\s*['\"]?)"
                r"[^\s'\",}&]+"), r"\1" + MASCARA),
    # Forma de las claves de Binance (64 alfanuméricos) y de una firma HMAC-SHA256 en hex.
    (re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]{64}(?![A-Za-z0-9])"), MASCARA),
)


def registrar_secreto(valor: str) -> None:
    """Hace que :func:`sanitizar` borre ``valor`` (y su forma en bytes repr) de todo texto."""
    if isinstance(valor, str) and len(valor) >= _MIN_LARGO_SECRETO:
        with _LOCK:
            _SECRETOS.add(valor)


def olvidar_secretos() -> None:
    """Vacía el registro de secretos (lo usan las pruebas)."""
    with _LOCK:
        _SECRETOS.clear()


def sanitizar(texto, *extra: str) -> str:
    """Devuelve ``texto`` (convertido a ``str``) sin secretos conocidos ni patrones de clave/firma."""
    s = texto if isinstance(texto, str) else str(texto)
    with _LOCK:
        secretos = sorted(_SECRETOS | {e for e in extra if isinstance(e, str) and e}, key=len,
                          reverse=True)
    for sec in secretos:
        if sec in s:
            s = s.replace(sec, MASCARA)
    for patron, reemplazo in _PATRONES:
        s = patron.sub(reemplazo, s)
    return s


def formatear_excepcion(exc: BaseException) -> str:
    """Traza completa de ``exc`` ya sanitizada (para mostrar o registrar)."""
    return sanitizar("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))


class FiltroSecretos(logging.Filter):
    """Filtro de ``logging`` que sanitiza el mensaje, sus argumentos y la traza adjunta."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            mensaje = record.getMessage()
        except Exception:  # argumentos que no encajan con el formato
            mensaje = str(record.msg)
        record.msg, record.args = sanitizar(mensaje), None
        if record.exc_info:
            record.exc_text = formatear_excepcion(record.exc_info[1])
            record.exc_info = None
        if record.stack_info:
            record.stack_info = sanitizar(record.stack_info)
        return True


# ---------------------------------------------------------------------------
# Objeto en memoria
# ---------------------------------------------------------------------------

def enmascarar(valor: str, visibles: int = 4) -> str:
    """``"****1234"``: solo los últimos ``visibles`` caracteres (ninguno si es corto)."""
    if not valor or len(valor) < 12 or visibles <= 0:
        return MASCARA
    return MASCARA + valor[-visibles:]


class Credenciales:
    """API Key + Secret en memoria. ``repr``/``str`` enmascaran; no se serializa ni se copia."""

    __slots__ = ("_api_key", "_api_secret")

    def __init__(self, api_key: str, api_secret: str):
        api_key, api_secret = _validar(api_key), _validar(api_secret)
        object.__setattr__(self, "_api_key", api_key)
        object.__setattr__(self, "_api_secret", api_secret)
        registrar_secreto(api_key)
        registrar_secreto(api_secret)

    @property
    def api_key(self) -> str:
        return self._api_key

    @property
    def api_secret(self) -> str:
        return self._api_secret

    @property
    def key_enmascarada(self) -> str:
        return enmascarar(self._api_key)

    def __setattr__(self, *_):
        raise AttributeError("Credenciales es inmutable")

    def __repr__(self) -> str:
        return f"Credenciales(api_key={self.key_enmascarada!r}, api_secret={MASCARA!r})"

    __str__ = __repr__

    def __format__(self, _spec: str) -> str:
        return repr(self)

    def __reduce_ex__(self, _protocolo):
        raise TypeError("Credenciales no se puede serializar")

    def __reduce__(self):
        raise TypeError("Credenciales no se puede serializar")

    def __getstate__(self):
        raise TypeError("Credenciales no se puede serializar")

    def __copy__(self):
        raise TypeError("Credenciales no se puede copiar")

    def __deepcopy__(self, _memo):
        raise TypeError("Credenciales no se puede copiar")


def _validar(valor) -> str:
    if not isinstance(valor, str):
        raise ErrorCredenciales(VALOR_INVALIDO)
    valor = valor.strip()
    if not valor or any(c.isspace() for c in valor):
        raise ErrorCredenciales(VALOR_INVALIDO)
    return valor


# ---------------------------------------------------------------------------
# Almacenes de la clave maestra
# ---------------------------------------------------------------------------

#: Backends de ``keyring`` que no guardan nada o guardan en texto plano (p. ej. keyrings.alt).
_BACKENDS_INSEGUROS = ("fail", "null", "plaintext", "unencrypted", "uncrypted")


class AlmacenKeyring:
    """Administrador de credenciales de Windows (u otro backend de ``keyring``)."""

    nombre = "Administrador de credenciales de Windows (keyring)"

    def __init__(self, modulo=None):
        if modulo is None:
            import keyring as modulo  # ImportError si no está instalado
        self._kr = modulo
        backend = modulo.get_keyring()
        nombre = f"{type(backend).__module__}.{type(backend).__name__}".lower()
        if (any(p in nombre for p in _BACKENDS_INSEGUROS)
                or getattr(backend, "priority", 1) <= 0):
            raise RuntimeError("keyring sin backend seguro")

    def leer(self) -> bytes | None:
        valor = self._kr.get_password(SERVICIO_KEYRING, USUARIO_KEYRING)
        return valor.encode("ascii") if valor else None

    def escribir(self, clave: bytes) -> None:
        self._kr.set_password(SERVICIO_KEYRING, USUARIO_KEYRING, clave.decode("ascii"))

    def borrar(self) -> None:
        try:
            self._kr.delete_password(SERVICIO_KEYRING, USUARIO_KEYRING)
        except Exception:  # no existía
            pass


class AlmacenEntorno:
    """Variable de entorno :data:`VAR_CLAVE_MAESTRA` (solo lectura: la define el usuario)."""

    nombre = f"variable de entorno {VAR_CLAVE_MAESTRA}"

    def __init__(self, entorno=None):
        self._env = os.environ if entorno is None else entorno

    def leer(self) -> bytes | None:
        valor = (self._env.get(VAR_CLAVE_MAESTRA) or "").strip()
        return valor.encode("ascii", "replace") if valor else None

    def escribir(self, _clave: bytes) -> None:
        raise ErrorCredenciales(SIN_ALMACEN)

    def borrar(self) -> None:
        pass


class AlmacenMemoria:
    """Almacén en memoria para pruebas."""

    nombre = "memoria (pruebas)"

    def __init__(self, clave: bytes | None = None):
        self.clave = clave

    def leer(self):
        return self.clave

    def escribir(self, clave):
        self.clave = clave

    def borrar(self):
        self.clave = None


def almacen_defecto():
    """``keyring`` si está disponible; si no, la variable de entorno."""
    try:
        return AlmacenKeyring()
    except Exception:
        return AlmacenEntorno()


def _fernet(clave: bytes):
    try:
        return _fernet_mod().Fernet(clave)
    except ErrorCredenciales:
        raise
    except Exception:
        raise ErrorCredenciales(CLAVE_MAESTRA_INVALIDA) from None


# ---------------------------------------------------------------------------
# Archivo
# ---------------------------------------------------------------------------

def restringir_permisos(ruta: Path) -> bool:
    """Deja ``ruta`` accesible solo para el usuario actual. ``True`` si se pudo.

    En Windows usa ``icacls`` (quita la herencia y concede control total solo al usuario);
    en otros sistemas ``chmod 600``/``700``. La salida de ``icacls`` no se muestra.
    """
    try:
        if os.name == "nt":
            usuario = os.environ.get("USERNAME")
            if not usuario:
                return False
            dominio = os.environ.get("USERDOMAIN")
            cuenta = f"{dominio}\\{usuario}" if dominio else usuario
            permiso = "(OI)(CI)F" if ruta.is_dir() else "F"
            r = subprocess.run(["icacls", str(ruta), "/inheritance:r", "/grant:r",
                                f"{cuenta}:{permiso}"], capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            return r.returncode == 0
        os.chmod(ruta, 0o700 if ruta.is_dir() else 0o600)
        return True
    except Exception:
        return False


def _escribir_atomico(ruta: Path, datos: bytes) -> bool:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    restringir_permisos(ruta.parent)
    fd, tmp = tempfile.mkstemp(prefix=".binance.", suffix=".tmp", dir=ruta.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(datos)
            f.flush()
            os.fsync(f.fileno())
        permisos_ok = restringir_permisos(Path(tmp))
        os.replace(tmp, ruta)
        return permisos_ok
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise ErrorCredenciales(NO_ESCRIBIBLE) from None


# ---------------------------------------------------------------------------
# API pública
# ---------------------------------------------------------------------------

class ResultadoGuardado:
    """Lo que se puede mostrar tras guardar (sin valores)."""

    __slots__ = ("key_enmascarada", "ruta", "almacen", "permisos_restringidos")

    def __init__(self, key_enmascarada, ruta, almacen, permisos_restringidos):
        self.key_enmascarada, self.ruta = key_enmascarada, ruta
        self.almacen, self.permisos_restringidos = almacen, permisos_restringidos

    def __repr__(self):
        return (f"ResultadoGuardado(key={self.key_enmascarada!r}, ruta={str(self.ruta)!r}, "
                f"almacen={self.almacen!r}, permisos_restringidos={self.permisos_restringidos})")


def guardar_credenciales(api_key: str, api_secret: str, ruta: Path | str | None = None,
                         almacen=None) -> ResultadoGuardado:
    """Cifra y guarda las credenciales. Reutiliza la clave maestra si ya existe; si no, la crea.

    La clave maestra se escribe en el almacén ANTES del archivo, para que el archivo nunca
    quede cifrado con una clave que no se pudo guardar.
    """
    cred = Credenciales(api_key, api_secret)
    ruta = Path(ruta) if ruta else ruta_defecto()
    almacen = almacen if almacen is not None else almacen_defecto()
    try:
        clave = almacen.leer()
    except Exception:
        clave = None
    if clave:
        f = _fernet(clave)
    else:
        clave = generar_clave_maestra()
        f = _fernet(clave)
        try:
            almacen.escribir(clave)
        except ErrorCredenciales:
            raise
        except Exception:
            raise ErrorCredenciales(SIN_ALMACEN) from None
    claro = json.dumps({"api_key": cred.api_key, "api_secret": cred.api_secret}).encode("utf-8")
    token = f.encrypt(claro)
    del claro
    permisos = _escribir_atomico(ruta, _CABECERA + token)
    return ResultadoGuardado(cred.key_enmascarada, ruta, almacen.nombre, permisos)


def cargar_credenciales(ruta: Path | str | None = None, almacen=None) -> Credenciales:
    """Descifra en memoria y devuelve :class:`Credenciales`. Lanza :class:`ErrorCredenciales`."""
    ruta = Path(ruta) if ruta else ruta_defecto()
    try:
        datos = ruta.read_bytes()
    except FileNotFoundError:
        raise ErrorCredenciales(NO_CONFIGURADAS) from None
    except OSError:
        raise ErrorCredenciales(NO_DESCIFRABLES) from None
    almacen = almacen if almacen is not None else almacen_defecto()
    try:
        clave = almacen.leer()
    except Exception:
        clave = None
    if not clave:
        raise ErrorCredenciales(SIN_CLAVE_MAESTRA)
    f = _fernet(clave)
    if not datos.startswith(_CABECERA):
        raise ErrorCredenciales(NO_DESCIFRABLES)
    try:
        claro = f.decrypt(datos[len(_CABECERA):].strip())
        obj = json.loads(claro.decode("utf-8"))
        return Credenciales(obj["api_key"], obj["api_secret"])
    except Exception:
        raise ErrorCredenciales(NO_DESCIFRABLES) from None


def borrar_credenciales(ruta: Path | str | None = None, almacen=None) -> bool:
    """Borra el archivo cifrado y la clave maestra del almacén. ``True`` si había archivo."""
    ruta = Path(ruta) if ruta else ruta_defecto()
    existia = ruta.exists()
    try:
        ruta.unlink()
    except FileNotFoundError:
        pass
    except OSError:
        raise ErrorCredenciales("No se pudo borrar el archivo cifrado de credenciales.") from None
    (almacen if almacen is not None else almacen_defecto()).borrar()
    return existia


def hay_archivo(ruta: Path | str | None = None) -> bool:
    """``True`` si existe el archivo cifrado (no lo descifra)."""
    return (Path(ruta) if ruta else ruta_defecto()).is_file()
