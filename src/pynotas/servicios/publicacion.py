"""Publicar notas: tabla anónima (RUT + columnas elegidas), desordenada, solo activos.

Las columnas se eligen libremente: cualquier nota o resultado del árbol del
esquema y, fuera del árbol, NP, Eximido, Nota requerida y Nota final. Cada
publicación sale en un orden distinto (``random.SystemRandom``), así que
comparando dos listados no se pueden deducir identidades.

Un resultado calculado con notas faltantes (que cuentan como 1,0) es
provisorio: por defecto se publica vacío, para no entregar un valor supuesto.
"""

import random
import sqlite3
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from pynotas.db.repos import cursos, publicaciones
from pynotas.dominio.decimales import formatear, texto_puntos, texto_resultado
from pynotas.dominio.esquema import Esquema, Nodo
from pynotas.dominio.reglas import Eximicion, NotaRequerida, PuntosExtra, Regla
from pynotas.dominio.rut import formatear as formatear_rut
from pynotas.servicios.notas import FilaCurso, Fuente, calcular_curso

# Columnas fuera del árbol: su clave no se confunde con las de los nodos («e12»).
NP, EXIMIDO, REQUERIDA, FINAL = "np", "eximido", "requerida", "final"
TITULOS_ESPECIALES = {
    NP: "NP",
    EXIMIDO: "Eximido",
    REQUERIDA: "Nota requerida",
    FINAL: "Nota final",
}


class SinColumnas(ValueError):
    pass


class EsquemaSinCalcular(ValueError):
    pass


@dataclass(frozen=True)
class Columna:
    clave: str
    titulo: str
    nodo: Nodo | None = None  # None: columna fuera del árbol

    @property
    def es_hoja(self) -> bool:
        return self.nodo is not None and self.nodo.es_hoja


def _examen(reglas: list[Regla]) -> str | None:
    for r in reglas:
        if isinstance(r, Eximicion | NotaRequerida) and r.activa:
            return r.examen
    return None


_VOCALES = set("aeiouáéíóú")


def singular(nombre: str) -> str:
    """Singular de la última palabra, solo si es seguro: «Solemnes» → «Solemne»,
    «Entregas» → «Entrega», «Informes» → «Informe». Si el plural pudo ser «-es»
    sobre una consonante («Controles», «Evaluaciones»), se deja como está."""
    cabeza, _, palabra = nombre.rpartition(" ")
    minuscula = palabra.lower()
    if len(palabra) < 4 or not minuscula.endswith("s") or minuscula.endswith("ss"):
        return nombre
    if minuscula[-2] not in _VOCALES:
        return nombre
    if minuscula.endswith("es") and minuscula[-3] not in _VOCALES and minuscula[-4] in _VOCALES:
        return nombre  # Control-es, Evaluación-es: no se adivina
    return f"{cabeza} {palabra[:-1]}" if cabeza else palabra[:-1]


def claves_de_puntos(reglas: list[Regla]) -> set[str]:
    """Hojas de puntos extra (se muestran con un decimal y no son notas)."""
    return {r.puntos for r in reglas if isinstance(r, PuntosExtra) and r.activa}


def columnas_elegibles(esquema: Esquema, reglas: list[Regla]) -> list[Columna]:
    """Las columnas publicables: el árbol (cada resultado tras sus notas) y las especiales.

    Los resultados se titulan «Nota final Solemne», para distinguirlos de sus notas.

    La raíz no va: su valor es la «Nota final» (que considera la eximición).
    """
    columnas = []
    nombres = [n.nombre for n in esquema.nodos()]

    def visitar(nodo: Nodo, padre: Nodo | None) -> None:
        for hijo in nodo.hijos:  # cada resultado después de sus notas, como en la planilla
            visitar(hijo, nodo)
        if padre is not None:
            titulo = nodo.nombre
            if nombres.count(nodo.nombre) > 1:  # «Informe» en cada laboratorio
                titulo = f"{padre.nombre} · {nodo.nombre}"
            if nodo.hijos:  # un resultado: que no se confunda con sus notas
                titulo = f"Nota final {singular(titulo)}"
            columnas.append(Columna(nodo.clave, titulo, nodo))

    visitar(esquema.raiz, None)
    activas = {type(r) for r in reglas if r.activa}
    if _examen(reglas) is not None:
        columnas.append(Columna(NP, TITULOS_ESPECIALES[NP]))
        if Eximicion in activas:
            columnas.append(Columna(EXIMIDO, TITULOS_ESPECIALES[EXIMIDO]))
        if NotaRequerida in activas:
            columnas.append(Columna(REQUERIDA, TITULOS_ESPECIALES[REQUERIDA]))
    columnas.append(Columna(FINAL, TITULOS_ESPECIALES[FINAL]))
    return columnas


@dataclass(frozen=True)
class Valor:
    texto: str
    provisorio: bool = False  # calculado con notas faltantes (1,0)
    omitido: bool = False  # provisorio que se publica vacío


# Qué estudiantes entran, según la eximición.
TODOS, SIN_EXIMIDOS, SOLO_EXIMIDOS = "todos", "sin eximidos", "solo eximidos"


@dataclass(frozen=True)
class FilaPublicada:
    rut: str  # formateado: 12.345.678-5
    valores: list[Valor]


