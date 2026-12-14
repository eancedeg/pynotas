"""Pestaña Esquema: árbol de evaluación, propiedades de cada evaluación y reglas del examen."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QBrush, QColor
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos.plantillas import PlantillaExistente
from pynotas.dominio.decimales import ValorDecimalInvalido, formatear, leer_decimal
from pynotas.dominio.esquema import EsquemaInvalido, Gravedad, Modo, Redondeo, TipoNodo
from pynotas.dominio.reglas import (
    MINIMO_COMPONENTES_POR_DEFECTO,
    NP_MINIMA_POR_DEFECTO,
    PUNTOS_MAXIMO_POR_DEFECTO,
)
from pynotas.ui.dialogos import Dialogos
from pynotas.ui.editor_esquema import EditorEsquema

TIPOS = {
    TipoNodo.NOTA: "Nota",
    TipoNodo.PROMEDIO: "Promedio simple",
    TipoNodo.PONDERACION: "Ponderación",
}
REDONDEOS = {
    Redondeo.AL_INGRESAR: "Al ingresar la nota",
    Redondeo.AL_RESULTADO: "Al calcular el resultado",
    Redondeo.NUNCA: "Nunca",
}
COLOR_ERROR = QColor("#b02a37")
COLOR_AVISO = QColor("#997404")
_CLAVE = Qt.ItemDataRole.UserRole


def _se_borraran(notas: int) -> str:
    if notas == 1:
        return "Se borrará 1 nota ingresada."
    return f"Se borrarán {notas} notas ingresadas."


class PestanaEsquema(QWidget):
    modificado = pyqtSignal()

    def __init__(self, dialogos: Dialogos, parent=None):
        super().__init__(parent)
        self.dialogos = dialogos
        self.editor: EditorEsquema | None = None
        self.solo_lectura = False
        self._cargando = False
        self._examen_pendiente: str | None = None  # elegido, pero sin reglas activas aún
        self._construir()

    # --- construcción ---

    def _construir(self) -> None:
        self.boton_plantilla = QPushButton("Aplicar plantilla…")
        self.boton_copiar = QPushButton("Copiar de otro curso…")
        self.boton_guardar_plantilla = QPushButton("Guardar como plantilla…")
        self.boton_plantilla.clicked.connect(self.aplicar_plantilla)
        self.boton_copiar.clicked.connect(self.copiar_de_otro_curso)
        self.boton_guardar_plantilla.clicked.connect(self.guardar_como_plantilla)
        arriba = QHBoxLayout()
        for b in (self.boton_plantilla, self.boton_copiar, self.boton_guardar_plantilla):
            arriba.addWidget(b)
        arriba.addStretch()

        self.arbol = QTreeWidget()
        self.arbol.setHeaderLabels(["Evaluación", "Peso", "Tipo", "Modo"])
        self.arbol.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in (1, 2, 3):
            self.arbol.header().setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.arbol.currentItemChanged.connect(lambda *_: self._mostrar_seleccion())

        self.boton_nota = QPushButton("+ Nota")
        self.boton_nota.setToolTip("Agrega una nota dentro de la evaluación seleccionada")
        self.boton_grupo = QPushButton("+ Grupo de evaluaciones")
        self.boton_grupo.setToolTip("Agrega un promedio (por ejemplo Solemnes) para agrupar notas")
        self.boton_quitar = QPushButton("Quitar")
        self.boton_subir = QPushButton("↑")
        self.boton_bajar = QPushButton("↓")
        self.boton_mover = QPushButton("Mover a…")
        self.boton_subir.setToolTip("Subir")
        self.boton_bajar.setToolTip("Bajar")
        self.boton_nota.clicked.connect(
            lambda: self._operar(self.editor.agregar_nota, self._clave())
        )
        self.boton_grupo.clicked.connect(
            lambda: self._operar(self.editor.agregar_grupo, self._clave())
        )
        self.boton_quitar.clicked.connect(self.quitar)
        self.boton_subir.clicked.connect(
            lambda: self._operar(self.editor.desplazar, self._clave(), -1)
        )
        self.boton_bajar.clicked.connect(
            lambda: self._operar(self.editor.desplazar, self._clave(), 1)
        )
        self.boton_mover.clicked.connect(self.mover)
        botones = QHBoxLayout()
        for b in (self.boton_nota, self.boton_grupo, self.boton_quitar, self.boton_subir,
                  self.boton_bajar, self.boton_mover):  # fmt: skip
            botones.addWidget(b)
        botones.addStretch()

        self.problemas = QListWidget()
        self.problemas.setMaximumHeight(110)
        self.problemas.itemClicked.connect(self._ir_al_problema)

        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.arbol)
        capa.addLayout(botones)
        capa.addWidget(QLabel("Revisión del esquema:"))
        capa.addWidget(self.problemas)

        # Propiedades de la evaluación seleccionada
        self.nombre = QLineEdit()
        self.nombre.editingFinished.connect(self._al_renombrar)
        self.tipo = QComboBox()
        for tipo, texto in TIPOS.items():
            self.tipo.addItem(texto, tipo)
        self.tipo.activated.connect(self._al_cambiar_tipo)
        self.peso = QLineEdit()
        self.peso.setPlaceholderText("%")
        self.peso.editingFinished.connect(self._al_cambiar_peso)
        self.modo = QComboBox()
        self.modo.addItem("Individual", Modo.INDIVIDUAL)
        self.modo.addItem("Grupal", Modo.GRUPAL)
        self.modo.activated.connect(self._al_cambiar_modo)
        self.agrupacion = QComboBox()
        self.agrupacion.setEditable(True)
        self.agrupacion.setToolTip("Agrupación de estudiantes que usa esta evaluación")
        self.agrupacion.activated.connect(self._al_cambiar_modo)
        self.redondeo = QComboBox()
        self.redondeo.activated.connect(self._al_cambiar_redondeo)
        self.decimales = QSpinBox()
        self.decimales.setRange(0, 4)
        self.decimales.editingFinished.connect(self._al_cambiar_redondeo)
        self.recuperativa = QCheckBox("Es recuperativa: reemplaza a la nota más baja")
        self.recuperativa.clicked.connect(self._al_marcar_recuperativa)
        self.puntos_extra = QCheckBox("Son puntos extra: se suman al promedio (tope 7,0)")
        self.puntos_extra.setToolTip(
            "Décimas por participación: no se promedian, se suman al resultado antes de "
            "redondearlo. Vacíos valen 0."
        )
        self.puntos_extra.clicked.connect(self._al_marcar_puntos_extra)
        self.maximo_puntos = QLineEdit()
        self.maximo_puntos.setMaximumWidth(60)
        self.maximo_puntos.setToolTip("Máximo de puntos extra que se pueden anotar")
        self.maximo_puntos.editingFinished.connect(self._al_marcar_puntos_extra)
        self.fila_puntos = QWidget()
        capa_puntos = QHBoxLayout(self.fila_puntos)
        capa_puntos.setContentsMargins(0, 0, 0, 0)
        capa_puntos.addWidget(self.puntos_extra)
        capa_puntos.addWidget(QLabel("máximo:"))
        capa_puntos.addWidget(self.maximo_puntos)
        capa_puntos.addStretch()
        self.error = QLabel()
        self.error.setStyleSheet("color: #b02a37;")
        self.error.setWordWrap(True)
        self.error.hide()

        self.formulario = QGroupBox("Evaluación seleccionada")
        form = QFormLayout(self.formulario)
        form.addRow("Nombre:", self.nombre)
        form.addRow("Tipo:", self.tipo)
        form.addRow("Peso (%):", self.peso)
        form.addRow("Modo:", self.modo)
        self.nota_modo = QLabel()
        self.nota_modo.setStyleSheet("color: #664d03; font-size: 11px;")
        form.addRow(self.nota_modo)
        form.addRow("Agrupación:", self.agrupacion)
        form.addRow("Redondeo:", self.redondeo)
        form.addRow("Decimales:", self.decimales)
        form.addRow(self.recuperativa)
        form.addRow(self.fila_puntos)

        # Examen y reglas
        self.examen = QComboBox()
        self.examen.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.examen.setMinimumContentsLength(14)
        self.examen.activated.connect(self._al_configurar_examen)
        self.eximicion = QCheckBox("Eximición")
        self.eximicion.clicked.connect(self._al_configurar_examen)
        self.np_minima = QLineEdit()
        self.np_minima.editingFinished.connect(self._al_configurar_examen)
        self.minimo_componentes = QLineEdit()
        self.minimo_componentes.editingFinished.connect(self._al_configurar_examen)
        self.nota_requerida = QCheckBox("Calcular la nota requerida en el examen")
        self.nota_requerida.clicked.connect(self._al_configurar_examen)
        self.reglas = QGroupBox("Examen y reglas")
        reglas = QFormLayout(self.reglas)
        reglas.addRow("Examen:", self.examen)
        reglas.addRow(self.eximicion)
        reglas.addRow("NP mínima para eximirse:", self.np_minima)
        reglas.addRow("Mínimo en cada componente:", self.minimo_componentes)
        reglas.addRow(self.nota_requerida)

        derecha = QWidget()
        capa = QVBoxLayout(derecha)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.formulario)
        capa.addWidget(self.reglas)
        capa.addWidget(self.error)
        capa.addStretch()

        divisor = QSplitter()
        divisor.addWidget(izquierda)
        divisor.addWidget(derecha)
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 2)

        capa = QVBoxLayout(self)
        capa.addLayout(arriba)
        capa.addWidget(divisor)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool) -> None:
        self.editor = EditorEsquema(con, curso_id)
        self._examen_pendiente = None
        self.solo_lectura = solo_lectura
        self._mostrar_error(None)
        self._refrescar(seleccionar=self.editor.esquema.raiz.clave)

    def limpiar(self) -> None:
        self.editor = None
        self.arbol.clear()
        self.problemas.clear()

    def _clave(self) -> str | None:
        item = self.arbol.currentItem()
        return None if item is None else item.data(0, _CLAVE)

    def seleccionar(self, clave: str) -> None:
        for item in self._items():
            if item.data(0, _CLAVE) == clave:
                self.arbol.setCurrentItem(item)
                return

    def _items(self):
        pendientes = [self.arbol.topLevelItem(i) for i in range(self.arbol.topLevelItemCount())]
        while pendientes:
            item = pendientes.pop(0)
            yield item
            pendientes.extend(item.child(i) for i in range(item.childCount()))

    def _refrescar(self, seleccionar: str | None = None) -> None:
        seleccionar = seleccionar or self._clave()
        problemas = self.editor.problemas()
        por_nodo: dict[str, list] = {}
        for p in problemas:
            por_nodo.setdefault(p.clave, []).append(p)

        self._cargando = True
        self.arbol.clear()
        self._agregar_item(self.arbol, self.editor.esquema.raiz, None, por_nodo)
        self.arbol.expandAll()
        self._cargando = False

        self.problemas.clear()
        for p in sorted(problemas, key=lambda p: p.gravedad is not Gravedad.ERROR):
            icono = "✖" if p.gravedad is Gravedad.ERROR else "⚠"
            item = QListWidgetItem(f"{icono} {p.mensaje}")
            item.setForeground(QBrush(COLOR_ERROR if p.gravedad is Gravedad.ERROR else COLOR_AVISO))
            item.setData(_CLAVE, p.clave)
            self.problemas.addItem(item)
        if not problemas:
            self.problemas.addItem("✔ El esquema está completo y sus pesos suman 100 %.")

        self._mostrar_reglas()
        self.seleccionar(seleccionar)
        self._mostrar_seleccion()

    def _agregar_item(self, padre_widget, nodo, padre, por_nodo) -> None:
        peso = ""
        if padre is not None and padre.tipo is TipoNodo.PONDERACION:
            peso = "—" if nodo.peso is None else f"{formatear(nodo.peso)} %"
        tipo = TIPOS[nodo.tipo]
        if self.editor.es_recuperativa(nodo.clave):
            tipo += " · recuperativa"
        if self.editor.es_puntos_extra(nodo.clave):
            tipo += " · puntos extra"
        if nodo.clave == self.editor.examen:
            tipo += " · examen"
        modo = "Grupal" if nodo.modo is Modo.GRUPAL else "Individual"
        if nodo.modo is Modo.GRUPAL and nodo.agrupacion != "Grupos":
            modo += f" ({nodo.agrupacion})"
        item = QTreeWidgetItem(padre_widget, [nodo.nombre, peso, tipo, modo])
        item.setData(0, _CLAVE, nodo.clave)
        problemas = por_nodo.get(nodo.clave, [])
        if problemas:
            grave = any(p.gravedad is Gravedad.ERROR for p in problemas)
            item.setForeground(0, QBrush(COLOR_ERROR if grave else COLOR_AVISO))
            item.setToolTip(0, "\n".join(p.mensaje for p in problemas))
        for hijo in nodo.hijos:
            self._agregar_item(item, hijo, nodo, por_nodo)

    def _mostrar_seleccion(self) -> None:
        if self._cargando or self.editor is None:
            return
        clave = self._clave()
        hay = clave is not None
        editable = hay and not self.solo_lectura
        for w in (self.boton_plantilla, self.boton_copiar):
            w.setEnabled(not self.solo_lectura)
        self.formulario.setEnabled(editable)
        self.reglas.setEnabled(not self.solo_lectura)
        es_raiz = hay and clave == self.editor.esquema.raiz.clave
        self.boton_nota.setEnabled(not self.solo_lectura)
        self.boton_grupo.setEnabled(not self.solo_lectura)
        for b in (self.boton_quitar, self.boton_subir, self.boton_bajar, self.boton_mover):
            b.setEnabled(editable and not es_raiz)
        if not hay:
            return

        nodo = self.editor.nodo(clave)
        padre = self.editor.padre(clave)
        self.nombre.setText(nodo.nombre)
        self.tipo.setCurrentIndex(self.tipo.findData(nodo.tipo))
        con_peso = padre is not None and padre.tipo is TipoNodo.PONDERACION
        self.peso.setEnabled(con_peso)
        self.peso.setText("" if nodo.peso is None or not con_peso else formatear(nodo.peso))
        self.peso.setToolTip("" if con_peso else "Solo lleva peso dentro de una ponderación")
        self.modo.setCurrentIndex(self.modo.findData(nodo.modo))
        heredado = self._grupal_por(clave)
        self.modo.setEnabled(heredado is None)
        explicacion = (
            ""
            if heredado is None
            else f"Es grupal porque está dentro de «{heredado.nombre}», que es grupal. "
            f"Para que sea individual, selecciona «{heredado.nombre}» y cámbialo a Individual; "
            "después vuelve aquí y cámbiala a Individual."
        )
        self.nota_modo.setText("" if heredado is None else f"ⓘ Grupal por «{heredado.nombre}»")
        self.nota_modo.setToolTip(explicacion)
        self.nota_modo.setVisible(heredado is not None)
        self.modo.setToolTip(explicacion)
        self.agrupacion.clear()
        self.agrupacion.addItems(self.editor.agrupaciones())
        self.agrupacion.setCurrentText(nodo.agrupacion or "Grupos")
        self.agrupacion.setEnabled(nodo.modo is Modo.GRUPAL and self.modo.isEnabled())
        self.redondeo.clear()
        opciones = (
            [Redondeo.AL_INGRESAR, Redondeo.NUNCA]
            if nodo.es_hoja
            else [Redondeo.AL_RESULTADO, Redondeo.NUNCA]
        )
        for r in opciones:
            self.redondeo.addItem(REDONDEOS[r], r)
        self.redondeo.setCurrentIndex(max(0, self.redondeo.findData(nodo.redondeo)))
        self.decimales.setValue(nodo.decimales)
        puede = self.editor.puede_ser_recuperativa(clave)
        self.recuperativa.setVisible(puede)
        self.recuperativa.setChecked(self.editor.es_recuperativa(clave))
        if puede:
            self.recuperativa.setText(
                f"Es recuperativa: reemplaza a la nota más baja de «{padre.nombre}»"
            )
            self.puntos_extra.setText(f"Son puntos extra: se suman a «{padre.nombre}» (tope 7,0)")
        self.fila_puntos.setVisible(puede)
        regla = self.editor.puntos_extra(clave)
        self.puntos_extra.setChecked(regla is not None)
        self.maximo_puntos.setText(formatear(regla.maximo if regla else PUNTOS_MAXIMO_POR_DEFECTO))
        self.maximo_puntos.setEnabled(regla is not None and not self.solo_lectura)
        self.puntos_extra.setEnabled(not self.solo_lectura)

    def _grupal_por(self, clave: str):
        """El antepasado grupal más alto que obliga a esta evaluación a ser grupal, si hay."""
        culpable = None
        padre = self.editor.padre(clave)
        while padre is not None:
            if padre.modo is Modo.GRUPAL:
                culpable = padre
            padre = self.editor.padre(padre.clave)
        return culpable

    def _mostrar_reglas(self) -> None:
        self.examen.clear()
        self.examen.addItem("(sin examen)", None)
        for nodo in self.editor.candidatos_a_examen():
            self.examen.addItem(nodo.nombre, nodo.clave)
        examen = self.editor.examen or self._examen_pendiente or self._examen_probable()
        self.examen.setCurrentIndex(max(0, self.examen.findData(examen)))
        exi = self.editor.eximicion
        self.eximicion.setChecked(exi is not None)
        self.np_minima.setText(formatear(exi.np_minima if exi else NP_MINIMA_POR_DEFECTO))
        self.minimo_componentes.setText(
            formatear(exi.minimo_componentes if exi else MINIMO_COMPONENTES_POR_DEFECTO)
        )
        self.nota_requerida.setChecked(self.editor.nota_requerida is not None)
        hay_examen = self.editor.examen is not None or self.examen.count() > 1
        for w in (self.eximicion, self.nota_requerida, self.np_minima, self.minimo_componentes):
            w.setEnabled(hay_examen)
        self.np_minima.setEnabled(exi is not None)
        self.minimo_componentes.setEnabled(exi is not None)

    def _examen_probable(self) -> str | None:
        """Preselecciona la nota de la nota final que se llame «Examen…»."""
        for nodo in self.editor.candidatos_a_examen():
            if nodo.nombre.casefold().startswith("examen"):
                return nodo.clave
        return None

    # --- operaciones ---

    def _mostrar_error(self, texto: str | None) -> None:
        self.error.setStyleSheet("color: #b02a37;")
        self.error.setText(texto or "")
        self.error.setVisible(bool(texto))

    def _mostrar_mensaje(self, texto: str) -> None:
        self.error.setStyleSheet("color: #146c43;")
        self.error.setText(texto)
        self.error.setVisible(True)

    def _operar(self, operacion, *argumentos) -> None:
        if self.editor is None or self.solo_lectura or self._cargando:
            return
        try:
            seleccion = operacion(*argumentos)
        except (EsquemaInvalido, ValueError) as error:
            self._mostrar_error(str(error))
            self._refrescar()
            return
        self._mostrar_error(None)
        self._refrescar(seleccionar=seleccion if isinstance(seleccion, str) else None)
        self.modificado.emit()

    def _al_renombrar(self) -> None:
        clave = self._clave()
        if clave and self.nombre.text() != self.editor.nodo(clave).nombre:
            self._operar(self.editor.renombrar, clave, self.nombre.text())

    def _al_cambiar_tipo(self) -> None:
        clave = self._clave()
        tipo = self.tipo.currentData()
        if clave and tipo is not self.editor.nodo(clave).tipo:
            self._operar(self.editor.cambiar_tipo, clave, tipo)

    def _al_cambiar_peso(self) -> None:
        clave = self._clave()
        if not clave or not self.peso.isEnabled():
            return
        texto = self.peso.text().replace("%", "").strip()
        try:
            peso = leer_decimal(texto) if texto else None
        except ValorDecimalInvalido:
            self._mostrar_error(
                f"«{self.peso.text()}» no es un peso válido; usa por ejemplo 36 o 33,3"
            )
            return
        if peso != self.editor.nodo(clave).peso:
            self._operar(self.editor.cambiar_peso, clave, peso)

    def _al_cambiar_modo(self) -> None:
        clave = self._clave()
        if not clave:
            return
        modo = self.modo.currentData()
        agrupacion = self.agrupacion.currentText().strip() or "Grupos"
        nodo = self.editor.nodo(clave)
        if modo is not nodo.modo or (modo is Modo.GRUPAL and agrupacion != nodo.agrupacion):
            self._operar(self.editor.cambiar_modo, clave, modo, agrupacion)

    def _al_cambiar_redondeo(self) -> None:
        clave = self._clave()
        if not clave or self.redondeo.currentData() is None:
            return
        nodo = self.editor.nodo(clave)
        redondeo, decimales = self.redondeo.currentData(), self.decimales.value()
        if (redondeo, decimales) != (nodo.redondeo, nodo.decimales):
            self._operar(self.editor.cambiar_redondeo, clave, redondeo, decimales)

    def _al_marcar_recuperativa(self) -> None:
        clave = self._clave()
        if clave:
            self._operar(self.editor.marcar_recuperativa, clave, self.recuperativa.isChecked())

    def _al_marcar_puntos_extra(self) -> None:
        clave = self._clave()
        if not clave or self._cargando or self.editor is None:
            return
        activa = self.puntos_extra.isChecked()
        try:
            maximo = leer_decimal(self.maximo_puntos.text())
        except ValueError:
            self._mostrar_error("El máximo de puntos extra debe ser un número, como 0,8")
            return
        regla = self.editor.puntos_extra(clave)
        if regla is not None and activa and regla.maximo == maximo:
            return  # nada cambió
        self._operar(self.editor.marcar_puntos_extra, clave, activa, maximo)

    def _al_configurar_examen(self) -> None:
        if self.editor is None or self._cargando:
            return
        try:
            np_minima = leer_decimal(self.np_minima.text())
            minimo = leer_decimal(self.minimo_componentes.text())
        except ValorDecimalInvalido as error:
            self._mostrar_error(str(error))
            return
        actual = self.editor.eximicion
        self._examen_pendiente = self.examen.currentData()
        datos = (
            self.examen.currentData(),
            self.eximicion.isChecked(),
            self.nota_requerida.isChecked(),
        )
        previos = (self.editor.examen, actual is not None, self.editor.nota_requerida is not None)
        umbrales_iguales = actual is None or (actual.np_minima, actual.minimo_componentes) == (
            np_minima,
            minimo,
        )
        if datos == previos and umbrales_iguales:
            return
        self._operar(
            lambda: self.editor.configurar_examen(
                datos[0],
                eximicion=datos[1],
                nota_requerida=datos[2],
                np_minima=np_minima,
                minimo_componentes=minimo,
            )
        )

    def quitar(self) -> None:
        clave = self._clave()
        if not clave or self.editor is None:
            return
        nodo = self.editor.nodo(clave)
        notas = self.editor.notas_en(clave)
        texto = f"¿Quitar «{nodo.nombre}»"
        texto += " y todo lo que contiene?" if nodo.hijos else "?"
        if notas:
            texto += f"\n\n{_se_borraran(notas)}"
        necesita_confirmar = notas or nodo.hijos
        if necesita_confirmar and not self.dialogos.confirmar("Quitar evaluación", texto, "Quitar"):
            return
        self._operar(self.editor.quitar, clave)

    def mover(self) -> None:
        clave = self._clave()
        if not clave or self.editor is None:
            return
        destinos = self.editor.destinos_para_mover(clave)
        if not destinos:
            self._mostrar_error("No hay otra rama donde moverla.")
            return
        i = self.dialogos.elegir_de_lista(
            "Mover evaluación", f"Mover «{self.editor.nodo(clave).nombre}» a:",
            [n.nombre for n in destinos],
        )  # fmt: skip
        if i is not None:
            self._operar(self.editor.mover, clave, destinos[i].clave)

    # --- plantillas y copias ---

    def _confirmar_reemplazo(self) -> bool:
        notas = self.editor.notas_del_curso()
        if not self.editor.esquema.raiz.hijos and not notas:
            return True  # curso sin esquema todavía: no hay nada que perder
        texto = "El esquema actual del curso se reemplazará completo."
        if notas:
            texto += f"\n\n{_se_borraran(notas)}"
        return self.dialogos.confirmar("Reemplazar el esquema", texto, "Reemplazar")

    def aplicar_plantilla(self) -> None:
        opciones = self.editor.plantillas_disponibles()
        i = self.dialogos.elegir_de_lista(
            "Aplicar plantilla", "Plantilla:", [nombre for nombre, _ in opciones]
        )
        if i is not None and self._confirmar_reemplazo():
            self._operar(self.editor.aplicar, opciones[i][1])

    def copiar_de_otro_curso(self) -> None:
        otros = self.editor.otros_cursos()
        if not otros:
            self.dialogos.aviso("Sin otros cursos", "No hay otros cursos de donde copiar.")
            return
        i = self.dialogos.elegir_de_lista(
            "Copiar esquema", "Copiar el esquema de:",
            [f"{c.titulo} · {c.semestre}" for c in otros],
        )  # fmt: skip
        if i is not None and self._confirmar_reemplazo():
            self._operar(self.editor.copiar_de, otros[i].id)

    def guardar_como_plantilla(self) -> None:
        propias = [p.nombre for p in self.editor.plantillas()]
        etiqueta = "Nombre de la plantilla nueva"
        if propias:
            etiqueta += ", o elige una de la lista para actualizarla"
        nombre = self.dialogos.pedir_texto(
            "Guardar como plantilla",
            etiqueta + ":",
            inicial=self.editor.nombre_de_plantilla_sugerido(),
            sugerencias=propias,
        )
        if not nombre:
            return
        nombre = " ".join(nombre.split())
        try:
            self.editor.guardar_como_plantilla(nombre)
        except PlantillaExistente:
            if not self.dialogos.confirmar(
                "Actualizar plantilla",
                f"¿Actualizar la plantilla «{nombre}» con el esquema de este curso?\n\n"
                "Los cursos que ya la usaron no cambian.",
                "Actualizar",
            ):
                return
            self.editor.guardar_como_plantilla(nombre, sobrescribir=True)
        except ValueError as error:
            self._mostrar_error(str(error))
            return
        self._mostrar_error(None)
        self._mostrar_mensaje(
            f"✔ Plantilla «{nombre}» guardada. Presiona Ctrl+S para guardarla en notas.db."
        )
        self.modificado.emit()

    def _ir_al_problema(self, item: QListWidgetItem) -> None:
        clave = item.data(_CLAVE)
        if clave:
            self.seleccionar(clave)
