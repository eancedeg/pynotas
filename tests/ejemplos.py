"""Esquemas y reglas de ejemplo del diseño, compartidos por las pruebas."""

from pynotas.dominio.esquema import Esquema, Nodo, grupal, nota, ponderacion, promedio
from pynotas.dominio.reglas import NotaRequerida, Recuperativa, eximicion_por_defecto


def _solemnes() -> Nodo:
    return promedio("Solemnes", [nota("Solemne 1"), nota("Solemne 2"), nota("Recuperativa")], 36)


def _proyecto() -> Nodo:
    return ponderacion(
        "Proyecto",
        [
            grupal(ponderacion("Entregas", [nota("Entrega 1", 30), nota("Entrega 2", 70)], 30)),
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
