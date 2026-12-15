"""Lanceur Windows (double-clic, sans console) et point d'entrée PyInstaller."""
import sys

from etiquettes.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
