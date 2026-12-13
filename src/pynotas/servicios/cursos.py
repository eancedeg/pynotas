"""Servicios de cursos, estudiantes, esquemas y plantillas.

Cada función es una operación completa para la interfaz y abre su propia
transacción (``with con:``): si algo falla, la base queda como estaba.
"""

import sqlite3
from datetime import date

from pynotas.db.repos import cursos, esquemas, estudiantes, plantillas
from pynotas.dominio.esquema import AGRUPACION_POR_DEFECTO, Esquema
from pynotas.dominio.reglas import Regla
from pynotas.importacion.listado_uft import Listado


class ListadoVacio(ValueError):
    pass


def semestre_de(fecha: date) -> str:
    """Semestre académico de una fecha: enero a julio → 1, agosto a diciembre → 2."""
    return f"{fecha.year}-{1 if fecha.month <= 7 else 2}"


# --- cursos ------------------------------------------------------------------------


def crear_curso_con_listado(
    con: sqlite3.Connection, *, asignatura: str, nrc: str, semestre: str, listado: Listado
) -> int:
    """Crea el curso con sus estudiantes, la agrupación «Grupos» y la raíz «Nota final».

    Solo se importan las filas válidas del listado. Todo ocurre en una sola
    transacción y queda registrado en la tabla ``importacion``.
    """
    if not listado.validas:
        raise ListadoVacio(f"{listado.archivo} no tiene estudiantes que se puedan importar")
    with con:
        curso_id = cursos.crear_curso(con, asignatura=asignatura, nrc=nrc, semestre=semestre)
        con.execute(
            "INSERT INTO agrupacion (curso_id, nombre) VALUES (?, ?)",
            (curso_id, AGRUPACION_POR_DEFECTO),
        )
        esquemas.guardar_esquema(con, curso_id, Esquema.vacio(), [])
        for fila in listado.validas:
            estudiantes.agregar_estudiante(
                con, curso_id, rut=fila.rut, apellidos=fila.apellidos, nombres=fila.nombres
            )
        con.execute(
            "INSERT INTO importacion (curso_id, archivo, importadas, omitidas) VALUES (?, ?, ?, ?)",
            (curso_id, listado.archivo, len(listado.validas), len(listado.con_error)),
        )
    return curso_id


def eliminar_curso(con: sqlite3.Connection, curso_id: int) -> None:
    with con:
        cursos.eliminar_curso(con, curso_id)


def actualizar_curso(con: sqlite3.Connection, curso_id: int, **campos: str | None) -> None:
    with con:
        cursos.actualizar_curso(con, curso_id, **campos)


# --- estudiantes ---------------------------------------------------------------------


def agregar_estudiante_tardio(
    con: sqlite3.Connection, curso_id: int, *, rut: str, apellidos: str, nombres: str
) -> int:
    """Estudiante que se suma con el curso en marcha: entra activo y sin grupo."""
    with con:
        cursos.obtener_curso(con, curso_id)
        return estudiantes.agregar_estudiante(
            con, curso_id, rut=rut, apellidos=apellidos, nombres=nombres
        )


def retirar_estudiante(con: sqlite3.Connection, estudiante_id: int) -> None:
    with con:
        estudiantes.retirar(con, estudiante_id)


def reactivar_estudiante(con: sqlite3.Connection, estudiante_id: int) -> None:
    with con:
        estudiantes.reactivar(con, estudiante_id)


def notas_de(con: sqlite3.Connection, estudiante_ids: list[int]) -> int:
    """Notas individuales (incluidas las excepciones) de esos estudiantes."""
    if not estudiante_ids:
        return 0
    marcas = ", ".join("?" for _ in estudiante_ids)
    return con.execute(
        f"SELECT count(*) FROM nota WHERE estudiante_id IN ({marcas})", estudiante_ids
    ).fetchone()[0]


def eliminar_estudiantes(con: sqlite3.Connection, estudiante_ids: list[int]) -> int:
    """Borra definitivamente a los estudiantes (con sus notas). Todo o nada."""
    with con:
        for est in estudiante_ids:
            estudiantes.eliminar_estudiante(con, est)
    return len(estudiante_ids)


