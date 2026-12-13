"""Números decimales exactos para notas, pesos y porcentajes.

Reglas del proyecto:

- Nunca se usa ``float``: todo valor numérico es ``decimal.Decimal``.
- Se redondea con ``ROUND_HALF_UP`` (4,95 → 5,0), nunca con ``round()``.
- En la base se guarda texto con punto (``"5.56"``); en la interfaz se muestra con coma.
"""

import re
from decimal import ROUND_HALF_UP, Decimal

NOTA_MINIMA = Decimal("1.0")
NOTA_MAXIMA = Decimal("7.0")

_PATRON = re.compile(r"\d+(?:[.,]\d+)?")


class ValorDecimalInvalido(ValueError):
    """El texto no representa un número decimal válido."""


class NotaFueraDeRango(ValueError):
    """La nota está fuera de la escala 1,0 a 7,0."""


def _exigir_decimal(valor: object) -> Decimal:
    if not isinstance(valor, Decimal):
        raise TypeError(f"Se esperaba Decimal, no {type(valor).__name__}")
    return valor


def leer_decimal(valor: str | int | Decimal) -> Decimal:
    """Convierte texto con coma o punto, un entero o un Decimal en Decimal.

    Rechaza ``float`` (y ``bool``) con ``TypeError``, para que ningún valor
    binario inexacto entre a los cálculos.
    """
    if isinstance(valor, bool | float):
        raise TypeError(f"No se aceptan valores {type(valor).__name__}; use texto o Decimal")
    if isinstance(valor, Decimal):
        if not valor.is_finite():
            raise ValorDecimalInvalido(f"Número no válido: {valor}")
        return valor
    if isinstance(valor, int):
        return Decimal(valor)
    if not isinstance(valor, str):
        raise TypeError(f"Tipo no admitido: {type(valor).__name__}")

    texto = valor.strip()
    if not _PATRON.fullmatch(texto):
        raise ValorDecimalInvalido(f"«{valor}» no es un número válido")
    return Decimal(texto.replace(",", "."))


def redondear(valor: Decimal, decimales: int = 1) -> Decimal:
    """Redondea con ROUND_HALF_UP a la cantidad de decimales indicada."""
    _exigir_decimal(valor)
    return valor.quantize(Decimal(1).scaleb(-decimales), rounding=ROUND_HALF_UP)


def a_texto_db(valor: Decimal) -> str:
    """Texto con punto y sin notación exponencial, para guardar en SQLite."""
    return format(_exigir_decimal(valor), "f")


def formatear(valor: Decimal, decimales: int | None = None) -> str:
    """Texto con coma decimal para mostrar al usuario.

    Sin ``decimales`` se muestra tal como está (5,56); con ``decimales`` se
    redondea antes (5,56 → 5,6).
    """
    _exigir_decimal(valor)
    if decimales is not None:
        valor = redondear(valor, decimales)
    return a_texto_db(valor).replace(".", ",")


def validar_nota(valor: Decimal) -> Decimal:
    """Devuelve la nota si está entre 1,0 y 7,0; si no, lanza NotaFueraDeRango."""
    _exigir_decimal(valor)
    if not NOTA_MINIMA <= valor <= NOTA_MAXIMA:
        raise NotaFueraDeRango(
            f"La nota {formatear(valor)} está fuera del rango "
            f"{formatear(NOTA_MINIMA)} a {formatear(NOTA_MAXIMA)}"
        )
    return valor


def leer_nota(valor: str | int | Decimal) -> Decimal:
    """Lee una nota tal como se ingresó (sin redondear) y valida su rango."""
    return validar_nota(leer_decimal(valor))
