"""Árbol de evaluación de un curso (Python puro: sin Qt ni SQLite).

Las hojas son notas que se ingresan; cada nodo interno combina a sus hijos
con un promedio simple o con una ponderación (pesos en %, que deberían sumar
100). Cada nodo declara cuándo redondea y si es individual o grupal.

Cada nodo tiene una ``clave`` estable dentro del árbol: con ella lo
referencian las reglas y las plantillas, independiente de los ids de la base.

Reglas de modo grupal: un nodo grupal necesita una agrupación (por nombre,
por ejemplo «Grupos»); si es interno, todos sus descendientes son grupales con
la misma agrupación. Un nodo individual puede tener hijos grupales (en Química,
cada laboratorio tiene un control individual y un informe grupal).
"""

import copy
import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum

from pynotas.dominio.decimales import a_texto_db, formatear, leer_decimal

VERSION_JSON = 1
CIEN = Decimal(100)
AGRUPACION_POR_DEFECTO = "Grupos"


class TipoNodo(Enum):
    NOTA = "nota"
    PROMEDIO = "promedio"
    PONDERACION = "ponderacion"


class Modo(Enum):
    INDIVIDUAL = "individual"
    GRUPAL = "grupal"


class Redondeo(Enum):
    AL_INGRESAR = "al_ingresar"  # solo notas: la nota ingresada se usa redondeada
    AL_RESULTADO = "al_resultado"  # solo nodos internos: se redondea el resultado
    NUNCA = "nunca"


class Gravedad(Enum):
    ERROR = "error"  # el esquema no se puede usar para calcular
    AVISO = "aviso"  # se puede guardar, pero conviene revisarlo


class EsquemaInvalido(ValueError):
    """El JSON o la operación no producen un árbol válido."""


def nueva_clave() -> str:
    # Empieza con «n» para no confundirse nunca con las claves de la base («e<id>»).
    return "n" + uuid.uuid4().hex[:10]


def _redondeo_por_defecto(tipo: TipoNodo) -> Redondeo:
    return Redondeo.AL_INGRESAR if tipo is TipoNodo.NOTA else Redondeo.AL_RESULTADO


@dataclass(eq=False)
class Nodo:
    nombre: str
    tipo: TipoNodo
    peso: Decimal | None = None  # % dentro del padre, si el padre es una ponderación
    modo: Modo = Modo.INDIVIDUAL
    agrupacion: str | None = None
    redondeo: Redondeo | None = None  # None → el que corresponde al tipo
    decimales: int = 1
    hijos: list["Nodo"] = field(default_factory=list)
    clave: str = field(default_factory=nueva_clave)

    def __post_init__(self) -> None:
        if self.redondeo is None:
            self.redondeo = _redondeo_por_defecto(self.tipo)
        if self.peso is not None:
            self.peso = leer_decimal(self.peso)

    @property
    def es_hoja(self) -> bool:
        return self.tipo is TipoNodo.NOTA


# --- constructores cómodos (plantillas y pruebas) ------------------------------


def nota(nombre: str, peso: str | int | Decimal | None = None, **opciones) -> Nodo:
    return Nodo(nombre, TipoNodo.NOTA, peso=peso, **opciones)


def promedio(
    nombre: str, hijos: list[Nodo], peso: str | int | Decimal | None = None, **opciones
) -> Nodo:
    return Nodo(nombre, TipoNodo.PROMEDIO, peso=peso, hijos=hijos, **opciones)


def ponderacion(
    nombre: str, hijos: list[Nodo], peso: str | int | Decimal | None = None, **opciones
) -> Nodo:
    return Nodo(nombre, TipoNodo.PONDERACION, peso=peso, hijos=hijos, **opciones)


def grupal(nodo: Nodo, agrupacion: str = AGRUPACION_POR_DEFECTO) -> Nodo:
    """Marca un nodo y todos sus descendientes como grupales."""
    for n in _descendientes_incluido(nodo):
        n.modo = Modo.GRUPAL
        n.agrupacion = agrupacion
    return nodo


def _descendientes_incluido(nodo: Nodo) -> Iterator[Nodo]:
    yield nodo
    for hijo in nodo.hijos:
        yield from _descendientes_incluido(hijo)


# --- validación ------------------------------------------------------------------


@dataclass(frozen=True)
class Problema:
    gravedad: Gravedad
    clave: str
    mensaje: str


@dataclass(frozen=True)
class Ubicacion:
    nodo: Nodo
    padre: Nodo | None
    profundidad: int


