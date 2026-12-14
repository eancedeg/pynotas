"""NP, eximición, nota requerida en el examen y nota final de un estudiante (Python puro).

Se calcula sobre el árbol ya resuelto por el motor (``dominio/motor.py``):

- **NP (nota de presentación):** la nota final sin el examen, con los pesos que
  quedan: (0,36 S + 0,14 L + 0,20 P) / 0,70, redondeada como la nota final.
- **Eximición:** NP ≥ 5,0 y cada componente ≥ 4,0 (umbrales de la regla). El
  eximido tiene nota final = NP y no necesita examen.
- **Nota requerida:** la menor nota de examen, con los decimales del examen,
  con la que la nota final redondeada llega a la nota de aprobación. Si ni con
  7,0 alcanza, es «Imposible». No se calcula a los eximidos.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from pynotas.dominio.decimales import NOTA_MAXIMA, NOTA_MINIMA, formatear, redondear
from pynotas.dominio.esquema import Esquema, Nodo, Redondeo, TipoNodo
from pynotas.dominio.motor import Calculo, Faltante, Nota, calcular
from pynotas.dominio.reglas import Eximicion, NotaRequerida, Regla

NOTA_APROBACION = Decimal("4.0")


@dataclass(frozen=True)
class Requerida:
    """Nota que necesita el estudiante en el examen para aprobar."""

    valor: Decimal | None  # None → imposible
    exacta: Decimal  # el despeje sin redondear (lo que mostraba la planilla)
    faltantes: tuple[Faltante, ...] = ()  # notas supuestas en 1,0 al calcularla

    @property
    def imposible(self) -> bool:
        return self.valor is None


@dataclass(frozen=True)
class ResultadoFinal:
    calculo: Calculo
    np: Decimal | None  # None si el curso no tiene examen configurado
    eximido: bool | None  # None si el curso no tiene eximición
    no_se_exime_por: tuple[str, ...]  # razones, para el detalle del cálculo
    requerida: Requerida | None  # None si no corresponde (eximido o sin la regla)
    final: Decimal
    faltantes: tuple[Faltante, ...]  # notas supuestas en 1,0 que afectan a la nota final


def _regla(reglas: list[Regla], tipo: type) -> Regla | None:
    return next((r for r in reglas if isinstance(r, tipo) and r.activa), None)


def _pesos(raiz: Nodo) -> dict[str, Decimal]:
    if raiz.tipo is TipoNodo.PROMEDIO:
        return {h.clave: Decimal(1) for h in raiz.hijos}
    return {h.clave: h.peso for h in raiz.hijos}


def _redondear_final(raiz: Nodo, valor: Decimal) -> Decimal:
    return redondear(valor, raiz.decimales) if raiz.redondeo is Redondeo.AL_RESULTADO else valor


def calcular_final(
    esquema: Esquema,
    reglas: list[Regla],
    notas: Mapping[str, Nota],
    nota_aprobacion: Decimal = NOTA_APROBACION,
) -> ResultadoFinal:
    calculo = calcular(esquema, reglas, notas)
    raiz = esquema.raiz
    eximicion = _regla(reglas, Eximicion)
    regla_requerida = _regla(reglas, NotaRequerida)
    examen = (eximicion or regla_requerida).examen if (eximicion or regla_requerida) else None

    if examen is None:
        return ResultadoFinal(
            calculo, None, None, (), None, calculo.final.valor, calculo.final.faltantes
        )

    pesos = _pesos(raiz)
    otros = [h for h in raiz.hijos if h.clave != examen]
    peso_otros = sum((pesos[h.clave] for h in otros), Decimal(0))
    suma_otros = sum((calculo[h.clave].valor * pesos[h.clave] for h in otros), Decimal(0))
    np = _redondear_final(raiz, suma_otros / peso_otros)
    faltantes_sin_examen = tuple(f for h in otros for f in calculo[h.clave].faltantes)

    eximido = None
    razones: tuple[str, ...] = ()
    if eximicion is not None:
        razones = _razones_para_no_eximirse(esquema, calculo, eximicion, np)
        eximido = not razones

    if eximido:
        return ResultadoFinal(calculo, np, True, (), None, np, faltantes_sin_examen)

    requerida = None
    if regla_requerida is not None:
        total = sum(pesos.values(), Decimal(0))
        requerida = _nota_requerida(
            raiz,
            esquema.buscar(examen),
            suma_otros / total,
            pesos[examen] / total,
            nota_aprobacion,
            faltantes_sin_examen,
        )
    return ResultadoFinal(
        calculo, np, eximido, razones, requerida, calculo.final.valor, calculo.final.faltantes
    )


def _razones_para_no_eximirse(
    esquema: Esquema, calculo: Calculo, regla: Eximicion, np: Decimal
) -> tuple[str, ...]:
    razones = []
    if np < regla.np_minima:
        razones.append(f"NP {formatear(np)} menor que {formatear(regla.np_minima)}")
    for clave in regla.componentes:
        valor = calculo[clave].valor
        if valor < regla.minimo_componentes:
            nombre = esquema.buscar(clave).nombre
            razones.append(
                f"{nombre} {formatear(valor)} menor que {formatear(regla.minimo_componentes)}"
            )
    return tuple(razones)


def _nota_requerida(
    raiz: Nodo,
    examen: Nodo,
    base: Decimal,
    fraccion_examen: Decimal,
    aprobacion: Decimal,
    faltantes: tuple[Faltante, ...],
) -> Requerida:
    """Menor nota de examen (en pasos de sus decimales) con la que se aprueba.

    ``base`` es lo que ya aporta el resto de la nota final; el examen aporta
    ``fraccion_examen`` por su nota.
    """
    # Lo que muestra la planilla: el despeje exacto contra el umbral de redondeo
    # (3,95 para aprobar con 4,0 si la nota final se redondea a 1 decimal).
    umbral = aprobacion
    if raiz.redondeo is Redondeo.AL_RESULTADO:
        umbral -= Decimal(5).scaleb(-(raiz.decimales + 1))
    exacta = (umbral - base) / fraccion_examen

    # La nota de examen que de verdad alcanza: el despeje subido al siguiente
    # paso de nota, comprobado con la misma aritmética de la nota final.
    paso = Decimal(1).scaleb(-examen.decimales)
    candidata = max(NOTA_MINIMA, exacta.quantize(paso, rounding=ROUND_CEILING))
    while candidata > NOTA_MINIMA and _aprueba(
        raiz, base, fraccion_examen, candidata - paso, aprobacion
    ):
        candidata -= paso
    while candidata <= NOTA_MAXIMA and not _aprueba(
        raiz, base, fraccion_examen, candidata, aprobacion
    ):
        candidata += paso
    valor = candidata if candidata <= NOTA_MAXIMA else None
    return Requerida(valor, exacta, faltantes)


def _aprueba(
    raiz: Nodo, base: Decimal, fraccion: Decimal, nota: Decimal, aprobacion: Decimal
) -> bool:
    return _redondear_final(raiz, base + fraccion * nota) >= aprobacion
