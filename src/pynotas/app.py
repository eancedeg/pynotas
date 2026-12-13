"""Arranque de la aplicación Qt."""

import sys

from PyQt6.QtWidgets import QApplication, QMessageBox

from pynotas.config import Configuracion, fijar_nombre_aplicacion
from pynotas.sesion import InstanciaUnica
from pynotas.ui import arranque
from pynotas.ui.dialogos import DialogosQt
from pynotas.ui.ventana_principal import VentanaPrincipal

NOMBRE_APLICACION = "PyNotas"


def crear_aplicacion(argv: list[str]) -> QApplication:
    fijar_nombre_aplicacion()  # define las carpetas del sistema: .../pynotas
    app = QApplication(argv)
    app.setApplicationDisplayName(NOMBRE_APLICACION)
    return app


def main() -> None:
    app = crear_aplicacion(sys.argv)
    config = Configuracion.del_sistema()
    carpeta_local = config.carpeta_por_defecto  # copia de trabajo, siempre en este equipo

    instancia = InstanciaUnica(carpeta_local)
    if not instancia.adquirir():
        QMessageBox.information(None, NOMBRE_APLICACION, "PyNotas ya está abierto en este equipo.")
        sys.exit(0)
    try:
        dialogos = DialogosQt()
        sesion = arranque.iniciar(config, carpeta_local, dialogos)
        if sesion is None:
            return
        ventana = VentanaPrincipal(config, sesion, dialogos, carpeta_local)
        dialogos.padre = ventana
        ventana.show()
        app.exec()
    finally:
        instancia.liberar()
