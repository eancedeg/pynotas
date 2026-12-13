"""Servicio de grupos: formar grupos, moverse entre ellos y armarlos al azar.

Regla clave (docs/design.md): si un estudiante deja su grupo (se cambia, queda
sin grupo o se elimina el grupo), las notas grupales que su grupo ya tenía se
le conservan como excepciones individuales (origen «excepcion_grupo»). Así un
cambio de grupo nunca altera notas ya puestas; las evaluaciones siguientes
vienen de su nuevo grupo.
"""

import math
import random
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from pynotas.db.repos import grupos, notas
from pynotas.db.repos.estudiantes import Estudiante, estudiantes_activos, listar_estudiantes
from pynotas.db.repos.notas import Origen
from pynotas.dominio.decimales import leer_decimal


@dataclass(frozen=True)
class GrupoConIntegrantes:
    grupo: grupos.Grupo
    integrantes: list[Estudiante]  # activos y retirados, en orden de apellido


def _notas_del_grupo_sin_excepcion(
    con: sqlite3.Connection, grupo_id: int, estudiante_id: int
) -> list[tuple[int, str]]:
    """(evaluación, valor) de las notas del grupo que el estudiante aún no tiene como propias."""
    filas = con.execute(
        """SELECT ng.evaluacion_id, ng.valor FROM nota_grupo ng
           WHERE ng.grupo_id = ?
             AND NOT EXISTS (SELECT 1 FROM nota n
                             WHERE n.estudiante_id = ? AND n.evaluacion_id = ng.evaluacion_id)""",
        (grupo_id, estudiante_id),
    ).fetchall()
    return [(f["evaluacion_id"], f["valor"]) for f in filas]


def _conservar_notas(con: sqlite3.Connection, grupo_id: int, estudiante_id: int) -> int:
    conservadas = _notas_del_grupo_sin_excepcion(con, grupo_id, estudiante_id)
    for evaluacion_id, valor in conservadas:
        notas.poner_nota(
            con, estudiante_id, evaluacion_id, leer_decimal(valor), Origen.EXCEPCION_GRUPO
        )
    return len(conservadas)


# --- consultas -------------------------------------------------------------------


def grupos_de(
    con: sqlite3.Connection, curso_id: int, agrupacion_id: int
) -> list[GrupoConIntegrantes]:
    por_id = {e.id: e for e in listar_estudiantes(con, curso_id)}
    orden = list(por_id)
    resultado = []
    for g in grupos.listar_grupos(con, agrupacion_id):
        ids = sorted(grupos.integrantes(con, g.id), key=orden.index)
        resultado.append(GrupoConIntegrantes(g, [por_id[i] for i in ids]))
    return resultado


def sin_grupo(con: sqlite3.Connection, curso_id: int, agrupacion_id: int) -> list[Estudiante]:
    """Estudiantes activos que no están en ningún grupo de la agrupación."""
    con_grupo = {e for (a, e) in grupos.mapa_de_grupos(con, curso_id) if a == agrupacion_id}
    return [e for e in estudiantes_activos(con, curso_id) if e.id not in con_grupo]


def notas_que_se_conservan(
    con: sqlite3.Connection, estudiante_ids: Sequence[int], agrupacion_id: int
) -> int:
    """Cuántas notas grupales quedarían como excepción si estos estudiantes dejan su grupo."""
    total = 0
    for est in estudiante_ids:
        actual = grupos.grupo_de(con, agrupacion_id, est)
        if actual is not None:
            total += len(_notas_del_grupo_sin_excepcion(con, actual.id, est))
    return total


def notas_que_se_conservan_al_eliminar(con: sqlite3.Connection, grupo_id: int) -> int:
    grupo = grupos.obtener_grupo(con, grupo_id)
    return notas_que_se_conservan(con, grupos.integrantes(con, grupo_id), grupo.agrupacion_id)


# --- cambios ---------------------------------------------------------------------


def crear_grupo(
    con: sqlite3.Connection, agrupacion_id: int, nombre: str | None = None
) -> grupos.Grupo:
    with con:
        return grupos.crear_grupo(con, agrupacion_id, nombre)


def renombrar_grupo(con: sqlite3.Connection, grupo_id: int, nombre: str | None) -> None:
    with con:
        grupos.renombrar_grupo(con, grupo_id, nombre)


def mover(
    con: sqlite3.Connection,
    estudiante_ids: Sequence[int],
    agrupacion_id: int,
    grupo_id: int | None,
) -> int:
    """Mueve a los estudiantes al grupo (``None``: sin grupo).

    Devuelve cuántas notas grupales se conservaron como excepción.
    """
    with con:
        if (
            grupo_id is not None
            and grupos.obtener_grupo(con, grupo_id).agrupacion_id != agrupacion_id
        ):
            raise ValueError("El grupo es de otra agrupación")
        conservadas = 0
        for est in estudiante_ids:
            actual = grupos.grupo_de(con, agrupacion_id, est)
            if actual is not None and actual.id == grupo_id:
                continue
            if actual is not None:
                conservadas += _conservar_notas(con, actual.id, est)
            if grupo_id is None:
                grupos.quitar_de_grupo(con, agrupacion_id, est)
            else:
                grupos.asignar(con, grupo_id, est)
        return conservadas


def eliminar_grupo(con: sqlite3.Connection, grupo_id: int) -> int:
    """Elimina el grupo; sus integrantes quedan sin grupo y conservan sus notas grupales."""
    with con:
        conservadas = sum(
            _conservar_notas(con, grupo_id, e) for e in grupos.integrantes(con, grupo_id)
        )
        grupos.eliminar_grupo(con, grupo_id)
        return conservadas


# --- al azar ---------------------------------------------------------------------


def proponer_al_azar(
    estudiantes: Sequence[Estudiante], tamano: int, azar: random.Random | None = None
) -> list[list[Estudiante]]:
    """Reparte en grupos de ``tamano`` o uno menos (nunca un grupo muy chico al final).

    Por ejemplo, 10 estudiantes en grupos de 3 → 3, 3, 2, 2.
    """
    if tamano < 1:
        raise ValueError("El tamaño del grupo debe ser al menos 1")
    if not estudiantes:
        return []
    lista = list(estudiantes)
    (azar or random.SystemRandom()).shuffle(lista)
    cantidad = math.ceil(len(lista) / tamano)
    return [lista[i::cantidad] for i in range(cantidad)]


def crear_grupos_propuestos(
    con: sqlite3.Connection, agrupacion_id: int, propuesta: Sequence[Sequence[Estudiante]]
) -> list[grupos.Grupo]:
    """Crea un grupo nuevo por cada grupo de la propuesta (ya revisada a mano)."""
    with con:
        creados = []
        for integrantes in propuesta:
            if not integrantes:
                continue
            g = grupos.crear_grupo(con, agrupacion_id)
            for e in integrantes:
                actual = grupos.grupo_de(con, agrupacion_id, e.id)
                if actual is not None:
                    _conservar_notas(con, actual.id, e.id)
                grupos.asignar(con, g.id, e.id)
            creados.append(g)
        return creados
