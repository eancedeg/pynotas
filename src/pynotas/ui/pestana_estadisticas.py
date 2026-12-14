"""Pestaña Estadísticas: se elige una evaluación y se ven su aprobación, indicadores y tramos.

Solo lectura. Los gráficos son de QtCharts y reciben cantidades enteras: las
notas y sus promedios se calculan con Decimal en el servicio.
"""

import html
from decimal import Decimal

from PyQt6.QtCharts import (
    QBarCategoryAxis,
    QBarSet,
    QChart,
    QChartView,
    QPieSeries,
    QPieSlice,
    QStackedBarSeries,
    QValueAxis,
)
from PyQt6.QtCore import QMimeData, Qt
from PyQt6.QtGui import QColor, QFont, QGuiApplication, QPainter
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pynotas.dominio.decimales import formatear
from pynotas.servicios import estadisticas as se
from pynotas.servicios import publicacion as pub

_CLAVE = Qt.ItemDataRole.UserRole
COLOR_APROBADO = "#a8dcb0"
COLOR_REPROBADO = "#f4a6a6"
INDICADORES = ("Notas", "Promedio", "Mediana", "Mínima", "Máxima", "Desviación")


def texto(valor: Decimal | None, decimales: int | None = None) -> str:
    return "—" if valor is None else formatear(valor, decimales)


def texto_porcentaje(valor: Decimal | None) -> str:
    return "—" if valor is None else f"{formatear(valor, 1)} %"


