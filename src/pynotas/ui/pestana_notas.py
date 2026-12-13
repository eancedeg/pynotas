"""Pestaña Notas: se elige una rama del esquema a la izquierda y se ingresan sus notas."""

from PyQt6.QtCore import QModelIndex, Qt, pyqtSignal
from PyQt6.QtGui import QGuiApplication, QKeySequence
from PyQt6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QSplitter,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos import cursos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.dominio.decimales import formatear
from pynotas.dominio.esquema import Modo, Nodo, TipoNodo
from pynotas.dominio.rut import es_valido, normalizar
from pynotas.dominio.rut import formatear as formatear_rut
from pynotas.servicios import notas as sn
from pynotas.ui.modelos.notas import FIJAS, ModeloNotas
from pynotas.ui.modelos.notas_grupo import FIJAS_GRUPO, ModeloNotasGrupo

_CLAVE = Qt.ItemDataRole.UserRole


class TablaNotas(QTableView):
    """Tabla con el teclado de la planilla: Enter baja, Supr borra, Ctrl+V pega."""

    pegar = pyqtSignal()
    borrar = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.verticalHeader().setVisible(False)

    def bajar(self) -> None:
        actual = self.currentIndex()
        if actual.isValid() and actual.row() + 1 < self.model().rowCount():
            self.setCurrentIndex(actual.siblingAtRow(actual.row() + 1))

    def closeEditor(self, editor, pista) -> None:
        super().closeEditor(editor, pista)
        if pista == QAbstractItemDelegate.EndEditHint.SubmitModelCache:  # Enter
            self.bajar()

    def keyPressEvent(self, evento) -> None:
        if evento.matches(QKeySequence.StandardKey.Paste):
            self.pegar.emit()
        elif evento.matches(QKeySequence.StandardKey.Copy):
            self.copiar()
        elif evento.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.borrar.emit()
        elif evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Si se estaba editando, baja closeEditor; aquí solo sin editor abierto.
            if self.state() != QAbstractItemView.State.EditingState:
                self.bajar()
        else:
            super().keyPressEvent(evento)

    def copiar(self) -> None:
        indices = self.selectedIndexes()
        if not indices:
            return
        filas = sorted({i.row() for i in indices})
        cols = sorted({i.column() for i in indices})
        elegidos = {(i.row(), i.column()) for i in indices}
        modelo = self.model()
        lineas = [
            "\t".join(
                (modelo.data(modelo.index(f, c)) or "") if (f, c) in elegidos else "" for c in cols
            )
            for f in filas
        ]
        QGuiApplication.clipboard().setText("\n".join(lineas))


def ruts_del_bloque(bloque: list[list[str]]) -> list[str] | None:
    """Los RUT normalizados de la primera columna, o None si no es una columna de RUT.

    Se exige un bloque de al menos dos columnas y RUT de 8 caracteres o más, para
    no confundir una nota (1.60 → «160») con un RUT.
    """
    if not bloque or max(len(f) for f in bloque) < 2:
        return None
    ruts = []
    for fila in bloque:
        texto = fila[0].strip()
        if not texto:
            ruts.append("")
            continue
        if not es_valido(texto):
            return None
        rut = normalizar(texto)
        if len(rut) < 8:
            return None
        ruts.append(rut)
    return ruts if any(ruts) else None


def _titulo_nodo(nodo: Nodo, padre: Nodo | None) -> str:
    texto = nodo.nombre
    if padre is not None and padre.tipo is TipoNodo.PONDERACION and nodo.peso is not None:
        texto += f" · {formatear(nodo.peso)} %"
    if nodo.modo is Modo.GRUPAL:
        texto += " 👥"
    return texto


