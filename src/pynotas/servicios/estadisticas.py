"""Estadísticas del curso: qué valores entran por columna, comparación, examen y grupos.

Solo estudiantes activos (como todo lo que se entrega). Reglas (docs/fase4.md):

- Una nota vacía, o «sin grupo» en una evaluación grupal, es «sin nota»: no es
  un reprobado y no entra en promedios ni porcentajes.
- Un resultado calculado con notas faltantes es «incompleto» y va aparte,
  salvo que se pida contarlo con su valor provisorio.
- El examen de un eximido no se considera (se cuenta como «eximido»).
- Los puntos extra no son nota: no son columnas de estadísticas.
"""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from pynotas.db.repos import cursos
from pynotas.dominio import estadisticas as est
from pynotas.dominio.decimales import NOTA_MINIMA
from pynotas.dominio.esquema import Modo
from pynotas.dominio.reglas import Eximicion, NotaRequerida
from pynotas.servicios import publicacion as pub
from pynotas.servicios.notas import (
    CalculoCurso,
    FilaCurso,
    Fuente,
    calcular_curso,
    numeros_de_grupo,
)


class EsquemaSinCalcular(ValueError):
    pass


def columnas(calculo: CalculoCurso) -> list[pub.Columna]:
    """Columnas con notas: el árbol (sin puntos extra), NP y Nota final."""
    puntos = pub.claves_de_puntos(calculo.reglas)
    return [
        c
        for c in pub.columnas_elegibles(calculo.esquema, calculo.reglas)
        if c.clave not in puntos and c.clave not in (pub.EXIMIDO, pub.REQUERIDA)
    ]


@dataclass(frozen=True)
class Valores:
    """Lo que aporta una columna: notas que cuentan y las que van aparte."""

    notas: list[Decimal]
    sin_nota: int = 0
    incompletos: int = 0  # contados aparte (o, si se incluyen, también en ``notas``)
    eximidos: int = 0  # en el examen: no lo rinden


def _faltantes_np(fila: FilaCurso, examen: str | None):
    r = fila.resultado
    return tuple(
        f for h in r.calculo.esquema.raiz.hijos if h.clave != examen
        for f in r.calculo[h.clave].faltantes
    )  # fmt: skip


def valores(
    calculo: CalculoCurso, columna: pub.Columna, *, incluir_incompletos: bool = False
) -> Valores:
    examen = pub._examen(calculo.reglas)
    notas: list[Decimal] = []
    sin_nota = incompletos = eximidos = 0

    def calculado(valor: Decimal | None, faltantes) -> None:
        nonlocal incompletos, sin_nota
        if valor is None:
            sin_nota += 1
        elif faltantes:
            incompletos += 1
            if incluir_incompletos:
                notas.append(valor)
        else:
            notas.append(valor)

    for fila in calculo.filas:
        if not fila.estudiante.activo or fila.resultado is None:
            continue
        r = fila.resultado
        if columna.nodo is not None and columna.es_hoja:
            if columna.clave == examen and r.eximido:
                eximidos += 1
                continue
            celda = fila.celdas[columna.clave]
            if celda.valor is None or celda.fuente is Fuente.SIN_GRUPO:
                sin_nota += 1
            else:
                notas.append(celda.valor)
        elif columna.nodo is not None:
            res = r.calculo[columna.clave]
            calculado(res.valor, res.faltantes)
        elif columna.clave == pub.NP:
            calculado(r.np, _faltantes_np(fila, examen))
        else:  # FINAL
            calculado(r.final, r.faltantes)
    return Valores(notas, sin_nota, incompletos, eximidos)


@dataclass(frozen=True)
class Estadistica:
    columna: pub.Columna
    valores: Valores
    aprobacion: est.Aprobacion
    indicadores: est.Indicadores
    tramos: list[est.Tramo]


def estadistica(
    calculo: CalculoCurso,
    columna: pub.Columna,
    nota_aprobacion: Decimal,
    *,
    incluir_incompletos: bool = False,
) -> Estadistica:
    v = valores(calculo, columna, incluir_incompletos=incluir_incompletos)
    aprobacion = est.aprobacion(
        v.notas, nota_aprobacion,
        sin_nota=v.sin_nota,
        incompletos=0 if incluir_incompletos else v.incompletos,
    )  # fmt: skip
    tramos = est.distribucion(v.notas, nota_aprobacion)
    return Estadistica(columna, v, aprobacion, est.indicadores(v.notas), tramos)


# --- examen ----------------------------------------------------------------------


@dataclass(frozen=True)
class SituacionExamen:
    eximidos: int
    rinden: int
    aprueban_con_cualquier_nota: int  # requerida 1,0: ya tienen la nota final asegurada
    imposibles: int  # necesitarían más de 7,0
    provisorios: int  # su NP o su requerida usa notas faltantes (1,0)
    tiene_eximicion: bool
    tiene_requerida: bool