class Esquema:
    def __init__(self, raiz: Nodo):
        self.raiz = raiz

    @classmethod
    def vacio(cls) -> "Esquema":
        """Esquema inicial de un curso nuevo: solo la raíz «Nota final»."""
        return cls(ponderacion("Nota final", []))

    # --- recorrido ---

    def recorrer(self) -> Iterator[Ubicacion]:
        """Todos los nodos en preorden (padre antes que sus hijos, hijos en orden)."""
        pendientes = [Ubicacion(self.raiz, None, 0)]
        while pendientes:
            actual = pendientes.pop()
            yield actual
            pendientes.extend(
                Ubicacion(h, actual.nodo, actual.profundidad + 1)
                for h in reversed(actual.nodo.hijos)
            )

    def nodos(self) -> list[Nodo]:
        return [u.nodo for u in self.recorrer()]

    def hojas(self) -> list[Nodo]:
        return [n for n in self.nodos() if n.es_hoja]

    def buscar(self, clave: str) -> Nodo:
        for n in self.nodos():
            if n.clave == clave:
                return n
        raise KeyError(f"No hay una evaluación con clave {clave}")

    def padre_de(self, clave: str) -> Nodo | None:
        for u in self.recorrer():
            if u.nodo.clave == clave:
                return u.padre
        raise KeyError(f"No hay una evaluación con clave {clave}")

    def agrupaciones_usadas(self) -> set[str]:
        return {n.agrupacion for n in self.nodos() if n.agrupacion}

    # --- edición ---

    def agregar(self, clave_padre: str, nodo: Nodo, posicion: int | None = None) -> Nodo:
        padre = self.buscar(clave_padre)
        if padre.es_hoja:
            raise EsquemaInvalido(f"«{padre.nombre}» es una nota: no puede tener evaluaciones")
        claves = {n.clave for n in self.nodos()}
        if any(n.clave in claves for n in _descendientes_incluido(nodo)):
            raise EsquemaInvalido("La evaluación ya está en el esquema")
        if padre.modo is Modo.GRUPAL:
            grupal(nodo, padre.agrupacion)
        padre.hijos.insert(len(padre.hijos) if posicion is None else posicion, nodo)
        return nodo

    def quitar(self, clave: str) -> Nodo:
        padre = self.padre_de(clave)
        if padre is None:
            raise EsquemaInvalido("No se puede quitar la raíz del esquema")
        nodo = self.buscar(clave)
        padre.hijos.remove(nodo)
        return nodo

    def mover(self, clave: str, clave_nuevo_padre: str, posicion: int | None = None) -> None:
        nodo = self.buscar(clave)
        if any(n.clave == clave_nuevo_padre for n in _descendientes_incluido(nodo)):
            raise EsquemaInvalido("No se puede mover una evaluación dentro de sí misma")
        nuevo_padre = self.buscar(clave_nuevo_padre)
        if nuevo_padre.es_hoja:
            raise EsquemaInvalido(
                f"«{nuevo_padre.nombre}» es una nota: no puede tener evaluaciones"
            )
        self.quitar(clave)
        if nuevo_padre.modo is Modo.GRUPAL:
            grupal(nodo, nuevo_padre.agrupacion)
        nuevo_padre.hijos.insert(len(nuevo_padre.hijos) if posicion is None else posicion, nodo)

    def marcar_grupal(self, clave: str, agrupacion: str = AGRUPACION_POR_DEFECTO) -> None:
        grupal(self.buscar(clave), agrupacion)

    def marcar_individual(self, clave: str) -> None:
        """Marca solo este nodo como individual; sus hijos conservan su modo."""
        padre = self.padre_de(clave)
        if padre is not None and padre.modo is Modo.GRUPAL:
            raise EsquemaInvalido(
                f"«{padre.nombre}» es grupal: todas sus evaluaciones son grupales"
            )
        nodo = self.buscar(clave)
        nodo.modo = Modo.INDIVIDUAL
        nodo.agrupacion = None

    def copiar(self) -> "Esquema":
        return Esquema(copy.deepcopy(self.raiz))

    def recodificar(self) -> tuple["Esquema", dict[str, str]]:
        """Copia con claves nuevas, y el mapa clave vieja → nueva (para remapear reglas).

        Se usa al copiar un esquema a otro curso o guardarlo como plantilla.
        """
        copia = self.copiar()
        mapa: dict[str, str] = {}
        for n in copia.nodos():
            mapa[n.clave] = n.clave = nueva_clave()
        return copia, mapa

    # --- validación ---

    def validar(self) -> list[Problema]:
        problemas: list[Problema] = []

        def error(n: Nodo, mensaje: str) -> None:
            problemas.append(Problema(Gravedad.ERROR, n.clave, mensaje))

        def aviso(n: Nodo, mensaje: str) -> None:
            problemas.append(Problema(Gravedad.AVISO, n.clave, mensaje))

        vistas: set[str] = set()
        for u in self.recorrer():
            n, padre = u.nodo, u.padre
            nombre = n.nombre.strip() or "(sin nombre)"

            if n.clave in vistas:
                error(n, f"Clave repetida en el esquema: {n.clave}")
            vistas.add(n.clave)
            if not n.nombre.strip():
                error(n, "Hay una evaluación sin nombre")

            # Tipo e hijos
            if n.es_hoja and n.hijos:
                error(n, f"«{nombre}» es una nota y no puede tener evaluaciones dentro")
            if not n.es_hoja and not n.hijos:
                aviso(n, f"«{nombre}» todavía no tiene evaluaciones")

            # Redondeo
            permitidos = (
                {Redondeo.AL_INGRESAR, Redondeo.NUNCA}
                if n.es_hoja
                else {Redondeo.AL_RESULTADO, Redondeo.NUNCA}
            )
            if n.redondeo not in permitidos:
                error(n, f"«{nombre}»: redondeo «{n.redondeo.value}» no corresponde a su tipo")
            if not 0 <= n.decimales <= 4:
                error(n, f"«{nombre}»: los decimales deben estar entre 0 y 4")

            # Pesos
            if padre is None:
                if n.peso is not None:
                    error(n, f"«{nombre}» es la nota final y no lleva peso")
            elif padre.tipo is TipoNodo.PONDERACION:
                if n.peso is None:
                    error(n, f"«{nombre}» necesita un peso dentro de «{padre.nombre}»")
                elif not 0 < n.peso <= CIEN:
                    error(n, f"«{nombre}»: el peso debe estar entre 0 % y 100 %")
            elif n.peso is not None:
                aviso(n, f"«{nombre}» tiene peso, pero «{padre.nombre}» es un promedio simple")

            if n.tipo is TipoNodo.PONDERACION and n.hijos:
                pesos = [h.peso for h in n.hijos if h.peso is not None]
                if len(pesos) == len(n.hijos) and sum(pesos) != CIEN:
                    aviso(
                        n,
                        f"Los pesos dentro de «{nombre}» suman {formatear(sum(pesos))} %, no 100 %",
                    )

            # Hermanos con el mismo nombre
            nombres = [h.nombre.strip().casefold() for h in n.hijos]
            for repetido in {x for x in nombres if x and nombres.count(x) > 1}:
                aviso(n, f"Dentro de «{nombre}» hay dos evaluaciones llamadas «{repetido}»")

            # Modo
            if n.modo is Modo.GRUPAL and not n.agrupacion:
                error(n, f"«{nombre}» es grupal pero no tiene agrupación")
            if n.modo is Modo.INDIVIDUAL and n.agrupacion:
                error(n, f"«{nombre}» es individual pero tiene agrupación")
            if (
                padre is not None
                and padre.modo is Modo.GRUPAL
                and (n.modo is not Modo.GRUPAL or n.agrupacion != padre.agrupacion)
            ):
                error(
                    n, f"«{nombre}» debe ser grupal como «{padre.nombre}», con la misma agrupación"
                )

        return problemas

    def errores(self) -> list[Problema]:
        return [p for p in self.validar() if p.gravedad is Gravedad.ERROR]

    @property
    def es_valido(self) -> bool:
        return not self.errores()

    # --- JSON ---

    def a_dict(self) -> dict:
        return {"version": VERSION_JSON, "raiz": _nodo_a_dict(self.raiz)}

    @classmethod
    def desde_dict(cls, datos: dict) -> "Esquema":
        try:
            if datos["version"] != VERSION_JSON:
                raise EsquemaInvalido(f"Versión de esquema no soportada: {datos['version']}")
            return cls(_nodo_desde_dict(datos["raiz"]))
        except (KeyError, TypeError, ValueError) as error:
            if isinstance(error, EsquemaInvalido):
                raise
            raise EsquemaInvalido(f"El esquema guardado está dañado: {error}") from error

    def a_json(self) -> str:
        return json.dumps(self.a_dict(), ensure_ascii=False)

    @classmethod
    def desde_json(cls, texto: str) -> "Esquema":
        try:
            datos = json.loads(texto)
        except ValueError as error:
            raise EsquemaInvalido(f"El esquema guardado no es JSON válido: {error}") from error
        return cls.desde_dict(datos)


def _nodo_a_dict(n: Nodo) -> dict:
    return {
        "clave": n.clave,
        "nombre": n.nombre,
        "tipo": n.tipo.value,
        "peso": None if n.peso is None else a_texto_db(n.peso),
        "modo": n.modo.value,
        "agrupacion": n.agrupacion,
        "redondeo": n.redondeo.value,
        "decimales": n.decimales,
        "hijos": [_nodo_a_dict(h) for h in n.hijos],
    }


def _nodo_desde_dict(d: dict) -> Nodo:
    decimales = d["decimales"]
    if isinstance(decimales, bool) or not isinstance(decimales, int):
        raise EsquemaInvalido("«decimales» debe ser un entero")
    if d["peso"] is not None and not isinstance(d["peso"], str):
        raise EsquemaInvalido("«peso» debe guardarse como texto decimal")
    return Nodo(
        clave=str(d["clave"]),
        nombre=str(d["nombre"]),
        tipo=TipoNodo(d["tipo"]),
        peso=d["peso"],
        modo=Modo(d["modo"]),
        agrupacion=d["agrupacion"],
        redondeo=Redondeo(d["redondeo"]),
        decimales=decimales,
        hijos=[_nodo_desde_dict(h) for h in d["hijos"]],
    )
