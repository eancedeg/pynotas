"""Pestaña Publicar: se marcan las columnas y se copia la tabla para Chamilo o se guarda."""

import random
import re
from pathlib import Path

from PyQt6.QtCore import QMimeData, Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QGuiApplication
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos import cursos
from pynotas.exportacion import publicacion as salida
from pynotas.servicios import publicacion as pub
from pynotas.servicios.cursos import obtener_esquema
from pynotas.ui.dialogos import Dialogos
from pynotas.ui.modelos.notas import COLOR_SUPUESTA

_CLAVE = Qt.ItemDataRole.UserRole
FILTROS = {
    "html": "Página web (*.html)",
    "pdf": "PDF (*.pdf)",
    "xlsx": "Excel (*.xlsx)",
    "csv": "CSV (*.csv)",
}


class _OrdenFijo(random.Random):
    """Mantiene el orden ya sorteado mientras se eligen columnas (no re-sortea en cada clic)."""

    def __init__(self, orden: list[str]):
        super().__init__()
        self.orden = {rut: i for i, rut in enumerate(orden)}

    def shuffle(self, filas) -> None:
        filas.sort(key=lambda f: self.orden.get(f.rut, len(self.orden)))


def nombre_de_archivo(publicacion: pub.Publicacion, nrc: str) -> str:
    """«Notas-NRC1001-Solemne-1-Solemnes»: sin espacios ni caracteres raros."""
    partes = "-".join(c.titulo for c in publicacion.columnas)
    limpio = re.sub(r"[^\w]+", "-", partes, flags=re.UNICODE).strip("-")
    return f"Notas-NRC{nrc}-{limpio}"[:120]


