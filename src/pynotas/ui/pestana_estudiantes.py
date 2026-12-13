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
        # Varios a la vez: Mayús (rango), Ctrl (uno más) o Ctrl+A (todos).
        self.tabla.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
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
        self.boton_eliminar = QPushButton("Eliminar…")
        self.boton_eliminar.setToolTip(
            "Borra definitivamente a los seleccionados, con sus notas. Para corregir errores; "
            "si un estudiante dejó el curso, usa Retirar."
        )
        self.boton_reemplazar = QPushButton("Reemplazar listado…")
        self.boton_reemplazar.setToolTip(
            "Si cargaste el listado equivocado: cambia a todos los estudiantes "
            "por los de otro Excel"
        )
        self.boton_agregar.clicked.connect(self.agregar)
        self.boton_retirar.clicked.connect(self.retirar_o_reactivar)
        self.boton_corregir.clicked.connect(self.corregir)
        self.boton_eliminar.clicked.connect(self.eliminar)
        self.boton_reemplazar.clicked.connect(self.reemplazar_listado)
        abajo = QHBoxLayout()
        for b in (self.boton_agregar, self.boton_retirar, self.boton_corregir, self.boton_eliminar):
            abajo.addWidget(b)
        abajo.addStretch()
        abajo.addWidget(self.boton_reemplazar)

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

    def seleccionados(self) -> list[Estudiante]:
        filas = sorted(i.row() for i in self.tabla.selectionModel().selectedRows())
        return [self.modelo.estudiante(f) for f in filas]

    def seleccionado(self) -> Estudiante | None:
        """El estudiante seleccionado, si hay exactamente uno."""
        lista = self.seleccionados()
        return lista[0] if len(lista) == 1 else None

    def seleccionar(self, estudiante_id: int) -> None:
        fila = self.modelo.fila_de(estudiante_id)
        if fila is not None:
            self.tabla.selectRow(fila)

    def _actualizar_botones(self) -> None:
        lista = self.seleccionados()
        editable = not self.solo_lectura and self.curso_id is not None
        activos = {e.activo for e in lista}
        self.boton_agregar.setEnabled(editable)
        self.boton_reemplazar.setEnabled(editable)
        self.boton_corregir.setEnabled(editable and len(lista) == 1)
        self.boton_eliminar.setEnabled(editable and bool(lista))
        # Retirar o volver a activo a varios, si todos están en el mismo estado.
        self.boton_retirar.setEnabled(editable and len(activos) == 1)
        self.boton_retirar.setText("Volver a activo" if activos == {False} else "Retirar")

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

    def _texto_de(self, lista: list[Estudiante]) -> str:
        if len(lista) == 1:
            e = lista[0]
            return f"{e.nombres} {e.apellidos} ({formatear(e.rut)})"
        return f"{len(lista)} estudiantes"

    def retirar_o_reactivar(self) -> None:
        lista = self.seleccionados()
        if not lista or self.solo_lectura or len({e.activo for e in lista}) != 1:
            return
        if lista[0].activo:
            if len(lista) == 1:
                efecto = "Conserva sus notas y su grupo, se verá en gris y no aparecerá"
            else:
                efecto = "Conservan sus notas y su grupo, se verán en gris y no aparecerán"
            texto = f"¿Retirar a {self._texto_de(lista)}?\n\n{efecto} al entregar notas."
            if not self.dialogos.confirmar("Retirar estudiantes", texto, "Retirar"):
                return
            for e in lista:
                servicio.retirar_estudiante(self.con, e.id)
        else:
            for e in lista:
                servicio.reactivar_estudiante(self.con, e.id)
        self._recargar()
        for e in lista:
            self._agregar_a_seleccion(e.id)
        self.modificado.emit()

    def _agregar_a_seleccion(self, estudiante_id: int) -> None:
        from PyQt6.QtCore import QItemSelectionModel

        fila = self.modelo.fila_de(estudiante_id)
        if fila is not None:
            self.tabla.selectionModel().select(
                self.modelo.index(fila, 0),
                QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
            )

    def eliminar(self) -> None:
        lista = self.seleccionados()
        if not lista or self.solo_lectura:
            return
        notas = servicio.notas_de(self.con, [e.id for e in lista])
        texto = f"¿Eliminar definitivamente a {self._texto_de(lista)}?"
        if notas:
            texto += (
                f"\n\nSe borrarán también {_plural(notas, 'nota ingresada', 'notas ingresadas')}."
            )
        texto += (
            "\n\nÚsalo para corregir un error (por ejemplo, un listado equivocado). "
            "Si un estudiante dejó el curso, es mejor Retirar: conserva sus notas."
        )
        if not self.dialogos.confirmar("Eliminar estudiantes", texto, "Eliminar"):
            return
        servicio.eliminar_estudiantes(self.con, [e.id for e in lista])
        self._mostrar_error(None)
        self._recargar()
        self.modificado.emit()

    def reemplazar_listado(self) -> None:
        if self.solo_lectura or self.curso_id is None:
            return
        if self.dialogos.reemplazar_listado(self.con, self.curso_id):
            self._mostrar_error(None)
            self._recargar()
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
