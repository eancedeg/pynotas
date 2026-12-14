"""Servicio de notas: ingresar notas y calcular el curso completo.

Nota efectiva de un estudiante en una hoja del árbol:
- Evaluación individual: su nota, o vacía.
- Evaluación grupal: su excepción (nota individual) si la tiene; si no, la nota
  de su grupo; si no tiene grupo, «sin grupo»; si el grupo no tiene nota, vacía.

Los cálculos para entregar notas usan solo a los estudiantes activos.
"""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from pynotas.db.repos import cursos, grupos, notas
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import Estudiante, estudiantes_activos, listar_estudiantes
from pynotas.dominio.decimales import leer_decimal, leer_nota
from pynotas.dominio.esquema import Esquema, EsquemaInvalido, Modo, Nodo
from pynotas.dominio.motor import Ausencia, Nota
from pynotas.dominio.reglas import Regla
from pynotas.dominio.resultado import ResultadoFinal, calcular_final
from pynotas.servicios.cursos import obtener_esquema


class Fuente(Enum):
    """De dónde sale la nota que se ve en una celda."""

    INDIVIDUAL = "individual"  # nota de una evaluación individual
    GRUPO = "grupo"  # nota del grupo del estudiante
    EXCEPCION = "excepción"  # nota individual que reemplaza a la del grupo
    VACIA = "vacía"
    SIN_GRUPO = "sin grupo"


@dataclass(frozen=True)
class Celda:
    valor: Decimal | None  # tal como se ingresó
    fuente: Fuente
    grupo_id: int | None = None  # grupo del estudiante, en evaluaciones grupales

    def para_el_motor(self) -> Nota:
        if self.valor is not None:
            return self.valor
        return Ausencia.SIN_GRUPO if self.fuente is Fuente.SIN_GRUPO else Ausencia.VACIA


@dataclass(frozen=True)
class FilaCurso:
    estudiante: Estudiante
    celdas: dict[str, Celda]  # clave de la hoja → celda
    resultado: ResultadoFinal | None  # None si el esquema no se puede calcular


@dataclass(frozen=True)
class CalculoCurso:
    esquema: Esquema
    reglas: list[Regla]
    filas: list[FilaCurso]
    error: str | None = None  # por qué el esquema no se puede calcular


# --- ingresar ------------------------------------------------------------------


def _leer(
    texto: str | Decimal | None, con: sqlite3.Connection | None = None, evaluacion_id=None
) -> Decimal | None:
    """Lee una nota (1,0 a 7,0) o, si la evaluación es de puntos extra, sus puntos."""
    if texto is None or (isinstance(texto, str) and not texto.strip()):
        return None
    texto = texto.strip() if isinstance(texto, str) else texto
    if con is None or evaluacion_id is None:
        return leer_nota(texto)
    return notas.validar_para(con, evaluacion_id, leer_decimal(texto))


def ingresar_nota(
    con: sqlite3.Connection, estudiante_id: int, evaluacion_id: int, texto: str | Decimal | None
) -> None:
    """Pone o borra (texto vacío) la nota de un estudiante.

    En una evaluación grupal, la nota queda como excepción a la de su grupo.
    """
    valor = _leer(texto, con, evaluacion_id)
    with con:
        if valor is None:
            notas.borrar_nota(con, estudiante_id, evaluacion_id)
        else:
            notas.poner_nota(con, estudiante_id, evaluacion_id, valor)


@dataclass(frozen=True)
class Cambio:
    estudiante_id: int
    evaluacion_id: int
    texto: str | Decimal | None


class NotasInvalidas(ValueError):
    """Alguna nota de un bloque no se pudo leer; no se guardó ninguna."""

    def __init__(self, errores: list[tuple[int, str]]):
        self.errores = errores  # (posición en la lista de cambios, motivo)
        super().__init__("; ".join(m for _, m in errores))


@dataclass(frozen=True)
class CambioGrupo:
    grupo_id: int
    evaluacion_id: int
    texto: str | Decimal | None


def _leer_todas(con: sqlite3.Connection, cambios: list) -> list[Decimal | None]:
    valores, errores = [], []
    for i, cambio in enumerate(cambios):
        try:
            valores.append(_leer(cambio.texto, con, cambio.evaluacion_id))
        except ValueError as error:
            errores.append((i, str(error)))
    if errores:
        raise NotasInvalidas(errores)
    return valores


def ingresar_varias(con: sqlite3.Connection, cambios: list[Cambio]) -> int:
    """Pone o borra varias notas de una vez (por ejemplo, al pegar desde Excel).

    Primero lee todas; si alguna no es válida no guarda ninguna (NotasInvalidas).
    """
    valores = _leer_todas(con, cambios)
    with con:
        for cambio, valor in zip(cambios, valores, strict=True):
            if valor is None:
                notas.borrar_nota(con, cambio.estudiante_id, cambio.evaluacion_id)
            else:
                notas.poner_nota(con, cambio.estudiante_id, cambio.evaluacion_id, valor)
    return len(cambios)


def ingresar_varias_grupo(con: sqlite3.Connection, cambios: list[CambioGrupo]) -> int:
    """Como ingresar_varias, para notas de grupo."""
    valores = _leer_todas(con, cambios)
    with con:
        for cambio, valor in zip(cambios, valores, strict=True):
            if valor is None:
                notas.borrar_nota_grupo(con, cambio.grupo_id, cambio.evaluacion_id)
            else:
                notas.poner_nota_grupo(con, cambio.grupo_id, cambio.evaluacion_id, valor)
    return len(cambios)