class PestanaPublicar(QWidget):
    publicado = pyqtSignal()  # se copió o guardó una publicación

    def __init__(self, dialogos: Dialogos, parent=None):
        super().__init__(parent)
        self.dialogos = dialogos
        self.con = None
        self.curso_id: int | None = None
        self.solo_lectura = False
        self.publicacion: pub.Publicacion | None = None
        self._orden: list[str] = []  # RUT en el orden sorteado
        self._marcadas: dict[int, set[str]] = {}  # por curso, para volver a la pestaña

        self.arbol = QTreeWidget()
        self.arbol.setHeaderHidden(True)
        self.arbol.itemChanged.connect(self._al_marcar)
        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(QLabel("<b>¿Qué publicar?</b>"))
        capa.addWidget(self.arbol)
        self.boton_ninguna = QPushButton("Desmarcar todo")
        self.boton_ninguna.clicked.connect(self.desmarcar_todo)
        capa.addWidget(self.boton_ninguna)

        self.titulo = QLabel()
        self.titulo.setWordWrap(True)
        self.incluir = QCheckBox("Publicar también los resultados con notas faltantes (1,0)")
        self.incluir.setToolTip(
            "Por defecto, un promedio calculado con notas que faltan se publica vacío"
        )
        self.incluir.toggled.connect(self.actualizar)
        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet(f"background: {COLOR_SUPUESTA.name()}; padding: 4px;")
        self.aviso.hide()

        self.tabla = QTableWidget()
        self.tabla.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.tabla.verticalHeader().setVisible(False)
        self.tabla.verticalHeader().setDefaultSectionSize(22)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

        self.boton_desordenar = QPushButton("Desordenar de nuevo")
        self.boton_desordenar.setToolTip("Sortea otro orden para los estudiantes")
        self.boton_desordenar.clicked.connect(self.desordenar)
        self.boton_copiar = QPushButton("Copiar para Chamilo")
        self.boton_copiar.setToolTip(
            "Copia la tabla: pégala en el editor del anuncio (o en «Código fuente»)"
        )
        self.boton_copiar.clicked.connect(self.copiar)
        self.boton_guardar = QToolButton()
        self.boton_guardar.setText("Guardar…")
        self.boton_guardar.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.boton_guardar)
        for formato, nombre in salida.FORMATOS.items():
            menu.addAction(nombre, lambda f=formato: self.guardar(f))
        self.boton_guardar.setMenu(menu)
        self.estado = QLabel()
        self.estado.setWordWrap(True)
        botones = QHBoxLayout()
        botones.addWidget(self.boton_desordenar)
        botones.addStretch()
        botones.addWidget(self.boton_copiar)
        botones.addWidget(self.boton_guardar)

        derecha = QWidget()
        capa = QVBoxLayout(derecha)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.titulo)
        capa.addWidget(self.incluir)
        capa.addWidget(self.aviso)
        capa.addWidget(self.tabla, 1)
        capa.addLayout(botones)
        capa.addWidget(self.estado)

        divisor = QSplitter()
        divisor.addWidget(izquierda)
        divisor.addWidget(derecha)
        divisor.setStretchFactor(1, 3)
        divisor.setSizes([260, 800])
        capa = QVBoxLayout(self)
        capa.addWidget(divisor)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool = False) -> None:
        if self.curso_id is not None and self.con is not None:
            self._marcadas[self.curso_id] = set(self.claves_marcadas())
        if curso_id != self.curso_id:
            self._orden = []
        self.con, self.curso_id, self.solo_lectura = con, curso_id, solo_lectura
        self._llenar_arbol(self._marcadas.get(curso_id, set()))
        self._mostrar_estado(None)
        self.actualizar()

    def limpiar(self) -> None:
        self.con = self.curso_id = self.publicacion = None
        self.arbol.clear()
        self.tabla.clear()
        self.tabla.setRowCount(0)
        self.tabla.setColumnCount(0)

    def _llenar_arbol(self, marcadas: set[str]) -> None:
        esquema, reglas = obtener_esquema(self.con, self.curso_id)
        elegibles = {c.clave: c for c in pub.columnas_elegibles(esquema, reglas)}
        self.arbol.blockSignals(True)
        self.arbol.clear()

        def marcable(texto: str, clave: str) -> QTreeWidgetItem:
            item = QTreeWidgetItem([texto])
            item.setData(0, _CLAVE, clave)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                0, Qt.CheckState.Checked if clave in marcadas else Qt.CheckState.Unchecked
            )
            return item

        def agregar(nodo, padre_item) -> None:
            for hijo in nodo.hijos:
                item = marcable(hijo.nombre, hijo.clave)
                padre_item.addChild(item)
                agregar(hijo, item)

        raiz = QTreeWidgetItem(["Evaluaciones"])
        raiz.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.arbol.addTopLevelItem(raiz)
        agregar(esquema.raiz, raiz)
        otras = QTreeWidgetItem(["Notas del curso"])
        otras.setFlags(Qt.ItemFlag.ItemIsEnabled)
        self.arbol.addTopLevelItem(otras)
        for clave in (pub.NP, pub.EXIMIDO, pub.REQUERIDA, pub.FINAL):
            if clave in elegibles:
                otras.addChild(marcable(elegibles[clave].titulo, clave))
        self.arbol.expandAll()
        self.arbol.blockSignals(False)

    def _items(self) -> list[QTreeWidgetItem]:
        pila = [self.arbol.topLevelItem(i) for i in range(self.arbol.topLevelItemCount())]
        items = []
        while pila:
            item = pila.pop(0)
            if item.data(0, _CLAVE):
                items.append(item)
            pila[0:0] = [item.child(i) for i in range(item.childCount())]
        return items

    def item_de(self, clave: str) -> QTreeWidgetItem | None:
        return next((i for i in self._items() if i.data(0, _CLAVE) == clave), None)

    def claves_marcadas(self) -> list[str]:
        return [
            i.data(0, _CLAVE) for i in self._items()
            if i.checkState(0) == Qt.CheckState.Checked
        ]  # fmt: skip

    def marcar(self, *claves: str, marcada: bool = True) -> None:
        for clave in claves:
            item = self.item_de(clave)
            if item is not None:
                item.setCheckState(0, Qt.CheckState.Checked if marcada else Qt.CheckState.Unchecked)

    def desmarcar_todo(self) -> None:
        self.arbol.blockSignals(True)
        for item in self._items():
            item.setCheckState(0, Qt.CheckState.Unchecked)
        self.arbol.blockSignals(False)
        self.actualizar()

    def _al_marcar(self, _item, _columna) -> None:
        self.actualizar()

    # --- vista previa ---

    def desordenar(self) -> None:
        self._orden = []
        self.actualizar()
        self._mostrar_estado("✔ Nuevo orden al azar.")

    def actualizar(self) -> None:
        """Rehace la publicación con las columnas marcadas (mismo orden, si ya se sorteó)."""
        if self.con is None:
            return
        claves = self.claves_marcadas()
        self.publicacion = None
        if claves:
            try:
                self.publicacion = pub.armar_publicacion(
                    self.con, self.curso_id, claves,
                    incluir_provisorios=self.incluir.isChecked(),
                    azar=_OrdenFijo(self._orden) if self._orden else None,
                )  # fmt: skip
            except pub.EsquemaSinCalcular as error:
                self._mostrar_estado(f"No se puede publicar: {error}", error=True)
        if self.publicacion is not None and not self._orden:
            self._orden = [f.rut for f in self.publicacion.filas]
        self._mostrar_tabla()

    def _mostrar_tabla(self) -> None:
        p = self.publicacion
        hay = p is not None
        for b in (self.boton_copiar, self.boton_guardar, self.boton_desordenar):
            b.setEnabled(hay)
        self.tabla.clear()
        if not hay:
            self.tabla.setRowCount(0)
            self.tabla.setColumnCount(0)
            self.titulo.setText("Marca a la izquierda las notas que quieres publicar.")
            self.aviso.hide()
            return
        self.titulo.setText(
            f"<b>{p.titulo}</b><br><span style='color:#555'>{p.subtitulo}</span>"
            f"<br>{len(p.filas)} estudiantes activos, en orden al azar · sin nombres"
        )
        self.tabla.setColumnCount(len(p.encabezados))
        self.tabla.setHorizontalHeaderLabels(p.encabezados)
        self.tabla.setRowCount(len(p.filas))
        for f, fila in enumerate(p.filas):
            self.tabla.setItem(f, 0, QTableWidgetItem(fila.rut))
            for c, valor in enumerate(fila.valores, start=1):
                item = QTableWidgetItem(valor.texto)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if valor.provisorio:
                    item.setBackground(QBrush(QColor(COLOR_SUPUESTA)))
                    item.setToolTip(
                        "Calculado con notas faltantes: "
                        + ("se publica vacío" if valor.omitido else "se publica con 1,0")
                    )
                self.tabla.setItem(f, c, item)
        provisorios = p.provisorios()
        if provisorios:
            detalle = ", ".join(f"{titulo}: {n}" for titulo, n in provisorios.items())
            accion = (
                "se publican calculados con 1,0" if p.incluir_provisorios
                else "quedan vacíos"
            )  # fmt: skip
            self.aviso.setText(f"⚠ Resultados con notas faltantes ({detalle}): {accion}.")
        self.aviso.setVisible(bool(provisorios))

    def _mostrar_estado(self, texto: str | None, error: bool = False) -> None:
        self.estado.setText(texto or "")
        self.estado.setStyleSheet(f"color: {'#b02a37' if error else '#146c43'};")

    # --- copiar y guardar ---

    def copiar(self) -> None:
        if self.publicacion is None:
            return
        html = salida.html_chamilo(self.publicacion)
        datos = QMimeData()
        datos.setHtml(html)  # pegar en el editor: tabla
        datos.setText(html)  # pegar en «Código fuente»: el HTML
        QGuiApplication.clipboard().setMimeData(datos)
        self._mostrar_estado(
            "✔ Copiada. En el anuncio de Chamilo, pégala con Ctrl+V (o en «Código fuente»)."
        )
        self.publicado.emit()

    def guardar(self, formato: str) -> Path | None:
        if self.publicacion is None:
            return None
        nrc = cursos.obtener_curso(self.con, self.curso_id).nrc
        inicial = Path.home() / f"{nombre_de_archivo(self.publicacion, nrc)}.{formato}"
        ruta = self.dialogos.elegir_ruta_para_guardar(
            "Guardar publicación", inicial, FILTROS[formato]
        )
        if ruta is None:
            return None
        try:
            destino = salida.guardar(self.publicacion, formato, ruta)
        except OSError as error:
            self._mostrar_estado(f"No se guardó: {error}", error=True)
            return None
        self._mostrar_estado(f"✔ Guardado en {destino}")
        self.publicado.emit()
        return destino
