"""Guardar y cargar el esquema de evaluación de un curso con sus reglas.

En la base, la clave de cada evaluación es ``e<id>`` (por ejemplo ``e12``).
Al guardar, las evaluaciones nuevas (con claves al azar) se insertan y reciben
su id; las que ya existían se actualizan **sin cambiar su id**, para que las
notas ya ingresadas sigan apuntando a ellas. Las que se quitaron del esquema
se borran junto con sus notas (la interfaz avisa antes).

Las reglas se reemplazan completas en cada guardado; sus referencias a
evaluaciones se traducen de claves del esquema a ``e<id>``.

Como los demás repositorios, no confirma la transacción: quien llama usa
``with con:`` para que todo el guardado sea una sola operación.
"""

import json
import sqlite3

from pynotas.dominio.decimales import a_texto_db
from pynotas.dominio.esquema import Esquema, Modo, Nodo, Redondeo, TipoNodo
from pynotas.dominio.reglas import Regla, ReglaGuardada, a_guardada, desde_guardada


def clave_de_id(evaluacion_id: int) -> str:
    return f"e{evaluacion_id}"


def id_de_clave(clave: str) -> int | None:
    """Id de la base si la clave es de la forma ``e<id>``; si no, None."""
    if clave.startswith("e") and clave[1:].isdigit():
        return int(clave[1:])
    return None


# --- cargar ------------------------------------------------------------------------


def cargar_esquema(con: sqlite3.Connection, curso_id: int) -> Esquema | None:
    """El árbol del curso, o None si todavía no tiene raíz."""
    filas = con.execute(
        """SELECT e.*, a.nombre AS agrupacion_nombre
           FROM evaluacion e LEFT JOIN agrupacion a ON a.id = e.agrupacion_id
           WHERE e.curso_id = ?
           ORDER BY e.orden""",
        (curso_id,),
    ).fetchall()
    nodos: dict[int, Nodo] = {}
    for f in filas:
        nodos[f["id"]] = Nodo(
            clave=clave_de_id(f["id"]),
            nombre=f["nombre"],
            tipo=TipoNodo(f["tipo"]),
            peso=f["peso"],
            modo=Modo(f["modo"]),
            agrupacion=f["agrupacion_nombre"],
            redondeo=Redondeo(f["redondeo"]),
            decimales=f["redondeo_decimales"],
        )
    raiz = None
    for f in filas:  # ya vienen ordenadas por «orden»
        if f["padre_id"] is None:
            raiz = nodos[f["id"]]
        else:
            nodos[f["padre_id"]].hijos.append(nodos[f["id"]])
    return None if raiz is None else Esquema(raiz)


def cargar_reglas(con: sqlite3.Connection, curso_id: int) -> list[Regla]:
    filas = con.execute(
        "SELECT * FROM regla WHERE curso_id = ? ORDER BY id", (curso_id,)
    ).fetchall()
    return [
        desde_guardada(
            ReglaGuardada(
                tipo=f["tipo"],
                nodo=clave_de_id(f["evaluacion_id"]),
                parametros=json.loads(f["parametros"]),
                activa=bool(f["activa"]),
            )
        )
        for f in filas
    ]


# --- guardar -----------------------------------------------------------------------


def _id_agrupacion(con: sqlite3.Connection, curso_id: int, nombre: str | None) -> int | None:
    if nombre is None:
        return None
    fila = con.execute(
        "SELECT id FROM agrupacion WHERE curso_id = ? AND nombre = ?", (curso_id, nombre)
    ).fetchone()
    if fila is not None:
        return fila["id"]
    return con.execute(
        "INSERT INTO agrupacion (curso_id, nombre) VALUES (?, ?)", (curso_id, nombre)
    ).lastrowid


def _valores(con, curso_id: int, nodo: Nodo, padre_id: int | None, orden: int) -> dict:
    return {
        "curso_id": curso_id,
        "padre_id": padre_id,
        "nombre": nodo.nombre,
        "tipo": nodo.tipo.value,
        "peso": None if nodo.peso is None else a_texto_db(nodo.peso),
        "orden": orden,
        "modo": nodo.modo.value,
        "agrupacion_id": _id_agrupacion(con, curso_id, nodo.agrupacion),
        "redondeo": nodo.redondeo.value,
        "redondeo_decimales": nodo.decimales,
    }


def guardar_esquema(
    con: sqlite3.Connection, curso_id: int, esquema: Esquema, reglas: list[Regla]
) -> tuple[Esquema, list[Regla]]:
    """Guarda el árbol y las reglas del curso. Devuelve ambos recargados (claves ``e<id>``)."""
    existentes = {
        f["id"] for f in con.execute("SELECT id FROM evaluacion WHERE curso_id = ?", (curso_id,))
    }

    claves = {n.clave for n in esquema.nodos()}
    for regla in reglas:
        ajenas = [c for c in regla.claves() if c not in claves]
        if ajenas:
            raise ValueError(f"Una regla usa evaluaciones que no están en el esquema: {ajenas}")

    # Un esquema con otra raíz (plantilla o copia de otro curso) reemplaza al anterior completo.
    if id_de_clave(esquema.raiz.clave) not in existentes:
        con.execute("DELETE FROM evaluacion WHERE curso_id = ?", (curso_id,))
        existentes = set()

    # Orden provisorio negativo, para reordenar hermanos sin chocar con UNIQUE (padre_id, orden).
    con.execute("UPDATE evaluacion SET orden = -id WHERE curso_id = ?", (curso_id,))

    nuevo_id: dict[str, int] = {}
    for u in esquema.recorrer():  # preorden: cada padre se guarda antes que sus hijos
        nodo = u.nodo
        padre_id = None if u.padre is None else nuevo_id[u.padre.clave]
        orden = 0 if u.padre is None else u.padre.hijos.index(nodo)
        valores = _valores(con, curso_id, nodo, padre_id, orden)
        actual = id_de_clave(nodo.clave)
        if actual in existentes:
            asignaciones = ", ".join(f"{c} = :{c}" for c in valores)
            con.execute(
                f"UPDATE evaluacion SET {asignaciones} WHERE id = :id", {**valores, "id": actual}
            )
            nuevo_id[nodo.clave] = actual
        else:
            columnas = ", ".join(valores)
            marcas = ", ".join(f":{c}" for c in valores)
            nuevo_id[nodo.clave] = con.execute(
                f"INSERT INTO evaluacion ({columnas}) VALUES ({marcas})", valores
            ).lastrowid

    quitadas = existentes - set(nuevo_id.values())
    con.executemany("DELETE FROM evaluacion WHERE id = ?", [(i,) for i in quitadas])

    con.execute("DELETE FROM regla WHERE curso_id = ?", (curso_id,))
    for regla in reglas:
        guardada = a_guardada(regla.remapear(lambda c: clave_de_id(nuevo_id[c])))
        con.execute(
            "INSERT INTO regla (curso_id, evaluacion_id, tipo, parametros, activa) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                curso_id,
                id_de_clave(guardada.nodo),
                guardada.tipo,
                json.dumps(guardada.parametros, ensure_ascii=False),
                int(guardada.activa),
            ),
        )

    return cargar_esquema(con, curso_id), cargar_reglas(con, curso_id)