def situacion_examen(calculo: CalculoCurso) -> SituacionExamen | None:
    """None si el curso no tiene reglas de examen."""
    examen = pub._examen(calculo.reglas)
    if examen is None:
        return None
    activas = {type(r) for r in calculo.reglas if r.activa}
    eximidos = rinden = cualquiera = imposibles = provisorios = 0
    for fila in calculo.filas:
        if not fila.estudiante.activo or fila.resultado is None:
            continue
        r = fila.resultado
        if _faltantes_np(fila, examen):
            provisorios += 1
        if r.eximido:
            eximidos += 1
            continue
        rinden += 1
        q = r.requerida
        if q is None:
            continue
        if q.imposible:
            imposibles += 1
        elif q.valor <= NOTA_MINIMA:
            cualquiera += 1
    return SituacionExamen(
        eximidos, rinden, cualquiera, imposibles, provisorios,
        tiene_eximicion=Eximicion in activas,
        tiene_requerida=NotaRequerida in activas,
    )  # fmt: skip


# --- grupos ----------------------------------------------------------------------


@dataclass(frozen=True)
class PromedioGrupo:
    numero: int
    integrantes: int  # activos del grupo
    indicadores: est.Indicadores  # de los que tienen nota en la columna


def _hojas_grupales(columna: pub.Columna) -> list[str]:
    if columna.nodo is None:
        return []
    pila, hojas = [columna.nodo], []
    while pila:
        n = pila.pop()
        if n.es_hoja and n.modo is Modo.GRUPAL:
            hojas.append(n.clave)
        pila.extend(n.hijos)
    return hojas


def columnas_grupales(columnas_curso: list[pub.Columna]) -> list[pub.Columna]:
    """Las columnas del árbol que tienen alguna nota grupal (Entrega 1, Entregas, Proyecto)."""
    return [c for c in columnas_curso if _hojas_grupales(c)]


def promedios_por_grupo(
    calculo: CalculoCurso,
    columna: pub.Columna,
    numeros: dict[int, int],
    *,
    incluir_incompletos: bool = False,
) -> list[PromedioGrupo]:
    """Por grupo (según la agrupación de las evaluaciones grupales), la columna elegida.

    El grupo de cada estudiante se toma de las notas grupales de la columna (o del
    curso, si la columna no tiene). Vacío si nadie tiene grupo.
    """
    propias = _hojas_grupales(columna)
    por_grupo: dict[int, list[FilaCurso]] = {}
    for fila in calculo.filas:
        if not fila.estudiante.activo:
            continue
        celdas = [fila.celdas[k] for k in propias] or list(fila.celdas.values())
        grupo = next((c.grupo_id for c in celdas if c.grupo_id is not None), None)
        if grupo is not None:
            por_grupo.setdefault(grupo, []).append(fila)
    resultado = []
    for grupo_id, filas in por_grupo.items():
        sub = CalculoCurso(calculo.esquema, calculo.reglas, filas, calculo.error)
        v = valores(sub, columna, incluir_incompletos=incluir_incompletos)
        resultado.append(
            PromedioGrupo(numeros.get(grupo_id, 0), len(filas), est.indicadores(v.notas))
        )
    return sorted(resultado, key=lambda g: g.numero)


# --- todo el curso ---------------------------------------------------------------


@dataclass(frozen=True)
class EstadisticasCurso:
    titulo: str
    nota_aprobacion: Decimal
    activos: int
    calculo: CalculoCurso
    columnas: list[pub.Columna]
    por_columna: dict[str, Estadistica]  # clave → estadística (la comparación)
    examen: SituacionExamen | None
    grupales: list[pub.Columna]  # columnas con notas grupales
    por_grupo: dict[str, list[PromedioGrupo]]  # clave → promedio de cada grupo


def del_curso(
    con: sqlite3.Connection, curso_id: int, *, incluir_incompletos: bool = False
) -> EstadisticasCurso:
    curso = cursos.obtener_curso(con, curso_id)
    calculo = calcular_curso(con, curso_id)  # solo activos
    if calculo.error:
        raise EsquemaSinCalcular(calculo.error)
    cols = columnas(calculo)
    por_columna = {
        c.clave: estadistica(
            calculo, c, curso.nota_aprobacion, incluir_incompletos=incluir_incompletos
        )
        for c in cols
    }
    grupales = columnas_grupales(cols)
    numeros = numeros_de_grupo(con, curso_id)
    por_grupo = {
        c.clave: promedios_por_grupo(calculo, c, numeros, incluir_incompletos=incluir_incompletos)
        for c in grupales
    }
    return EstadisticasCurso(
        curso.titulo, curso.nota_aprobacion,
        sum(1 for f in calculo.filas if f.estudiante.activo),
        calculo, cols, por_columna, situacion_examen(calculo),
        grupales, por_grupo,
    )  # fmt: skip
