"""Modelo de la tabla de notas por grupo: una fila por grupo, una columna por nota grupal."""

from collections.abc import Callable
from decimal import Decimal

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush

from pynotas.dominio.decimales import redondear, texto_ingresada
from pynotas.dominio.esquema import Nodo
from pynotas.servicios.notas import FilaGrupo
from pynotas.ui.modelos.notas import COLOR_APROBADO, COLOR_REPROBADO

FIJAS_GRUPO = ("Grupo", "Integrantes")
_PARTICULAS = {"de", "del", "la", "las", "los", "da", "das", "do", "dos", "van", "von", "y"}


def primer_apellido(apellidos: str) -> str:
    """«Rojas Pérez» → «Rojas»; «De la Fuente Soto» → «De la Fuente»."""
    palabras = apellidos.split()
    for i, palabra in enumerate(palabras):
        if palabra.lower() not in _PARTICULAS:
            return " ".join(palabras[: i + 1])
    return apellidos.strip()


def resumen_integrantes(integrantes) -> str:
    """Primer apellido de cada integrante: «Rojas, Soto, Pérez»."""
    return ", ".join(primer_apellido(e.apellidos) for e in integrantes) or "—"


class ModeloNotasGrupo(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.hojas: list[Nodo] = []
        self.ids: list[int] = []  # evaluación de cada hoja
        self._filas: list[FilaGrupo] = []
        self.solo_lectura = False
        self.aprobacion: Decimal | None = Decimal("4.0")
        # Lo pone la pestaña: guarda la nota del grupo y devuelve si se aceptó.
        self.editar: Callable[[FilaGrupo, Nodo, str], bool] | None = None

    def cargar(self, filas: list[FilaGrupo], hojas: list[Nodo], ids: list[int]) -> None:
        self.beginResetModel()
        self._filas, self.hojas, self.ids = filas, hojas, ids
        self.endResetModel()

    def actualizar(self, filas: list[FilaGrupo]) -> None:
        if len(filas) != len(self._filas):
            self.cargar(filas, self.hojas, self.ids)
            return
        self._filas = filas
        self._todo_cambio()

    def fijar_aprobacion(self, aprobacion: Decimal | None) -> None:
        self.aprobacion = aprobacion
        self._todo_cambio()

    def _todo_cambio(self) -> None:
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(
                self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
            )

    def fila(self, fila: int) -> FilaGrupo:
        return self._filas[fila]

    def hoja(self, columna: int) -> tuple[Nodo, int] | None:
        i = columna - len(FIJAS_GRUPO)
        return (self.hojas[i], self.ids[i]) if i >= 0 else None

    def es_editable(self, indice: QModelIndex) -> bool:
        return indice.isValid() and indice.column() >= len(FIJAS_GRUPO) and not self.solo_lectura

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._filas)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        if (parent is not None and parent.isValid()) or not self.hojas:
            return 0
        return len(FIJAS_GRUPO) + len(self.hojas)

    def headerData(self, seccion, orientacion, rol=Qt.ItemDataRole.DisplayRole):
        if orientacion != Qt.Orientation.Horizontal:
            return None
        if rol == Qt.ItemDataRole.DisplayRole:
            if seccion < len(FIJAS_GRUPO):
                return FIJAS_GRUPO[seccion]
            return self.hojas[seccion - len(FIJAS_GRUPO)].nombre
        if rol == Qt.ItemDataRole.ToolTipRole and seccion == 1:
            return "Integrantes activos del grupo (primer apellido); el detalle, en cada fila"
        return None

    def flags(self, indice: QModelIndex) -> Qt.ItemFlag:
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.es_editable(indice):
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    def _valor(self, fila: FilaGrupo, columna: int) -> Decimal | None:
        hoja = self.hoja(columna)
        return None if hoja is None else fila.notas.get(hoja[1])

    def data(self, indice: QModelIndex, rol=Qt.ItemDataRole.DisplayRole):
        if not indice.isValid():
            return None
        fila = self._filas[indice.row()]
        c = indice.column()
        if rol in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            if c == 0:
                g = fila.grupo
                return str(g.numero) if not g.nombre else f"{g.numero} · {g.nombre}"
            if c == 1:
                return resumen_integrantes(fila.integrantes)
            valor = self._valor(fila, c)
            return "" if valor is None else texto_ingresada(valor)
        if rol == Qt.ItemDataRole.TextAlignmentRole and c >= len(FIJAS_GRUPO):
            return Qt.AlignmentFlag.AlignCenter
        if rol == Qt.ItemDataRole.ToolTipRole and c < len(FIJAS_GRUPO):
            nombres = [f"{e.apellidos}, {e.nombres}" for e in fila.integrantes]
            return "\n".join(nombres) or "Sin integrantes activos"
        if rol == Qt.ItemDataRole.BackgroundRole and c >= len(FIJAS_GRUPO):
            valor = self._valor(fila, c)
            if self.aprobacion is None or valor is None:
                return None
            aprueba = redondear(valor, 1) >= self.aprobacion
            return QBrush(COLOR_APROBADO if aprueba else COLOR_REPROBADO)
        return None

    def setData(self, indice: QModelIndex, valor, rol=Qt.ItemDataRole.EditRole) -> bool:
        if rol != Qt.ItemDataRole.EditRole or not self.es_editable(indice) or not self.editar:
            return False
        hoja, _ = self.hoja(indice.column())
        return self.editar(self._filas[indice.row()], hoja, str(valor or ""))
