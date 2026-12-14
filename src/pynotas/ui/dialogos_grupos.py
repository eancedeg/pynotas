"""Diálogos de la pestaña Grupos: crear la estructura y ver/guardar el listado."""

from collections.abc import Callable
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from pynotas.dominio.reparto import describir
from pynotas.exportacion.listado_grupos import ListadoGrupos

Sugeridor = Callable[[int, int], list[tuple[int, int]] | None]


def _numero(minimo: int, maximo: int, valor: int) -> QSpinBox:
    caja = QSpinBox()
    caja.setRange(minimo, maximo)
    caja.setValue(valor)
    return caja


class _Bloque(QWidget):
    def __init__(self, cantidad: int, integrantes: int, al_cambiar, al_quitar):
        super().__init__()
        self.cantidad = _numero(1, 99, cantidad)
        self.integrantes = _numero(1, 50, integrantes)
        quitar = QPushButton("✕")
        quitar.setToolTip("Quitar este bloque")
        quitar.setFixedWidth(28)
        capa = QHBoxLayout(self)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.cantidad)
        capa.addWidget(QLabel("grupos de"))
        capa.addWidget(self.integrantes)
        capa.addWidget(QLabel("integrantes"))
        capa.addStretch()
        capa.addWidget(quitar)
        self.cantidad.valueChanged.connect(al_cambiar)
        self.integrantes.valueChanged.connect(al_cambiar)
        quitar.clicked.connect(lambda: al_quitar(self))

    def valor(self) -> tuple[int, int]:
        return self.cantidad.value(), self.integrantes.value()


class DialogoCrearGrupos(QDialog):
    """«5 grupos de 5 + 4 grupos de 4», con una sugerencia para que todos queden llenos."""

    def __init__(self, estudiantes: int, sugerir: Sugeridor, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Crear grupos")
        self.estudiantes = estudiantes
        self.sugerir_con = sugerir
        self.bloques_widgets: list[_Bloque] = []

        self.minimo = _numero(1, 50, 4)
        self.maximo = _numero(1, 50, 5)
        self.boton_sugerir = QPushButton("Sugerir")
        self.boton_sugerir.setToolTip(
            "La menor cantidad de grupos con todos llenos; entre esas, la más pareja"
        )
        self.boton_sugerir.clicked.connect(self.sugerir)
        self.mensaje = QLabel()
        self.mensaje.setWordWrap(True)
        arriba = QHBoxLayout()
        arriba.addWidget(QLabel("Integrantes por grupo: entre"))
        arriba.addWidget(self.minimo)
        arriba.addWidget(QLabel("y"))
        arriba.addWidget(self.maximo)
        arriba.addWidget(self.boton_sugerir)
        arriba.addStretch()

        self.capa_bloques = QVBoxLayout()
        self.boton_agregar = QPushButton("+ Agregar bloque")
        self.boton_agregar.clicked.connect(lambda: self.agregar_bloque(1, self.maximo.value()))
        self.resumen = QLabel()

        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.boton_crear = botones.button(QDialogButtonBox.StandardButton.Ok)
        self.boton_crear.setText("Crear grupos")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)

        capa = QVBoxLayout(self)
        capa.addLayout(arriba)
        capa.addWidget(self.mensaje)
        capa.addLayout(self.capa_bloques)
        capa.addWidget(self.boton_agregar, alignment=Qt.AlignmentFlag.AlignLeft)
        capa.addWidget(self.resumen)
        capa.addWidget(botones)
        self._actualizar()
        self.sugerir()

    def agregar_bloque(self, cantidad: int, integrantes: int) -> None:
        bloque = _Bloque(cantidad, integrantes, self._actualizar, self._quitar)
        self.bloques_widgets.append(bloque)
        self.capa_bloques.addWidget(bloque)
        self._actualizar()

    def _quitar(self, bloque: _Bloque) -> None:
        self.bloques_widgets.remove(bloque)
        bloque.setParent(None)
        bloque.deleteLater()
        self._actualizar()

    def _limpiar(self) -> None:
        for b in list(self.bloques_widgets):
            self._quitar(b)

    def sugerir(self) -> None:
        minimo, maximo = self.minimo.value(), self.maximo.value()
        if minimo > maximo:
            self.mensaje.setText("El mínimo no puede ser mayor que el máximo.")
            return
        sugerencia = self.sugerir_con(minimo, maximo)
        if sugerencia is None:
            self.mensaje.setText(
                f"Con {self.estudiantes} estudiantes activos no hay forma de que todos los "
                f"grupos de {minimo} a {maximo} queden llenos. Arma los bloques a mano."
            )
            return
        self._limpiar()
        for cantidad, integrantes in sugerencia:
            self.agregar_bloque(cantidad, integrantes)
        self.mensaje.setText(
            f"{self.estudiantes} estudiantes activos: {describir(sugerencia)}."
            if sugerencia
            else "No hay estudiantes activos."
        )

    def bloques(self) -> list[tuple[int, int]]:
        return [b.valor() for b in self.bloques_widgets]

    def _actualizar(self) -> None:
        cupos = sum(c * i for c, i in self.bloques())
        grupos = sum(c for c, _ in self.bloques())
        texto = f"{grupos} grupos · {cupos} cupos para {self.estudiantes} estudiantes activos"
        if cupos < self.estudiantes:
            texto += f" (faltan {self.estudiantes - cupos} cupos)"
            color = "#b02a37"
        elif cupos > self.estudiantes:
            texto += f" (sobran {cupos - self.estudiantes})"
            color = "#997404"
        else:
            color = "#146c43"
        self.resumen.setText(texto)
        self.resumen.setStyleSheet(f"color: {color};")
        self.boton_crear.setEnabled(bool(self.bloques_widgets))


