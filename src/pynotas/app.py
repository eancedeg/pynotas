"""Arranque de la aplicación Qt."""

import sys

from PyQt6.QtWidgets import QApplication, QMainWindow

from pynotas.config import fijar_nombre_aplicacion

NOMBRE_APLICACION = "PyNotas"


def crear_aplicacion(argv: list[str]) -> QApplication:
    fijar_nombre_aplicacion()  # define las carpetas del sistema: .../pynotas
    app = QApplication(argv)
    app.setApplicationDisplayName(NOMBRE_APLICACION)
    return app


def main() -> None:
    app = crear_aplicacion(sys.argv)
    ventana = QMainWindow()
    ventana.setWindowTitle(NOMBRE_APLICACION)
    ventana.resize(1100, 700)
    ventana.show()
    sys.exit(app.exec())
