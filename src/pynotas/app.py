"""Arranque de la aplicación Qt."""

import sys

from PyQt6.QtWidgets import QApplication, QMainWindow

NOMBRE_APLICACION = "PyNotas"


def crear_aplicacion(argv: list[str]) -> QApplication:
    app = QApplication(argv)
    app.setApplicationName(NOMBRE_APLICACION)
    app.setOrganizationName(NOMBRE_APLICACION)
    return app


def main() -> None:
    app = crear_aplicacion(sys.argv)
    ventana = QMainWindow()
    ventana.setWindowTitle(NOMBRE_APLICACION)
    ventana.resize(1100, 700)
    ventana.show()
    sys.exit(app.exec())