@dataclass(frozen=True)
class FilaGrupo:
    grupo: grupos.Grupo
    integrantes: list[Estudiante]  # activos
    notas: dict[int, Decimal]  # evaluación → nota del grupo


def notas_por_grupo(con: sqlite3.Connection, curso_id: int, agrupacion: str) -> list[FilaGrupo]:
    """Grupos de la agrupación (por nombre) con sus integrantes activos y sus notas."""
    agr = next(
        (a for a in grupos.listar_agrupaciones(con, curso_id) if a.nombre == agrupacion), None
    )
    if agr is None:
        return []
    de_grupo = notas.notas_de_grupo_del_curso(con, curso_id)
    activos = {e.id: e for e in estudiantes_activos(con, curso_id)}
    filas = []
    for g in grupos.listar_grupos(con, agr.id):
        integrantes = [activos[i] for i in grupos.integrantes(con, g.id) if i in activos]
        propias = {ev: v for (gid, ev), v in de_grupo.items() if gid == g.id}
        filas.append(FilaGrupo(g, integrantes, propias))
    return filas


def numeros_de_grupo(con: sqlite3.Connection, curso_id: int) -> dict[int, int]:
    """grupo_id → número del grupo, para todo el curso."""
    filas = con.execute(
        """SELECT g.id, g.numero FROM grupo g JOIN agrupacion a ON a.id = g.agrupacion_id
           WHERE a.curso_id = ?""",
        (curso_id,),
    ).fetchall()
    return {f[0]: f[1] for f in filas}


def ingresar_nota_grupo(
    con: sqlite3.Connection, grupo_id: int, evaluacion_id: int, texto: str | Decimal | None
) -> None:
    valor = _leer(texto, con, evaluacion_id)
    with con:
        if valor is None:
            notas.borrar_nota_grupo(con, grupo_id, evaluacion_id)
        else:
            notas.poner_nota_grupo(con, grupo_id, evaluacion_id, valor)


def volver_a_nota_del_grupo(
    con: sqlite3.Connection, estudiante_id: int, evaluacion_id: int
) -> None:
    """Quita la excepción: el estudiante vuelve a tener la nota de su grupo."""
    with con:
        hoja = notas.obtener_hoja(con, evaluacion_id)
        if hoja.modo != Modo.GRUPAL.value:
            raise notas.EvaluacionNoCalificable(f"«{hoja.nombre}» no es grupal")
        notas.borrar_nota(con, estudiante_id, evaluacion_id)


# --- notas efectivas y cálculo -------------------------------------------------------


def _celdas(
    hojas: list[Nodo],
    estudiante_id: int,
    individuales: dict,
    de_grupo: dict,
    mapa_grupos: dict,
    agrupaciones: dict[str, int],
) -> dict[str, Celda]:
    celdas = {}
    for hoja in hojas:
        evaluacion_id = id_de_clave(hoja.clave)
        propia = individuales.get((estudiante_id, evaluacion_id))
        if hoja.modo is Modo.INDIVIDUAL:
            celdas[hoja.clave] = (
                Celda(propia.valor, Fuente.INDIVIDUAL) if propia else Celda(None, Fuente.VACIA)
            )
            continue
        grupo_id = mapa_grupos.get((agrupaciones.get(hoja.agrupacion), estudiante_id))
        if propia is not None:
            celdas[hoja.clave] = Celda(propia.valor, Fuente.EXCEPCION, grupo_id)
        elif grupo_id is None:
            celdas[hoja.clave] = Celda(None, Fuente.SIN_GRUPO)
        elif (valor := de_grupo.get((grupo_id, evaluacion_id))) is not None:
            celdas[hoja.clave] = Celda(valor, Fuente.GRUPO, grupo_id)
        else:
            celdas[hoja.clave] = Celda(None, Fuente.VACIA, grupo_id)
    return celdas


def calcular_curso(
    con: sqlite3.Connection, curso_id: int, *, incluir_retirados: bool = False
) -> CalculoCurso:
    """Notas efectivas y resultado de cada estudiante (por defecto, solo activos)."""
    curso = cursos.obtener_curso(con, curso_id)
    esquema, reglas = obtener_esquema(con, curso_id)
    estudiantes = (
        listar_estudiantes(con, curso_id)
        if incluir_retirados
        else estudiantes_activos(con, curso_id)
    )
    hojas = esquema.hojas()
    individuales = notas.notas_del_curso(con, curso_id)
    de_grupo = notas.notas_de_grupo_del_curso(con, curso_id)
    mapa_grupos = grupos.mapa_de_grupos(con, curso_id)
    agrupaciones = {a.nombre: a.id for a in grupos.listar_agrupaciones(con, curso_id)}

    try:  # el esquema se puede calcular (por ejemplo, no está vacío)?
        calcular_final(esquema, reglas, {}, curso.nota_aprobacion)
        error = None
    except EsquemaInvalido as e:
        error = str(e)

    filas = []
    for est in estudiantes:
        celdas = _celdas(hojas, est.id, individuales, de_grupo, mapa_grupos, agrupaciones)
        resultado = None
        if error is None:
            notas_motor = {clave: celda.para_el_motor() for clave, celda in celdas.items()}
            resultado = calcular_final(esquema, reglas, notas_motor, curso.nota_aprobacion)
        filas.append(FilaCurso(est, celdas, resultado))
    return CalculoCurso(esquema, reglas, filas, error)
