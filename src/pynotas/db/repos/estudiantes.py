"""Acceso a la tabla ``estudiante``. Cada curso tiene sus propios estudiantes.

Regla del proyecto: todo lo que entregue notas (publicar, exportar,
estadísticas) lee a los estudiantes con ``estudiantes_activos``, para que los
retirados nunca aparezcan.
"""

import sqlite3
import unicodedata
from dataclasses import dataclass
from datetime import date

from pynotas.dominio.rut import normalizar

ACTIVO = "activo"
RETIRADO = "retirado"


class EstudianteNoEncontrado(LookupError):
    pass


class RutRepetido(ValueError):
    def __init__(self, rut: str):
        super().__init__(f"El RUT {rut} ya está en este curso")
        self.rut = rut


@dataclass(frozen=True)
class Estudiante:
    id: int
    curso_id: int
    rut: str
    apellidos: str
    nombres: str
    estado: str
    fecha_retiro: str | None

    @property
    def activo(self) -> bool:
        return self.estado == ACTIVO

    @property
    def nombre_completo(self) -> str:
        return f"{self.apellidos}, {self.nombres}"


def _a_estudiante(fila: sqlite3.Row) -> Estudiante:
    return Estudiante(
        id=fila["id"],
        curso_id=fila["curso_id"],
        rut=fila["rut"],
        apellidos=fila["apellidos"],
        nombres=fila["nombres"],
        estado=fila["estado"],
        fecha_retiro=fila["fecha_retiro"],
    )


def clave_orden(texto: str) -> str:
    """Orden alfabético en español: sin distinguir mayúsculas ni tildes (Á junto a A)."""
    sin_tildes = unicodedata.normalize("NFD", texto.casefold())
    # La ñ se conserva como letra propia (después de la n).
    sin_tildes = sin_tildes.replace("ñ", "n~")
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn")


def _ordenar(estudiantes: list[Estudiante]) -> list[Estudiante]:
    return sorted(estudiantes, key=lambda e: (clave_orden(e.apellidos), clave_orden(e.nombres)))


def _texto_obligatorio(valor: str, campo: str) -> str:
    limpio = " ".join((valor or "").split())
    if not limpio:
        raise ValueError(f"Faltan los {campo}")
    return limpio


def agregar_estudiante(
    con: sqlite3.Connection, curso_id: int, *, rut: str | int, apellidos: str, nombres: str
) -> int:
    """Agrega un estudiante activo al curso. Lanza RutInvalido o RutRepetido."""
    rut_normalizado = normalizar(rut)
    apellidos = _texto_obligatorio(apellidos, "apellidos")
    nombres = _texto_obligatorio(nombres, "nombres")
    try:
        cursor = con.execute(
            "INSERT INTO estudiante (curso_id, rut, apellidos, nombres) VALUES (?, ?, ?, ?)",
            (curso_id, rut_normalizado, apellidos, nombres),
        )
    except sqlite3.IntegrityError as error:
        if "estudiante.curso_id, estudiante.rut" in str(error):
            raise RutRepetido(rut_normalizado) from error
        raise
    return cursor.lastrowid


def obtener_estudiante(con: sqlite3.Connection, estudiante_id: int) -> Estudiante:
    fila = con.execute("SELECT * FROM estudiante WHERE id = ?", (estudiante_id,)).fetchone()
    if fila is None:
        raise EstudianteNoEncontrado(f"No existe el estudiante {estudiante_id}")
    return _a_estudiante(fila)


def listar_estudiantes(
    con: sqlite3.Connection, curso_id: int, *, incluir_retirados: bool = True
) -> list[Estudiante]:
    """Estudiantes del curso en orden alfabético por apellidos."""
    consulta = "SELECT * FROM estudiante WHERE curso_id = ?"
    if not incluir_retirados:
        consulta += f" AND estado = '{ACTIVO}'"
    return _ordenar([_a_estudiante(f) for f in con.execute(consulta, (curso_id,))])


def estudiantes_activos(con: sqlite3.Connection, curso_id: int) -> list[Estudiante]:
    """Única vía para leer a quién se le entregan notas: excluye a los retirados."""
    return listar_estudiantes(con, curso_id, incluir_retirados=False)


def retirar(con: sqlite3.Connection, estudiante_id: int, fecha: date | None = None) -> None:
    """Marca al estudiante como retirado. Conserva sus notas y su grupo.

    Si ya estaba retirado, conserva la fecha original.
    """
    estudiante = obtener_estudiante(con, estudiante_id)
    if not estudiante.activo:
        return
    con.execute(
        "UPDATE estudiante SET estado = ?, fecha_retiro = ? WHERE id = ?",
        (RETIRADO, (fecha or date.today()).isoformat(), estudiante_id),
    )


def reactivar(con: sqlite3.Connection, estudiante_id: int) -> None:
    obtener_estudiante(con, estudiante_id)
    con.execute(
        "UPDATE estudiante SET estado = ?, fecha_retiro = NULL WHERE id = ?",
        (ACTIVO, estudiante_id),
    )


def corregir_nombre(
    con: sqlite3.Connection, estudiante_id: int, *, apellidos: str, nombres: str
) -> None:
    obtener_estudiante(con, estudiante_id)
    con.execute(
        "UPDATE estudiante SET apellidos = ?, nombres = ? WHERE id = ?",
        (
            _texto_obligatorio(apellidos, "apellidos"),
            _texto_obligatorio(nombres, "nombres"),
            estudiante_id,
        ),
    )


def eliminar_estudiante(con: sqlite3.Connection, estudiante_id: int) -> None:
    """Borra al estudiante con sus notas y su lugar en los grupos.

    Solo para corregir errores (un listado equivocado, un estudiante agregado
    por error). Si el estudiante dejó el curso, se usa ``retirar``.
    """
    obtener_estudiante(con, estudiante_id)
    con.execute("DELETE FROM estudiante WHERE id = ?", (estudiante_id,))
