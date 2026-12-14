"""Acceso a la tabla ``publicacion``: el historial de lo que se entregó a los estudiantes."""

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime

FORMATOS = ("chamilo", "html", "xlsx", "pdf", "csv")


@dataclass(frozen=True)
class RegistroPublicacion:
    id: int
    fecha: datetime
    columnas: list[tuple[str, str]]  # (clave, título al publicar)
    formato: str
    estudiantes: int
    provisorios: bool

    @property
    def claves(self) -> list[str]:
        return [c for c, _ in self.columnas]

    @property
    def titulos(self) -> list[str]:
        return [t for _, t in self.columnas]


def _columnas(texto: str) -> list[tuple[str, str]]:
    columnas = []
    for c in json.loads(texto):
        if isinstance(c, dict):
            columnas.append((str(c.get("clave", "")), str(c.get("titulo", c.get("clave", "")))))
        else:  # versión 2: solo la clave
            columnas.append((str(c), str(c)))
    return columnas


def registrar(
    con: sqlite3.Connection,
    curso_id: int,
    columnas: list[tuple[str, str]],
    formato: str,
    estudiantes: int,
    provisorios: bool,
    fecha: datetime | None = None,
) -> int:
    if formato not in FORMATOS:
        raise ValueError(f"Formato desconocido: {formato}")
    texto = json.dumps([{"clave": c, "titulo": t} for c, t in columnas], ensure_ascii=False)
    momento = (fecha or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    cursor = con.execute(
        """INSERT INTO publicacion
               (curso_id, fecha, evaluaciones, formato, estudiantes, provisorios)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (curso_id, momento, texto, formato, estudiantes, int(provisorios)),
    )
    return cursor.lastrowid


def listar(con: sqlite3.Connection, curso_id: int) -> list[RegistroPublicacion]:
    """Del curso, la más reciente primero."""
    filas = con.execute(
        "SELECT * FROM publicacion WHERE curso_id = ? ORDER BY fecha DESC, id DESC", (curso_id,)
    ).fetchall()
    return [_registro(f) for f in filas]


def _registro(f: sqlite3.Row) -> RegistroPublicacion:
    return RegistroPublicacion(
        id=f["id"],
        fecha=datetime.fromisoformat(f["fecha"]),
        columnas=_columnas(f["evaluaciones"]),
        formato=f["formato"],
        estudiantes=f["estudiantes"],
        provisorios=bool(f["provisorios"]),
    )


def eliminar(con: sqlite3.Connection, publicacion_id: int) -> None:
    con.execute("DELETE FROM publicacion WHERE id = ?", (publicacion_id,))
