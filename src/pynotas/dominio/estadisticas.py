"""Estadísticas de un conjunto de notas, con aritmética decimal exacta.

Python puro, sin base ni Qt. Cada nota se considera redondeada a 1 decimal,
como entra al cálculo (5,56 cuenta como 5,6). Las notas vacías o incompletas
no llegan aquí: quien llama las cuenta aparte, porque no son reprobados.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext

from pynotas.dominio.decimales import redondear

CIEN = Decimal(100)
RAYA = "\u2013"  # raya corta, entre los extremos de un tramo
# Tramos de la distribución: [desde, hasta], ambos incluidos (a 1 decimal).
TRAMOS: tuple[tuple[Decimal, Decimal], ...] = (
    (Decimal("1.0"), Decimal("1.9")),
    (Decimal("2.0"), Decimal("2.9")),
    (Decimal("3.0"), Decimal("3.9")),
    (Decimal("4.0"), Decimal("4.9")),
    (Decimal("5.0"), Decimal("5.9")),
    (Decimal("6.0"), Decimal("7.0")),
)


def _a_un_decimal(notas: list[Decimal]) -> list[Decimal]:
    for nota in notas:
        if not isinstance(nota, Decimal):
            raise TypeError(f"Las notas deben ser Decimal, no {type(nota).__name__}")
    return [redondear(n, 1) for n in notas]


@dataclass(frozen=True)
class Indicadores:
    cantidad: int
    promedio: Decimal | None  # a 2 decimales; None si no hay notas
    mediana: Decimal | None  # a 2 decimales (con cantidad par, promedio de las dos centrales)
    minima: Decimal | None
    maxima: Decimal | None
    desviacion: Decimal | None  # estándar poblacional (todo el curso), a 2 decimales


def indicadores(notas: list[Decimal]) -> Indicadores:
    valores = sorted(_a_un_decimal(notas))
    n = len(valores)
    if n == 0:
        return Indicadores(0, None, None, None, None, None)
    with localcontext() as ctx:
        ctx.prec = 28
        media = sum(valores, Decimal(0)) / n
        mitad = n // 2
        mediana = valores[mitad] if n % 2 else (valores[mitad - 1] + valores[mitad]) / 2
        varianza = sum(((v - media) ** 2 for v in valores), Decimal(0)) / n
        desviacion = varianza.sqrt()
    return Indicadores(
        cantidad=n,
        promedio=redondear(media, 2),
        mediana=redondear(mediana, 2),
        minima=valores[0],
        maxima=valores[-1],
        desviacion=redondear(desviacion, 2),
    )


def porcentaje(parte: int, total: int) -> Decimal | None:
    """Porcentaje a 1 decimal (ROUND_HALF_UP); None si el total es cero."""
    if total == 0:
        return None
    return redondear(Decimal(parte) * CIEN / Decimal(total), 1)


@dataclass(frozen=True)
class Aprobacion:
    aprobados: int
    reprobados: int
    sin_nota: int = 0  # vacías: no cuentan en los porcentajes
    incompletos: int = 0  # resultados con notas faltantes: tampoco

    @property
    def con_nota(self) -> int:
        return self.aprobados + self.reprobados

    @property
    def porcentaje_aprobados(self) -> Decimal | None:
        return porcentaje(self.aprobados, self.con_nota)

    @property
    def porcentaje_reprobados(self) -> Decimal | None:
        """Lo que falta para 100, para que ambos porcentajes sumen siempre 100,0."""
        aprobados = self.porcentaje_aprobados
        return None if aprobados is None else CIEN - aprobados


def aprobacion(
    notas: list[Decimal], nota_aprobacion: Decimal, *, sin_nota: int = 0, incompletos: int = 0
) -> Aprobacion:
    """Aprueba quien tiene, a 1 decimal, al menos la nota de aprobación (3,95 → 4,0 aprueba)."""
    valores = _a_un_decimal(notas)
    aprobados = sum(1 for v in valores if v >= nota_aprobacion)
    return Aprobacion(aprobados, len(valores) - aprobados, sin_nota, incompletos)


@dataclass(frozen=True)
class Tramo:
    desde: Decimal
    hasta: Decimal
    cantidad: int
    aprobados: int = 0  # de ``cantidad``, los que aprueban (para pintar la barra)

    @property
    def reprobados(self) -> int:
        return self.cantidad - self.aprobados

    @property
    def etiqueta(self) -> str:
        return f"{self.desde}{RAYA}{self.hasta}".replace(".", ",")


def distribucion(notas: list[Decimal], nota_aprobacion: Decimal | None = None) -> list[Tramo]:
    """Cantidad de notas en cada tramo de TRAMOS (y cuántas aprueban, si se indica la nota)."""
    cuentas = [0] * len(TRAMOS)
    aprobados = [0] * len(TRAMOS)
    for v in _a_un_decimal(notas):
        for i, (desde, hasta) in enumerate(TRAMOS):
            if desde <= v <= hasta:
                cuentas[i] += 1
                if nota_aprobacion is not None and v >= nota_aprobacion:
                    aprobados[i] += 1
                break
        else:
            raise ValueError(f"Nota fuera de rango: {v}")
    return [Tramo(d, h, c, a) for (d, h), c, a in zip(TRAMOS, cuentas, aprobados, strict=True)]
