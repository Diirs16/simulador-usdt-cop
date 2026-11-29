"""Permite ejecutar ``python -m simulador`` (y es el punto de entrada del .exe)."""

import sys

from simulador.interfaz.app import main

if __name__ == "__main__":
    sys.exit(main())
