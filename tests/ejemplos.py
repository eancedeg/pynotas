"""Esquemas, reglas y listados de ejemplo, compartidos por las pruebas (datos ficticios)."""

from openpyxl import Workbook

from pynotas.dominio.esquema import (
    Esquema,
    Nodo,
    Redondeo,
    grupal,
    nota,
    ponderacion,
    promedio,
)
from pynotas.dominio.reglas import NotaRequerida, Recuperativa, eximicion_por_defecto


def _solemnes() -> Nodo:
    return promedio("Solemnes", [nota("Solemne 1"), nota("Solemne 2"), nota("Recuperativa")], 36)


def _proyecto() -> Nodo:
    return ponderacion(
        "Proyecto",
        [
            grupal(
                ponderacion(
                    "Entregas",
                    [nota("Entrega 1", 30), nota("Entrega 2", 70)],
                    30,
                    redondeo=Redondeo.NUNCA,  # como la planilla: entra sin redondear
                )
            ),
            nota("Presentación", 70),
        ],
        20,
    )


def electricidad() -> Esquema:
    return Esquema(
        ponderacion(
            "Nota final",
            [
                _solemnes(),
                promedio("Laboratorio", [nota("Minicontrol 1"), nota("Minicontrol 2")], 14),
                _proyecto(),
                nota("Examen final", 30),
            ],
        )
    )


def laboratorio_quimica(numero: int) -> Nodo:
    return ponderacion(
        f"Laboratorio {numero}",
        [nota("Control de entrada", 50), grupal(nota("Informe", 50))],
    )


def quimica() -> Esquema:
    """Igual que Electricidad salvo la estructura interna del Laboratorio (14 %)."""
    return Esquema(
        ponderacion(
            "Nota final",
            [
                _solemnes(),
                promedio(
                    "Laboratorio",
                    [
                        laboratorio_quimica(1),
                        laboratorio_quimica(2),
                        nota("Laboratorio recuperativo"),
                    ],
                    14,
                ),
                _proyecto(),
                nota("Examen final", 30),
            ],
        )
    )


def buscar(esquema: Esquema, nombre: str) -> Nodo:
    """Primer nodo con ese nombre, en preorden."""
    return next(n for n in esquema.nodos() if n.nombre == nombre)


def reglas_del_diseno(esquema: Esquema) -> list:
    """Recuperativa en Solemnes (y en Laboratorio si existe), eximición y nota requerida."""
    examen = buscar(esquema, "Examen final").clave
    reglas = [
        Recuperativa(buscar(esquema, "Solemnes").clave, buscar(esquema, "Recuperativa").clave),
        eximicion_por_defecto(esquema, examen),
        NotaRequerida(examen),
    ]
    recup_lab = [n for n in esquema.nodos() if n.nombre == "Laboratorio recuperativo"]
    if recup_lab:
        reglas.append(Recuperativa(buscar(esquema, "Laboratorio").clave, recup_lab[0].clave))
    return reglas


# --- listados con el formato real de la universidad ---

ENCABEZADOS_REALES = (
    "id",
    "Apellidos",
    "Nombres",
    "Nombre de usuario",
    "Correo electrónico",
    "Teléfono",
    "Código oficial",
    "activo",
)


def fila_real(rut, apellidos="Apellido Ficticio", nombres="Nombre Ficticio", id_=900001):
    return (id_, apellidos, nombres, rut, "ficticio@correo.invalid", None, None, 1)


def crear_listado(ruta, filas, encabezados=ENCABEZADOS_REALES, hoja="Worksheet", antes=()):
    libro = Workbook()
    hoja_activa = libro.active
    hoja_activa.title = hoja
    for fila in antes:
        hoja_activa.append(fila)
    hoja_activa.append(encabezados)
    for fila in filas:
        hoja_activa.append(fila)
    libro.save(ruta)
    return ruta
