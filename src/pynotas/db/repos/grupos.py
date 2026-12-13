"""Acceso a ``agrupacion``, ``grupo`` y ``grupo_miembro``.

Los grupos pertenecen a una agrupación (por defecto «Grupos»), no directamente
al curso. Un estudiante está a lo más en un grupo de cada agrupación, y solo
en grupos de su propio curso. Las funciones no hacen commit: lo hace el servicio.
"""

import sqlite3
from dataclasses import dataclass

from pynotas.db.repos.estudiantes import obtener_estudiante


class GrupoNoEncontrado(LookupError):
    pass


class AgrupacionNoEncontrada(LookupError):
    pass


class OtroCurso(ValueError):
    """El estudiante y el grupo (o la evaluación) son de cursos distintos."""


@dataclass(frozen=True)
class Agrupacion:
    id: int
    curso_id: int
    nombre: str


@dataclass(frozen=True)
class Grupo:
    id: int
    agrupacion_id: int
    numero: int
    nombre: str | None
    capacidad: int | None = None  # cupo; None → sin cupo definido

    @property
    def titulo(self) -> str:
        return f"Grupo {self.numero}" + (f" · {self.nombre}" if self.nombre else "")


def _texto_opcional(nombre: str | None) -> str | None:
    nombre = " ".join((nombre or "").split())
    return nombre or None


# --- agrupaciones ------------------------------------------------------------


def listar_agrupaciones(con: sqlite3.Connection, curso_id: int) -> list[Agrupacion]:
    filas = con.execute(
        "SELECT id, curso_id, nombre FROM agrupacion WHERE curso_id = ? ORDER BY id", (curso_id,)
    ).fetchall()
    return [Agrupacion(f["id"], f["curso_id"], f["nombre"]) for f in filas]


def obtener_agrupacion(con: sqlite3.Connection, agrupacion_id: int) -> Agrupacion:
    f = con.execute(
        "SELECT id, curso_id, nombre FROM agrupacion WHERE id = ?", (agrupacion_id,)
    ).fetchone()
    if f is None:
        raise AgrupacionNoEncontrada(agrupacion_id)
    return Agrupacion(f["id"], f["curso_id"], f["nombre"])


def agrupacion_por_nombre(con: sqlite3.Connection, curso_id: int, nombre: str) -> Agrupacion:
    """La agrupación con ese nombre; la crea si no existe."""
    f = con.execute(
        "SELECT id FROM agrupacion WHERE curso_id = ? AND nombre = ?", (curso_id, nombre)
    ).fetchone()
    if f is None:
        cur = con.execute(
            "INSERT INTO agrupacion (curso_id, nombre) VALUES (?, ?)", (curso_id, nombre)
        )
        return Agrupacion(cur.lastrowid, curso_id, nombre)
    return Agrupacion(f["id"], curso_id, nombre)


# --- grupos ------------------------------------------------------------------


def _a_grupo(f: sqlite3.Row) -> Grupo:
    return Grupo(f["id"], f["agrupacion_id"], f["numero"], f["nombre"], f["capacidad"])


def _validar_capacidad(capacidad: int | None) -> int | None:
    if capacidad is not None and capacidad < 1:
        raise ValueError("El cupo del grupo debe ser al menos 1")
    return capacidad


def crear_grupo(
    con: sqlite3.Connection,
    agrupacion_id: int,
    nombre: str | None = None,
    capacidad: int | None = None,
) -> Grupo:
    """Crea el grupo con el número siguiente al mayor de la agrupación."""
    obtener_agrupacion(con, agrupacion_id)
    numero = con.execute(
        "SELECT coalesce(max(numero), 0) + 1 FROM grupo WHERE agrupacion_id = ?",
        (agrupacion_id,),
    ).fetchone()[0]
    nombre = _texto_opcional(nombre)
    capacidad = _validar_capacidad(capacidad)
    cur = con.execute(
        "INSERT INTO grupo (agrupacion_id, numero, nombre, capacidad) VALUES (?, ?, ?, ?)",
        (agrupacion_id, numero, nombre, capacidad),
    )
    return Grupo(cur.lastrowid, agrupacion_id, numero, nombre, capacidad)


