"""Credenciales de Binance de SOLO LECTURA cifradas en disco: HMAC (API Key + Secret Key) o
claves autogeneradas Ed25519/RSA (API Key + clave privada PEM).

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
* **Formato del archivo:** ``SIMULADOR-BINANCE-v2`` (JSON cifrado con ``tipo`` ∈ {``hmac``,
  ``ed25519``, ``rsa``}; las claves autogeneradas guardan ``api_key`` + ``clave_privada_pem`` en
  PKCS#8 sin contraseña *dentro* del cifrado, nunca ``api_secret``). Se sigue leyendo el formato
  ``v1`` (solo HMAC) de versiones anteriores.
* **Sanitización:** :func:`sanitizar` borra de cualquier texto los secretos cargados en este
  proceso, firmas ``signature=...``, cabeceras ``X-MBX-APIKEY``, cadenas con forma de clave de
  Binance (64 caracteres alfanuméricos), bloques ``-----BEGIN … PRIVATE KEY-----``, firmas en
  base64 (Ed25519 = 88 caracteres, RSA-2048 = 344) y su forma percent-encoded.
  :class:`FiltroSecretos` aplica lo mismo al ``logging``.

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
_CABECERA_V1 = b"SIMULADOR-BINANCE-v1\n"
_CABECERA = b"SIMULADOR-BINANCE-v2\n"
MASCARA = "****"

TIPO_HMAC = "hmac"
TIPO_ED25519 = "ed25519"
TIPO_RSA = "rsa"
TIPOS = (TIPO_HMAC, TIPO_ED25519, TIPO_RSA)
NOMBRES_TIPO = {TIPO_HMAC: "HMAC (generada por el sistema)", TIPO_ED25519: "Ed25519 (autogenerada)",
                TIPO_RSA: "RSA (autogenerada)"}
#: Binance exige RSA de al menos 2048 bits.
RSA_BITS_MIN = 2048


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
TIPO_INVALIDO = "Tipo de clave no válido (use hmac, ed25519 o rsa)."
PEM_INVALIDO = "El archivo no es una clave privada PEM válida."
PEM_CON_CONTRASENA = "La clave privada PEM está protegida con contraseña: escríbala cuando se le pida."
PEM_CONTRASENA_INCORRECTA = "Contraseña de la clave privada incorrecta (o archivo PEM dañado)."
PEM_SIN_CONTRASENA = "Se dio una contraseña, pero la clave privada PEM no está cifrada."
PEM_TIPO_DISTINTO = "La clave privada no es del tipo elegido ({tipo})."
PEM_RSA_CORTA = f"La clave RSA es demasiado corta (mínimo {RSA_BITS_MIN} bits)."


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

_B64 = r"A-Za-z0-9+/"
_PATRONES = (
    # Bloques PEM de clave privada (completos, o cortados sin la línea END), también con los
    # saltos de línea escapados como en un repr (``\\n``).
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----.*?-----END [A-Z0-9 ]*PRIVATE KEY-----",
                re.DOTALL), MASCARA),
    (re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:[A-Za-z0-9+/=:,\- \t\r\n]|\\[rn])*"),
     MASCARA),
    (re.compile(r"(?i)(signature=)[^&\s'\"]+"), r"\1" + MASCARA),
    (re.compile(r"(?i)(x-mbx-apikey['\"]?\s*[:=]\s*['\"]?)[^\s'\",}]+"), r"\1" + MASCARA),
    (re.compile(r"(?i)((?:api[_-]?key|api[_-]?secret|secret[_-]?key|secret)['\"]?\s*[:=]\s*['\"]?)"
                r"[^\s'\",}&]+"), r"\1" + MASCARA),
    # Firmas Ed25519 (88) / RSA (344+) en base64 y cualquier tira base64 de 80+ caracteres.
    (re.compile(rf"(?<![{_B64}=%])[{_B64}]{{80,}}={{0,2}}(?![{_B64}=%])"), MASCARA),
    # La misma firma percent-encoded (``+``→%2B, ``/``→%2F, ``=``→%3D) tal como viaja en la URL.
    (re.compile(r"(?<![A-Za-z0-9%])(?:[A-Za-z0-9]|%2[BbFf]|%3[Dd]){80,}(?![A-Za-z0-9%])"), MASCARA),
    # Forma de las claves de Binance (64 alfanuméricos) y de una firma HMAC-SHA256 en hex.
    (re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]{64}(?![A-Za-z0-9])"), MASCARA),
)


def registrar_secreto(valor: str) -> None:
    """Hace que :func:`sanitizar` borre ``valor`` (y su forma en bytes repr) de todo texto."""
    if isinstance(valor, str) and len(valor) >= _MIN_LARGO_SECRETO:
        with _LOCK:
            _SECRETOS.add(valor)


def _registrar_pem(pem: str) -> None:
    """Registra el PEM completo, su cuerpo sin saltos y cada línea base64 (por si se corta)."""
    registrar_secreto(pem)
    lineas = [ln.strip() for ln in pem.splitlines() if ln.strip() and not ln.startswith("-----")]
    registrar_secreto("".join(lineas))
    registrar_secreto("\n".join(lineas))
    registrar_secreto("\\n".join(lineas))  # forma escapada (repr)
    registrar_secreto(pem.replace("\r", "").replace("\n", "\\n"))
    for ln in lineas:
        registrar_secreto(ln)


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
    """Credenciales en memoria. ``repr``/``str`` enmascaran; no se serializa ni se copia.

    * HMAC: ``Credenciales(api_key, api_secret)``.
    * Ed25519/RSA: ``Credenciales(api_key, tipo="ed25519", clave_privada_pem=pem)``. El PEM (y la
      clave ya cargada) solo se alcanzan por propiedades internas (``_pem``/``_clave_privada``)
      que usa el firmador de :mod:`simulador.binance_privado`.
    """

    __slots__ = ("_api_key", "_api_secret", "_tipo", "_pem_privado", "_clave_obj")

    def __init__(self, api_key: str, api_secret: str | None = None, *, tipo: str = TIPO_HMAC,
                 clave_privada_pem: str | bytes | None = None):
        if tipo not in TIPOS:
            raise ErrorCredenciales(TIPO_INVALIDO)
        api_key = _validar(api_key)
        pem = clave = None
        if tipo == TIPO_HMAC:
            if clave_privada_pem is not None:
                raise ErrorCredenciales(TIPO_INVALIDO)
            api_secret = _validar(api_secret)
        else:
            if api_secret is not None:
                raise ErrorCredenciales(TIPO_INVALIDO)
            pem, clave = normalizar_clave_privada(clave_privada_pem, tipo)
        object.__setattr__(self, "_api_key", api_key)
        object.__setattr__(self, "_api_secret", api_secret)
        object.__setattr__(self, "_tipo", tipo)
        object.__setattr__(self, "_pem_privado", pem)
        object.__setattr__(self, "_clave_obj", clave)
        registrar_secreto(api_key)
        if api_secret:
            registrar_secreto(api_secret)
        if pem:
            _registrar_pem(pem)

    @property
    def tipo(self) -> str:
        return self._tipo

    @property
    def nombre_tipo(self) -> str:
        return NOMBRES_TIPO[self._tipo]

    @property
    def api_key(self) -> str:
        return self._api_key

    @property
    def api_secret(self) -> str:
        """Secret de HMAC. Las claves Ed25519/RSA no tienen Secret (lanza ``AttributeError``)."""
        if self._tipo != TIPO_HMAC:
            raise AttributeError("las claves Ed25519/RSA no tienen Secret Key")
        return self._api_secret

    @property
    def _pem(self) -> str | None:
        """PEM PKCS#8 sin contraseña (uso interno: solo para volver a cifrarlo al guardar)."""
        return self._pem_privado

    @property
    def _clave_privada(self):
        """Objeto de clave privada de ``cryptography`` (uso interno: solo para firmar)."""
        return self._clave_obj

    def _sensibles(self) -> tuple[str, ...]:
        """Valores a borrar de cualquier texto (para :func:`sanitizar`)."""
        return tuple(v for v in (self._api_key, self._api_secret, self._pem_privado) if v)

    @property
    def key_enmascarada(self) -> str:
        return enmascarar(self._api_key)

    def __setattr__(self, *_):
        raise AttributeError("Credenciales es inmutable")

    def __delattr__(self, *_):
        raise AttributeError("Credenciales es inmutable")

    def __repr__(self) -> str:
        if self._tipo == TIPO_HMAC:
            return f"Credenciales(api_key={self.key_enmascarada!r}, api_secret={MASCARA!r})"
        return (f"Credenciales(tipo={self._tipo!r}, api_key={self.key_enmascarada!r}, "
                f"clave_privada={MASCARA!r})")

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