class PestanaEstadisticas(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.con = None
        self.curso_id: int | None = None
        self.datos: se.EstadisticasCurso | None = None
        self._elegida: dict[int, str] = {}  # por curso, la columna que se estaba mirando

        self.arbol = QTreeWidget()
        self.arbol.setHeaderHidden(True)
        self.arbol.currentItemChanged.connect(lambda *_: self._mostrar())
        izquierda = QWidget()
        capa = QVBoxLayout(izquierda)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(QLabel("<b>¿Qué evaluación?</b>"))
        capa.addWidget(self.arbol)

        self.titulo = QLabel()
        self.titulo.setWordWrap(True)
        self.incluir = QCheckBox("Contar también los resultados con notas faltantes (1,0)")
        self.incluir.setToolTip(
            "Por defecto, un resultado calculado con notas que faltan no entra en las cifras"
        )
        self.incluir.toggled.connect(self.actualizar)
        self.resumen = QLabel()
        self.resumen.setWordWrap(True)
        self.error = QLabel()
        self.error.setStyleSheet("color: #b02a37;")
        self.error.setWordWrap(True)
        self.error.hide()

        # Indicadores
        self.cuadro_indicadores = QGroupBox("Indicadores")
        rejilla = QGridLayout(self.cuadro_indicadores)
        self.valores_indicadores: dict[str, QLabel] = {}
        grande = QFont()
        grande.setPointSizeF(grande.pointSizeF() * 1.4)
        grande.setBold(True)
        for i, nombre in enumerate(INDICADORES):
            etiqueta = QLabel(nombre)
            etiqueta.setAlignment(Qt.AlignmentFlag.AlignCenter)
            valor = QLabel("—")
            valor.setFont(grande)
            valor.setAlignment(Qt.AlignmentFlag.AlignCenter)
            rejilla.addWidget(valor, 0, i)
            rejilla.addWidget(etiqueta, 1, i)
            self.valores_indicadores[nombre] = valor

        # Gráficos
        self.torta = QChartView()
        self.torta.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.torta.setMinimumSize(300, 260)
        self.barras = QChartView()
        self.barras.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.barras.setMinimumSize(380, 260)
        graficos = QHBoxLayout()
        graficos.addWidget(self.torta, 2)
        graficos.addWidget(self.barras, 3)

        derecha = QWidget()
        capa = QVBoxLayout(derecha)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.titulo)
        capa.addWidget(self.incluir)
        capa.addWidget(self.error)
        capa.addWidget(self.resumen)
        capa.addWidget(self.cuadro_indicadores)
        capa.addLayout(graficos, 1)

        # Debajo: comparación, examen y grupos
        self.comparacion = _tabla(COMPARACION)
        self.comparacion.itemClicked.connect(self._al_elegir_en_comparacion)
        self.examen = _tabla(("Situación ante el examen", "Estudiantes"))
        self.nota_examen = QLabel()
        self.nota_examen.setWordWrap(True)
        self.nota_examen.setStyleSheet("color: #664d03;")
        pagina_examen = QWidget()
        capa_examen = QVBoxLayout(pagina_examen)
        capa_examen.addWidget(self.examen)
        capa_examen.addWidget(self.nota_examen)
        self.grupos = _tabla(("Grupo", "Integrantes"))
        self.secciones = QTabWidget()
        self.secciones.addTab(self.comparacion, "Comparación")
        self.secciones.addTab(pagina_examen, "Examen")
        self.secciones.addTab(self.grupos, "Por grupo")
        self.copiar = QPushButton("Copiar tabla")
        self.copiar.setToolTip("Copia la tabla visible para pegarla en una planilla o un informe")
        self.copiar.clicked.connect(self.copiar_tabla)
        self.secciones.setCornerWidget(self.copiar)

        vertical = QSplitter(Qt.Orientation.Vertical)
        vertical.addWidget(derecha)
        vertical.addWidget(self.secciones)
        vertical.setStretchFactor(0, 3)
        vertical.setStretchFactor(1, 2)
        vertical.setSizes([520, 260])

        divisor = QSplitter()
        divisor.addWidget(izquierda)
        divisor.addWidget(vertical)
        divisor.setStretchFactor(1, 3)
        divisor.setSizes([260, 840])
        capa = QVBoxLayout(self)
        capa.addWidget(divisor)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool = False) -> None:
        if curso_id != self.curso_id:
            if self.curso_id is not None and (clave := self.clave_elegida()) is not None:
                self._elegida[self.curso_id] = clave
            self.arbol.clear()  # la columna elegida se recuerda por curso
        self.con, self.curso_id = con, curso_id
        self.actualizar()

    def limpiar(self) -> None:
        self.con = self.curso_id = self.datos = None
        self.arbol.clear()

    def actualizar(self) -> None:
        """Recalcula las estadísticas del curso y vuelve a mostrar la columna elegida."""
        if self.con is None:
            return
        elegida = self.clave_elegida() or self._elegida.get(self.curso_id) or pub.FINAL
        try:
            self.datos = se.del_curso(
                self.con, self.curso_id, incluir_incompletos=self.incluir.isChecked()
            )
        except se.EsquemaSinCalcular as error:
            self.datos = None
            self.arbol.clear()
            self.error.setText(f"No hay estadísticas: {error}")
            self.error.show()
            for tabla in (self.comparacion, self.examen, self.grupos):
                tabla.setRowCount(0)
            self._mostrar()
            return
        self.error.hide()
        self._llenar_arbol(elegida)
        self._llenar_comparacion()
        self._llenar_examen()
        self._llenar_grupos()
        self._mostrar()

    def _llenar_arbol(self, elegida: str) -> None:
        columnas = {c.clave: c for c in self.datos.columnas}
        self.arbol.blockSignals(True)
        self.arbol.clear()
        seleccion = None

        def item_de(titulo: str, clave: str | None) -> QTreeWidgetItem:
            nonlocal seleccion
            item = QTreeWidgetItem([titulo])
            if clave is None:
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            else:
                item.setData(0, _CLAVE, clave)
                if clave == elegida:
                    seleccion = item
            return item

        def agregar(nodo, padre_item) -> None:
            for hijo in nodo.hijos:
                if hijo.clave not in columnas:  # puntos extra
                    continue
                item = item_de(hijo.nombre, hijo.clave)
                padre_item.addChild(item)
                agregar(hijo, item)

        raiz = item_de("Evaluaciones", None)
        self.arbol.addTopLevelItem(raiz)
        agregar(self.datos.calculo.esquema.raiz, raiz)
        otras = item_de("Notas del curso", None)
        self.arbol.addTopLevelItem(otras)
        for clave in (pub.NP, pub.FINAL):
            if clave in columnas:
                otras.addChild(item_de(columnas[clave].titulo, clave))
        self.arbol.expandAll()
        self.arbol.setCurrentItem(seleccion or self.item_de(pub.FINAL))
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

    def clave_elegida(self) -> str | None:
        item = self.arbol.currentItem()
        return None if item is None else item.data(0, _CLAVE)

    def elegir(self, clave: str) -> None:
        item = self.item_de(clave)
        if item is not None:
            self.arbol.setCurrentItem(item)

    @property
    def estadistica(self) -> se.Estadistica | None:
        clave = self.clave_elegida()
        if self.datos is None or clave is None:
            return None
        return self.datos.por_columna.get(clave)

    # --- mostrar ---

    def _mostrar(self) -> None:
        e = self.estadistica
        if e is None:
            self.titulo.setText("Elige a la izquierda una evaluación.")
            self.resumen.clear()
            for etiqueta in self.valores_indicadores.values():
                etiqueta.setText("—")
            self.torta.setChart(QChart())
            self.barras.setChart(QChart())
            return
        d = self.datos
        self.titulo.setText(
            f"<b>{d.titulo}</b> · {e.columna.titulo}<br>"
            f"<span style='color:#555'>{d.activos} estudiantes activos · aprueba con "
            f"{formatear(d.nota_aprobacion)}</span>"
        )
        self._mostrar_resumen(e)
        i = e.indicadores
        textos = {
            "Notas": str(i.cantidad),
            "Promedio": texto(i.promedio),
            "Mediana": texto(i.mediana),
            "Mínima": texto(i.minima, 1),
            "Máxima": texto(i.maxima, 1),
            "Desviación": texto(i.desviacion),
        }
        for nombre, valor in textos.items():
            self.valores_indicadores[nombre].setText(valor)
        self._marcar_en_comparacion(e.columna.clave)
        self.torta.setChart(self._grafico_torta(e))
        self.barras.setChart(self._grafico_barras(e))

    def _mostrar_resumen(self, e: se.Estadistica) -> None:
        a, v = e.aprobacion, e.valores
        partes = [
            f"<b>Aprobados:</b> {a.aprobados} ({texto_porcentaje(a.porcentaje_aprobados)})",
            f"<b>Reprobados:</b> {a.reprobados} ({texto_porcentaje(a.porcentaje_reprobados)})",
        ]
        aparte = []
        if v.sin_nota:
            aparte.append(f"{v.sin_nota} sin nota")
        if a.incompletos:
            aparte.append(f"{a.incompletos} con notas faltantes")
        if v.eximidos:
            aparte.append(f"{v.eximidos} eximidos (no rinden)")
        texto_resumen = " · ".join(partes)
        if aparte:
            texto_resumen += (
                "<br><span style='color:#664d03'>No cuentan en los porcentajes: "
                + ", ".join(aparte) + "</span>"
            )  # fmt: skip
        if self.incluir.isChecked() and v.incompletos:
            texto_resumen += (
                f"<br><span style='color:#664d03'>Incluye {v.incompletos} resultados "
                "provisorios (notas faltantes como 1,0)</span>"
            )
        self.resumen.setText(texto_resumen)

    def _grafico_torta(self, e: se.Estadistica) -> QChart:
        grafico = QChart()
        grafico.setTitle("Aprobación")
        a = e.aprobacion
        if a.con_nota == 0:
            grafico.setTitle("Aprobación: todavía no hay notas")
            return grafico
        serie = QPieSeries()
        nombres = []
        for nombre, cantidad, porcentaje, color in (
            ("Aprobados", a.aprobados, a.porcentaje_aprobados, COLOR_APROBADO),
            ("Reprobados", a.reprobados, a.porcentaje_reprobados, COLOR_REPROBADO),
        ):
            if cantidad == 0:
                continue
            rebanada = serie.append(f"{cantidad} ({texto_porcentaje(porcentaje)})", cantidad)
            rebanada.setColor(QColor(color))
            rebanada.setBorderColor(QColor("white"))
            rebanada.setLabelVisible(True)
            rebanada.setLabelPosition(QPieSlice.LabelPosition.LabelInsideHorizontal)
            fuente = rebanada.labelFont()
            fuente.setBold(True)
            rebanada.setLabelFont(fuente)
            nombres.append(nombre)
        grafico.addSeries(serie)
        grafico.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        for marcador, nombre in zip(grafico.legend().markers(serie), nombres, strict=True):
            marcador.setLabel(nombre)
        return grafico

    def _grafico_barras(self, e: se.Estadistica) -> QChart:
        grafico = QChart()
        grafico.setTitle("Distribución de las notas")
        reprobados = QBarSet("Reprueban")
        reprobados.setColor(QColor(COLOR_REPROBADO))
        aprobados = QBarSet("Aprueban")
        aprobados.setColor(QColor(COLOR_APROBADO))
        for t in e.tramos:
            reprobados.append(t.reprobados)
            aprobados.append(t.aprobados)
        serie = QStackedBarSeries()
        serie.append(reprobados)
        serie.append(aprobados)
        grafico.addSeries(serie)
        eje_x = QBarCategoryAxis()
        eje_x.append([t.etiqueta for t in e.tramos])
        grafico.addAxis(eje_x, Qt.AlignmentFlag.AlignBottom)
        serie.attachAxis(eje_x)
        maximo = max((t.cantidad for t in e.tramos), default=0)
        eje_y = QValueAxis()
        eje_y.setRange(0, max(1, maximo))
        eje_y.setTickCount(min(max(1, maximo), 10) + 1 if maximo <= 10 else 6)
        eje_y.setLabelFormat("%d")
        eje_y.setTitleText("Estudiantes")
        grafico.addAxis(eje_y, Qt.AlignmentFlag.AlignLeft)
        serie.attachAxis(eje_y)
        grafico.legend().setAlignment(Qt.AlignmentFlag.AlignBottom)
        return grafico

    # --- secciones de abajo ---

    def _llenar_comparacion(self) -> None:
        d = self.datos
        tabla = self.comparacion
        tabla.setRowCount(len(d.columnas))
        for fila, columna in enumerate(d.columnas):
            e = d.por_columna[columna.clave]
            i, a, v = e.indicadores, e.aprobacion, e.valores
            textos = (
                columna.titulo, str(i.cantidad), _cifra(v.sin_nota), _cifra(v.incompletos),
                texto(i.promedio), texto(i.mediana), texto(i.minima, 1), texto(i.maxima, 1),
                texto_porcentaje(a.porcentaje_aprobados),
            )  # fmt: skip
            for c, valor in enumerate(textos):
                item = _celda(valor, numero=c > 0)
                if c == 0:
                    item.setData(_CLAVE, columna.clave)
                    if columna.nodo is None:
                        fuente = item.font()
                        fuente.setBold(True)
                        item.setFont(fuente)
                tabla.setItem(fila, c, item)
            if i.promedio is not None:
                aprueba = i.promedio >= d.nota_aprobacion
                tabla.item(fila, 4).setBackground(
                    QColor(COLOR_APROBADO if aprueba else COLOR_REPROBADO)
                )
        tabla.resizeColumnsToContents()

    def _marcar_en_comparacion(self, clave: str) -> None:
        for fila in range(self.comparacion.rowCount()):
            if self.comparacion.item(fila, 0).data(_CLAVE) == clave:
                self.comparacion.selectRow(fila)
                self.comparacion.scrollToItem(self.comparacion.item(fila, 0))
                return

    def _al_elegir_en_comparacion(self, item: QTableWidgetItem) -> None:
        clave = self.comparacion.item(item.row(), 0).data(_CLAVE)
        if clave:
            self.elegir(clave)

    def _llenar_examen(self) -> None:
        s = self.datos.examen
        indice = self.secciones.indexOf(self.examen.parentWidget())
        self.secciones.setTabEnabled(indice, s is not None)
        self.examen.setRowCount(0)
        self.nota_examen.clear()
        if s is None:
            self.secciones.setTabToolTip(indice, "El curso no tiene reglas de examen")
            return
        self.secciones.setTabToolTip(indice, "")
        filas = []
        if s.tiene_eximicion:
            filas.append(("Se eximen: aprueban sin rendir examen", s.eximidos))
        filas.append(("Rinden examen", s.rinden))
        if s.tiene_requerida:
            filas.append(("   ya aprueban con cualquier nota (requerida 1,0)",
                          s.aprueban_con_cualquier_nota))  # fmt: skip
            filas.append(("   necesitan una nota imposible (más de 7,0)", s.imposibles))
        self.examen.setRowCount(len(filas))
        for fila, (nombre, cantidad) in enumerate(filas):
            self.examen.setItem(fila, 0, _celda(nombre))
            self.examen.setItem(fila, 1, _celda(str(cantidad), numero=True))
        self.examen.resizeColumnsToContents()
        if s.provisorios:
            self.nota_examen.setText(
                f"Provisorio: a {s.provisorios} estudiantes les faltan notas antes del "
                "examen (cuentan como 1,0), así que su situación puede cambiar."
            )

    def _llenar_grupos(self) -> None:
        d = self.datos
        indice = self.secciones.indexOf(self.grupos)
        hay = any(d.por_grupo.get(c.clave) for c in d.grupales)
        self.secciones.setTabEnabled(indice, hay)
        self.secciones.setTabToolTip(
            indice, "" if hay else "El curso no tiene evaluaciones grupales con grupos armados"
        )
        tabla = self.grupos
        encabezados = ["Grupo", "Integrantes"] + [c.titulo for c in d.grupales]
        tabla.setColumnCount(len(encabezados))
        tabla.setHorizontalHeaderLabels(encabezados)
        filas: dict[int, dict] = {}
        for columna in d.grupales:
            for g in d.por_grupo.get(columna.clave, []):
                fila = filas.setdefault(g.numero, {"integrantes": g.integrantes})
                fila[columna.clave] = g.indicadores.promedio
        tabla.setRowCount(len(filas))
        for r, numero in enumerate(sorted(filas)):
            fila = filas[numero]
            tabla.setItem(r, 0, _celda(f"Grupo {numero}"))
            tabla.setItem(r, 1, _celda(str(fila["integrantes"]), numero=True))
            for c, columna in enumerate(d.grupales, start=2):
                valor = fila.get(columna.clave)
                item = _celda(texto(valor), numero=True)
                if valor is not None:
                    aprueba = valor >= d.nota_aprobacion
                    item.setBackground(QColor(COLOR_APROBADO if aprueba else COLOR_REPROBADO))
                tabla.setItem(r, c, item)
        tabla.resizeColumnsToContents()

    def tabla_visible(self) -> QTableWidget:
        pagina = self.secciones.currentWidget()
        return pagina if isinstance(pagina, QTableWidget) else self.examen

    def copiar_tabla(self) -> None:
        tabla = self.tabla_visible()
        encabezados = [tabla.horizontalHeaderItem(c).text() for c in range(tabla.columnCount())]
        filas = [
            [tabla.item(r, c).text().strip() if tabla.item(r, c) else ""
             for c in range(tabla.columnCount())]
            for r in range(tabla.rowCount())
        ]  # fmt: skip
        datos = QMimeData()
        datos.setText(texto_tabulado(encabezados, filas))
        datos.setHtml(html_tabla(encabezados, filas))
        QGuiApplication.clipboard().setMimeData(datos)


