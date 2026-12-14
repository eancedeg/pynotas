"""Apertura de la base SQLite y creación del esquema.

Toda conexión a ``notas.db`` (o a su copia de trabajo) pasa por ``abrir``:
activa las claves foráneas, usa el diario clásico de SQLite (sin archivos
-wal que Dropbox podría sincronizar a medias) y comprueba la versión del
esquema.
"""

import re
import sqlite3
from importlib.resources import files
from pathlib import Path

VERSION_ESQUEMA = 2

# Migraciones: de la versión N a la N + 1. Cada una se aplica en una sola
# transacción; la base no queda nunca a medio migrar.
MIGRACIONES = {
    1: """
        ALTER TABLE grupo ADD COLUMN capacidad INTEGER
            CHECK (capacidad IS NULL OR capacidad >= 1);
    """,
}
EN_MEMORIA = ":memory:"


class BaseNoEncontrada(FileNotFoundError):
    """La base no existe y no se pidió crearla."""


class BaseIncompatible(RuntimeError):
    """El archivo no es una base de PyNotas que esta versión pueda abrir."""


def _script_esquema() -> str:
    return files("pynotas.db").joinpath("esquema.sql").read_text(encoding="utf-8")


def _version_del_script(script: str) -> int:
    coincidencia = re.search(r"PRAGMA user_version\s*=\s*(\d+)", script)
    if coincidencia is None:
        raise RuntimeError("esquema.sql no declara PRAGMA user_version")
    return int(coincidencia.group(1))


def _crear_esquema(con: sqlite3.Connection) -> None:
    script = _script_esquema()
    if _version_del_script(script) != VERSION_ESQUEMA:
        raise RuntimeError("La versión de esquema.sql no coincide con VERSION_ESQUEMA")
    # Todo o nada: si algo falla, la base queda vacía.
    con.executescript(f"BEGIN;\n{script}\nCOMMIT;")


def _migrar(con: sqlite3.Connection, desde: int) -> None:
    for version in range(desde, VERSION_ESQUEMA):
        if version not in MIGRACIONES:
            raise BaseIncompatible(f"No hay migración del esquema {version} al {version + 1}")
        con.executescript(
            f"BEGIN;\n{MIGRACIONES[version]}\nPRAGMA user_version = {version + 1};\nCOMMIT;"
        )


def _tiene_tablas(con: sqlite3.Connection) -> bool:
    fila = con.execute("SELECT count(*) FROM sqlite_master WHERE type = 'table'").fetchone()
    return fila[0] > 0


def abrir(ruta: str | Path, *, crear: bool = False) -> sqlite3.Connection:
    """Abre la base y la deja lista para usar.

    Con ``crear=False`` (por defecto) nunca crea un archivo nuevo: si no
    existe, lanza ``BaseNoEncontrada``, para que la aplicación pregunte en
    lugar de crear una base vacía sin avisar.
    """
    en_memoria = str(ruta) == EN_MEMORIA
    if not en_memoria and not Path(ruta).exists() and not crear:
        raise BaseNoEncontrada(f"No existe la base {ruta}")

    con = sqlite3.connect(ruta)
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        if not en_memoria:
            con.execute("PRAGMA journal_mode = DELETE")
        version = con.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as error:
        con.close()
        raise BaseIncompatible(f"{ruta} no es una base SQLite válida") from error

    try:
        if version == 0:
            if _tiene_tablas(con):
                raise BaseIncompatible(f"{ruta} es una base SQLite, pero no de PyNotas")
            _crear_esquema(con)
        elif version > VERSION_ESQUEMA:
            raise BaseIncompatible(
                f"{ruta} fue creada por una versión más nueva de PyNotas "
                f"(esquema {version}); actualiza la aplicación"
            )
        elif version < VERSION_ESQUEMA:
            _migrar(con, version)
    except BaseException:
        con.close()
        raise
    return con