class DialogoListadoGrupos(QDialog):
    """Vista previa del listado (lo mismo que el PDF) y botones para guardarlo."""

    def __init__(self, listado: ListadoGrupos, nombre_sugerido: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Listado de grupos")
        self.listado = listado
        self.nombre_sugerido = nombre_sugerido
        self.ultima_ruta: Path | None = None

        paginas = QWidget()
        capa_paginas = QVBoxLayout(paginas)
        for i in range(listado.paginas):
            imagen = QLabel()
            imagen.setPixmap(QPixmap.fromImage(listado.imagen(i, 720)))
            imagen.setStyleSheet("border: 1px solid #999;")
            capa_paginas.addWidget(imagen, alignment=Qt.AlignmentFlag.AlignHCenter)
        desplazable = QScrollArea()
        desplazable.setWidget(paginas)
        desplazable.setWidgetResizable(True)

        self.boton_pdf = QPushButton("Guardar PDF…")
        self.boton_html = QPushButton("Guardar HTML…")
        cerrar = QPushButton("Cerrar")
        self.boton_pdf.clicked.connect(lambda: self.guardar("pdf"))
        self.boton_html.clicked.connect(lambda: self.guardar("html"))
        cerrar.clicked.connect(self.accept)
        self.estado = QLabel()
        self.estado.setStyleSheet("color: #146c43;")
        abajo = QHBoxLayout()
        abajo.addWidget(self.estado, 1)
        abajo.addWidget(self.boton_pdf)
        abajo.addWidget(self.boton_html)
        abajo.addWidget(cerrar)

        capa = QVBoxLayout(self)
        capa.addWidget(desplazable)
        capa.addLayout(abajo)
        self.resize(800, 900)

    def guardar(self, formato: str, ruta: str | None = None) -> Path | None:
        if ruta is None:
            filtro = "PDF (*.pdf)" if formato == "pdf" else "Página web (*.html)"
            ruta, _ = QFileDialog.getSaveFileName(
                self, "Guardar listado", f"{self.nombre_sugerido}.{formato}", filtro
            )
            if not ruta:
                return None
        destino = Path(ruta)
        if destino.suffix.lower() != f".{formato}":
            destino = destino.with_suffix(f".{formato}")
        if formato == "pdf":
            self.listado.guardar_pdf(destino)
        else:
            self.listado.guardar_html(destino)
        self.ultima_ruta = destino
        self.estado.setText(f"✔ Guardado en {destino}")
        return destino
