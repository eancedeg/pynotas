"""Reglas del curso fuera del árbol: recuperativa, eximición y nota requerida.

Este módulo define y valida sus parámetros; el cálculo es de la fase 2.

- **Recuperativa:** se activa en un nodo de promedio simple (Solemnes, o
  Laboratorio en Química). Una de sus notas hijas es la recuperativa: no entra
  al promedio y, si el estudiante la tiene, reemplaza al hijo con la nota más
  baja (una solemne, o el laboratorio completo con su control e informe).
  Reemplaza siempre, aunque la recuperativa sea más baja que esa nota.
- **Eximición:** con NP ≥ ``np_minima`` y cada componente ≥ ``minimo_componentes``
  el estudiante no da el examen y su nota final es la NP. La NP es la
  ponderación de los componentes de la nota final distintos del examen.
- **Nota requerida:** la nota que necesita cada estudiante en el examen para
  llegar a la nota de aprobación del curso.
- **Puntos extra:** una nota hija de un promedio (Solemnes, Laboratorio) que no
  se promedia: se suma al resultado antes de redondearlo, con tope 7,0. Va de
  0,0 a ``maximo`` (0,8 por defecto); vacía cuenta como 0 y no es faltante.

Las reglas referencian evaluaciones por su ``clave`` en el esquema.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from decimal import Decimal
from enum import Enum

from pynotas.dominio.decimales import (
    NotaFueraDeRango,
    ValorDecimalInvalido,
    a_texto_db,
    formatear,
    leer_decimal,
    validar_nota,
)
from pynotas.dominio.esquema import Esquema, Gravedad, Modo, Nodo, Problema, TipoNodo

NP_MINIMA_POR_DEFECTO = Decimal("5.0")
PUNTOS_MAXIMO_POR_DEFECTO = Decimal("0.8")
MINIMO_COMPONENTES_POR_DEFECTO = Decimal("4.0")


class TipoRegla(Enum):
    RECUPERATIVA = "recuperativa"
    EXIMICION = "eximicion"
    NOTA_REQUERIDA = "nota_requerida"
    PUNTOS_EXTRA = "puntos_extra"


class ReglaInvalida(ValueError):
    """Los parámetros guardados de una regla no se pueden leer."""


@dataclass(frozen=True)
class Recuperativa:
    nodo: str  # nodo de promedio donde actúa (Solemnes, Laboratorio)
    recuperativa: str  # nota hija que hace de recuperativa
    activa: bool = True
    tipo = TipoRegla.RECUPERATIVA

    @property
    def nodo_principal(self) -> str:
        return self.nodo

    def parametros(self) -> dict:
        return {"recuperativa": self.recuperativa, "reemplaza": "menor"}

    def claves(self) -> list[str]:
        return [self.nodo, self.recuperativa]

    def remapear(self, f: Callable[[str], str]) -> "Recuperativa":
        return replace(self, nodo=f(self.nodo), recuperativa=f(self.recuperativa))


@dataclass(frozen=True)
class Eximicion:
    examen: str
    componentes: tuple[str, ...]
    np_minima: Decimal = NP_MINIMA_POR_DEFECTO
    minimo_componentes: Decimal = MINIMO_COMPONENTES_POR_DEFECTO
    activa: bool = True
    tipo = TipoRegla.EXIMICION

    @property
    def nodo_principal(self) -> str:
        return self.examen

    def parametros(self) -> dict:
        return {
            "componentes": list(self.componentes),
            "np_minima": a_texto_db(self.np_minima),
            "minimo_componentes": a_texto_db(self.minimo_componentes),
        }

    def claves(self) -> list[str]:
        return [self.examen, *self.componentes]

    def remapear(self, f: Callable[[str], str]) -> "Eximicion":
        return replace(
            self, examen=f(self.examen), componentes=tuple(f(c) for c in self.componentes)
        )


@dataclass(frozen=True)
class NotaRequerida:
    examen: str
    activa: bool = True
    tipo = TipoRegla.NOTA_REQUERIDA

    @property
    def nodo_principal(self) -> str:
        return self.examen

    def parametros(self) -> dict:
        return {}

    def claves(self) -> list[str]:
        return [self.examen]

    def remapear(self, f: Callable[[str], str]) -> "NotaRequerida":
        return replace(self, examen=f(self.examen))


@dataclass(frozen=True)
class PuntosExtra:
    nodo: str  # promedio al que se suman (Solemnes, Laboratorio)
    puntos: str  # nota hija donde se anotan los puntos
    maximo: Decimal = PUNTOS_MAXIMO_POR_DEFECTO
    activa: bool = True
    tipo = TipoRegla.PUNTOS_EXTRA

    @property
    def nodo_principal(self) -> str:
        return self.nodo

    def parametros(self) -> dict:
        return {"puntos": self.puntos, "maximo": a_texto_db(self.maximo)}

    def claves(self) -> list[str]:
        return [self.nodo, self.puntos]

    def remapear(self, f: Callable[[str], str]) -> "PuntosExtra":
        return replace(self, nodo=f(self.nodo), puntos=f(self.puntos))


Regla = Recuperativa | Eximicion | NotaRequerida | PuntosExtra


# --- valores por defecto -------------------------------------------------------


def eximicion_por_defecto(esquema: Esquema, examen: str) -> Eximicion:
    """NP ≥ 5,0 y cada componente de la nota final (salvo el examen) ≥ 4,0."""
    componentes = tuple(h.clave for h in esquema.raiz.hijos if h.clave != examen)
    return Eximicion(examen=examen, componentes=componentes)


# --- lectura desde la base o una plantilla --------------------------------------


@dataclass(frozen=True)
class ReglaGuardada:
    """Forma en que se guarda una regla: tabla ``regla`` o JSON de una plantilla."""

    tipo: str
    nodo: str  # clave del nodo principal (evaluacion_id en la base)
    parametros: dict = field(default_factory=dict)
    activa: bool = True


def a_guardada(regla: Regla) -> ReglaGuardada:
    return ReglaGuardada(regla.tipo.value, regla.nodo_principal, regla.parametros(), regla.activa)


def _decimal(parametros: dict, nombre: str, por_defecto: Decimal) -> Decimal:
    valor = parametros.get(nombre)
    if valor is None:
        return por_defecto
    if not isinstance(valor, str):
        raise ReglaInvalida(f"«{nombre}» debe guardarse como texto decimal")
    try:
        return leer_decimal(valor)
    except ValorDecimalInvalido as error:
        raise ReglaInvalida(str(error)) from error


def desde_guardada(guardada: ReglaGuardada) -> Regla:
    p = guardada.parametros
    try:
        tipo = TipoRegla(guardada.tipo)
    except ValueError as error:
        raise ReglaInvalida(f"Tipo de regla desconocido: {guardada.tipo}") from error

    if tipo is TipoRegla.RECUPERATIVA:
        if not isinstance(p.get("recuperativa"), str):
            raise ReglaInvalida("La recuperativa no indica cuál es su nota")
        if p.get("reemplaza", "menor") != "menor":
            raise ReglaInvalida(f"Reemplazo no soportado: {p.get('reemplaza')}")
        return Recuperativa(guardada.nodo, p["recuperativa"], guardada.activa)

    if tipo is TipoRegla.PUNTOS_EXTRA:
        if not isinstance(p.get("puntos"), str):
            raise ReglaInvalida("Los puntos extra no indican cuál es su nota")
        return PuntosExtra(
            guardada.nodo,
            p["puntos"],
            _decimal(p, "maximo", PUNTOS_MAXIMO_POR_DEFECTO),
            guardada.activa,
        )

    if tipo is TipoRegla.EXIMICION:
        componentes = p.get("componentes")
        if not isinstance(componentes, list) or not all(isinstance(c, str) for c in componentes):
            raise ReglaInvalida("La eximición no indica sus componentes")
        return Eximicion(
            examen=guardada.nodo,
            componentes=tuple(componentes),
            np_minima=_decimal(p, "np_minima", NP_MINIMA_POR_DEFECTO),
            minimo_componentes=_decimal(p, "minimo_componentes", MINIMO_COMPONENTES_POR_DEFECTO),
            activa=guardada.activa,
        )

    return NotaRequerida(guardada.nodo, guardada.activa)


# --- validación ------------------------------------------------------------------


def _hijo_directo_de_la_raiz(esquema: Esquema, clave: str) -> bool:
    return any(h.clave == clave for h in esquema.raiz.hijos)


def validar_reglas(esquema: Esquema, reglas: list[Regla]) -> list[Problema]:
    """Problemas de las reglas activas frente al esquema."""
    problemas: list[Problema] = []
    nodos = {n.clave: n for n in esquema.nodos()}

    def error(clave: str, mensaje: str) -> None:
        problemas.append(Problema(Gravedad.ERROR, clave, mensaje))

    def nombre(clave: str) -> str:
        return f"«{nodos[clave].nombre}»" if clave in nodos else "(evaluación eliminada)"

    activas = [r for r in reglas if r.activa]
    for tipo in (TipoRegla.EXIMICION, TipoRegla.NOTA_REQUERIDA):
        if sum(r.tipo is tipo for r in activas) > 1:
            error("", f"Hay más de una regla de {tipo.value.replace('_', ' ')} activa")

    recuperativas_por_nodo: dict[str, int] = {}
    puntos_por_nodo: dict[str, int] = {}
    for regla in activas:
        faltantes = [c for c in regla.claves() if c not in nodos]
        if faltantes:
            error(
                regla.nodo_principal,
                f"La regla de {regla.tipo.value.replace('_', ' ')} usa una evaluación "
                "que ya no está en el esquema",
            )
            continue

        if isinstance(regla, Recuperativa):
            recuperativas_por_nodo[regla.nodo] = recuperativas_por_nodo.get(regla.nodo, 0) + 1
            _validar_recuperativa(regla, nodos, error, nombre)
        elif isinstance(regla, PuntosExtra):
            puntos_por_nodo[regla.nodo] = puntos_por_nodo.get(regla.nodo, 0) + 1
            _validar_puntos_extra(esquema, regla, nodos, error, nombre)
        else:
            _validar_examen(esquema, regla.examen, nodos, error, nombre)
            if isinstance(regla, Eximicion):
                _validar_eximicion(esquema, regla, error, nombre)

    for clave, cantidad in recuperativas_por_nodo.items():
        if cantidad > 1:
            error(clave, f"{nombre(clave)} tiene más de una recuperativa")

    for clave, cantidad in puntos_por_nodo.items():
        if cantidad > 1:
            error(clave, f"{nombre(clave)} tiene más de una columna de puntos extra")
    recuperativas = {r.recuperativa for r in activas if isinstance(r, Recuperativa)}
    for regla in activas:
        if isinstance(regla, PuntosExtra) and regla.puntos in recuperativas:
            error(regla.puntos, f"{nombre(regla.puntos)} no puede ser recuperativa y puntos extra")

    examenes = {r.examen for r in activas if isinstance(r, Eximicion | NotaRequerida)}
    if len(examenes) > 1:
        error("", "La eximición y la nota requerida indican exámenes distintos")
    return problemas


def _validar_recuperativa(regla: Recuperativa, nodos: dict[str, Nodo], error, nombre) -> None:
    nodo, hoja = nodos[regla.nodo], nodos[regla.recuperativa]
    if nodo.tipo is not TipoNodo.PROMEDIO:
        error(
            regla.nodo,
            f"La recuperativa solo se aplica a un promedio simple, y {nombre(regla.nodo)} no lo es",
        )
    if hoja not in nodo.hijos:
        error(
            regla.recuperativa,
            f"{nombre(regla.recuperativa)} debe estar dentro de {nombre(regla.nodo)}",
        )
    if not hoja.es_hoja:
        error(regla.recuperativa, f"{nombre(regla.recuperativa)} debe ser una nota")
    if hoja.modo is not Modo.INDIVIDUAL:
        error(regla.recuperativa, f"{nombre(regla.recuperativa)} debe ser individual")
    if len([h for h in nodo.hijos if h is not hoja]) < 2:
        error(regla.nodo, f"{nombre(regla.nodo)} necesita al menos dos evaluaciones que reemplazar")


def _validar_puntos_extra(
    esquema: Esquema, regla: PuntosExtra, nodos: dict[str, Nodo], error, nombre
) -> None:
    nodo, hoja = nodos[regla.nodo], nodos[regla.puntos]
    if nodo.tipo is not TipoNodo.PROMEDIO or nodo is esquema.raiz:
        error(
            regla.nodo,
            f"Los puntos extra solo se suman a un promedio simple, y {nombre(regla.nodo)} no lo es",
        )
    if hoja not in nodo.hijos:
        error(regla.puntos, f"{nombre(regla.puntos)} debe estar dentro de {nombre(regla.nodo)}")
    if not hoja.es_hoja:
        error(regla.puntos, f"{nombre(regla.puntos)} debe ser una nota")
    if not [h for h in nodo.hijos if h is not hoja]:
        error(regla.nodo, f"{nombre(regla.nodo)} necesita al menos una nota además de los puntos")
    if not Decimal(0) < regla.maximo <= Decimal("6.0"):
        error(regla.puntos, f"El máximo de puntos extra ({formatear(regla.maximo)}) no es válido")


def _validar_examen(esquema: Esquema, examen: str, nodos, error, nombre) -> None:
    if esquema.raiz.tipo is not TipoNodo.PONDERACION:
        error(examen, "La nota final debe ser una ponderación para usar el examen")
    if not _hijo_directo_de_la_raiz(esquema, examen):
        error(examen, f"El examen {nombre(examen)} debe estar directamente en la nota final")
    elif nodos[examen].peso is None:
        error(examen, f"El examen {nombre(examen)} necesita un peso")


def _validar_eximicion(esquema: Esquema, regla: Eximicion, error, nombre) -> None:
    if not regla.componentes:
        error(regla.examen, "La eximición necesita al menos un componente")
    if regla.examen in regla.componentes:
        error(regla.examen, "El examen no puede ser un componente de la eximición")
    if len(set(regla.componentes)) != len(regla.componentes):
        error(regla.examen, "La eximición repite un componente")
    for clave in regla.componentes:
        if not _hijo_directo_de_la_raiz(esquema, clave):
            error(clave, f"{nombre(clave)} debe estar directamente en la nota final")
    for campo, valor in (
        ("La NP mínima", regla.np_minima),
        ("El mínimo por componente", regla.minimo_componentes),
    ):
        try:
            validar_nota(valor)
        except NotaFueraDeRango:
            error(
                regla.examen,
                f"{campo} de la eximición ({formatear(valor)}) debe estar entre 1,0 y 7,0",
            )