def obtener_grupo(con: sqlite3.Connection, grupo_id: int) -> Grupo:
    f = con.execute("SELECT * FROM grupo WHERE id = ?", (grupo_id,)).fetchone()
    if f is None:
        raise GrupoNoEncontrado(grupo_id)
    return _a_grupo(f)


def listar_grupos(con: sqlite3.Connection, agrupacion_id: int) -> list[Grupo]:
    filas = con.execute(
        "SELECT * FROM grupo WHERE agrupacion_id = ? ORDER BY numero", (agrupacion_id,)
    ).fetchall()
    return [_a_grupo(f) for f in filas]


def renombrar_grupo(con: sqlite3.Connection, grupo_id: int, nombre: str | None) -> None:
    obtener_grupo(con, grupo_id)
    con.execute("UPDATE grupo SET nombre = ? WHERE id = ?", (_texto_opcional(nombre), grupo_id))


def cambiar_capacidad(con: sqlite3.Connection, grupo_id: int, capacidad: int | None) -> None:
    obtener_grupo(con, grupo_id)
    con.execute(
        "UPDATE grupo SET capacidad = ? WHERE id = ?", (_validar_capacidad(capacidad), grupo_id)
    )


def eliminar_grupo(con: sqlite3.Connection, grupo_id: int) -> None:
    """Borra el grupo: sus integrantes quedan sin grupo y sus notas de grupo se borran."""
    obtener_grupo(con, grupo_id)
    con.execute("DELETE FROM grupo WHERE id = ?", (grupo_id,))


# --- integrantes -------------------------------------------------------------


def asignar(con: sqlite3.Connection, grupo_id: int, estudiante_id: int) -> None:
    """Pone al estudiante en el grupo, sacándolo del que tuviera en esa agrupación."""
    grupo = obtener_grupo(con, grupo_id)
    agrupacion = obtener_agrupacion(con, grupo.agrupacion_id)
    if obtener_estudiante(con, estudiante_id).curso_id != agrupacion.curso_id:
        raise OtroCurso("El estudiante no es de este curso")
    quitar_de_grupo(con, agrupacion.id, estudiante_id)
    con.execute(
        "INSERT INTO grupo_miembro (grupo_id, agrupacion_id, estudiante_id) VALUES (?, ?, ?)",
        (grupo_id, agrupacion.id, estudiante_id),
    )


def quitar_de_grupo(con: sqlite3.Connection, agrupacion_id: int, estudiante_id: int) -> None:
    con.execute(
        "DELETE FROM grupo_miembro WHERE agrupacion_id = ? AND estudiante_id = ?",
        (agrupacion_id, estudiante_id),
    )


def grupo_de(con: sqlite3.Connection, agrupacion_id: int, estudiante_id: int) -> Grupo | None:
    f = con.execute(
        """SELECT g.* FROM grupo g JOIN grupo_miembro m ON m.grupo_id = g.id
           WHERE m.agrupacion_id = ? AND m.estudiante_id = ?""",
        (agrupacion_id, estudiante_id),
    ).fetchone()
    return None if f is None else _a_grupo(f)


def integrantes(con: sqlite3.Connection, grupo_id: int) -> list[int]:
    filas = con.execute(
        "SELECT estudiante_id FROM grupo_miembro WHERE grupo_id = ? ORDER BY estudiante_id",
        (grupo_id,),
    ).fetchall()
    return [f["estudiante_id"] for f in filas]


def mapa_de_grupos(con: sqlite3.Connection, curso_id: int) -> dict[tuple[int, int], int]:
    """(agrupación, estudiante) → grupo, para todo el curso."""
    filas = con.execute(
        """SELECT m.agrupacion_id, m.estudiante_id, m.grupo_id
           FROM grupo_miembro m JOIN agrupacion a ON a.id = m.agrupacion_id
           WHERE a.curso_id = ?""",
        (curso_id,),
    ).fetchall()
    return {(f["agrupacion_id"], f["estudiante_id"]): f["grupo_id"] for f in filas}
