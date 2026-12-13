"""Diálogo «Reemplazar listado»: cambia todos los estudiantes del curso por los de otro Excel."""

import sqlite3
from pathlib import Path

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from pynotas.db.repos.estudiantes import listar_estudiantes
from pynotas.importacion.listado_uft import Listado, ListadoInvalido, leer_listado
from pynotas.servicios.cursos import notas_de, reemplazar_listado
from pynotas.ui.dialogo_nuevo_curso import _plural, resumen_de_listado
from pynotas.ui.modelos.vista_previa import ModeloVistaPrevia


class DialogoReemplazarListado(QDialog):
    def __init__(self, con: sqlite3.Connection, curso_id: int, parent=None):
        super().__init__(parent)
        self.con = con
        self.curso_id = curso_id
        self.listado: Listado | None = None
        self.reemplazados = False
        self.setWindowTitle("Reemplazar listado")
        self.resize(720, 540)

        actuales = listar_estudiantes(con, curso_id)
        notas = notas_de(con, [e.id for e in actuales])
        texto = (
            f"Se borrarán los {_plural(len(actuales), 'estudiante actual', 'estudiantes actuales')}"
        )
        if notas:
            texto += f" y sus {_plural(notas, 'nota ingresada', 'notas ingresadas')}"
        texto += (
            ", y se importarán los del archivo que elijas. El esquema y los grupos se "
            "conservan (los grupos quedan vacíos)."
        )
        self.aviso = QLabel("⚠ " + texto)
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet(
            "background: #fff3cd; color: #664d03; padding: 6px; border: 1px solid #ffe69c;"
        )

        self.archivo = QLineEdit()
        self.archivo.setReadOnly(True)
        self.archivo.setPlaceholderText("Listado de estudiantes exportado de la plataforma (.xlsx)")
        boton_archivo = QPushButton("Elegir…")
        boton_archivo.clicked.connect(self._elegir_archivo)
        fila = QHBoxLayout()
        fila.addWidget(QLabel("Listado:"))
        fila.addWidget(self.archivo)
        fila.addWidget(boton_archivo)

        self.resumen = QLabel("Elige el Excel con el listado correcto.")
        self.modelo = ModeloVistaPrevia(self)
        self.tabla = QTableView()
        self.tabla.setModel(self.modelo)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.horizontalHeader().setStretchLastSection(True)
        self.error = QLabel()
        self.error.setStyleSheet("color: #b02a37;")
        self.error.setWordWrap(True)
        self.error.hide()

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.boton_reemplazar = botones.button(QDialogButtonBox.StandardButton.Ok)
        self.boton_reemplazar.setText("Reemplazar listado")
        self.boton_reemplazar.setEnabled(False)
        botones.accepted.connect(self.reemplazar)
        botones.rejected.connect(self.reject)

        capa = QVBoxLayout(self)
        capa.addWidget(self.aviso)
        capa.addLayout(fila)
        capa.addWidget(self.resumen)
        capa.addWidget(self.tabla)
        capa.addWidget(self.error)
        capa.addWidget(botones)

    def _elegir_archivo(self) -> None:
        ruta, _ = QFileDialog.getOpenFileName(
            self, "Listado de estudiantes", str(Path.home()), "Excel (*.xlsx);;Todos (*)"
        )
        if ruta:
            self.cargar_listado(Path(ruta))

    def cargar_listado(self, ruta: Path) -> None:
        self.archivo.setText(str(ruta))
        try:
            self.listado = leer_listado(ruta)
        except ListadoInvalido as error:
            self.listado = None
            self.modelo.cargar(None)
            self.resumen.setText("")
            self.error.setText(str(error))
            self.error.show()
            self.boton_reemplazar.setEnabled(False)
            return
        self.error.hide()
        self.modelo.cargar(self.listado)
        self.resumen.setText(resumen_de_listado(self.listado))
        self.boton_reemplazar.setEnabled(bool(self.listado.validas))

    def reemplazar(self) -> None:
        if self.listado is None or not self.listado.validas:
            return
        reemplazar_listado(self.con, self.curso_id, self.listado)
        self.reemplazados = True
        self.accept()
