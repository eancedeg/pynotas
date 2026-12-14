"""Motor de cálculo: recorre el árbol de evaluación de un estudiante (Python puro).

Recibe las notas efectivas de un estudiante por hoja (ya resuelta la nota de su
grupo o su excepción) y devuelve el valor de cada nodo, desde las hojas hasta
la nota final.

Reglas (docs/fase2.md):
- Una nota que falta se calcula como 1,0 y queda anotada como faltante.
- Cada hoja se usa redondeada si su redondeo es «al ingresar»; cada nodo
  interno redondea su resultado si su redondeo es «al resultado».
- La recuperativa reemplaza siempre a la nota más baja de su nodo, aunque sea
  todavía más baja. Si está vacía, no la rindió: no reemplaza nada.
- Los puntos extra no se promedian: se suman al resultado de su nodo antes de
  redondearlo, con tope 7,0. Vacíos cuentan como 0 y no son faltantes.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

from pynotas.dominio.decimales import NOTA_MAXIMA, NOTA_MINIMA, redondear
from pynotas.dominio.esquema import CIEN, Esquema, EsquemaInvalido, Nodo, Redondeo, TipoNodo
from pynotas.dominio.reglas import PuntosExtra, Recuperativa, Regla


class Ausencia(Enum):
    """Por qué una hoja no tiene nota."""

    VACIA = "vacía"
    SIN_GRUPO = "sin grupo"


@dataclass(frozen=True)
class Faltante:
    clave: str
    nombre: str
    motivo: Ausencia


@dataclass(frozen=True)
class Resultado:
    """Valor de un nodo para un estudiante."""

    valor: Decimal
    faltantes: tuple[Faltante, ...] = ()
    reemplazada: str | None = None  # hijo que reemplazó la recuperativa
    sin_rendir: bool = False  # recuperativa vacía: no entra al cálculo

    @property
    def completo(self) -> bool:
        return not self.faltantes


Nota = Decimal | Ausencia


@dataclass
class Calculo:
    """Resultados de todos los nodos de un estudiante, por clave."""

    esquema: Esquema
    resultados: dict[str, Resultado] = field(default_factory=dict)

    def __getitem__(self, clave: str) -> Resultado:
        return self.resultados[clave]

    @property
    def final(self) -> Resultado:
        return self.resultados[self.esquema.raiz.clave]


def calcular(esquema: Esquema, reglas: list[Regla], notas: Mapping[str, Nota]) -> Calculo:
    """Calcula el árbol para un estudiante.

    ``notas`` va de la clave de cada hoja a su nota (sin redondear, tal como se
    ingresó) o a la razón de que no tenga; una hoja ausente cuenta como vacía.
    """
    errores = esquema.errores()
    if errores:
        raise EsquemaInvalido(f"El esquema tiene errores: {errores[0].mensaje}")
    recuperativas = {
        r.nodo: r.recuperativa for r in reglas if isinstance(r, Recuperativa) and r.activa
    }
    puntos = {r.nodo: r.puntos for r in reglas if isinstance(r, PuntosExtra) and r.activa}
    calculo = Calculo(esquema)
    _calcular_nodo(esquema.raiz, notas, recuperativas, calculo, puntos)
    return calculo


def _redondear_si(nodo: Nodo, valor: Decimal, cuando: Redondeo) -> Decimal:
    return redondear(valor, nodo.decimales) if nodo.redondeo is cuando else valor


def _calcular_nodo(
    nodo: Nodo,
    notas: Mapping[str, Nota],
    recuperativas: dict[str, str],
    calculo: Calculo,
    puntos: dict[str, str] | None = None,
) -> Resultado:
    puntos = puntos or {}
    if nodo.es_hoja:
        resultado = _calcular_hoja(nodo, notas.get(nodo.clave, Ausencia.VACIA))
    else:
        hijos = [(h, _calcular_nodo(h, notas, recuperativas, calculo, puntos)) for h in nodo.hijos]
        extra = Decimal(0)
        if (clave_puntos := puntos.get(nodo.clave)) is not None:
            hijos, extra = _separar_puntos(hijos, clave_puntos, calculo)
        resultado = _combinar(nodo, hijos, recuperativas.get(nodo.clave), calculo, extra)
    calculo.resultados[nodo.clave] = resultado
    return resultado


def _separar_puntos(
    hijos: list[tuple[Nodo, Resultado]], clave: str, calculo: Calculo
) -> tuple[list[tuple[Nodo, Resultado]], Decimal]:
    """Quita los puntos extra de los hijos; vacíos valen 0 y no son faltantes."""
    hoja = next(r for h, r in hijos if h.clave == clave)
    extra = Decimal(0) if hoja.faltantes else hoja.valor
    calculo.resultados[clave] = Resultado(extra)
    return [(h, r) for h, r in hijos if h.clave != clave], extra


def _calcular_hoja(nodo: Nodo, nota: Nota) -> Resultado:
    if isinstance(nota, Ausencia):
        return Resultado(NOTA_MINIMA, (Faltante(nodo.clave, nodo.nombre, nota),))
    return Resultado(_redondear_si(nodo, nota, Redondeo.AL_INGRESAR))


def _combinar(
    nodo: Nodo,
    hijos: list[tuple[Nodo, Resultado]],
    clave_recuperativa: str | None,
    calculo: Calculo,
    extra: Decimal = Decimal(0),
) -> Resultado:
    if not hijos:
        raise EsquemaInvalido(f"«{nodo.nombre}» no tiene evaluaciones: no se puede calcular")
    reemplazada = None
    if clave_recuperativa is not None:
        hijos, reemplazada = _aplicar_recuperativa(hijos, clave_recuperativa, calculo)

    if nodo.tipo is TipoNodo.PROMEDIO:
        valor = sum((r.valor for _, r in hijos), Decimal(0)) / len(hijos)
    else:
        valor = sum((r.valor * h.peso for h, r in hijos), Decimal(0)) / CIEN
    if extra:
        valor = min(valor + extra, NOTA_MAXIMA)  # se suman antes de redondear, con tope 7,0
    faltantes = tuple(f for _, r in hijos for f in r.faltantes)
    return Resultado(_redondear_si(nodo, valor, Redondeo.AL_RESULTADO), faltantes, reemplazada)


def _aplicar_recuperativa(
    hijos: list[tuple[Nodo, Resultado]], clave: str, calculo: Calculo
) -> tuple[list[tuple[Nodo, Resultado]], str | None]:
    """Quita la recuperativa de los hijos y, si la rindió, la pone en lugar de la más baja."""
    recuperativa = next(r for h, r in hijos if h.clave == clave)
    otros = [(h, r) for h, r in hijos if h.clave != clave]
    if recuperativa.faltantes:  # vacía: no la rindió y no cuenta como faltante
        calculo.resultados[clave] = Resultado(recuperativa.valor, sin_rendir=True)
        return otros, None
    # La más baja; ante un empate, la primera. Siempre se reemplaza, aunque la
    # recuperativa sea todavía más baja.
    i = min(range(len(otros)), key=lambda k: otros[k][1].valor)
    nodo_reemplazado = otros[i][0]
    otros[i] = (nodo_reemplazado, recuperativa)
    return otros, nodo_reemplazado.clave