def _serial_mod():
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ed25519, rsa
    except ImportError:
        raise ErrorCredenciales(SIN_CRYPTOGRAPHY) from None
    return serialization, ed25519, rsa


def cargar_clave_privada(datos: str | bytes, tipo: str, contrasena: str | bytes | None = None):
    """Carga un PEM de clave privada (opcionalmente cifrado) y comprueba que sea del ``tipo``.

    Devuelve ``(pem_pkcs8_sin_contrasena: str, objeto_clave)``. Los errores son
    :class:`ErrorCredenciales` con mensajes genéricos (nunca incluyen el contenido) y sin
    encadenar la excepción original.
    """
    serialization, ed25519, rsa = _serial_mod()
    if tipo not in (TIPO_ED25519, TIPO_RSA):
        raise ErrorCredenciales(TIPO_INVALIDO)
    if isinstance(datos, str):
        datos = datos.encode("utf-8")
    if not isinstance(datos, (bytes, bytearray)) or b"PRIVATE KEY-----" not in datos:
        raise ErrorCredenciales(PEM_INVALIDO)
    if isinstance(contrasena, str):
        contrasena = contrasena.encode("utf-8")
    cifrado = b"ENCRYPTED" in datos
    error = None
    try:
        clave = serialization.load_pem_private_key(bytes(datos), password=contrasena or None)
    except TypeError:
        error = PEM_CON_CONTRASENA if cifrado else PEM_SIN_CONTRASENA
    except ValueError:
        error = PEM_CONTRASENA_INCORRECTA if (cifrado and contrasena) else (
            PEM_CON_CONTRASENA if cifrado else PEM_INVALIDO)
    except Exception:
        error = PEM_INVALIDO
    if error:
        raise ErrorCredenciales(error)
    if tipo == TIPO_ED25519 and not isinstance(clave, ed25519.Ed25519PrivateKey):
        raise ErrorCredenciales(PEM_TIPO_DISTINTO.format(tipo="Ed25519"))
    if tipo == TIPO_RSA:
        if not isinstance(clave, rsa.RSAPrivateKey):
            raise ErrorCredenciales(PEM_TIPO_DISTINTO.format(tipo="RSA"))
        if clave.key_size < RSA_BITS_MIN:
            raise ErrorCredenciales(PEM_RSA_CORTA)
    pem = clave.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("ascii")
    return pem, clave


