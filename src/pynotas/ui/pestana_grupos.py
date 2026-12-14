"""Pestaña Grupos: «Sin grupo» a la izquierda y un recuadro por grupo, con arrastrar y soltar."""

import json

from PyQt6.QtCore import QMimeData, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos import cursos, grupos
from pynotas.db.repos.estudiantes import Estudiante
from pynotas.exportacion.listado_grupos import color_de
from pynotas.servicios import grupos as sg
from pynotas.ui.dialogos import Dialogos

TIPO_MIME = "application/x-pynotas-estudiantes"
_ID = Qt.ItemDataRole.UserRole
COLUMNAS = 3


class ListaEstudiantes(QListWidget):
    """Lista de estudiantes de un grupo (o «Sin grupo») que acepta arrastrar y soltar."""

    soltados = pyqtSignal(list, object)  # ids, grupo destino (None: sin grupo)

    def __init__(self, destino: int | None):
        super().__init__()
        self.destino = destino
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setAcceptDrops(True)

    def cargar(self, estudiantes: list[Estudiante]) -> None:
        self.clear()
        for e in estudiantes:
            item = QListWidgetItem(f"{e.apellidos}, {e.nombres}")
            item.setData(_ID, e.id)
            if not e.activo:
                item.setForeground(QBrush(QColor("#8a8a8a")))
                fuente = QFont()
                fuente.setItalic(True)
                item.setFont(fuente)
                item.setToolTip("Retirado: conserva su grupo, pero no aparece al publicar")
            self.addItem(item)

    def ids_seleccionados(self) -> list[int]:
        return [i.data(_ID) for i in self.selectedItems()]

    def mimeTypes(self) -> list[str]:
        return [TIPO_MIME]

    def mimeData(self, items) -> QMimeData:
        datos = QMimeData()
        datos.setData(TIPO_MIME, json.dumps([i.data(_ID) for i in items]).encode())
        return datos

    def dragEnterEvent(self, evento) -> None:
        if evento.mimeData().hasFormat(TIPO_MIME):
            evento.acceptProposedAction()
        else:
            evento.ignore()

    def dragMoveEvent(self, evento) -> None:
        self.dragEnterEvent(evento)

    def dropEvent(self, evento) -> None:
        if not evento.mimeData().hasFormat(TIPO_MIME):
            evento.ignore()
            return
        ids = json.loads(bytes(evento.mimeData().data(TIPO_MIME)).decode())
        evento.setDropAction(Qt.DropAction.CopyAction)  # la lista se rehace desde la base
        evento.accept()
        self.soltados.emit(ids, self.destino)


class TarjetaGrupo(QGroupBox):
    def __init__(self, info: sg.GrupoConIntegrantes, color: str, pestana: "PestanaGrupos"):
        super().__init__()
        g = info.grupo
        self.grupo = g
        activos = sum(e.activo for e in info.integrantes)
        cupo = f" · {activos}/{g.capacidad}" if g.capacidad else f" · {activos}"
        self.titulo = QLabel(f"<b>{g.titulo}</b>{cupo}")
        lleno = g.capacidad is not None and activos >= g.capacidad
        if g.capacidad is None:
            self.titulo.setToolTip("Sin cupo definido")
        else:
            self.titulo.setToolTip("Completo" if lleno else "Con cupos libres")
        self.menu = QToolButton()
        self.menu.setText("⋯")
        self.menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.menu.setStyleSheet("QToolButton::menu-indicator { image: none; }")
        self.menu.setToolTip("Renombrar, cambiar cupo o eliminar")
        acciones = QMenu(self.menu)
        acciones.addAction("Renombrar…", lambda: pestana.renombrar(g.id))
        acciones.addAction("Cambiar cupo…", lambda: pestana.cambiar_cupo(g.id))
        acciones.addSeparator()
        acciones.addAction("Eliminar grupo…", lambda: pestana.eliminar(g.id))
        self.menu.setMenu(acciones)
        self.menu.setEnabled(not pestana.solo_lectura)

        encabezado = QWidget()
        encabezado.setStyleSheet(f"background: {color}; border-radius: 3px;")
        encabezado.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        capa_enc = QHBoxLayout(encabezado)
        capa_enc.setContentsMargins(6, 2, 2, 2)
        capa_enc.addWidget(self.titulo, 1)
        capa_enc.addWidget(self.menu)

        self.lista = ListaEstudiantes(g.id)
        self.lista.cargar(info.integrantes)
        filas = max(len(info.integrantes), g.capacidad or 0, 3)
        alto_fila = self.lista.sizeHintForRow(0) if info.integrantes else 22
        self.lista.setFixedHeight(alto_fila * filas + 8)
        self.lista.soltados.connect(pestana.mover_ids)

        capa = QVBoxLayout(self)
        capa.setContentsMargins(4, 4, 4, 4)
        capa.addWidget(encabezado)
        capa.addWidget(self.lista)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)


