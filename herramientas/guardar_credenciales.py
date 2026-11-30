"""Guarda (cifradas) la API Key y la Secret Key de Binance de SOLO LECTURA.

Uso, desde la carpeta del proyecto y en SU PROPIA terminal:

    python herramientas/guardar_credenciales.py            # pide Key y Secret sin eco
    python herramientas/guardar_credenciales.py --borrar   # borra archivo cifrado y clave maestra

Los valores se piden con ``getpass`` (no se ven al escribir ni al pegar), se cifran con
``simulador/credenciales.py`` y solo se confirma «Credenciales guardadas (key ****1234)».
Nunca se imprimen la Key, la Secret ni la clave maestra.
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
    decir("Compruebe la clave desde la app: «2 · Precios del mercado» → «Verificar clave».")
    return 0


def main(argv=None, pedir=getpass.getpass, es_terminal=None, ruta=None, almacen=None,
         salida=None) -> int:
    """Punto de entrada. Los parámetros extra permiten probarlo sin terminal ni claves reales."""
    args = _parser().parse_args(sys.argv[1:] if argv is None else argv)
    return _ejecutar(args, pedir, es_terminal, ruta, almacen, salida or sys.stdout)


if __name__ == "__main__":
    sys.exit(main())
