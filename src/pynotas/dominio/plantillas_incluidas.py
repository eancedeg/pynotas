"""Esquemas que trae la aplicación, listos para aplicar a un curso nuevo.

Reproducen las reglas de la planilla actual (ver «Reglas de cálculo actuales» en
docs/design.md). Se pueden ajustar después de aplicarlos, en la pestaña Esquema.
"""

from collections.abc import Callable
from dataclasses import dataclass

from pynotas.dominio.esquema import (
    Esquema,
    Nodo,
    Redondeo,
    grupal,
    nota,
    ponderacion,
    promedio,
)
from pynotas.dominio.reglas import NotaRequerida, Recuperativa, Regla, eximicion_por_defecto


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


def _examen() -> Nodo:
    return nota("Examen final", 30)


def esquema_electricidad() -> Esquema:
    return Esquema(
        ponderacion(
            "Nota final",
            [
                _solemnes(),
                promedio("Laboratorio", [nota("Minicontrol 1"), nota("Minicontrol 2")], 14),
                _proyecto(),
                _examen(),
            ],
        )
    )


def laboratorio_quimica(numero: int) -> Nodo:
    return ponderacion(
        f"Laboratorio {numero}",
        [nota("Control de entrada", 50), grupal(nota("Informe", 50))],
    )


def esquema_quimica() -> Esquema:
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
                _examen(),
            ],
        )
    )


def _hijo(nodo: Nodo, nombre: str) -> Nodo:
    return next(h for h in nodo.hijos if h.nombre == nombre)


def reglas_actuales(esquema: Esquema) -> list[Regla]:
    """Recuperativa en Solemnes (y en Laboratorio si la tiene), eximición y nota requerida."""
    raiz = esquema.raiz
    solemnes = _hijo(raiz, "Solemnes")
    laboratorio = _hijo(raiz, "Laboratorio")
    examen = _hijo(raiz, "Examen final").clave
    reglas: list[Regla] = [
        Recuperativa(solemnes.clave, _hijo(solemnes, "Recuperativa").clave),
        eximicion_por_defecto(esquema, examen),
        NotaRequerida(examen),
    ]
    recuperativo = [h for h in laboratorio.hijos if h.nombre == "Laboratorio recuperativo"]
    if recuperativo:
        reglas.append(Recuperativa(laboratorio.clave, recuperativo[0].clave))
    return reglas


@dataclass(frozen=True)
class PlantillaIncluida:
    nombre: str
    crear_esquema: Callable[[], Esquema]

    def crear(self) -> tuple[Esquema, list[Regla]]:
        esquema = self.crear_esquema()
        return esquema, reglas_actuales(esquema)


PLANTILLAS_INCLUIDAS = (
    PlantillaIncluida("Introducción a la Electricidad", esquema_electricidad),
    PlantillaIncluida("Química", esquema_quimica),
)
