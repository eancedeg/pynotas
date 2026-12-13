"""Acceso a la tabla ``curso``.

Los repositorios no confirman transacciones: lo hace quien los llama
(los servicios, con ``with con:``), para poder agrupar varias operaciones.
"""

import re
import sqlite3
from dataclasses import dataclass
from decimal import Decimal

from pynotas.dominio.decimales import a_texto_db, leer_decimal, validar_nota

_SEMESTRE = re.compile(r"\d{4}-[12]")
_EDITABLES = {"asignatura", "nrc", "seccion", "semestre", "institucion"}


class CursoNoEncontrado(LookupError):
    pass


class NrcRepetido(ValueError):
    def __init__(self, nrc: str, semestre: str):
        super().__init__(f"Ya existe un curso con NRC {nrc} en el semestre {semestre}")


@dataclass(frozen=True)
class Curso:
    id: int
    asignatura: str
    nrc: str
    seccion: str | None
    semestre: str
    institucion: str
    nota_aprobacion: Decimal
    decimales: int
    creado_en: str

    @property
    def titulo(self) -> str:
        return f"{self.asignatura} (NRC {self.nrc})"


def _a_curso(fila: sqlite3.Row) -> Curso:
    return Curso(
        id=fila["id"],
        asignatura=fila["asignatura"],
        nrc=fila["nrc"],
        seccion=fila["seccion"],
        semestre=fila["semestre"],
        institucion=fila["institucion"],
        nota_aprobacion=leer_decimal(fila["nota_aprobacion"]),
        decimales=fila["decimales"],
        creado_en=fila["creado_en"],
    )


def _texto_obligatorio(valor: str, campo: str) -> str:
    limpio = (valor or "").strip()
    if not limpio:
        raise ValueError(f"Falta {campo}")
    return limpio


def validar_semestre(semestre: str) -> str:
    limpio = (semestre or "").strip()
    if not _SEMESTRE.fullmatch(limpio):
        raise ValueError(f"El semestre «{semestre}» debe tener la forma 2026-1 o 2026-2")
    return limpio


def _es_nrc_repetido(error: sqlite3.IntegrityError) -> bool:
    return "curso.semestre, curso.nrc" in str(error)


def crear_curso(
    con: sqlite3.Connection,
    *,
    asignatura: str,
    nrc: str,
    semestre: str,
    seccion: str | None = None,
    institucion: str = "UFT",
    nota_aprobacion: Decimal = Decimal("4.0"),
    decimales: int = 1,
) -> int:
    asignatura = _texto_obligatorio(asignatura, "el nombre del curso")
    nrc = _texto_obligatorio(nrc, "el NRC")
    semestre = validar_semestre(semestre)
    validar_nota(nota_aprobacion)
    try:
        cursor = con.execute(
            """INSERT INTO curso
               (asignatura, nrc, seccion, semestre, institucion, nota_aprobacion, decimales)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                asignatura,
                nrc,
                (seccion or "").strip() or None,
                semestre,
                institucion,
                a_texto_db(nota_aprobacion),
                decimales,
            ),
        )
    except sqlite3.IntegrityError as error:
        if _es_nrc_repetido(error):
            raise NrcRepetido(nrc, semestre) from error
        raise
    return cursor.lastrowid


def obtener_curso(con: sqlite3.Connection, curso_id: int) -> Curso:
    fila = con.execute("SELECT * FROM curso WHERE id = ?", (curso_id,)).fetchone()
    if fila is None:
        raise CursoNoEncontrado(f"No existe el curso {curso_id}")
    return _a_curso(fila)


def listar_cursos(con: sqlite3.Connection) -> list[Curso]:
    """Todos los cursos, del semestre más reciente al más antiguo."""
    filas = con.execute(
        "SELECT * FROM curso ORDER BY semestre DESC, asignatura COLLATE NOCASE, nrc"
    ).fetchall()
    return [_a_curso(f) for f in filas]


def actualizar_curso(con: sqlite3.Connection, curso_id: int, **campos: str | None) -> None:
    """Cambia asignatura, NRC, sección, semestre o institución."""
    desconocidos = set(campos) - _EDITABLES
    if desconocidos:
        raise ValueError(f"Campos no editables: {', '.join(sorted(desconocidos))}")
    actual = obtener_curso(con, curso_id)
    if "asignatura" in campos:
        campos["asignatura"] = _texto_obligatorio(campos["asignatura"], "el nombre del curso")
    if "nrc" in campos:
        campos["nrc"] = _texto_obligatorio(campos["nrc"], "el NRC")
    if "semestre" in campos:
        campos["semestre"] = validar_semestre(campos["semestre"])
    if not campos:
        return
    asignaciones = ", ".join(f"{c} = ?" for c in campos)
    try:
        con.execute(f"UPDATE curso SET {asignaciones} WHERE id = ?", (*campos.values(), curso_id))
    except sqlite3.IntegrityError as error:
        if _es_nrc_repetido(error):
            raise NrcRepetido(
                campos.get("nrc", actual.nrc), campos.get("semestre", actual.semestre)
            ) from error
        raise


@dataclass(frozen=True)
class ResumenCurso:
    """Lo que se pierde al eliminar un curso, para el diálogo de confirmación."""

    estudiantes: int
    notas: int


def resumen_para_eliminar(con: sqlite3.Connection, curso_id: int) -> ResumenCurso:
    obtener_curso(con, curso_id)
    estudiantes = con.execute(
        "SELECT count(*) FROM estudiante WHERE curso_id = ?", (curso_id,)
    ).fetchone()[0]
    notas = con.execute(
        """SELECT
             (SELECT count(*) FROM nota n JOIN estudiante e ON e.id = n.estudiante_id
              WHERE e.curso_id = :c)
           + (SELECT count(*) FROM nota_grupo ng JOIN evaluacion ev ON ev.id = ng.evaluacion_id
              WHERE ev.curso_id = :c)""",
        {"c": curso_id},
    ).fetchone()[0]
    return ResumenCurso(estudiantes, notas)


def eliminar_curso(con: sqlite3.Connection, curso_id: int) -> None:
    """Borra el curso y todo lo suyo (estudiantes, notas, grupos, esquema)."""
    cursor = con.execute("DELETE FROM curso WHERE id = ?", (curso_id,))
    if cursor.rowcount == 0:
        raise CursoNoEncontrado(f"No existe el curso {curso_id}")
