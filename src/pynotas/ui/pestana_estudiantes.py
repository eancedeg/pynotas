"""Pestaña Estudiantes: lista del curso, retirados en gris, agregar, retirar y corregir."""

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos import estudiantes
from pynotas.db.repos.estudiantes import Estudiante, RutRepetido
from pynotas.dominio.rut import RutInvalido, formatear
from pynotas.servicios import cursos as servicio
from pynotas.ui.dialogos import Dialogos
from pynotas.ui.modelos.estudiantes import ModeloEstudiantes


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


class PestanaEstudiantes(QWidget):
    modificado = pyqtSignal()

    def __init__(self, dialogos: Dialogos, parent=None):
        super().__init__(parent)
        self.dialogos = dialogos
        self.con = None
        self.curso_id: int | None = None
        self.solo_lectura = False

        self.resumen = QLabel()
        self.mostrar_retirados = QCheckBox("Mostrar retirados")
        self.mostrar_retirados.setChecked(True)
        self.mostrar_retirados.toggled.connect(self._al_filtrar)
        arriba = QHBoxLayout()
        arriba.addWidget(self.resumen)
        arriba.addStretch()
        arriba.addWidget(self.mostrar_retirados)

        self.modelo = ModeloEstudiantes(self)
        self.tabla = QTableView()
        self.tabla.setModel(self.modelo)
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabla.verticalHeader().setVisible(False)
        cabecera = self.tabla.horizontalHeader()
        cabecera.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        cabecera.setStretchLastSection(True)
        self.tabla.doubleClicked.connect(lambda *_: self.corregir())
        self.tabla.selectionModel().selectionChanged.connect(lambda *_: self._actualizar_botones())

        self.boton_agregar = QPushButton("Agregar estudiante…")
        self.boton_agregar.setToolTip("Para un estudiante que se suma con el curso en marcha")
        self.boton_retirar = QPushButton("Retirar")
        self.boton_corregir = QPushButton("Corregir nombre…")
        self.boton_agregar.clicked.connect(self.agregar)
        self.boton_retirar.clicked.connect(self.retirar_o_reactivar)
        self.boton_corregir.clicked.connect(self.corregir)
        abajo = QHBoxLayout()
        for b in (self.boton_agregar, self.boton_retirar, self.boton_corregir):
            abajo.addWidget(b)
        abajo.addStretch()

        self.error = QLabel()
        self.error.setStyleSheet("color: #b02a37;")
        self.error.setWordWrap(True)
        self.error.hide()

        capa = QVBoxLayout(self)
        capa.addLayout(arriba)
        capa.addWidget(self.tabla)
        capa.addLayout(abajo)
        capa.addWidget(self.error)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool) -> None:
        self.con, self.curso_id, self.solo_lectura = con, curso_id, solo_lectura
        self._mostrar_error(None)
        self._recargar()

    def limpiar(self) -> None:
        self.con = self.curso_id = None
        self.modelo.cargar([])
        self.resumen.setText("")

    def _recargar(self, seleccionar: int | None = None) -> None:
        self.modelo.cargar(estudiantes.listar_estudiantes(self.con, self.curso_id))
        activos, retirados = self.modelo.conteo()
        texto = _plural(activos, "estudiante activo", "estudiantes activos")
        if retirados:
            texto += f" · {_plural(retirados, 'retirado', 'retirados')}"
        self.resumen.setText(texto)
        if seleccionar is not None and (fila := self.modelo.fila_de(seleccionar)) is not None:
            self.tabla.selectRow(fila)
        self._actualizar_botones()

    def _al_filtrar(self, mostrar: bool) -> None:
        actual = self.seleccionado()
        self.modelo.fijar_mostrar_retirados(mostrar)
        if actual is not None and (fila := self.modelo.fila_de(actual.id)) is not None:
            self.tabla.selectRow(fila)
        self._actualizar_botones()

    def seleccionado(self) -> Estudiante | None:
        filas = self.tabla.selectionModel().selectedRows()
        return self.modelo.estudiante(filas[0].row()) if filas else None

    def seleccionar(self, estudiante_id: int) -> None:
        fila = self.modelo.fila_de(estudiante_id)
        if fila is not None:
            self.tabla.selectRow(fila)

    def _actualizar_botones(self) -> None:
        e = self.seleccionado()
        editable = not self.solo_lectura and self.curso_id is not None
        self.boton_agregar.setEnabled(editable)
        self.boton_retirar.setEnabled(editable and e is not None)
        self.boton_corregir.setEnabled(editable and e is not None)
        self.boton_retirar.setText(
            "Volver a activo" if e is not None and not e.activo else "Retirar"
        )

    def _mostrar_error(self, texto: str | None) -> None:
        self.error.setText(texto or "")
        self.error.setVisible(bool(texto))

    # --- acciones ---

    def agregar(self) -> None:
        if self.solo_lectura or self.curso_id is None:
            return
        datos = self.dialogos.pedir_estudiante("Agregar estudiante", None, "", "")
        if datos is None:
            return
        rut, apellidos, nombres = datos
        try:
            nuevo = servicio.agregar_estudiante_tardio(
                self.con, self.curso_id, rut=rut, apellidos=apellidos, nombres=nombres
            )
        except (RutInvalido, RutRepetido, ValueError) as error:
            self._mostrar_error(f"No se agregó: {error}")
            return
        self._mostrar_error(None)
        self._recargar(seleccionar=nuevo)
        self.modificado.emit()

    def retirar_o_reactivar(self) -> None:
        e = self.seleccionado()
        if e is None or self.solo_lectura:
            return
        if e.activo:
            texto = (
                f"¿Retirar a {e.nombres} {e.apellidos} ({formatear(e.rut)})?\n\n"
                "Conserva sus notas y su grupo, se verá en gris y no aparecerá al entregar notas."
            )
            if not self.dialogos.confirmar("Retirar estudiante", texto, "Retirar"):
                return
            servicio.retirar_estudiante(self.con, e.id)
        else:
            servicio.reactivar_estudiante(self.con, e.id)
        self._recargar(seleccionar=e.id)
        self.modificado.emit()

    def corregir(self) -> None:
        e = self.seleccionado()
        if e is None or self.solo_lectura:
            return
        datos = self.dialogos.pedir_estudiante(
            "Corregir nombre", formatear(e.rut), e.apellidos, e.nombres
        )
        if datos is None:
            return
        _, apellidos, nombres = datos
        if (apellidos, nombres) == (e.apellidos, e.nombres):
            return
        try:
            servicio.corregir_nombre(self.con, e.id, apellidos=apellidos, nombres=nombres)
        except ValueError as error:
            self._mostrar_error(f"No se corrigió: {error}")
            return
        self._mostrar_error(None)
        self._recargar(seleccionar=e.id)
        self.modificado.emit()