@dataclass
class Publicacion:
    titulo: str  # «Electricidad (NRC 1001)»
    semestre: str
    columnas: list[Columna]
    filas: list[FilaPublicada]
    incluir_provisorios: bool
    fecha: date = field(default_factory=date.today)
    eximidos: str = TODOS

    @property
    def subtitulo(self) -> str:
        evaluaciones = ", ".join(c.titulo for c in self.columnas)
        quienes = " · Estudiantes eximidos" if self.eximidos == SOLO_EXIMIDOS else ""
        return f"Semestre {self.semestre} · {evaluaciones}{quienes} · {self.fecha:%d-%m-%Y}"

    @property
    def encabezados(self) -> list[str]:
        return ["RUT", *(c.titulo for c in self.columnas)]

    def provisorios(self) -> dict[str, int]:
        """Por columna, cuántas celdas son provisorias (las marca la vista previa)."""
        cuenta = {}
        for i, c in enumerate(self.columnas):
            n = sum(f.valores[i].provisorio for f in self.filas)
            if n:
                cuenta[c.titulo] = n
        return cuenta

    def textos(self) -> list[list[str]]:
        """Filas como texto: RUT y valores (lo que se publica)."""
        return [[f.rut, *(v.texto for v in f.valores)] for f in self.filas]


def texto_nota(valor: Decimal) -> str:
    """Nota ingresada: dos decimales, tal como se ingresó (5,56 → «5,56»; 6 → «6,00»)."""
    return formatear(valor, 2)


def _valor(
    fila: FilaCurso, col: Columna, examen: str | None, incluir: bool, puntos: set[str] = frozenset()
) -> Valor:
    r = fila.resultado

    def calculado(texto: str, faltantes) -> Valor:
        if faltantes and not incluir:
            return Valor("", provisorio=True, omitido=True)
        return Valor(texto, provisorio=bool(faltantes))

    if col.nodo is not None:
        if col.es_hoja:
            celda = fila.celdas[col.clave]
            ignorado = r.eximido and col.clave == examen
            if celda.valor is None or celda.fuente is Fuente.SIN_GRUPO or ignorado:
                return Valor("")
            if col.clave in puntos:
                return Valor(texto_puntos(celda.valor))
            return Valor(texto_nota(celda.valor))  # el examen también: se ingresa
        res = r.calculo[col.clave]
        return calculado(texto_resultado(res.valor), res.faltantes)

    faltantes_np = tuple(
        f for h in r.calculo.esquema.raiz.hijos if h.clave != examen
        for f in r.calculo[h.clave].faltantes
    )  # fmt: skip
    if col.clave == NP:
        return calculado(texto_resultado(r.np), faltantes_np)
    if col.clave == EXIMIDO:
        return calculado("Sí" if r.eximido else "No", faltantes_np)
    if col.clave == REQUERIDA:
        q = r.requerida
        if r.eximido:
            return calculado("Eximido", faltantes_np)
        if q is None:
            return Valor("")
        texto = "Imposible" if q.imposible else texto_resultado(q.valor)
        return calculado(texto, q.faltantes)
    return calculado(texto_resultado(r.final), r.faltantes)  # FINAL


def armar_publicacion(
    con: sqlite3.Connection,
    curso_id: int,
    claves: list[str],
    *,
    incluir_provisorios: bool = False,
    azar: random.Random | None = None,
    fecha: date | None = None,
    eximidos: str = TODOS,
) -> Publicacion:
    """Tabla anónima con las columnas pedidas (en el orden del árbol), desordenada.

    ``eximidos``: TODOS, SIN_EXIMIDOS (p. ej., la nota requerida en el examen) o
    SOLO_EXIMIDOS (p. ej., para avisarles que se eximieron).
    """
    if eximidos not in (TODOS, SIN_EXIMIDOS, SOLO_EXIMIDOS):
        raise ValueError(f"Opción de eximidos desconocida: {eximidos}")
    calculo = calcular_curso(con, curso_id)  # solo activos
    if calculo.error:
        raise EsquemaSinCalcular(calculo.error)
    elegibles = columnas_elegibles(calculo.esquema, calculo.reglas)
    pedidas = set(claves)
    columnas = [c for c in elegibles if c.clave in pedidas]
    if not columnas:
        raise SinColumnas("Elige al menos una evaluación para publicar")
    examen = _examen(calculo.reglas)
    puntos = claves_de_puntos(calculo.reglas)
    filas = [
        FilaPublicada(
            formatear_rut(f.estudiante.rut),
            [_valor(f, c, examen, incluir_provisorios, puntos) for c in columnas],
        )
        for f in calculo.filas
        if f.estudiante.activo
        and (eximidos == TODOS or (f.resultado.eximido == (eximidos == SOLO_EXIMIDOS)))
    ]
    (azar or random.SystemRandom()).shuffle(filas)
    curso = cursos.obtener_curso(con, curso_id)
    return Publicacion(
        curso.titulo, curso.semestre, columnas, filas, incluir_provisorios,
        fecha or date.today(), eximidos,
    )  # fmt: skip


# --- historial -------------------------------------------------------------------------------


def registrar(con: sqlite3.Connection, curso_id: int, p: Publicacion, formato: str) -> int:
    """Anota en el historial que se entregó (copió o guardó) esta publicación."""
    with con:
        return publicaciones.registrar(
            con, curso_id, [(c.clave, c.titulo) for c in p.columnas], formato,
            len(p.filas), p.incluir_provisorios,
        )  # fmt: skip


def historial(con: sqlite3.Connection, curso_id: int):
    return publicaciones.listar(con, curso_id)


def quitar_del_historial(con: sqlite3.Connection, publicacion_id: int) -> None:
    with con:
        publicaciones.eliminar(con, publicacion_id)


def ultima_por_columna(con: sqlite3.Connection, curso_id: int) -> dict[str, datetime]:
    """Clave → cuándo se publicó por última vez (para marcarla en el árbol)."""
    ultimas: dict[str, datetime] = {}
    for registro in historial(con, curso_id):  # la más reciente primero
        for clave in registro.claves:
            ultimas.setdefault(clave, registro.fecha)
    return ultimas
