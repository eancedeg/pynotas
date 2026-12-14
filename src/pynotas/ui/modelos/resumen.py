"""Modelo de la tabla Resumen: una fila por estudiante activo con NP, eximición y nota final."""

from dataclasses import dataclass
from decimal import Decimal

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont

from pynotas.dominio.decimales import formatear, redondear, texto_ingresada
from pynotas.dominio.esquema import Nodo
from pynotas.dominio.reglas import Eximicion, NotaRequerida
from pynotas.servicios.notas import CalculoCurso, FilaCurso
from pynotas.ui.modelos.notas import (
    COLOR_APROBADO,
    COLOR_REPROBADO,
    COLOR_SUPUESTA,
    describir_faltantes,
    mostrar,
)

FIJAS = ("N°", "Apellidos", "Nombres")
COLOR_EXIMIDO = QColor("#cfe8d5")
COLOR_IMPOSIBLE = QColor("#e8a0a0")
COLOR_GRIS = QColor("#8a8a8a")


@dataclass(frozen=True)
class ColumnaResumen:
    tipo: str  # componente, np, eximido, examen, requerida, final
    titulo: str
    nodo: Nodo | None = None


def examen_de(calculo: CalculoCurso) -> str | None:
    """Clave del examen según las reglas activas (eximición o nota requerida)."""
    for regla in calculo.reglas:
        if isinstance(regla, Eximicion | NotaRequerida) and regla.activa:
            return regla.examen
    return None


def columnas_resumen(calculo: CalculoCurso) -> list[ColumnaResumen]:
    raiz = calculo.esquema.raiz
    examen = examen_de(calculo)
    columnas = [ColumnaResumen("componente", h.nombre, h) for h in raiz.hijos if h.clave != examen]
    if examen is not None:
        nodo_examen = calculo.esquema.buscar(examen)
        columnas.append(ColumnaResumen("np", "NP"))
        if any(isinstance(r, Eximicion) and r.activa for r in calculo.reglas):
            columnas.append(ColumnaResumen("eximido", "Eximido"))
        columnas.append(ColumnaResumen("examen", nodo_examen.nombre, nodo_examen))
        if any(isinstance(r, NotaRequerida) and r.activa for r in calculo.reglas):
            columnas.append(ColumnaResumen("requerida", "Requerida"))
    columnas.append(ColumnaResumen("final", raiz.nombre))
    return columnas