class PestanaGrupos(QWidget):
    modificado = pyqtSignal()

    def __init__(self, dialogos: Dialogos, parent=None):
        super().__init__(parent)
        self.dialogos = dialogos
        self.con = None
        self.curso_id: int | None = None
        self.agrupacion_id: int | None = None
        self.solo_lectura = False
        self.tarjetas: list[TarjetaGrupo] = []

        self.agrupacion = QComboBox()
        self.agrupacion.currentIndexChanged.connect(self._al_cambiar_agrupacion)
        self.etiqueta_agrupacion = QLabel("Agrupación:")
        self.boton_crear = QPushButton("Crear grupos…")
        self.boton_crear.setToolTip("Crea varios grupos de una vez, cada uno con su cupo")
        self.boton_nuevo = QPushButton("+ Grupo")
        self.boton_rellenar = QPushButton("Rellenar al azar…")
        self.boton_rellenar.setToolTip(
            "Reparte a los estudiantes sin grupo en los cupos libres, dejando los grupos parejos"
        )
        self.boton_listado = QPushButton("Ver listado…")
        self.boton_listado.setToolTip("Listado por grupo con colores, para guardarlo en PDF o HTML")
        self.boton_crear.clicked.connect(self.crear_estructura)
        self.boton_nuevo.clicked.connect(self.nuevo_grupo)
        self.boton_rellenar.clicked.connect(self.rellenar)
        self.boton_listado.clicked.connect(self.ver_listado)
        arriba = QHBoxLayout()
        arriba.addWidget(self.etiqueta_agrupacion)
        arriba.addWidget(self.agrupacion)
        for b in (self.boton_crear, self.boton_nuevo, self.boton_rellenar, self.boton_listado):
            arriba.addWidget(b)
        arriba.addStretch()
        self.resumen = QLabel()
        arriba.addWidget(self.resumen)

        self.titulo_sin_grupo = QLabel()
        self.sin_grupo = ListaEstudiantes(None)
        self.sin_grupo.soltados.connect(self.mover_ids)
        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.titulo_sin_grupo)
        capa.addWidget(self.sin_grupo)

        self.contenedor = QWidget()
        self.grilla = QGridLayout(self.contenedor)
        self.grilla.setAlignment(Qt.AlignmentFlag.AlignTop)
        desplazable = QScrollArea()
        desplazable.setWidgetResizable(True)
        desplazable.setWidget(self.contenedor)
        self.sin_grupos = QLabel(
            "Todavía no hay grupos. Usa «Crear grupos…» para crearlos de una vez con su cupo."
        )
        self.sin_grupos.setStyleSheet("color: palette(mid);")
        derecha = QWidget()
        capa = QVBoxLayout(derecha)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.sin_grupos)
        capa.addWidget(desplazable)

        divisor = QSplitter()
        divisor.addWidget(izquierda)
        divisor.addWidget(derecha)
        divisor.setStretchFactor(1, 3)

        self.boton_mover = QPushButton("Mover a grupo…")
        self.boton_mover.setToolTip(
            "Mueve a los estudiantes seleccionados (también se pueden arrastrar)"
        )
        self.boton_mover.clicked.connect(self.mover_seleccionados)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        abajo = QHBoxLayout()
        abajo.addWidget(self.boton_mover)
        abajo.addWidget(self.estado, 1)

        capa = QVBoxLayout(self)
        capa.addLayout(arriba)
        capa.addWidget(divisor, 1)
        capa.addLayout(abajo)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool) -> None:
        self.con, self.curso_id, self.solo_lectura = con, curso_id, solo_lectura
        self._mostrar_estado(None)
        agrupaciones = grupos.listar_agrupaciones(con, curso_id)
        if not agrupaciones:
            with con:
                agrupaciones = [grupos.agrupacion_por_nombre(con, curso_id, "Grupos")]
        actual = self.agrupacion_id if self.agrupacion_id in [a.id for a in agrupaciones] else None
        self.agrupacion.blockSignals(True)
        self.agrupacion.clear()
        for a in agrupaciones:
            self.agrupacion.addItem(a.nombre, a.id)
        self.agrupacion_id = actual or agrupaciones[0].id
        self.agrupacion.setCurrentIndex(self.agrupacion.findData(self.agrupacion_id))
        self.agrupacion.blockSignals(False)
        varias = len(agrupaciones) > 1
        self.agrupacion.setVisible(varias)
        self.etiqueta_agrupacion.setVisible(varias)
        self.recargar()

    def limpiar(self) -> None:
        self.con = self.curso_id = self.agrupacion_id = None
        self.sin_grupo.clear()
        self._quitar_tarjetas()

    def _al_cambiar_agrupacion(self) -> None:
        if self.con is not None and self.agrupacion.currentData() is not None:
            self.agrupacion_id = self.agrupacion.currentData()
            self.recargar()

    def _quitar_tarjetas(self) -> None:
        for t in self.tarjetas:
            t.setParent(None)
            t.deleteLater()
        self.tarjetas = []

    def recargar(self) -> None:
        if self.con is None:
            return
        lista = sg.grupos_de(self.con, self.curso_id, self.agrupacion_id)
        sin = sg.sin_grupo(self.con, self.curso_id, self.agrupacion_id)
        self.sin_grupo.cargar(sin)
        self.titulo_sin_grupo.setText(f"<b>Sin grupo</b> ({len(sin)})")
        self._quitar_tarjetas()
        for i, info in enumerate(lista):
            tarjeta = TarjetaGrupo(info, color_de(i), self)
            self.tarjetas.append(tarjeta)
            self.grilla.addWidget(
                tarjeta, i // COLUMNAS, i % COLUMNAS, alignment=Qt.AlignmentFlag.AlignTop
            )
        self.sin_grupos.setVisible(not lista)

        con_grupo = sum(e.activo for info in lista for e in info.integrantes)
        cupos = sum(info.grupo.capacidad or 0 for info in lista)
        texto = f"{len(lista)} grupos · {con_grupo} con grupo · {len(sin)} sin grupo"
        if cupos:
            texto += f" · {cupos} cupos"
        self.resumen.setText(texto)

        editable = not self.solo_lectura
        for b in (self.boton_crear, self.boton_nuevo, self.boton_rellenar, self.boton_mover):
            b.setEnabled(editable)
        for lista_w in self.listas():
            lista_w.setDragEnabled(editable)
            lista_w.setAcceptDrops(editable)

    def listas(self) -> list[ListaEstudiantes]:
        return [self.sin_grupo, *(t.lista for t in self.tarjetas)]

    def tarjeta(self, grupo_id: int) -> TarjetaGrupo:
        return next(t for t in self.tarjetas if t.grupo.id == grupo_id)

    def _mostrar_estado(self, texto: str | None, error: bool = False) -> None:
        self.estado.setText(texto or "")
        self.estado.setStyleSheet(f"color: {'#b02a37' if error else '#146c43'};")

    def _cambio(self, mensaje: str | None = None) -> None:
        self.recargar()
        self._mostrar_estado(mensaje)
        self.modificado.emit()

    # --- mover ---

    def mover_ids(self, ids: list[int], destino: int | None) -> None:
        if self.solo_lectura or not ids:
            return
        conservadas = sg.mover(self.con, ids, self.agrupacion_id, destino)
        mensaje = None
        if conservadas:
            mensaje = (
                f"✔ Se conservaron {conservadas} "
                + ("nota grupal" if conservadas == 1 else "notas grupales")
                + " ya puestas, como excepción individual."
            )
        self._cambio(mensaje)

    def mover_seleccionados(self) -> None:
        ids = [i for lista in self.listas() for i in lista.ids_seleccionados()]
        if not ids:
            self._mostrar_estado(
                "Selecciona uno o más estudiantes (Ctrl o Mayús para varios).", True
            )
            return
        destinos = [(None, "Sin grupo")] + [(t.grupo.id, t.grupo.titulo) for t in self.tarjetas]
        i = self.dialogos.elegir_de_lista(
            "Mover a grupo",
            f"Mover {len(ids)} {'estudiante' if len(ids) == 1 else 'estudiantes'} a:",
            [texto for _, texto in destinos],
        )
        if i is not None:
            self.mover_ids(ids, destinos[i][0])

    # --- grupos ---

    def crear_estructura(self) -> None:
        def sugerir(minimo, maximo):
            return sg.sugerir_estructura(self.con, self.curso_id, minimo, maximo)[1]

        activos = len(sg.sin_grupo(self.con, self.curso_id, self.agrupacion_id)) + sum(
            e.activo for t in sg.grupos_de(self.con, self.curso_id, self.agrupacion_id)
            for e in t.integrantes
        )  # fmt: skip
        bloques = self.dialogos.pedir_estructura_grupos(activos, sugerir)
        if not bloques:
            return
        creados = sg.crear_estructura(self.con, self.agrupacion_id, bloques)
        self._cambio(f"✔ Se crearon {len(creados)} grupos.")

    def nuevo_grupo(self) -> None:
        cupo = self.dialogos.pedir_numero("Nuevo grupo", "Cupo (integrantes):", 5, 1, 50)
        if cupo is None:
            return
        g = sg.crear_grupo(self.con, self.agrupacion_id)
        sg.cambiar_capacidad(self.con, g.id, cupo)
        self._cambio(f"✔ Se creó el {g.titulo}.")

    def renombrar(self, grupo_id: int) -> None:
        g = grupos.obtener_grupo(self.con, grupo_id)
        nombre = self.dialogos.pedir_texto(
            "Renombrar grupo", f"Nombre para el Grupo {g.numero} (vacío para quitarlo):",
            inicial=g.nombre or "",
        )  # fmt: skip
        if nombre is not None:
            sg.renombrar_grupo(self.con, grupo_id, nombre)
            self._cambio()

    def cambiar_cupo(self, grupo_id: int) -> None:
        g = grupos.obtener_grupo(self.con, grupo_id)
        cupo = self.dialogos.pedir_numero(
            "Cambiar cupo", f"Integrantes del {g.titulo}:", g.capacidad or 5, 1, 50
        )
        if cupo is not None:
            sg.cambiar_capacidad(self.con, grupo_id, cupo)
            self._cambio()

    def eliminar(self, grupo_id: int) -> None:
        g = grupos.obtener_grupo(self.con, grupo_id)
        integrantes = len(grupos.integrantes(self.con, grupo_id))
        conservadas = sg.notas_que_se_conservan_al_eliminar(self.con, grupo_id)
        texto = f"¿Eliminar el {g.titulo}?"
        if integrantes:
            texto += f"\n\nSus {integrantes} integrantes quedan sin grupo."
        if conservadas:
            texto += (
                f" Sus notas grupales ya puestas ({conservadas}) se les conservan como excepción."
            )
        if self.dialogos.confirmar("Eliminar grupo", texto, "Eliminar"):
            sg.eliminar_grupo(self.con, grupo_id)
            self._cambio(f"✔ Se eliminó el {g.titulo}.")

    def rellenar(self) -> None:
        propuesta = sg.proponer_relleno(self.con, self.curso_id, self.agrupacion_id)
        if propuesta.total == 0:
            if not propuesta.sin_cupo:
                texto = "No hay estudiantes activos sin grupo."
            elif propuesta.grupos_sin_cupo_definido and not any(
                t.grupo.capacidad for t in self.tarjetas
            ):
                texto = "Los grupos no tienen cupo definido: usa «Cambiar cupo…» o «Crear grupos…»."
            else:
                texto = "No quedan cupos libres. Crea más grupos o aumenta algún cupo."
            self.dialogos.aviso("Rellenar al azar", texto)
            return
        nombres = {e.id: f"{e.apellidos}, {e.nombres}" for e in propuesta.sin_cupo}
        lineas = []
        for t in self.tarjetas:
            nuevos = propuesta.asignaciones.get(t.grupo.id, [])
            if nuevos:
                lista = "; ".join(f"{e.apellidos}, {e.nombres}" for e in nuevos)
                lineas.append(f"{t.grupo.titulo} (+{len(nuevos)}): {lista}")
        texto = f"Se asignarán {propuesta.total} estudiantes al azar:\n\n" + "\n".join(lineas)
        if propuesta.sin_cupo:
            texto += (
                f"\n\n⚠ {len(propuesta.sin_cupo)} quedan sin grupo porque no alcanzan los cupos: "
                + "; ".join(nombres.values())
            )
        texto += "\n\nDespués puedes corregir a mano arrastrando."
        if self.dialogos.confirmar("Rellenar al azar", texto, "Asignar"):
            total = sg.confirmar_relleno(self.con, self.agrupacion_id, propuesta.asignaciones)
            self._cambio(f"✔ Se asignaron {total} estudiantes al azar.")

    def ver_listado(self) -> None:
        curso = cursos.obtener_curso(self.con, self.curso_id)
        listado = sg.listado_para_publicar(self.con, self.curso_id, self.agrupacion_id)
        self.dialogos.ver_listado_grupos(listado, f"Grupos-NRC{curso.nrc}")
