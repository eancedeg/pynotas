"""Pestaña Resumen: NP, eximición, nota requerida y nota final, con el detalle del cálculo."""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QBrush
from PyQt6.QtWidgets import (
    QCheckBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from pynotas.db.repos import cursos
from pynotas.dominio.decimales import formatear, redondear
from pynotas.dominio.esquema import Nodo
from pynotas.dominio.rut import formatear as formatear_rut
from pynotas.servicios import notas as sn
from pynotas.ui.modelos.notas import COLOR_SUPUESTA, mostrar
from pynotas.ui.modelos.resumen import ModeloResumen, contar, examen_de
from pynotas.ui.pestana_notas import TablaNotas


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


class PestanaResumen(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.con = None
        self.curso_id: int | None = None
        self.calculo: sn.CalculoCurso | None = None
        self.aprobacion = None

        self.contadores = QLabel()
        self.contadores.setTextFormat(Qt.TextFormat.RichText)
        self.colorear = QCheckBox("Colorear aprobados")
        self.colorear.setChecked(True)
        self.colorear.toggled.connect(self._al_colorear)
        arriba = QHBoxLayout()
        arriba.addWidget(self.contadores, 1)
        arriba.addWidget(self.colorear)

        self.aviso = QLabel()
        self.aviso.setWordWrap(True)
        self.aviso.setStyleSheet("color: #664d03;")
        self.aviso.hide()

        self.modelo = ModeloResumen(self)
        self.tabla = TablaNotas()  # solo lectura: Ctrl+C copia
        self.tabla.setModel(self.modelo)
        self.tabla.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.tabla.selectionModel().currentRowChanged.connect(self._mostrar_detalle)

        self.titulo_detalle = QLabel("Selecciona un estudiante para ver el detalle del cálculo.")
        self.titulo_detalle.setWordWrap(True)
        self.detalle = QTreeWidget()
        self.detalle.setHeaderLabels(["Evaluación", "Nota", "Detalle"])
        self.detalle.header().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.conclusion = QLabel()
        self.conclusion.setWordWrap(True)
        self.conclusion.setTextFormat(Qt.TextFormat.RichText)
        abajo = QWidget()
        capa = QVBoxLayout(abajo)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.titulo_detalle)
        capa.addWidget(self.detalle, 1)
        capa.addWidget(self.conclusion)

        divisor = QSplitter(Qt.Orientation.Vertical)
        divisor.addWidget(self.tabla)
        divisor.addWidget(abajo)
        divisor.setStretchFactor(0, 3)
        divisor.setStretchFactor(1, 2)

        capa = QVBoxLayout(self)
        capa.addLayout(arriba)
        capa.addWidget(self.aviso)
        capa.addWidget(divisor, 1)

    # --- carga ---

    def cargar(self, con, curso_id: int, solo_lectura: bool = False) -> None:
        self.con, self.curso_id = con, curso_id
        self.aprobacion = cursos.obtener_curso(con, curso_id).nota_aprobacion
        self.calculo = sn.calcular_curso(con, curso_id)  # solo activos
        seleccionado = self._estudiante_actual()
        self.modelo.cargar(self.calculo)
        self._al_colorear(self.colorear.isChecked())
        self._mostrar_aviso()
        self._mostrar_contadores()
        fila = next(
            (i for i in range(self.modelo.rowCount())
             if self.modelo.fila(i).estudiante.id == seleccionado),
            0 if self.modelo.rowCount() else None,
        )  # fmt: skip
        if fila is not None:
            self.tabla.selectRow(fila)
            self._mostrar_detalle(self.modelo.index(fila, 0))
        else:
            self._limpiar_detalle()

    def limpiar(self) -> None:
        self.con = self.curso_id = self.calculo = None
        self.modelo.cargar(None)
        self.contadores.setText("")
        self._limpiar_detalle()

    def _estudiante_actual(self) -> int | None:
        i = self.tabla.currentIndex()
        return self.modelo.fila(i.row()).estudiante.id if i.isValid() else None

    def _al_colorear(self, colorear: bool) -> None:
        self.modelo.fijar_aprobacion(self.aprobacion if colorear else None)

    def _mostrar_aviso(self) -> None:
        texto = ""
        if not self.calculo.esquema.raiz.hijos:
            texto = "Este curso todavía no tiene evaluaciones: defínelas en la pestaña Esquema."
        elif self.calculo.error:
            texto = (
                f"⚠ No se puede calcular: {self.calculo.error}. Corrígelo en la pestaña Esquema."
            )
        elif examen_de(self.calculo) is None:
            texto = (
                "Sin examen configurado: no hay NP, eximición ni nota requerida. "
                "Actívalos en las reglas del esquema."
            )
        self.aviso.setText(texto)
        self.aviso.setVisible(bool(texto))

    def _mostrar_contadores(self) -> None:
        c = contar(self.calculo)
        if not c["activos"]:
            self.contadores.setText("")
            return
        partes = [f"<b>{_plural(c['activos'], 'estudiante activo', 'estudiantes activos')}</b>"]
        if examen_de(self.calculo) is not None:
            partes.append(f"Eximidos: <b>{c['eximidos']}</b>")
            rinden = f"Deben rendir examen: <b>{c['examen']}</b>"
            if c["sin_examen"]:
                rinden += f" ({c['sin_examen']} sin nota aún)"
            partes.append(rinden)
            color = "#b02a37" if c["imposibles"] else "inherit"
            partes.append(f"<span style='color:{color}'>Imposible: <b>{c['imposibles']}</b></span>")
        self.contadores.setText(" · ".join(partes))

    # --- detalle ---

    def _limpiar_detalle(self) -> None:
        self.detalle.clear()
        self.conclusion.setText("")
        self.titulo_detalle.setText("Selecciona un estudiante para ver el detalle del cálculo.")

    def _mostrar_detalle(self, indice, _anterior=None) -> None:
        if not indice.isValid() or indice.row() >= self.modelo.rowCount():
            self._limpiar_detalle()
            return
        fila = self.modelo.fila(indice.row())
        e = fila.estudiante
        self.titulo_detalle.setText(f"<b>{e.apellidos}, {e.nombres}</b> · {formatear_rut(e.rut)}")
        r = fila.resultado
        self.detalle.clear()
        examen = examen_de(self.calculo)

        reemplazos = {
            res.reemplazada: clave for clave, res in r.calculo.resultados.items() if res.reemplazada
        }

        def agregar(nodo: Nodo, padre) -> None:
            res = r.calculo[nodo.clave]
            valor = mostrar(res.valor)
            faltantes = res.faltantes
            detalle = []
            examen_ignorado = bool(r.eximido) and nodo.clave == examen
            if padre is None:
                # La raíz es la nota final de verdad: al eximido, la NP (sin examen).
                valor, faltantes = mostrar(r.final), r.faltantes
                if r.eximido:
                    detalle.append("eximido: la nota final es la NP")
            if examen_ignorado:
                faltantes = ()
                celda = fila.celdas[nodo.clave]
                valor = "" if celda.valor is None else formatear(celda.valor)
                detalle.append("no se considera: eximido")
            elif nodo.es_hoja:
                celda = fila.celdas[nodo.clave]
                if res.sin_rendir:
                    valor, detalle = "", ["no rendida: no reemplaza ninguna nota"]
                elif celda.fuente is sn.Fuente.VACIA:
                    detalle.append("vacía: cuenta como 1,0")
                elif celda.fuente is sn.Fuente.SIN_GRUPO:
                    detalle.append("sin grupo: cuenta como 1,0")
                elif celda.fuente is sn.Fuente.GRUPO:
                    detalle.append("nota del grupo")
                elif celda.fuente is sn.Fuente.EXCEPCION:
                    detalle.append("nota individual (reemplaza a la del grupo)")
                if celda.valor is not None and celda.valor != redondear(celda.valor, 1):
                    detalle.append(
                        f"ingresada {formatear(celda.valor)}, se calcula {formatear(res.valor)}"
                    )
                if nodo.clave in reemplazos:
                    detalle.append("reemplazada por la recuperativa")
            else:
                if nodo.peso is not None and padre is not None:
                    detalle.append(f"pesa {formatear(nodo.peso)} %")
                if faltantes:
                    detalle.append(_plural(len(faltantes), "nota supuesta", "notas supuestas"))
            item = QTreeWidgetItem([nodo.nombre, valor, " · ".join(detalle)])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignCenter)
            if faltantes and not res.sin_rendir:
                item.setBackground(1, QBrush(COLOR_SUPUESTA))
            if nodo.clave in reemplazos:
                fuente = item.font(1)
                fuente.setStrikeOut(True)
                item.setFont(1, fuente)
            if padre is None:
                self.detalle.addTopLevelItem(item)
            else:
                padre.addChild(item)
            for hijo in nodo.hijos:
                agregar(hijo, item)

        agregar(self.calculo.esquema.raiz, None)
        self.detalle.expandAll()
        self.conclusion.setText(self._conclusion(fila))

    def _conclusion(self, fila: sn.FilaCurso) -> str:
        r = fila.resultado
        lineas = []
        if r.np is not None:
            lineas.append(f"NP: <b>{mostrar(r.np)}</b>")
        if r.eximido:
            lineas.append("<b style='color:#146c43'>Se exime</b>: la nota final es la NP.")
        elif r.eximido is False:
            lineas.append("No se exime: " + "; ".join(r.no_se_exime_por) + ".")
        q = r.requerida
        if q is not None:
            if q.imposible:
                lineas.append(
                    "<b style='color:#b02a37'>Imposible</b>: necesitaría "
                    f"{formatear(redondear(q.exacta, 3))} en el examen."
                )
            else:
                lineas.append(
                    f"Necesita <b>{formatear(q.valor)}</b> en el examen para aprobar "
                    f"(exacto: {formatear(redondear(q.exacta, 3))})."
                )
        texto = f"Nota final: <b>{mostrar(r.final)}</b>"
        if r.faltantes:
            verbo = "cuenta" if len(r.faltantes) == 1 else "cuentan"
            nombres = ", ".join(f.nombre for f in r.faltantes)
            texto += f" (provisoria: {nombres} {verbo} como 1,0)"
        lineas.append(texto)
        return "<br>".join(lineas)
