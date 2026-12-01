r"""Guarda (cifradas) las credenciales de Binance de SOLO LECTURA.

Uso, desde la carpeta del proyecto y en SU PROPIA terminal:

    python herramientas/guardar_credenciales.py                        # HMAC: pide Key y Secret
    python herramientas/guardar_credenciales.py --tipo ed25519 --pem C:\ruta\clave_privada.pem
    python herramientas/guardar_credenciales.py --tipo rsa --pem C:\ruta\clave_privada.pem
    python herramientas/guardar_credenciales.py --borrar               # borra archivo y clave maestra

* **HMAC** («generada por el sistema»): Binance le dio API Key y Secret Key.
* **Ed25519 / RSA** («autogenerada»): usted creó un par de claves, registró la PÚBLICA en
  Binance y conserva la PRIVADA en un archivo PEM. Solo se pide la API Key; la clave privada se
  lee del archivo ``--pem`` (si tiene contraseña, se pide sin eco), se valida y se cifra.

Los valores se piden con ``getpass`` (no se ven al escribir ni al pegar), se cifran con
``simulador/credenciales.py`` y solo se confirma «Credenciales guardadas (key ****1234)».
Nunca se imprimen la Key, la Secret, el contenido del PEM ni la clave maestra.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from simulador import credenciales as cr  # noqa: E402


def _parser():
    p = argparse.ArgumentParser(description="Guarda cifradas las credenciales de Binance (solo lectura).")
    p.add_argument("--borrar", action="store_true",
                   help="borra el archivo cifrado y la clave maestra (después revoque la clave en Binance)")
    p.add_argument("--tipo", choices=cr.TIPOS, default=cr.TIPO_HMAC,
                   help="tipo de clave: hmac (generada por el sistema, por defecto), ed25519 o rsa "
                        "(autogeneradas)")
    p.add_argument("--pem", metavar="RUTA",
                   help="archivo PEM con la clave PRIVADA (obligatorio con --tipo ed25519 o rsa)")
    return p


def _quitar_pegado_doble(valor):
    """En la terminal de Windows, pegar en una entrada oculta a veces duplica el texto.

    Si el valor son dos mitades idénticas (p. ej. 128 caracteres = 64 + 64), devuelve una sola.
    """
    if not isinstance(valor, str):
        return valor, False
    valor = valor.strip()
    mitad = len(valor) // 2
    if mitad >= 16 and len(valor) % 2 == 0 and valor[:mitad] == valor[mitad:]:
        return valor[:mitad], True
    return valor, False


def _ejecutar(args, pedir, es_terminal, ruta, almacen, salida) -> int:
    def decir(texto):
        print(cr.sanitizar(texto), file=salida)

    if getattr(args, "borrar", False):
        try:
            existia = cr.borrar_credenciales(ruta, almacen)
        except cr.ErrorCredenciales as e:
            decir(f"Error: {e}")
            return 1
        decir("Credenciales borradas de este equipo." if existia else "No había credenciales guardadas.")
        decir("Recuerde eliminar también la clave en Binance (Perfil → Gestión de API).")
        return 0

    terminal = es_terminal if es_terminal is not None else (sys.stdin.isatty() and sys.stdout.isatty())
    if not terminal:
        decir("Ejecute este script en una terminal interactiva (no con tuberías ni redirecciones).")
        return 2

    tipo = getattr(args, "tipo", cr.TIPO_HMAC) or cr.TIPO_HMAC
    if tipo != cr.TIPO_HMAC:
        return _guardar_autogenerada(args, tipo, pedir, ruta, almacen, decir)
    if getattr(args, "pem", None):
        decir("--pem solo se usa con --tipo ed25519 o --tipo rsa.")
        return 2

    decir("Credenciales de Binance de SOLO LECTURA. Lo que escriba o pegue NO se mostrará.")
    decir("Cree la clave en Binance solo con «Habilitar lectura» (sin trading ni retiros).")
    try:
        api_key = pedir("API Key: ")
        api_secret = pedir("Secret Key: ")
    except (KeyboardInterrupt, EOFError):
        decir("\nCancelado; no se guardó nada.")
        return 130
    api_key, doble_key = _quitar_pegado_doble(api_key)
    api_secret, doble_secret = _quitar_pegado_doble(api_secret)
    if doble_key or doble_secret:
        decir("Aviso: el valor se pegó dos veces (pasa en la terminal de Windows); se guardó una sola copia.")
    try:
        res = cr.guardar_credenciales(api_key, api_secret, ruta, almacen)
    except cr.ErrorCredenciales as e:
        decir(f"Error: {e}")
        return 1
    except Exception as e:  # nunca se muestra la traza (podría contener valores)
        decir(f"Error inesperado al guardar ({e.__class__.__name__}).")
        return 1
    finally:
        api_key = api_secret = None  # noqa: F841 - soltar referencias cuanto antes
    decir(f"Credenciales guardadas (key {res.key_enmascarada}).")
    decir(f"Archivo cifrado: {res.ruta}")
    decir(f"Clave maestra en: {res.almacen}")
    if not res.permisos_restringidos:
        decir("Aviso: no se pudieron restringir los permisos del archivo al usuario actual.")
    decir("Compruebe la clave desde la app: «2 · Precios del mercado» → «Probar credenciales».")
    return 0


def _guardar_autogenerada(args, tipo, pedir, ruta, almacen, decir) -> int:
    """Ed25519/RSA: API Key por getpass + clave privada desde el archivo ``--pem``."""
    nombre = cr.NOMBRES_TIPO[tipo]
    if not args.pem:
        decir(f"Con --tipo {tipo} indique el archivo de la clave PRIVADA: --pem RUTA")
        return 2
    ruta_pem = Path(args.pem).expanduser()
    try:
        datos = ruta_pem.read_bytes()
    except FileNotFoundError:
        decir(f"No existe el archivo PEM: {ruta_pem}")
        return 1
    except OSError:
        decir(f"No se pudo leer el archivo PEM: {ruta_pem}")
        return 1
    if len(datos) > 64 * 1024:
        decir("El archivo es demasiado grande para ser una clave privada PEM.")
        return 1

    decir(f"Credenciales de Binance de SOLO LECTURA · tipo {nombre}. Lo que escriba o pegue NO se mostrará.")
    decir("En Binance debe estar registrada la clave PÚBLICA de este par, con solo «Habilitar lectura».")
    contrasena = None
    try:
        api_key = pedir("API Key: ")
        api_key, doble_key = _quitar_pegado_doble(api_key)
        if doble_key:
            decir("Aviso: el valor se pegó dos veces (pasa en la terminal de Windows); se guardó una sola copia.")
        try:
            pem, _clave = cr.cargar_clave_privada(datos, tipo)
        except cr.ErrorCredenciales as e:
            if str(e) != cr.PEM_CON_CONTRASENA:
                decir(f"Error: {e}")
                return 1
            contrasena = pedir("Contraseña de la clave privada (no se mostrará): ")
            if not contrasena:
                decir("Error: la clave privada tiene contraseña y no se escribió ninguna.")
                return 1
            pem, _clave = cr.cargar_clave_privada(datos, tipo, contrasena)
        res = cr.guardar_credenciales(api_key, ruta=ruta, almacen=almacen, tipo=tipo,
                                      clave_privada_pem=pem)
    except (KeyboardInterrupt, EOFError):
        decir("\nCancelado; no se guardó nada.")
        return 130
    except cr.ErrorCredenciales as e:
        decir(f"Error: {e}")
        return 1
    except Exception as e:  # nunca se muestra la traza (podría contener valores)
        decir(f"Error inesperado al guardar ({e.__class__.__name__}).")
        return 1
    finally:
        datos = api_key = contrasena = pem = _clave = None  # noqa: F841 - soltar referencias
    decir(f"Credenciales guardadas (tipo {nombre}, key {res.key_enmascarada}).")
    decir(f"Archivo cifrado: {res.ruta}")
    decir(f"Clave maestra en: {res.almacen}")
    if not res.permisos_restringidos:
        decir("Aviso: no se pudieron restringir los permisos del archivo al usuario actual.")
    decir(f"Recomendado: el archivo PEM original sigue en {ruta_pem}. Ya no hace falta para la app: "
          "bórrelo o muévalo a un lugar seguro FUERA de OneDrive y de la carpeta del proyecto.")
    if "onedrive" in str(ruta_pem.resolve()).lower():
        decir("⚠ Ese PEM está dentro de OneDrive: se sincroniza a la nube. Muévalo o bórrelo cuanto antes.")
    decir("Compruebe la clave desde la app: «2 · Precios del mercado» → «Probar credenciales».")
    return 0


def main(argv=None, pedir=getpass.getpass, es_terminal=None, ruta=None, almacen=None,
         salida=None) -> int:
    """Punto de entrada. Los parámetros extra permiten probarlo sin terminal ni claves reales."""
    args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    return _ejecutar(args, pedir, es_terminal, ruta, almacen, salida or sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
