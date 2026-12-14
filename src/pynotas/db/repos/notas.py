"""Acceso a ``nota`` (individual) y ``nota_grupo``.

Las notas se guardan como texto decimal tal como se ingresaron ("5.56") y se
leen como ``Decimal``. Solo se guardan notas en hojas del árbol (tipo «nota»).

Una ``nota`` individual en una evaluación grupal es una excepción explícita:
reemplaza, para ese estudiante, a la nota de su grupo. Su ``origen`` dice si la
escribió el profesor («manual») o si se conservó al cambiar al estudiante de
grupo («excepcion_grupo»). Las funciones no hacen commit: lo hace el servicio.
"""

import sqlite3
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from pynotas.db.repos.estudiantes import obtener_estudiante
from pynotas.db.repos.grupos import OtroCurso, obtener_grupo
from pynotas.dominio.decimales import a_texto_db, leer_decimal, validar_nota, validar_puntos


class Origen(Enum):
    MANUAL = "manual"
    EXCEPCION_GRUPO = "excepcion_grupo"


class EvaluacionNoCalificable(ValueError):
    """La evaluación no existe, no es una nota o no admite ese tipo de nota."""


@dataclass(frozen=True)
class NotaGuardada:
    estudiante_id: int
    evaluacion_id: int
    valor: Decimal
    origen: Origen
    fecha: str


@dataclass(frozen=True)
class Hoja:
    id: int
    curso_id: int
    nombre: str
    modo: str
    agrupacion_id: int | None


def obtener_hoja(con: sqlite3.Connection, evaluacion_id: int) -> Hoja:
    f = con.execute(
        "SELECT id, curso_id, nombre, tipo, modo, agrupacion_id FROM evaluacion WHERE id = ?",
        (evaluacion_id,),
    ).fetchone()
    if f is None:
        raise EvaluacionNoCalificable("La evaluación no existe")
    if f["tipo"] != "nota":
        raise EvaluacionNoCalificable(
            f"«{f['nombre']}» se calcula a partir de otras notas: no se le ingresa nota"
        )
    return Hoja(f["id"], f["curso_id"], f["nombre"], f["modo"], f["agrupacion_id"])


# --- rango de cada evaluación ------------------------------------------------------


def maximo_de_puntos(con: sqlite3.Connection, evaluacion_id: int) -> Decimal | None:
    """Si la evaluación es de puntos extra, su máximo; si es una nota normal, None."""
    fila = con.execute(
        """SELECT json_extract(parametros, '$.maximo') FROM regla
           WHERE tipo = 'puntos_extra' AND activa = 1
             AND json_extract(parametros, '$.puntos') = ?""",
        (f"e{evaluacion_id}",),
    ).fetchone()
    if fila is None:
        return None
    return leer_decimal(fila[0]) if fila[0] is not None else Decimal("0.8")


def validar_para(con: sqlite3.Connection, evaluacion_id: int, valor: Decimal) -> Decimal:
    """Nota de 1,0 a 7,0, o puntos extra de 0,0 a su máximo (NotaFueraDeRango si no)."""
    maximo = maximo_de_puntos(con, evaluacion_id)
    return validar_nota(valor) if maximo is None else validar_puntos(valor, maximo)


# --- notas individuales (y excepciones) -------------------------------------------


def poner_nota(
    con: sqlite3.Connection,
    estudiante_id: int,
    evaluacion_id: int,
    valor: Decimal,
    origen: Origen = Origen.MANUAL,
) -> None:
    hoja = obtener_hoja(con, evaluacion_id)
    if obtener_estudiante(con, estudiante_id).curso_id != hoja.curso_id:
        raise OtroCurso("El estudiante no es de este curso")
    texto = a_texto_db(validar_para(con, evaluacion_id, valor))
    con.execute(
        """INSERT INTO nota (estudiante_id, evaluacion_id, valor, origen)
           VALUES (?, ?, ?, ?)
           ON CONFLICT (estudiante_id, evaluacion_id)
           DO UPDATE SET valor = excluded.valor, origen = excluded.origen,
                         fecha = datetime('now')""",
        (estudiante_id, evaluacion_id, texto, origen.value),
    )


def borrar_nota(con: sqlite3.Connection, estudiante_id: int, evaluacion_id: int) -> None:
    con.execute(
        "DELETE FROM nota WHERE estudiante_id = ? AND evaluacion_id = ?",
        (estudiante_id, evaluacion_id),
    )


def _a_nota(f: sqlite3.Row) -> NotaGuardada:
    return NotaGuardada(
        f["estudiante_id"], f["evaluacion_id"], leer_decimal(f["valor"]), Origen(f["origen"]),
        f["fecha"],
    )  # fmt: skip


def obtener_nota(
    con: sqlite3.Connection, estudiante_id: int, evaluacion_id: int
) -> NotaGuardada | None:
    f = con.execute(
        "SELECT * FROM nota WHERE estudiante_id = ? AND evaluacion_id = ?",
        (estudiante_id, evaluacion_id),
    ).fetchone()
    return None if f is None else _a_nota(f)


def notas_del_curso(con: sqlite3.Connection, curso_id: int) -> dict[tuple[int, int], NotaGuardada]:
    """(estudiante, evaluación) → nota individual, para todo el curso."""
    filas = con.execute(
        """SELECT n.* FROM nota n JOIN evaluacion e ON e.id = n.evaluacion_id
           WHERE e.curso_id = ?""",
        (curso_id,),
    ).fetchall()
    return {(f["estudiante_id"], f["evaluacion_id"]): _a_nota(f) for f in filas}


# --- notas de grupo --------------------------------------------------------------


def _hoja_grupal_del_grupo(con: sqlite3.Connection, grupo_id: int, evaluacion_id: int) -> Hoja:
    hoja = obtener_hoja(con, evaluacion_id)
    if hoja.modo != "grupal":
        raise EvaluacionNoCalificable(f"«{hoja.nombre}» es individual: no lleva nota de grupo")
    if obtener_grupo(con, grupo_id).agrupacion_id != hoja.agrupacion_id:
        raise EvaluacionNoCalificable(f"«{hoja.nombre}» usa otra agrupación de grupos")
    return hoja


def poner_nota_grupo(
    con: sqlite3.Connection, grupo_id: int, evaluacion_id: int, valor: Decimal
) -> None:
    _hoja_grupal_del_grupo(con, grupo_id, evaluacion_id)
    con.execute(
        """INSERT INTO nota_grupo (grupo_id, evaluacion_id, valor) VALUES (?, ?, ?)
           ON CONFLICT (grupo_id, evaluacion_id) DO UPDATE SET valor = excluded.valor""",
        (grupo_id, evaluacion_id, a_texto_db(validar_para(con, evaluacion_id, valor))),
    )


def borrar_nota_grupo(con: sqlite3.Connection, grupo_id: int, evaluacion_id: int) -> None:
    con.execute(
        "DELETE FROM nota_grupo WHERE grupo_id = ? AND evaluacion_id = ?",
        (grupo_id, evaluacion_id),
    )


def notas_de_grupo_del_curso(
    con: sqlite3.Connection, curso_id: int
) -> dict[tuple[int, int], Decimal]:
    """(grupo, evaluación) → nota del grupo, para todo el curso."""
    filas = con.execute(
        """SELECT ng.grupo_id, ng.evaluacion_id, ng.valor
           FROM nota_grupo ng JOIN evaluacion e ON e.id = ng.evaluacion_id
           WHERE e.curso_id = ?""",
        (curso_id,),
    ).fetchall()
    return {(f["grupo_id"], f["evaluacion_id"]): leer_decimal(f["valor"]) for f in filas}
