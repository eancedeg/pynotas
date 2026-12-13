"""RUT chileno: normalización, dígito verificador y formato.

Forma normalizada (la que se guarda en la base): cuerpo sin ceros a la
izquierda seguido del dígito verificador, sin puntos ni guión y con K
mayúscula, por ejemplo ``"12345678K"``.

El listado de la universidad trae el RUT en la columna «Nombre de usuario»,
y Excel lo guarda como número entero (``123456785``) salvo cuando termina en
K, que viene como texto (``"10000013K"``).
"""

import re

_PATRON = re.compile(r"(\d{1,8})([\dK])")


class RutInvalido(ValueError):
    """El valor no es un RUT válido."""


def digito_verificador(cuerpo: str) -> str:
    """Calcula el dígito verificador (módulo 11) de un cuerpo de RUT."""
    if not cuerpo.isdigit():
        raise RutInvalido(f"«{cuerpo}» no es un cuerpo de RUT")
    suma, factor = 0, 2
    for digito in reversed(cuerpo):
        suma += int(digito) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    return {11: "0", 10: "K"}.get(resto, str(resto))


def _a_texto(valor: str | int | float) -> str:
    if isinstance(valor, bool):
        raise TypeError("Un RUT no puede ser booleano")
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        # Excel a veces entrega 123456785.0; solo se acepta si es entero.
        if not valor.is_integer():
            raise RutInvalido(f"«{valor}» no es un RUT")
        return str(int(valor))
    if isinstance(valor, str):
        return valor
    raise TypeError(f"Tipo no admitido para un RUT: {type(valor).__name__}")


def normalizar(valor: str | int | float | None) -> str:
    """Devuelve el RUT normalizado (``"12345678K"``) o lanza RutInvalido.

    Acepta texto con o sin puntos, guión y espacios, k minúscula, y enteros
    o flotantes enteros como los que entrega Excel. Valida el dígito
    verificador.
    """
    if valor is None:
        raise RutInvalido("RUT vacío")
    texto = re.sub(r"[.\-\s]", "", _a_texto(valor)).upper()
    if not texto:
        raise RutInvalido("RUT vacío")

    coincidencia = _PATRON.fullmatch(texto.lstrip("0") or "0")
    if coincidencia is None:
        raise RutInvalido(f"«{valor}» no tiene formato de RUT")
    cuerpo, dv = coincidencia.groups()
    if int(cuerpo) == 0:
        raise RutInvalido(f"«{valor}» no tiene formato de RUT")

    esperado = digito_verificador(cuerpo)
    if dv != esperado:
        raise RutInvalido(f"El RUT «{valor}» tiene un dígito verificador incorrecto")
    return cuerpo + dv


def es_valido(valor: str | int | float | None) -> bool:
    try:
        normalizar(valor)
    except (RutInvalido, TypeError):
        return False
    return True


def formatear(rut: str) -> str:
    """Formato para mostrar: ``"12345678K"`` → ``"12.345.678-K"``."""
    normalizado = normalizar(rut)
    cuerpo, dv = normalizado[:-1], normalizado[-1]
    return f"{int(cuerpo):,}".replace(",", ".") + "-" + dv
