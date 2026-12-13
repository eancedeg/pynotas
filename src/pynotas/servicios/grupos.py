"""Servicio de grupos: formar grupos, moverse entre ellos y armarlos al azar.

Regla clave (docs/design.md): si un estudiante deja su grupo (se cambia, queda
sin grupo o se elimina el grupo), las notas grupales que su grupo ya tenía se
le conservan como excepciones individuales (origen «excepcion_grupo»). Así un
cambio de grupo nunca altera notas ya puestas; las evaluaciones siguientes
vienen de su nuevo grupo.
"""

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


# --- estructura y relleno al azar ---------------------------------------------------


def crear_estructura(
    con: sqlite3.Connection, agrupacion_id: int, bloques: Sequence[tuple[int, int]]
) -> list[grupos.Grupo]:
    """Crea los grupos de una vez: ``[(5, 5), (4, 4)]`` → 5 grupos de 5 y 4 grupos de 4.

    Los grupos nuevos se numeran a continuación de los que ya existan.
    """
    if not bloques:
        raise ValueError("Indica cuántos grupos crear")
    for cantidad, integrantes in bloques:
        if cantidad < 1 or integrantes < 1:
            raise ValueError("La cantidad de grupos y de integrantes debe ser al menos 1")
    with con:
        return [
            grupos.crear_grupo(con, agrupacion_id, capacidad=integrantes)
            for cantidad, integrantes in bloques
            for _ in range(cantidad)
        ]


def cambiar_capacidad(con: sqlite3.Connection, grupo_id: int, capacidad: int | None) -> None:
    with con:
        grupos.cambiar_capacidad(con, grupo_id, capacidad)


@dataclass(frozen=True)
class PropuestaRelleno:
    asignaciones: dict[int, list[Estudiante]]  # grupo → estudiantes que se le agregan
    sin_cupo: list[Estudiante]  # no alcanzaron los cupos libres
    grupos_sin_cupo_definido: int  # grupos que no se rellenan porque no tienen cupo

    @property
    def total(self) -> int:
        return sum(len(v) for v in self.asignaciones.values())


def proponer_relleno(
    con: sqlite3.Connection,
    curso_id: int,
    agrupacion_id: int,
    azar: random.Random | None = None,
) -> PropuestaRelleno:
    """Reparte al azar a los activos sin grupo en los cupos libres.

    Cada estudiante va al grupo con más cupos libres (empate al azar), así los
    grupos quedan parejos. No guarda nada: se revisa y luego se confirma.
    Los retirados no ocupan cupo.
    """
    azar = azar or random.SystemRandom()
    pendientes = sin_grupo(con, curso_id, agrupacion_id)
    azar.shuffle(pendientes)
    libres: dict[int, int] = {}
    sin_definir = 0
    for g in grupos_de(con, curso_id, agrupacion_id):
        if g.grupo.capacidad is None:
            sin_definir += 1
            continue
        activos = sum(e.activo for e in g.integrantes)
        if g.grupo.capacidad > activos:
            libres[g.grupo.id] = g.grupo.capacidad - activos

    asignaciones: dict[int, list[Estudiante]] = {}
    sin_cupo = []
    for est in pendientes:
        if not libres:
            sin_cupo.append(est)
            continue
        mayor = max(libres.values())
        elegido = azar.choice([g for g, n in libres.items() if n == mayor])
        asignaciones.setdefault(elegido, []).append(est)
        libres[elegido] -= 1
        if libres[elegido] == 0:
            del libres[elegido]
    return PropuestaRelleno(asignaciones, sin_cupo, sin_definir)


def confirmar_relleno(
    con: sqlite3.Connection, agrupacion_id: int, asignaciones: dict[int, Sequence[Estudiante]]
) -> int:
    """Aplica la propuesta (quizá corregida a mano). Devuelve cuántos se asignaron."""
    total = 0
    with con:
        for grupo_id, estudiantes in asignaciones.items():
            if grupos.obtener_grupo(con, grupo_id).agrupacion_id != agrupacion_id:
                raise ValueError("El grupo es de otra agrupación")
            for e in estudiantes:
                actual = grupos.grupo_de(con, agrupacion_id, e.id)
                if actual is not None and actual.id != grupo_id:
                    _conservar_notas(con, actual.id, e.id)
                grupos.asignar(con, grupo_id, e.id)
                total += 1
    return total


# --- listado para publicar -----------------------------------------------------------


def listado_para_publicar(con: sqlite3.Connection, curso_id: int, agrupacion_id: int):
    """Listado por grupo, solo con estudiantes activos (para entregar a los estudiantes)."""
    from pynotas.db.repos.cursos import obtener_curso
    from pynotas.exportacion.listado_grupos import GrupoListado, ListadoGrupos

    curso = obtener_curso(con, curso_id)
    agrupacion = grupos.obtener_agrupacion(con, agrupacion_id)
    lista = [
        GrupoListado(
            str(g.grupo.numero) + (f" · {g.grupo.nombre}" if g.grupo.nombre else ""),
            [e for e in g.integrantes if e.activo],
        )
        for g in grupos_de(con, curso_id, agrupacion_id)
    ]
    subtitulo = f"Semestre {curso.semestre} · {agrupacion.nombre}"
    return ListadoGrupos(curso.titulo, subtitulo, lista, sin_grupo(con, curso_id, agrupacion_id))


def sugerir_estructura(
    con: sqlite3.Connection, curso_id: int, minimo: int, maximo: int
) -> tuple[int, list[tuple[int, int]] | None]:
    """Cuántos grupos de cada tamaño para los estudiantes activos del curso.

    Devuelve (estudiantes activos, bloques); bloques es ``None`` si no hay forma
    de que todos los grupos queden llenos con esos tamaños.
    """
    from pynotas.dominio.reparto import sugerir_grupos

    n = len(estudiantes_activos(con, curso_id))
    return n, sugerir_grupos(n, minimo, maximo)
