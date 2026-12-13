"""Modelo de tabla para la vista previa del listado: filas válidas y con error, por fila."""

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor

from pynotas.dominio.rut import formatear
from pynotas.importacion.listado_uft import FilaConError, FilaListado, Listado

# N°: numeración de los que se importan (1 a N), como en la pestaña Estudiantes.
COLUMNAS = ("N°", "Apellidos", "Nombres", "RUT", "Estado")
COLOR_ERROR = QColor("#f8d7da")


class ModeloVistaPrevia(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._filas: list[FilaListado | FilaConError] = []
        self._numeros: list[str] = []

    def cargar(self, listado: Listado | None) -> None:
        self.beginResetModel()
        self._filas = (
            []
            if listado is None
            else sorted([*listado.validas, *listado.con_error], key=lambda f: f.fila)
        )
        self._numeros = []
        n = 0
        for fila in self._filas:
            if isinstance(fila, FilaConError):
                self._numeros.append("—")
            else:
                n += 1
                self._numeros.append(str(n))
        self.endResetModel()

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
        fila = self._filas[indice.row()]
        con_error = isinstance(fila, FilaConError)
        if rol == Qt.ItemDataRole.DisplayRole:
            rut = fila.rut if con_error else formatear(fila.rut)
            estado = fila.motivo if con_error else "Se importa"
            numero = self._numeros[indice.row()]
            return (numero, fila.apellidos, fila.nombres, rut, estado)[indice.column()]
        if rol == Qt.ItemDataRole.BackgroundRole and con_error:
            return QBrush(COLOR_ERROR)
        if rol == Qt.ItemDataRole.ToolTipRole:
            donde = f"Fila {fila.fila} del Excel"
            return f"{donde}. No se importa: {fila.motivo}" if con_error else donde
        return None