class ModeloResumen(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.calculo: CalculoCurso | None = None
        self.columnas: list[ColumnaResumen] = []
        self._filas: list[FilaCurso] = []
        self.aprobacion: Decimal | None = Decimal("4.0")

    def cargar(self, calculo: CalculoCurso | None) -> None:
        self.beginResetModel()
        self.calculo = calculo
        valido = calculo is not None and calculo.error is None and calculo.esquema.raiz.hijos
        self.columnas = columnas_resumen(calculo) if valido else []
        # Solo activos: el Resumen es lo que se entrega.
        self._filas = [f for f in calculo.filas if f.estudiante.activo] if valido else []
        self.endResetModel()

    def fijar_aprobacion(self, aprobacion: Decimal | None) -> None:
        self.aprobacion = aprobacion
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(
                self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
            )

    def fila(self, fila: int) -> FilaCurso:
        return self._filas[fila]

    def columna(self, columna: int) -> ColumnaResumen | None:
        return self.columnas[columna - len(FIJAS)] if columna >= len(FIJAS) else None

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._filas)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        if (parent is not None and parent.isValid()) or not self.columnas:
            return 0
        return len(FIJAS) + len(self.columnas)

    def headerData(self, seccion, orientacion, rol=Qt.ItemDataRole.DisplayRole):
        if orientacion != Qt.Orientation.Horizontal:
            return None
        col = self.columna(seccion)
        if rol == Qt.ItemDataRole.DisplayRole:
            return FIJAS[seccion] if col is None else col.titulo
        if rol == Qt.ItemDataRole.ToolTipRole and col is not None:
            return {
                "np": "Nota de presentación: la nota final sin el examen",
                "requerida": "Nota mínima en el examen para aprobar (hacia arriba, a 1 decimal)",
            }.get(col.tipo)
        return None

    def flags(self, indice: QModelIndex) -> Qt.ItemFlag:
        return Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable

    # --- datos ---

    def _celda(self, fila: FilaCurso, col: ColumnaResumen):
        """(texto, valor para colorear, faltantes, ayuda, fondo fijo)."""
        r = fila.resultado
        if col.tipo == "componente":
            res = r.calculo[col.nodo.clave]
            return mostrar(res.valor), res.valor, res.faltantes, None, None
        if col.tipo == "np":
            faltantes = tuple(
                f for c in self.columnas if c.tipo == "componente"
                for f in r.calculo[c.nodo.clave].faltantes
            )  # fmt: skip
            return mostrar(r.np), r.np, faltantes, None, None
        if col.tipo == "eximido":
            if r.eximido:
                return "Sí", None, (), "Se exime: la nota final es la NP", QBrush(COLOR_EXIMIDO)
            return "No", None, (), "No se exime: " + "; ".join(r.no_se_exime_por), None
        if col.tipo == "examen":
            celda = fila.celdas[col.nodo.clave]
            texto = "" if celda.valor is None else texto_ingresada(celda.valor)
            if r.eximido:
                ayuda = "No se considera: está eximido" if texto else None
                return texto, None, (), ayuda, None
            ayuda = None
            if celda.valor is not None and redondear(celda.valor, 1) != celda.valor:
                ayuda = f"En la nota final cuenta como {formatear(celda.valor, 1)}"
            return texto, celda.valor, (), ayuda, None
        if col.tipo == "requerida":
            q = r.requerida
            if r.eximido or q is None:
                return "—", None, (), "No rinde examen" if r.eximido else None, None
            if q.imposible:
                ayuda = f"Necesitaría {formatear(redondear(q.exacta, 3))}: más que 7,0"
                return "Imposible", None, q.faltantes, ayuda, QBrush(COLOR_IMPOSIBLE)
            ayuda = f"Valor exacto: {formatear(redondear(q.exacta, 3))}"
            return formatear(q.valor), None, q.faltantes, ayuda, None
        # final
        ayuda = "Eximido: la nota final es la NP" if r.eximido else None
        return mostrar(r.final), r.final, r.faltantes, ayuda, None

    def data(self, indice: QModelIndex, rol=Qt.ItemDataRole.DisplayRole):
        if not indice.isValid():
            return None
        fila = self._filas[indice.row()]
        col = self.columna(indice.column())
        if col is None:
            if rol == Qt.ItemDataRole.DisplayRole:
                e = fila.estudiante
                return (str(indice.row() + 1), e.apellidos, e.nombres)[indice.column()]
            return None
        texto, valor, faltantes, ayuda, fondo = self._celda(fila, col)
        if rol == Qt.ItemDataRole.DisplayRole:
            return texto
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if rol == Qt.ItemDataRole.FontRole and col.tipo in ("final", "requerida", "np"):
            fuente = QFont()
            fuente.setBold(True)
            return fuente
        if (
            rol == Qt.ItemDataRole.ForegroundRole
            and col.tipo == "examen"
            and fila.resultado.eximido
        ):
            return QBrush(COLOR_GRIS)
        if rol == Qt.ItemDataRole.BackgroundRole:
            if fondo is not None:
                return fondo
            if faltantes:
                return QBrush(COLOR_SUPUESTA)
            if self.aprobacion is not None and valor is not None:
                aprueba = redondear(valor, 1) >= self.aprobacion
                return QBrush(COLOR_APROBADO if aprueba else COLOR_REPROBADO)
            return None
        if rol == Qt.ItemDataRole.ToolTipRole:
            partes = [p for p in (ayuda,) if p]
            if faltantes:
                partes.append(describir_faltantes(faltantes))
            return "\n".join(partes) or None
        return None


def contar(calculo: CalculoCurso | None) -> dict[str, int]:
    """Contadores de arriba: activos, eximidos, deben rendir examen, imposibles, sin examen."""
    cuenta = {"activos": 0, "eximidos": 0, "examen": 0, "imposibles": 0, "sin_examen": 0}
    if calculo is None or calculo.error:
        return cuenta
    examen = examen_de(calculo)
    for f in calculo.filas:
        if not f.estudiante.activo or f.resultado is None:
            continue
        cuenta["activos"] += 1
        r = f.resultado
        if r.eximido:
            cuenta["eximidos"] += 1
            continue
        if examen is None:
            continue
        cuenta["examen"] += 1
        if r.requerida is not None and r.requerida.imposible:
            cuenta["imposibles"] += 1
        if f.celdas[examen].valor is None:
            cuenta["sin_examen"] += 1
    return cuenta
