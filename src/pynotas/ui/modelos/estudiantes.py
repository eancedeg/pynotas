"""Modelo de tabla de los estudiantes de un curso: los retirados se ven en gris."""

from datetime import date

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont

from pynotas.db.repos.estudiantes import Estudiante
from pynotas.dominio.rut import formatear

COLUMNAS = ("N°", "RUT", "Apellidos", "Nombres", "Estado")
COLOR_RETIRADO = QColor("#8a8a8a")


def _fecha(iso: str | None) -> str:
    return "" if not iso else date.fromisoformat(iso).strftime("%d-%m-%Y")


class ModeloEstudiantes(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._todos: list[Estudiante] = []
        self._filas: list[Estudiante] = []
        self.mostrar_retirados = True

    def cargar(self, estudiantes: list[Estudiante]) -> None:
        self.beginResetModel()
        self._todos = estudiantes
        self._filtrar()
        self.endResetModel()

    def fijar_mostrar_retirados(self, mostrar: bool) -> None:
        self.beginResetModel()
        self.mostrar_retirados = mostrar
        self._filtrar()
        self.endResetModel()

    def _filtrar(self) -> None:
        self._filas = [e for e in self._todos if self.mostrar_retirados or e.activo]

    def estudiante(self, fila: int) -> Estudiante:
        return self._filas[fila]

    def fila_de(self, estudiante_id: int) -> int | None:
        return next((i for i, e in enumerate(self._filas) if e.id == estudiante_id), None)

    def conteo(self) -> tuple[int, int]:
        activos = sum(e.activo for e in self._todos)
        return activos, len(self._todos) - activos

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._filas)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(COLUMNAS)

    def headerData(self, seccion, orientacion, rol=Qt.ItemDataRole.DisplayRole):
        if orientacion == Qt.Orientation.Horizontal and rol == Qt.ItemDataRole.DisplayRole:
            return COLUMNAS[seccion]
        return None

    def data(self, indice: QModelIndex, rol=Qt.ItemDataRole.DisplayRole):
        if not indice.isValid():
            return None
        e = self._filas[indice.row()]
        if rol == Qt.ItemDataRole.DisplayRole:
            estado = "Activo" if e.activo else f"Retirado el {_fecha(e.fecha_retiro)}"
            numero = str(indice.row() + 1)
            return (numero, formatear(e.rut), e.apellidos, e.nombres, estado)[indice.column()]
        if rol == Qt.ItemDataRole.ForegroundRole and not e.activo:
            return QBrush(COLOR_RETIRADO)
        if rol == Qt.ItemDataRole.FontRole and not e.activo:
            fuente = QFont()
            fuente.setItalic(True)
            return fuente
        if rol == Qt.ItemDataRole.ToolTipRole and not e.activo:
            return "Retirado: conserva sus notas, pero no aparece al entregar notas"
        return None