COMPARACION = (
    "Evaluación", "Notas", "Sin nota", "Incompletos", "Promedio", "Mediana",
    "Mínima", "Máxima", "Aprobación",
)  # fmt: skip


def _cifra(n: int) -> str:
    return str(n) if n else ""


def _tabla(encabezados) -> QTableWidget:
    tabla = QTableWidget(0, len(encabezados))
    tabla.setHorizontalHeaderLabels(list(encabezados))
    tabla.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    tabla.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
    tabla.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    tabla.verticalHeader().hide()
    tabla.verticalHeader().setDefaultSectionSize(tabla.fontMetrics().height() + 8)
    tabla.horizontalHeader().setStretchLastSection(False)
    tabla.setWordWrap(False)
    return tabla


def _celda(valor: str, *, numero: bool = False) -> QTableWidgetItem:
    item = QTableWidgetItem(valor)
    if numero:
        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    return item


def texto_tabulado(encabezados: list[str], filas: list[list[str]]) -> str:
    """Para pegar en una planilla: tabuladores y decimales con coma, como se ven."""
    return "\n".join("\t".join(f) for f in [encabezados, *filas]) + "\n"


def html_tabla(encabezados: list[str], filas: list[list[str]]) -> str:
    def celda(etiqueta: str, valor: str) -> str:
        return f"<{etiqueta}>{html.escape(valor)}</{etiqueta}>"

    cabeza = "".join(celda("th", e) for e in encabezados)
    cuerpo = "".join("<tr>" + "".join(celda("td", v) for v in fila) + "</tr>" for fila in filas)
    return f'<table border="1" cellpadding="4"><tr>{cabeza}</tr>{cuerpo}</table>'