def reemplazar_listado(con: sqlite3.Connection, curso_id: int, listado: Listado) -> int:
    """Cambia todos los estudiantes del curso por los del listado (si se cargó el equivocado).

    Se borran los estudiantes actuales con sus notas individuales; se conservan
    el esquema, las reglas y los grupos (vacíos). Todo en una transacción.
    """
    if not listado.validas:
        raise ListadoVacio(f"{listado.archivo} no tiene estudiantes que se puedan importar")
    with con:
        cursos.obtener_curso(con, curso_id)
        con.execute("DELETE FROM estudiante WHERE curso_id = ?", (curso_id,))
        for fila in listado.validas:
            estudiantes.agregar_estudiante(
                con, curso_id, rut=fila.rut, apellidos=fila.apellidos, nombres=fila.nombres
            )
        con.execute(
            """INSERT INTO importacion (curso_id, archivo, importadas, omitidas)
               VALUES (?, ?, ?, ?)
               ON CONFLICT (curso_id) DO UPDATE SET archivo = excluded.archivo,
                   fecha = datetime('now'), importadas = excluded.importadas,
                   omitidas = excluded.omitidas""",
            (curso_id, listado.archivo, len(listado.validas), len(listado.con_error)),
        )
    return len(listado.validas)


def corregir_nombre(
    con: sqlite3.Connection, estudiante_id: int, *, apellidos: str, nombres: str
) -> None:
    with con:
        estudiantes.corregir_nombre(con, estudiante_id, apellidos=apellidos, nombres=nombres)


# --- esquema -------------------------------------------------------------------------


def obtener_esquema(con: sqlite3.Connection, curso_id: int) -> tuple[Esquema, list[Regla]]:
    cursos.obtener_curso(con, curso_id)
    esquema = esquemas.cargar_esquema(con, curso_id) or Esquema.vacio()
    return esquema, esquemas.cargar_reglas(con, curso_id)


def guardar_esquema(
    con: sqlite3.Connection, curso_id: int, esquema: Esquema, reglas: list[Regla]
) -> tuple[Esquema, list[Regla]]:
    with con:
        cursos.obtener_curso(con, curso_id)
        return esquemas.guardar_esquema(con, curso_id, esquema, reglas)


def _con_claves_nuevas(esquema: Esquema, reglas: list[Regla]) -> tuple[Esquema, list[Regla]]:
    copia, mapa = esquema.recodificar()
    return copia, [r.remapear(mapa.__getitem__) for r in reglas]


def copiar_esquema_de(
    con: sqlite3.Connection, origen_id: int, destino_id: int
) -> tuple[Esquema, list[Regla]]:
    """Reemplaza el esquema del curso destino por una copia del de origen.

    Solo se copia la estructura y las reglas, nunca estudiantes ni notas.
    """
    esquema, reglas = obtener_esquema(con, origen_id)
    return guardar_esquema(con, destino_id, *_con_claves_nuevas(esquema, reglas))


# --- plantillas ----------------------------------------------------------------------


def guardar_como_plantilla(
    con: sqlite3.Connection, curso_id: int, nombre: str, *, sobrescribir: bool = False
) -> int:
    """Guarda el esquema y las reglas del curso como plantilla («Química», «Electricidad»)."""
    esquema, reglas = obtener_esquema(con, curso_id)
    with con:
        return plantillas.guardar_plantilla(
            con, nombre, *_con_claves_nuevas(esquema, reglas), sobrescribir=sobrescribir
        )


def aplicar_plantilla(
    con: sqlite3.Connection, plantilla_id: int, curso_id: int
) -> tuple[Esquema, list[Regla]]:
    """Reemplaza el esquema del curso por el de la plantilla."""
    plantilla = plantillas.obtener_plantilla(con, plantilla_id)
    return guardar_esquema(con, curso_id, *_con_claves_nuevas(plantilla.esquema, plantilla.reglas))


def aplicar_esquema(
    con: sqlite3.Connection, curso_id: int, esquema: Esquema, reglas: list[Regla]
) -> tuple[Esquema, list[Regla]]:
    """Reemplaza el esquema del curso por uno dado (por ejemplo, una plantilla incluida)."""
    return guardar_esquema(con, curso_id, *_con_claves_nuevas(esquema, reglas))


def eliminar_plantilla(con: sqlite3.Connection, plantilla_id: int) -> None:
    with con:
        plantillas.eliminar_plantilla(con, plantilla_id)
