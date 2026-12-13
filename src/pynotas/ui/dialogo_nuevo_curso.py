"""Diálogo «Nuevo curso»: NRC, nombre, semestre y el Excel del listado, con vista previa."""

import sqlite3
from datetime import date
from pathlib import Path

from PyQt6.QtCore import QRegularExpression
from PyQt6.QtGui import QRegularExpressionValidator
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
)

from pynotas.db.repos.cursos import NrcRepetido
from pynotas.importacion.listado_uft import Listado, ListadoInvalido, leer_listado
from pynotas.servicios.cursos import crear_curso_con_listado, semestre_de
from pynotas.ui.modelos.vista_previa import ModeloVistaPrevia


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


class DialogoNuevoCurso(QDialog):
    def __init__(self, con: sqlite3.Connection, parent=None, *, hoy: date | None = None):
        super().__init__(parent)
        self.con = con
        self.listado: Listado | None = None
        self.curso_id: int | None = None
        self.setWindowTitle("Nuevo curso")
        self.resize(720, 540)

        self.nrc = QLineEdit()
        self.nrc.setPlaceholderText("Por ejemplo 2345")
        self.nombre = QLineEdit()
        self.nombre.setPlaceholderText("Por ejemplo Química General")
        self.semestre = QLineEdit(semestre_de(hoy or date.today()))
        self.semestre.setValidator(
            QRegularExpressionValidator(QRegularExpression(r"\d{4}-[12]"), self.semestre)
        )
        self.semestre.setToolTip(
            "Año y semestre: 2026-1 (enero a julio) o 2026-2 (agosto a diciembre)"
        )

        self.archivo = QLineEdit()
        self.archivo.setReadOnly(True)
        self.archivo.setPlaceholderText("Listado de estudiantes exportado de la plataforma (.xlsx)")
        boton_archivo = QPushButton("Elegir…")
        boton_archivo.clicked.connect(self._elegir_archivo)
        fila_archivo = QHBoxLayout()
        fila_archivo.addWidget(self.archivo)
        fila_archivo.addWidget(boton_archivo)

        formulario = QFormLayout()
        formulario.addRow("NRC:", self.nrc)
        formulario.addRow("Nombre del curso:", self.nombre)
        formulario.addRow("Semestre:", self.semestre)
        formulario.addRow("Listado:", fila_archivo)

        self.resumen = QLabel("Elige el Excel con el listado de estudiantes.")
        self.resumen.setWordWrap(True)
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

        self.botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.boton_crear = self.botones.button(QDialogButtonBox.StandardButton.Ok)
        self.boton_crear.setText("Crear curso")
        self.botones.accepted.connect(self.crear)
        self.botones.rejected.connect(self.reject)

        capa = QVBoxLayout(self)
        capa.addLayout(formulario)
        capa.addWidget(self.resumen)
        capa.addWidget(self.tabla)
        capa.addWidget(self.error)
        capa.addWidget(self.botones)

        for campo in (self.nrc, self.nombre, self.semestre):
            campo.textChanged.connect(self._actualizar)
        self._actualizar()

    # --- listado ---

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
            self._mostrar_error(str(error))
            self._actualizar()
            return

        self._mostrar_error(None)
        self.modelo.cargar(self.listado)
        validas, errores = len(self.listado.validas), len(self.listado.con_error)
        texto = f"{_plural(validas, 'estudiante', 'estudiantes')} para importar"
        if errores:
            texto += (
                f" · {_plural(errores, 'fila con error', 'filas con error')} (en rojo), "
                "que no se importan"
            )
        if not validas:
            texto = "El listado no tiene ningún estudiante que se pueda importar."
        self.resumen.setText(texto)
        self._actualizar()

    # --- crear ---

    def _datos_completos(self) -> bool:
        return bool(
            self.nrc.text().strip()
            and self.nombre.text().strip()
            and self.semestre.hasAcceptableInput()
            and self.listado is not None
            and self.listado.validas
        )

    def _actualizar(self) -> None:
        self.boton_crear.setEnabled(self._datos_completos())

    def _mostrar_error(self, texto: str | None) -> None:
        self.error.setText(texto or "")
        self.error.setVisible(bool(texto))

    def crear(self) -> None:
        if not self._datos_completos():
            return
        try:
            self.curso_id = crear_curso_con_listado(
                self.con,
                asignatura=self.nombre.text(),
                nrc=self.nrc.text(),
                semestre=self.semestre.text(),
                listado=self.listado,
            )
        except (NrcRepetido, ValueError) as error:
            self._mostrar_error(str(error))
            return
        self.accept()
