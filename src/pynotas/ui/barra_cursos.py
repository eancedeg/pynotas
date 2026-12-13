"""Barra lateral: los cursos agrupados por semestre, del más reciente al más antiguo."""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QTreeWidget, QTreeWidgetItem

from pynotas.db.repos.cursos import Curso

_ROL_CURSO = Qt.ItemDataRole.UserRole


class BarraCursos(QTreeWidget):
    curso_elegido = pyqtSignal(object)  # id del curso, o None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setHeaderHidden(True)
        self.setMinimumWidth(220)
        self.currentItemChanged.connect(self._al_cambiar)

    def cargar(self, cursos: list[Curso], seleccionar: int | None = None) -> None:
        """Muestra los cursos y selecciona ``seleccionar`` (o el primero)."""
        self.blockSignals(True)
        self.clear()
        semestres: dict[str, QTreeWidgetItem] = {}
        primero = elegido = None
        for curso in cursos:  # ya vienen ordenados por semestre descendente
            if curso.semestre not in semestres:
                item = QTreeWidgetItem(self, [f"Semestre {curso.semestre}"])
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setExpanded(True)
                semestres[curso.semestre] = item
            hijo = QTreeWidgetItem(semestres[curso.semestre], [curso.titulo])
            hijo.setData(0, _ROL_CURSO, curso.id)
            primero = primero or hijo
            if curso.id == seleccionar:
                elegido = hijo
        self.blockSignals(False)
        self.setCurrentItem(elegido or primero)
        if (elegido or primero) is None:
            self.curso_elegido.emit(None)

    def curso_actual(self) -> int | None:
        item = self.currentItem()
        return None if item is None else item.data(0, _ROL_CURSO)

    def _al_cambiar(self, actual, _anterior) -> None:
        self.curso_elegido.emit(None if actual is None else actual.data(0, _ROL_CURSO))