class PestanaNotas(QWidget):
    modificado = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.con = None
        self.curso_id: int | None = None
        self.solo_lectura = False
        self.clave: str | None = None
        self.calculo: sn.CalculoCurso | None = None
        self.aprobacion = None
        self.agrupacion: str | None = None

        self.arbol = QTreeWidget()
        self.arbol.setHeaderHidden(True)
        self.arbol.currentItemChanged.connect(self._al_elegir_rama)
        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(QLabel("<b>Evaluaciones</b>"))
        capa.addWidget(self.arbol)

        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color: #664d03;")
        self.mostrar_retirados = QCheckBox("Mostrar retirados")
        self.mostrar_retirados.setChecked(True)
        self.mostrar_retirados.toggled.connect(self._al_filtrar)
        self.colorear = QCheckBox("Colorear aprobados")
        self.colorear.setToolTip("Verde si la nota aprueba, rojo si no")
        self.colorear.setChecked(True)
        self.colorear.toggled.connect(self._al_colorear)
        self.ayuda = QLabel(
            "Enter baja · Supr borra · Ctrl+V pega desde Excel "
            "(si la 1.ª columna es el RUT, pega por RUT)"
        )
        self.ayuda.setStyleSheet("color: #6c757d;")
        arriba = QHBoxLayout()
        arriba.addWidget(self.ayuda, 1)
        arriba.addWidget(self.colorear)
        arriba.addWidget(self.mostrar_retirados)

        self.modelo = ModeloNotas(self)
        self.modelo.editar = self._editar
        self.tabla = TablaNotas()
        self.tabla.setModel(self.modelo)
        self.tabla.pegar.connect(self.pegar)
        self.tabla.borrar.connect(self.borrar_seleccion)
        cabecera = self.tabla.horizontalHeader()
        cabecera.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)

        self.tabla.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tabla.customContextMenuRequested.connect(self._menu_tabla)

        # Notas por grupo: se ve cuando la rama tiene evaluaciones grupales.
        self.modelo_grupos = ModeloNotasGrupo(self)
        self.modelo_grupos.editar = self._editar_grupo
        self.tabla_grupos = TablaNotas()
        self.tabla_grupos.setModel(self.modelo_grupos)
        self.tabla_grupos.pegar.connect(self.pegar_grupos)
        self.tabla_grupos.borrar.connect(self.borrar_grupos)
        self.tabla_grupos.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self.titulo_grupos = QLabel()
        self.titulo_grupos.setWordWrap(True)
        self.panel_grupos = QWidget()
        capa = QVBoxLayout(self.panel_grupos)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.titulo_grupos)
        capa.addWidget(self.tabla_grupos, 1)
        self.panel_grupos.hide()
        self.tablas = tablas = QSplitter()
        tablas.addWidget(self.tabla)
        tablas.addWidget(self.panel_grupos)
        tablas.setStretchFactor(0, 3)
        tablas.setStretchFactor(1, 1)

        self.estado = QLabel()
        self.estado.setWordWrap(True)

        derecha = QWidget()
        capa = QVBoxLayout(derecha)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addLayout(arriba)
        capa.addWidget(self.aviso)
        capa.addWidget(tablas, 1)
        capa.addWidget(self.estado)

        divisor = QSplitter()
        divisor.addWidget(izquierda)
        divisor.addWidget(derecha)
        divisor.setStretchFactor(1, 4)
        divisor.setSizes([220, 900])
        capa = QVBoxLayout(self)
        capa.addWidget(divisor)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool) -> None:
        if curso_id != self.curso_id:
            self.clave = None
        self.con, self.curso_id, self.solo_lectura = con, curso_id, solo_lectura
        self.modelo.solo_lectura = solo_lectura
        self.modelo_grupos.solo_lectura = solo_lectura
        self.aprobacion = cursos.obtener_curso(con, curso_id).nota_aprobacion
        self._al_colorear(self.colorear.isChecked())
        self._mostrar_estado(None)
        self.calculo = sn.calcular_curso(con, curso_id, incluir_retirados=True)
        self._llenar_arbol()
        self._mostrar_tabla()

    def limpiar(self) -> None:
        self.con = self.curso_id = self.calculo = self.clave = None
        self.arbol.clear()
        self.modelo.cargar(None, None)
        self.modelo_grupos.cargar([], [], [])
        self.panel_grupos.hide()

    def _llenar_arbol(self) -> None:
        esquema = self.calculo.esquema
        self.arbol.blockSignals(True)
        self.arbol.clear()

        def agregar(nodo: Nodo, padre_item, padre: Nodo | None):
            item = QTreeWidgetItem([_titulo_nodo(nodo, padre)])
            item.setData(0, _CLAVE, nodo.clave)
            if padre_item is None:
                self.arbol.addTopLevelItem(item)
            else:
                padre_item.addChild(item)
            for hijo in nodo.hijos:
                agregar(hijo, item, nodo)
            return item

        raiz = agregar(esquema.raiz, None, None)
        self.arbol.expandAll()
        claves = {n.clave for n in esquema.nodos()}
        if self.clave not in claves:  # por defecto, la primera rama (Solemnes)
            primera = esquema.raiz.hijos[0] if esquema.raiz.hijos else esquema.raiz
            self.clave = primera.clave
        actual = self._item_de(self.clave) or raiz
        self.arbol.setCurrentItem(actual)
        self.arbol.blockSignals(False)

    def _item_de(self, clave: str) -> QTreeWidgetItem | None:
        pila = [self.arbol.topLevelItem(i) for i in range(self.arbol.topLevelItemCount())]
        while pila:
            item = pila.pop()
            if item.data(0, _CLAVE) == clave:
                return item
            pila.extend(item.child(i) for i in range(item.childCount()))
        return None

    def elegir_rama(self, clave: str) -> None:
        item = self._item_de(clave)
        if item is not None:
            self.arbol.setCurrentItem(item)

    def _al_elegir_rama(self, item, _anterior) -> None:
        if item is None or self.calculo is None:
            return
        self.clave = item.data(0, _CLAVE)
        self._mostrar_estado(None)
        self._mostrar_tabla()

    def _mostrar_tabla(self) -> None:
        esquema = self.calculo.esquema
        sin_notas = not esquema.raiz.hijos
        if sin_notas:
            self.aviso.setText(
                "Este curso todavía no tiene evaluaciones: defínelas en la pestaña Esquema."
            )
        elif self.calculo.error:
            self.aviso.setText(
                f"⚠ Las notas se pueden ingresar, pero no se calculan: {self.calculo.error}. "
                "Corrígelo en la pestaña Esquema."
            )
        else:
            self.aviso.setText("")
        self.aviso.setVisible(bool(self.aviso.text()))
        numeros = sn.numeros_de_grupo(self.con, self.curso_id)
        self.modelo.cargar(self.calculo, None if sin_notas else self.clave, numeros)
        for c in range(len(FIJAS), self.modelo.columnCount()):
            self.tabla.setColumnWidth(c, max(self.tabla.columnWidth(c), 64))
        primera = self.modelo.index(0, len(FIJAS))
        if primera.isValid():
            self.tabla.setCurrentIndex(primera)
        self._mostrar_grupos()

    def _mostrar_grupos(self) -> None:
        grupales = [c.nodo for c in self.modelo.columnas if c.grupal]
        if not grupales:
            self.modelo_grupos.cargar([], [], [])
            self.panel_grupos.hide()
            return
        # Una tabla por agrupación: la de la primera evaluación grupal de la rama.
        self.agrupacion = grupales[0].agrupacion
        hojas = [n for n in grupales if n.agrupacion == self.agrupacion]
        filas = sn.notas_por_grupo(self.con, self.curso_id, self.agrupacion)
        self.modelo_grupos.cargar(filas, hojas, [id_de_clave(n.clave) for n in hojas])
        if filas:
            self.titulo_grupos.setText(
                f"<b>Notas por grupo</b> ({self.agrupacion}): se ven en cada integrante"
            )
        else:
            self.titulo_grupos.setText(
                f"<b>Notas por grupo</b><br>Todavía no hay grupos en «{self.agrupacion}»: "
                "fórmalos en la pestaña Grupos."
            )
        self.panel_grupos.show()
        # Que la tabla de grupos se vea entera al abrir la rama.
        ancho = (
            self.tabla_grupos.horizontalHeader().length()
            + 2 * self.tabla_grupos.frameWidth()
            + self.tabla_grupos.verticalScrollBar().sizeHint().width()
        )
        total = sum(self.tablas.sizes()) or self.tablas.width()
        if total > ancho:
            self.tablas.setSizes([total - ancho, ancho])

    def _al_colorear(self, colorear: bool) -> None:
        self.modelo.fijar_aprobacion(self.aprobacion if colorear else None)
        self.modelo_grupos.fijar_aprobacion(self.aprobacion if colorear else None)

    def _al_filtrar(self, mostrar: bool) -> None:
        self.modelo.fijar_mostrar_retirados(mostrar)

    def _recalcular(self) -> None:
        self.calculo = sn.calcular_curso(self.con, self.curso_id, incluir_retirados=True)
        self.modelo.actualizar(self.calculo, sn.numeros_de_grupo(self.con, self.curso_id))
        if self.modelo_grupos.hojas:
            self.modelo_grupos.actualizar(
                sn.notas_por_grupo(self.con, self.curso_id, self.agrupacion)
            )

    def _mostrar_estado(self, texto: str | None, error: bool = False) -> None:
        self.estado.setText(texto or "")
        self.estado.setStyleSheet(f"color: {'#b02a37' if error else '#146c43'};")
        self.estado.setVisible(bool(texto))

    # --- editar ---

    def _editar(self, fila: sn.FilaCurso, hoja: Nodo, texto: str) -> bool:
        if self.solo_lectura:
            return False
        e = fila.estudiante
        try:
            sn.ingresar_nota(self.con, e.id, id_de_clave(hoja.clave), texto)
        except ValueError as error:
            self._mostrar_estado(
                f"No se guardó la nota de {e.apellidos}, {e.nombres} en {hoja.nombre}: {error}",
                error=True,
            )
            return False
        mensaje = None
        if hoja.modo is Modo.GRUPAL:
            if texto.strip():
                mensaje = (
                    f"✎ {e.apellidos}, {e.nombres} tiene nota individual en {hoja.nombre}: "
                    "reemplaza a la de su grupo (clic derecho para volver a la del grupo)."
                )
            else:
                mensaje = f"✔ {e.apellidos}, {e.nombres} volvió a la nota de su grupo."
        self._mostrar_estado(mensaje)
        self._recalcular()
        self.modificado.emit()
        return True

    def _menu_tabla(self, posicion) -> None:
        excepciones = self._excepciones_seleccionadas()
        if not excepciones or self.solo_lectura:
            return
        menu = QMenu(self.tabla)
        texto = "Volver a la nota del grupo"
        if len(excepciones) > 1:
            texto += f" ({len(excepciones)} notas)"
        menu.addAction(texto, self.volver_al_grupo)
        menu.exec(self.tabla.viewport().mapToGlobal(posicion))

    def _excepciones_seleccionadas(self) -> list[QModelIndex]:
        return [
            i
            for i in self.tabla.selectedIndexes()
            if (c := self.modelo.celda(i)) is not None and c.fuente is sn.Fuente.EXCEPCION
        ]

    def volver_al_grupo(self) -> None:
        destinos = [(i, "") for i in self._excepciones_seleccionadas()]
        if destinos and not self.solo_lectura:
            self._aplicar(
                destinos, 0, "quitaron" if len(destinos) != 1 else "quitó",
                " Vuelven a tener la nota de su grupo.",
            )  # fmt: skip

    def _cambios(self, destinos: list[tuple[QModelIndex, str]]) -> list[sn.Cambio]:
        cambios = []
        for indice, texto in destinos:
            fila = self.modelo.fila(indice.row())
            hoja = self.modelo.columna(indice.column()).nodo
            cambios.append(sn.Cambio(fila.estudiante.id, id_de_clave(hoja.clave), texto))
        return cambios

    def _aplicar(
        self, destinos: list[tuple[QModelIndex, str]], omitidas: int, verbo: str, extra: str = ""
    ) -> bool:
        """Guarda las notas (todo o nada) y muestra el resultado; devuelve si se guardaron."""
        if not destinos:
            if omitidas:
                self._mostrar_estado(
                    "Esas celdas no se pegan aquí: son resultados, o notas grupales "
                    "(esas se pegan en la tabla de grupos).",
                    error=True,
                )
            return False
        try:
            sn.ingresar_varias(self.con, self._cambios(destinos))
        except sn.NotasInvalidas as error:
            lineas = []
            for posicion, motivo in error.errores[:3]:
                indice = destinos[posicion][0]
                e = self.modelo.fila(indice.row()).estudiante
                hoja = self.modelo.columna(indice.column()).nodo
                lineas.append(f"{e.apellidos}, {e.nombres} en {hoja.nombre}: {motivo}")
            if len(error.errores) > 3:
                lineas.append(f"y {len(error.errores) - 3} más")
            self._mostrar_estado("No se guardó ninguna nota. " + " · ".join(lineas), error=True)
            return False
        texto = f"✔ Se {verbo} {len(destinos)} " + ("nota" if len(destinos) == 1 else "notas")
        if omitidas:
            texto += (
                f" · {omitidas} celdas omitidas (resultados, o notas grupales: "
                "esas se pegan en la tabla de grupos)"
            )
        self._mostrar_estado(texto + "." + extra)
        self._recalcular()
        self.modificado.emit()
        return True

    def pegar(self, texto: str | None = None) -> None:
        if self.solo_lectura:
            return
        if texto is None:
            texto = QGuiApplication.clipboard().text()
        bloque = [linea.split("\t") for linea in texto.replace("\r", "").rstrip("\n").split("\n")]
        if not bloque or bloque == [[""]]:
            return
        seleccion = self.tabla.selectedIndexes()
        if ruts_del_bloque(bloque) is not None:
            self._pegar_por_rut(bloque, seleccion)
            return
        if len(bloque) == 1 and len(bloque[0]) == 1 and len(seleccion) > 1:
            # Un solo valor sobre varias celdas: se repite en todas, como en Excel.
            objetivos = [(i, bloque[0][0]) for i in seleccion]
        else:
            inicio = (
                min(seleccion, key=lambda i: (i.row(), i.column()))
                if seleccion
                else (self.tabla.currentIndex())
            )
            if not inicio.isValid():
                return
            disponibles = self.modelo.rowCount() - inicio.row()
            if len(bloque) > disponibles:
                # Pegar es por posición: si sobran filas, algo no calza (por ejemplo,
                # filas ocultas en la planilla, que también se copian). Mejor no pegar.
                self._mostrar_estado(
                    f"No se pegó nada: el bloque tiene {len(bloque)} filas y desde aquí hay "
                    f"{disponibles} {'estudiante' if disponibles == 1 else 'estudiantes'}. "
                    "Revisa si la planilla tiene filas ocultas (también se copian) o "
                    "estudiantes que no están en este curso.",
                    error=True,
                )
                return
            objetivos = []
            for df, valores in enumerate(bloque):
                for dc, valor in enumerate(valores):
                    indice = self.modelo.index(inicio.row() + df, inicio.column() + dc)
                    if indice.isValid():
                        objetivos.append((indice, valor.strip()))
        destinos = [(i, v) for i, v in objetivos if self.modelo.es_pegable(i)]
        omitidas = sum(1 for i, v in objetivos if not self.modelo.es_pegable(i) and v)
        self._aplicar(destinos, omitidas, "pegaron" if len(destinos) != 1 else "pegó")

    def _pegar_por_rut(self, bloque: list[list[str]], seleccion) -> None:
        """Primera columna RUT, el resto notas: cada fila va al estudiante con ese RUT."""
        inicio = (
            min(seleccion, key=lambda i: i.column()) if seleccion else self.tabla.currentIndex()
        )
        if not inicio.isValid() or self.modelo.columna(inicio.column()) is None:
            self._mostrar_estado(
                "Para pegar por RUT, ubícate en la columna de la primera nota (por ejemplo "
                "Solemne 1) y vuelve a pegar.",
                error=True,
            )
            return
        ruts = ruts_del_bloque(bloque)
        repetidos = sorted({r for r in ruts if r and ruts.count(r) > 1})
        if repetidos:
            self._mostrar_estado(
                "No se pegó nada: el bloque repite el RUT "
                + ", ".join(formatear_rut(r) for r in repetidos),
                error=True,
            )
            return
        filas = {self.modelo.fila(f).estudiante.rut: f for f in range(self.modelo.rowCount())}
        objetivos, ajenos = [], []
        for rut, valores in zip(ruts, bloque, strict=True):
            if not rut:
                continue  # fila vacía
            if rut not in filas:
                ajenos.append(rut)
                continue
            for dc, valor in enumerate(valores[1:]):
                indice = self.modelo.index(filas[rut], inicio.column() + dc)
                if indice.isValid():
                    objetivos.append((indice, valor.strip()))
        destinos = [(i, v) for i, v in objetivos if self.modelo.es_pegable(i)]
        omitidas = sum(1 for i, v in objetivos if not self.modelo.es_pegable(i) and v)
        extra = " Pegado por RUT."
        if ajenos:
            lista = ", ".join(formatear_rut(r) for r in ajenos[:5])
            if len(ajenos) > 5:
                lista += f" y {len(ajenos) - 5} más"
            extra += (
                f" {len(ajenos)} "
                + ("RUT no está" if len(ajenos) == 1 else "RUT no están")
                + f" en este curso (o están ocultos) y se omitieron: {lista}."
            )
        self._aplicar(destinos, omitidas, "pegaron" if len(destinos) != 1 else "pegó", extra)

    def borrar_seleccion(self) -> None:
        if self.solo_lectura:
            return
        seleccion = self.tabla.selectedIndexes()
        destinos = [
            (i, "")
            for i in seleccion
            if (self.modelo.es_pegable(i) and self.modelo.data(i))
            or ((c := self.modelo.celda(i)) is not None and c.fuente is sn.Fuente.EXCEPCION)
        ]
        if destinos:
            self._aplicar(destinos, 0, "borraron" if len(destinos) != 1 else "borró")

    # --- notas por grupo ---

    def _editar_grupo(self, fila: sn.FilaGrupo, hoja: Nodo, texto: str) -> bool:
        if self.solo_lectura:
            return False
        try:
            sn.ingresar_nota_grupo(self.con, fila.grupo.id, id_de_clave(hoja.clave), texto)
        except ValueError as error:
            self._mostrar_estado(
                f"No se guardó la nota del {fila.grupo.titulo} en {hoja.nombre}: {error}",
                error=True,
            )
            return False
        self._mostrar_estado(None)
        self._recalcular()
        self.modificado.emit()
        return True

    def _aplicar_grupos(self, destinos: list[tuple[QModelIndex, str]], verbo: str) -> None:
        cambios = []
        for indice, texto in destinos:
            _, evaluacion_id = self.modelo_grupos.hoja(indice.column())
            fila = self.modelo_grupos.fila(indice.row())
            cambios.append(sn.CambioGrupo(fila.grupo.id, evaluacion_id, texto))
        try:
            sn.ingresar_varias_grupo(self.con, cambios)
        except sn.NotasInvalidas as error:
            lineas = []
            for posicion, motivo in error.errores[:3]:
                indice = destinos[posicion][0]
                g = self.modelo_grupos.fila(indice.row()).grupo
                hoja, _ = self.modelo_grupos.hoja(indice.column())
                lineas.append(f"{g.titulo} en {hoja.nombre}: {motivo}")
            self._mostrar_estado("No se guardó ninguna nota. " + " · ".join(lineas), error=True)
            return
        n = len(destinos)
        self._mostrar_estado(f"✔ Se {verbo} {n} {'nota' if n == 1 else 'notas'} de grupo.")
        self._recalcular()
        self.modificado.emit()

    def pegar_grupos(self, texto: str | None = None) -> None:
        """Pega por posición, en el orden de los grupos (Grupo 1, 2, …)."""
        if self.solo_lectura:
            return
        if texto is None:
            texto = QGuiApplication.clipboard().text()
        lineas = texto.replace("\r", "").rstrip("\n").split("\n")
        bloque = [linea.split("\t") for linea in lineas]
        if not bloque or bloque == [[""]]:
            return
        modelo = self.modelo_grupos
        seleccion = self.tabla_grupos.selectedIndexes()
        inicio = self.tabla_grupos.currentIndex()
        if seleccion:
            inicio = min(seleccion, key=lambda i: (i.row(), i.column()))
        if not inicio.isValid() or inicio.column() < len(FIJAS_GRUPO):
            self._mostrar_estado(
                "Ubícate en la columna de la primera nota del grupo y vuelve a pegar.", error=True
            )
            return
        if len(bloque) == 1 and len(bloque[0]) == 1 and len(seleccion) > 1:
            valor = bloque[0][0].strip()
            destinos = [(i, valor) for i in seleccion if modelo.es_editable(i)]
        else:
            disponibles = modelo.rowCount() - inicio.row()
            if len(bloque) > disponibles:
                self._mostrar_estado(
                    f"No se pegó nada: el bloque tiene {len(bloque)} filas y desde aquí hay "
                    f"{disponibles} grupos.",
                    error=True,
                )
                return
            destinos = []
            for df, valores in enumerate(bloque):
                for dc, valor in enumerate(valores):
                    i = modelo.index(inicio.row() + df, inicio.column() + dc)
                    if modelo.es_editable(i):
                        destinos.append((i, valor.strip()))
        if destinos:
            self._aplicar_grupos(destinos, "pegaron" if len(destinos) != 1 else "pegó")

    def borrar_grupos(self) -> None:
        if self.solo_lectura:
            return
        destinos = [
            (i, "")
            for i in self.tabla_grupos.selectedIndexes()
            if self.modelo_grupos.es_editable(i) and self.modelo_grupos.data(i)
        ]
        if destinos:
            self._aplicar_grupos(destinos, "borraron" if len(destinos) != 1 else "borró")
