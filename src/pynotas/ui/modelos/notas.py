"""Modelo de la tabla de notas de una rama del esquema.

Una fila por estudiante y, en orden, las notas de la rama y los resultados de
sus nodos internos (como en la planilla: Entrega 1, Entrega 2, Entregas,
Presentación, Proyecto). Las hojas individuales se editan; los resultados se
calculan al vuelo y son de solo lectura.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from PyQt6.QtCore import QAbstractTableModel, QModelIndex, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPixmap

from pynotas.dominio.decimales import (
    formatear,
    redondear,
    texto_ingresada,
    texto_puntos,
    texto_resultado,
)
from pynotas.dominio.esquema import Esquema, Modo, Nodo
from pynotas.dominio.motor import Ausencia, Faltante, Resultado
from pynotas.dominio.reglas import PuntosExtra
from pynotas.servicios.notas import CalculoCurso, Celda, FilaCurso, Fuente

FIJAS = ("N°", "Apellidos", "Nombres", "Grupo")
COLOR_RETIRADO = QColor("#8a8a8a")
COLOR_RESULTADO = QColor("#eef1f4")
COLOR_SUPUESTA = QColor("#ffe69c")  # resultado calculado con notas faltantes (1,0)
COLOR_APROBADO = QColor("#a8dcb0")
COLOR_REPROBADO = QColor("#f4a6a6")
COLOR_GRUPO = QColor("#e3eefb")  # nota que viene del grupo
COLOR_EXCEPCION = QColor("#fde2c8")  # nota individual que reemplaza a la del grupo


@dataclass(frozen=True)
class Columna:
    nodo: Nodo
    titulo: str
    seleccionada: bool  # el nodo elegido en el árbol (su resultado va en negrita)
    es_raiz: bool

    @property
    def es_hoja(self) -> bool:
        return self.nodo.es_hoja

    @property
    def grupal(self) -> bool:
        return self.es_hoja and self.nodo.modo is Modo.GRUPAL

    @property
    def editable(self) -> bool:
        """Se escribe en todas las hojas; en una grupal, crea una excepción."""
        return self.es_hoja

    @property
    def pegable(self) -> bool:
        """Pegar y borrar en bloque, solo en las individuales (las grupales, por grupo)."""
        return self.es_hoja and self.nodo.modo is Modo.INDIVIDUAL


_ICONO: QIcon | None = None


def icono_excepcion() -> QIcon:
    """Lápiz pequeño: nota individual que reemplaza a la del grupo."""
    global _ICONO
    if _ICONO is None:
        imagen = QPixmap(12, 12)
        imagen.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(imagen)
        pintor.setPen(QColor("#b35c00"))
        fuente = QFont()
        fuente.setPixelSize(12)
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.drawText(imagen.rect(), Qt.AlignmentFlag.AlignCenter, "✎")
        pintor.end()
        _ICONO = QIcon(imagen)
    return _ICONO


def columnas_de(esquema: Esquema, clave: str) -> list[Columna]:
    """Las hojas y nodos internos de la rama, en postorden (cada resultado tras sus notas)."""
    elegido = esquema.buscar(clave)
    columnas: list[Columna] = []

    def visitar(nodo: Nodo, ruta: list[str]) -> None:
        for hijo in nodo.hijos:
            visitar(hijo, [*ruta, nodo.nombre] if nodo is not elegido else ruta)
        # Si el nombre se repite dentro de la rama (Control de entrada en cada
        # laboratorio), se antepone el nodo que lo contiene.
        titulo = nodo.nombre
        if ruta and nombres.count(nodo.nombre) > 1:
            titulo = f"{ruta[-1]}\n{nodo.nombre}"
        columnas.append(Columna(nodo, titulo, nodo is elegido, nodo is esquema.raiz))

    nombres = [n.nombre for n in _subarbol(elegido)]
    visitar(elegido, [])
    return columnas


def _subarbol(nodo: Nodo) -> list[Nodo]:
    return [nodo, *(d for h in nodo.hijos for d in _subarbol(h))]


def _puntos_extra(calculo: CalculoCurso | None) -> dict[str, PuntosExtra]:
    """Hoja de puntos extra → su regla."""
    if calculo is None:
        return {}
    return {r.puntos: r for r in calculo.reglas if isinstance(r, PuntosExtra) and r.activa}


def mostrar(valor: Decimal) -> str:
    """Un resultado calculado: un decimal, o dos si el esquema no lo redondea."""
    return texto_resultado(valor)


def describir_faltantes(faltantes: tuple[Faltante, ...]) -> str:
    partes = [
        f"{f.nombre} ({'sin grupo' if f.motivo is Ausencia.SIN_GRUPO else 'vacía'})"
        for f in faltantes
    ]
    return "Calculado con 1,0 en: " + ", ".join(partes)


class ModeloNotas(QAbstractTableModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.calculo: CalculoCurso | None = None
        self.columnas: list[Columna] = []
        self._filas: list[FilaCurso] = []
        self.mostrar_retirados = True
        self.solo_lectura = False
        self.numeros_grupo: dict[int, int] = {}
        self.puntos: dict[str, PuntosExtra] = {}  # hojas de puntos extra
        # Verde/rojo según la nota de aprobación (None: sin colores).
        self.aprobacion: Decimal | None = Decimal("4.0")
        # Lo pone la pestaña: guarda la nota y devuelve si se aceptó.
        self.editar: Callable[[FilaCurso, Nodo, str], bool] | None = None

    # --- carga ---

    def cargar(
        self,
        calculo: CalculoCurso | None,
        clave: str | None,
        numeros_grupo: dict[int, int] | None = None,
    ) -> None:
        self.beginResetModel()
        self.calculo = calculo
        self.numeros_grupo = numeros_grupo or {}
        self.puntos = _puntos_extra(calculo)
        self.columnas = columnas_de(calculo.esquema, clave) if calculo and clave else []
        self._filtrar()
        self.endResetModel()

    def actualizar(self, calculo: CalculoCurso, numeros_grupo: dict[int, int]) -> None:
        """Mismos estudiantes y columnas, valores nuevos (tras editar una nota)."""
        self.calculo = calculo
        self.puntos = _puntos_extra(calculo)
        self.numeros_grupo = numeros_grupo
        self._filtrar()
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(
                self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
            )

    def fijar_mostrar_retirados(self, mostrar: bool) -> None:
        self.beginResetModel()
        self.mostrar_retirados = mostrar
        self._filtrar()
        self.endResetModel()

    def _filtrar(self) -> None:
        filas = self.calculo.filas if self.calculo else []
        self._filas = [f for f in filas if self.mostrar_retirados or f.estudiante.activo]

    # --- acceso ---

    def fila(self, fila: int) -> FilaCurso:
        return self._filas[fila]

    def columna(self, columna: int) -> Columna | None:
        return self.columnas[columna - len(FIJAS)] if columna >= len(FIJAS) else None

    def fila_de(self, estudiante_id: int) -> int | None:
        return next(
            (i for i, f in enumerate(self._filas) if f.estudiante.id == estudiante_id), None
        )

    def columna_de(self, clave: str) -> int | None:
        return next(
            (i + len(FIJAS) for i, c in enumerate(self.columnas) if c.nodo.clave == clave), None
        )

    def es_editable(self, indice: QModelIndex) -> bool:
        col = self.columna(indice.column())
        return col is not None and col.editable and not self.solo_lectura

    def es_pegable(self, indice: QModelIndex) -> bool:
        col = self.columna(indice.column())
        return col is not None and col.pegable and not self.solo_lectura

    def celda(self, indice: QModelIndex) -> Celda | None:
        col = self.columna(indice.column())
        if col is None or not col.es_hoja:
            return None
        return self._filas[indice.row()].celdas[col.nodo.clave]

    def rowCount(self, parent: QModelIndex | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self._filas)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(FIJAS) + len(self.columnas) if self.columnas else 0

    def headerData(self, seccion, orientacion, rol=Qt.ItemDataRole.DisplayRole):
        if orientacion != Qt.Orientation.Horizontal:
            return None
        col = self.columna(seccion)
        if rol == Qt.ItemDataRole.DisplayRole:
            return FIJAS[seccion] if col is None else col.titulo
        if rol == Qt.ItemDataRole.FontRole and col is not None and not col.es_hoja:
            fuente = QFont()
            fuente.setBold(True)
            return fuente
        if rol == Qt.ItemDataRole.ToolTipRole and col is not None:
            if not col.es_hoja:
                return f"Resultado de «{col.nodo.nombre}», calculado (no se edita)"
            if col.nodo.modo is Modo.GRUPAL:
                return (
                    f"«{col.nodo.nombre}» es grupal: se ingresa en la tabla de grupos. "
                    "Escribir aquí le da al estudiante una nota individual (excepción)."
                )
        return None

    def flags(self, indice: QModelIndex) -> Qt.ItemFlag:
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.es_editable(indice):
            base |= Qt.ItemFlag.ItemIsEditable
        return base

    # --- datos ---

    def data(self, indice: QModelIndex, rol=Qt.ItemDataRole.DisplayRole):
        if not indice.isValid():
            return None
        fila = self._filas[indice.row()]
        col = self.columna(indice.column())
        if col is None:
            return self._fija(fila, indice, rol)
        if col.es_hoja:
            return self._hoja(fila, col, rol)
        return self._resultado(fila, col, rol)

    def _retirado(self, fila: FilaCurso, rol):
        if fila.estudiante.activo:
            return None
        if rol == Qt.ItemDataRole.ForegroundRole:
            return QBrush(COLOR_RETIRADO)
        if rol == Qt.ItemDataRole.FontRole:
            fuente = QFont()
            fuente.setItalic(True)
            return fuente
        return None

    def _fija(self, fila: FilaCurso, indice: QModelIndex, rol):
        e = fila.estudiante
        if indice.column() == 3:
            return self._grupo(fila, rol)
        if rol == Qt.ItemDataRole.DisplayRole:
            return (str(indice.row() + 1), e.apellidos, e.nombres)[indice.column()]
        if rol == Qt.ItemDataRole.ToolTipRole and not e.activo:
            return "Retirado: no aparece al entregar notas"
        return self._retirado(fila, rol)

    def _grupo(self, fila: FilaCurso, rol):
        """Número del grupo del estudiante (en las evaluaciones grupales del esquema)."""
        grupales = [
            celda for celda in fila.celdas.values()
            if celda.grupo_id is not None or celda.fuente is Fuente.SIN_GRUPO
        ]  # fmt: skip
        if rol == Qt.ItemDataRole.DisplayRole:
            if not grupales:
                return ""
            numeros = []
            for celda in grupales:
                n = self.numeros_grupo.get(celda.grupo_id) if celda.grupo_id else None
                texto = "—" if n is None else str(n)
                if texto not in numeros:
                    numeros.append(texto)
            return " / ".join(numeros)
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if rol == Qt.ItemDataRole.ToolTipRole and grupales:
            return "Grupo del estudiante («—»: sin grupo)"
        return self._retirado(fila, rol)

    def fijar_aprobacion(self, aprobacion: Decimal | None) -> None:
        self.aprobacion = aprobacion
        if self.rowCount() and self.columnCount():
            self.dataChanged.emit(
                self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1)
            )

    def _color_aprobacion(self, fila: FilaCurso, valor: Decimal | None) -> QBrush | None:
        """Verde si aprueba, rojo si no; se compara la nota a 1 decimal (3,95 aprueba)."""
        if self.aprobacion is None or valor is None or not fila.estudiante.activo:
            return None
        aprueba = redondear(valor, 1) >= self.aprobacion
        return QBrush(COLOR_APROBADO if aprueba else COLOR_REPROBADO)

    def _reemplazo(self, fila: FilaCurso, nodo: Nodo) -> Resultado | None:
        """El resultado del padre, si la recuperativa reemplazó a esta nota."""
        if fila.resultado is None:
            return None
        for r in fila.resultado.calculo.resultados.values():
            if r.reemplazada == nodo.clave:
                return r
        return None

    def _hoja(self, fila: FilaCurso, col: Columna, rol):
        celda: Celda = fila.celdas[col.nodo.clave]
        puntos = self.puntos.get(col.nodo.clave)
        formato = texto_ingresada if puntos is None else texto_puntos
        texto = "" if celda.valor is None else formato(celda.valor)
        if rol == Qt.ItemDataRole.DisplayRole:
            if celda.fuente is Fuente.SIN_GRUPO:
                return "sin grupo"
            return texto
        if rol == Qt.ItemDataRole.EditRole:
            return texto
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if rol == Qt.ItemDataRole.DecorationRole:
            return icono_excepcion() if celda.fuente is Fuente.EXCEPCION else None
        reemplazada = self._reemplazo(fila, col.nodo)
        if rol == Qt.ItemDataRole.FontRole:
            fuente = self._retirado(fila, rol) or QFont()
            if reemplazada is not None:
                fuente.setStrikeOut(True)
            if celda.fuente is Fuente.SIN_GRUPO:
                fuente.setItalic(True)
            return fuente
        if rol == Qt.ItemDataRole.BackgroundRole:
            if puntos is None and (color := self._color_aprobacion(fila, celda.valor)) is not None:
                return color
            if celda.fuente is Fuente.GRUPO:
                return QBrush(COLOR_GRUPO)
            if celda.fuente is Fuente.EXCEPCION:
                return QBrush(COLOR_EXCEPCION)
            return None
        if rol == Qt.ItemDataRole.ForegroundRole:
            if celda.fuente is Fuente.SIN_GRUPO:
                return QBrush(COLOR_RETIRADO)
            return self._retirado(fila, rol)
        if rol == Qt.ItemDataRole.ToolTipRole:
            return self._ayuda_hoja(fila, col, celda, reemplazada)
        return None

    def _ayuda_hoja(self, fila, col, celda: Celda, reemplazada) -> str | None:
        partes = []
        puntos = self.puntos.get(col.nodo.clave)
        if puntos is not None:
            padre = self.calculo.esquema.buscar(puntos.nodo).nombre
            partes.append(
                f"Puntos extra (0,0 a {formatear(puntos.maximo)}): se suman a «{padre}», "
                "con tope 7,0. Vacío: 0."
            )
        numero = self.numeros_grupo.get(celda.grupo_id) if celda.grupo_id else None
        if celda.fuente is Fuente.GRUPO:
            partes.append(f"Nota del Grupo {numero}")
        elif celda.fuente is Fuente.EXCEPCION:
            if numero is None:
                partes.append("Nota individual (no tiene grupo)")
            else:
                partes.append(
                    f"✎ Nota individual: reemplaza a la del Grupo {numero}. "
                    "Clic derecho → «Volver a la nota del grupo» para quitarla."
                )
        elif celda.fuente is Fuente.SIN_GRUPO:
            partes.append("No tiene grupo: cuenta como 1,0")
        elif celda.fuente is Fuente.VACIA and celda.grupo_id:
            partes.append(f"El Grupo {numero} todavía no tiene nota")
        if celda.valor is not None and celda.valor != celda.valor.quantize(Decimal("0.1")):
            partes.append(f"Se calcula como {formatear(celda.valor, 1)}")
        if reemplazada is not None:
            partes.append("Reemplazada por la recuperativa")
        if fila.resultado is not None:
            propio = fila.resultado.calculo.resultados.get(col.nodo.clave)
            if propio is not None and propio.sin_rendir:
                partes.append("No rendida: no reemplaza ninguna nota")
        return "\n".join(partes) or None

    def _resultado(self, fila: FilaCurso, col: Columna, rol):
        valor, faltantes, extra = None, (), None
        if fila.resultado is not None:
            if col.es_raiz:
                valor, faltantes = fila.resultado.final, fila.resultado.faltantes
                if fila.resultado.eximido:
                    extra = "Eximido: la nota final es la NP"
            else:
                r = fila.resultado.calculo[col.nodo.clave]
                valor, faltantes = r.valor, r.faltantes
        if rol == Qt.ItemDataRole.DisplayRole:
            return "—" if valor is None else mostrar(valor)
        if rol == Qt.ItemDataRole.TextAlignmentRole:
            return Qt.AlignmentFlag.AlignCenter
        if rol == Qt.ItemDataRole.BackgroundRole:
            if faltantes:
                return QBrush(COLOR_SUPUESTA)
            return self._color_aprobacion(fila, valor) or QBrush(COLOR_RESULTADO)
        if rol == Qt.ItemDataRole.FontRole:
            fuente = self._retirado(fila, rol) or QFont()
            fuente.setBold(col.seleccionada)
            return fuente
        if rol == Qt.ItemDataRole.ForegroundRole:
            return self._retirado(fila, rol)
        if rol == Qt.ItemDataRole.ToolTipRole:
            partes = []
            if valor is not None and mostrar(valor) != formatear(valor):
                partes.append(f"Valor exacto: {formatear(valor)}")
            if faltantes:
                partes.append(describir_faltantes(faltantes))
            if extra:
                partes.append(extra)
            return "\n".join(partes) or None
        return None

    def setData(self, indice: QModelIndex, valor, rol=Qt.ItemDataRole.EditRole) -> bool:
        if rol != Qt.ItemDataRole.EditRole or not self.es_editable(indice) or not self.editar:
            return False
        col = self.columna(indice.column())
        return self.editar(self._filas[indice.row()], col.nodo, str(valor or ""))
