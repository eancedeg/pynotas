import importlib

import pytest

MODULOS = [
    "pynotas",
    "pynotas.app",
    "pynotas.dominio",
    "pynotas.db",
    "pynotas.db.repos",
    "pynotas.importacion",
    "pynotas.servicios",
    "pynotas.ui",
    "pynotas.ui.modelos",
]


@pytest.mark.parametrize("nombre", MODULOS)
def test_modulo_se_importa(nombre):
    importlib.import_module(nombre)


def test_ventana_principal_abre(qtbot):
    from PyQt6.QtWidgets import QMainWindow

    ventana = QMainWindow()
    qtbot.addWidget(ventana)
    ventana.show()
    assert ventana.isVisible()
