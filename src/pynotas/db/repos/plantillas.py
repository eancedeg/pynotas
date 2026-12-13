"""Acceso a la tabla ``plantilla``: esquemas reutilizables por asignatura.

El contenido es un JSON con el árbol y las reglas:
``{"version": 1, "esquema": {...}, "reglas": [{"tipo", "nodo", "parametros", "activa"}]}``.
Las reglas referencian evaluaciones por las claves del árbol guardado.
"""

import json
import sqlite3
from dataclasses import dataclass

from pynotas.dominio.esquema import Esquema, EsquemaInvalido
from pynotas.dominio.reglas import Regla, ReglaGuardada, ReglaInvalida, a_guardada, desde_guardada

VERSION_PLANTILLA = 1


class PlantillaNoEncontrada(LookupError):
    pass


class PlantillaExistente(ValueError):
    def __init__(self, nombre: str):
        super().__init__(f"Ya existe una plantilla llamada «{nombre}»")
        self.nombre = nombre


@dataclass(frozen=True)
class ResumenPlantilla:
    id: int
    nombre: str
    actualizado_en: str


@dataclass(frozen=True)
class Plantilla:
    id: int
    nombre: str
    esquema: Esquema
    reglas: list[Regla]


def _a_json(esquema: Esquema, reglas: list[Regla]) -> str:
    return json.dumps(
        {
            "version": VERSION_PLANTILLA,
            "esquema": esquema.a_dict(),
            "reglas": [
                {"tipo": g.tipo, "nodo": g.nodo, "parametros": g.parametros, "activa": g.activa}
                for g in map(a_guardada, reglas)
            ],
        },
        ensure_ascii=False,
    )


def _desde_json(texto: str) -> tuple[Esquema, list[Regla]]:
    try:
        datos = json.loads(texto)
        if datos["version"] != VERSION_PLANTILLA:
            raise EsquemaInvalido(f"Versión de plantilla no soportada: {datos['version']}")
        esquema = Esquema.desde_dict(datos["esquema"])
        reglas = [
            desde_guardada(ReglaGuardada(r["tipo"], r["nodo"], r["parametros"], r["activa"]))
            for r in datos["reglas"]
        ]
    except (ValueError, KeyError, TypeError) as error:
        if isinstance(error, EsquemaInvalido | ReglaInvalida):
            raise
        raise EsquemaInvalido(f"La plantilla guardada está dañada: {error}") from error
    return esquema, reglas


def _nombre(nombre: str) -> str:
    limpio = " ".join((nombre or "").split())
    if not limpio:
        raise ValueError("La plantilla necesita un nombre")
    return limpio


def guardar_plantilla(
    con: sqlite3.Connection,
    nombre: str,
    esquema: Esquema,
    reglas: list[Regla],
    *,
    sobrescribir: bool = False,
) -> int:
    """Guarda el esquema como plantilla. Con el nombre ya usado exige ``sobrescribir=True``."""
    nombre = _nombre(nombre)
    contenido = _a_json(esquema, reglas)
    existente = con.execute("SELECT id FROM plantilla WHERE nombre = ?", (nombre,)).fetchone()
    if existente is not None:
        if not sobrescribir:
            raise PlantillaExistente(nombre)
        con.execute(
            "UPDATE plantilla SET contenido = ?, actualizado_en = datetime('now') WHERE id = ?",
            (contenido, existente["id"]),
        )
        return existente["id"]
    return con.execute(
        "INSERT INTO plantilla (nombre, contenido) VALUES (?, ?)", (nombre, contenido)
    ).lastrowid


def listar_plantillas(con: sqlite3.Connection) -> list[ResumenPlantilla]:
    filas = con.execute(
        "SELECT id, nombre, actualizado_en FROM plantilla ORDER BY nombre COLLATE NOCASE"
    ).fetchall()
    return [ResumenPlantilla(f["id"], f["nombre"], f["actualizado_en"]) for f in filas]


def obtener_plantilla(con: sqlite3.Connection, plantilla_id: int) -> Plantilla:
    fila = con.execute("SELECT * FROM plantilla WHERE id = ?", (plantilla_id,)).fetchone()
    if fila is None:
        raise PlantillaNoEncontrada(f"No existe la plantilla {plantilla_id}")
    esquema, reglas = _desde_json(fila["contenido"])
    return Plantilla(fila["id"], fila["nombre"], esquema, reglas)


def eliminar_plantilla(con: sqlite3.Connection, plantilla_id: int) -> None:
    if con.execute("DELETE FROM plantilla WHERE id = ?", (plantilla_id,)).rowcount == 0:
        raise PlantillaNoEncontrada(f"No existe la plantilla {plantilla_id}")