def normalizar_clave_privada(pem, tipo: str):
    """Como :func:`cargar_clave_privada` sin contraseña (el PEM ya viene descifrado)."""
    if not pem:
        raise ErrorCredenciales(PEM_INVALIDO)
    return cargar_clave_privada(pem, tipo)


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

    __slots__ = ("key_enmascarada", "ruta", "almacen", "permisos_restringidos", "tipo")

    def __init__(self, key_enmascarada, ruta, almacen, permisos_restringidos, tipo=TIPO_HMAC):
        self.key_enmascarada, self.ruta = key_enmascarada, ruta
        self.almacen, self.permisos_restringidos = almacen, permisos_restringidos
        self.tipo = tipo

    def __repr__(self):
        return (f"ResultadoGuardado(tipo={self.tipo!r}, key={self.key_enmascarada!r}, "
                f"ruta={str(self.ruta)!r}, almacen={self.almacen!r}, "
                f"permisos_restringidos={self.permisos_restringidos})")


def guardar_credenciales(api_key: str, api_secret: str | None = None,
                         ruta: Path | str | None = None, almacen=None, *, tipo: str = TIPO_HMAC,
                         clave_privada_pem: str | bytes | None = None) -> ResultadoGuardado:
    """Cifra y guarda las credenciales. Reutiliza la clave maestra si ya existe; si no, la crea.

    HMAC: ``api_key`` + ``api_secret``. Ed25519/RSA: ``api_key`` + ``clave_privada_pem`` (PEM sin
    contraseña; use :func:`cargar_clave_privada` antes si el original está cifrado).
    La clave maestra se escribe en el almacén ANTES del archivo, para que el archivo nunca
    quede cifrado con una clave que no se pudo guardar.
    """
    cred = Credenciales(api_key, api_secret, tipo=tipo, clave_privada_pem=clave_privada_pem)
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
    if cred.tipo == TIPO_HMAC:
        obj = {"tipo": TIPO_HMAC, "api_key": cred.api_key, "api_secret": cred.api_secret}
    else:
        obj = {"tipo": cred.tipo, "api_key": cred.api_key, "clave_privada_pem": cred._pem}
    claro = json.dumps(obj).encode("utf-8")
    token = f.encrypt(claro)
    del claro, obj
    permisos = _escribir_atomico(ruta, _CABECERA + token)
    return ResultadoGuardado(cred.key_enmascarada, ruta, almacen.nombre, permisos, cred.tipo)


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
    if datos.startswith(_CABECERA):
        cabecera, version = _CABECERA, 2
    elif datos.startswith(_CABECERA_V1):
        cabecera, version = _CABECERA_V1, 1
    else:
        raise ErrorCredenciales(NO_DESCIFRABLES)
    try:
        claro = f.decrypt(datos[len(cabecera):].strip())
        obj = json.loads(claro.decode("utf-8"))
        del claro
        tipo = TIPO_HMAC if version == 1 else obj["tipo"]
        if tipo == TIPO_HMAC:
            return Credenciales(obj["api_key"], obj["api_secret"])
        return Credenciales(obj["api_key"], tipo=tipo, clave_privada_pem=obj["clave_privada_pem"])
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
