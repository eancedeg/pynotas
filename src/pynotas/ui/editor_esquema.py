"""Lógica del editor de esquema (sin widgets), usada por la pestaña Esquema.

Cada operación modifica el árbol o las reglas y lo guarda de inmediato en la
copia de trabajo (``notas.db`` solo cambia al Guardar). Tras guardar, las
evaluaciones nuevas reciben su clave definitiva (``e<id>``); por eso las
operaciones devuelven la clave del nodo que debe quedar seleccionado.

Reglas que el editor mantiene solo:
- Si se quita una evaluación, se quitan las reglas que la usaban.
- Los componentes de la eximición son siempre todos los hijos de la nota
  final salvo el examen (Solemnes, Laboratorio, Proyecto…).
"""

import sqlite3
from decimal import Decimal

from pynotas.db.repos import cursos, plantillas
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.dominio.decimales import formatear, leer_decimal
from pynotas.dominio.esquema import (
    AGRUPACION_POR_DEFECTO,
    Esquema,
    EsquemaInvalido,
    Modo,
    Nodo,
    Problema,
    Redondeo,
    TipoNodo,
    nota,
    promedio,
)
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS, PlantillaIncluida
from pynotas.dominio.reglas import (
    MINIMO_COMPONENTES_POR_DEFECTO,
    NP_MINIMA_POR_DEFECTO,
    PUNTOS_MAXIMO_POR_DEFECTO,
    Eximicion,
    NotaRequerida,
    PuntosExtra,
    Recuperativa,
    Regla,
    validar_reglas,
)
from pynotas.servicios import cursos as servicio

CIEN = Decimal(100)


class EditorEsquema:
    def __init__(self, con: sqlite3.Connection, curso_id: int):
        self.con = con
        self.curso_id = curso_id
        self.esquema, self.reglas = servicio.obtener_esquema(con, curso_id)

    # --- consulta ---

    def nodo(self, clave: str) -> Nodo:
        return self.esquema.buscar(clave)

    def padre(self, clave: str) -> Nodo | None:
        return self.esquema.padre_de(clave)

    def problemas(self) -> list[Problema]:
        return self.esquema.validar() + validar_reglas(self.esquema, self.reglas)

    def agrupaciones(self) -> list[str]:
        filas = self.con.execute(
            "SELECT nombre FROM agrupacion WHERE curso_id = ? ORDER BY id", (self.curso_id,)
        ).fetchall()
        nombres = [f["nombre"] for f in filas]
        return nombres or [AGRUPACION_POR_DEFECTO]

    def notas_en(self, clave: str) -> int:
        """Notas ingresadas en esta evaluación y todo lo que contiene."""
        ids = [id_de_clave(n.clave) for n in Esquema(self.nodo(clave)).nodos()]
        ids = [i for i in ids if i is not None]
        if not ids:
            return 0
        marcas = ", ".join("?" for _ in ids)
        individuales = self.con.execute(
            f"SELECT count(*) FROM nota WHERE evaluacion_id IN ({marcas})", ids
        ).fetchone()[0]
        grupales = self.con.execute(
            f"SELECT count(*) FROM nota_grupo WHERE evaluacion_id IN ({marcas})", ids
        ).fetchone()[0]
        return individuales + grupales

    def notas_del_curso(self) -> int:
        return cursos.resumen_para_eliminar(self.con, self.curso_id).notas

    def es_recuperativa(self, clave: str) -> bool:
        return any(isinstance(r, Recuperativa) and r.recuperativa == clave for r in self.reglas)

    def puede_ser_recuperativa(self, clave: str) -> bool:
        padre = self.padre(clave)
        return (
            self.nodo(clave).es_hoja
            and padre is not None
            and padre.tipo is TipoNodo.PROMEDIO
            and padre is not self.esquema.raiz
        )

    def puntos_extra(self, clave: str) -> PuntosExtra | None:
        """La regla de puntos extra cuya nota es ``clave``, si la hay."""
        return next(
            (r for r in self.reglas if isinstance(r, PuntosExtra) and r.puntos == clave), None
        )

    def es_puntos_extra(self, clave: str) -> bool:
        return self.puntos_extra(clave) is not None

    def recuperativa_del_nodo(self, clave_nodo: str) -> str | None:
        for r in self.reglas:
            if isinstance(r, Recuperativa) and r.nodo == clave_nodo:
                return r.recuperativa
        return None

    @property
    def eximicion(self) -> Eximicion | None:
        return next((r for r in self.reglas if isinstance(r, Eximicion)), None)

    @property
    def nota_requerida(self) -> NotaRequerida | None:
        return next((r for r in self.reglas if isinstance(r, NotaRequerida)), None)

    @property
    def examen(self) -> str | None:
        regla = self.eximicion or self.nota_requerida
        return None if regla is None else regla.examen

    def candidatos_a_examen(self) -> list[Nodo]:
        return [h for h in self.esquema.raiz.hijos if h.es_hoja]

    # --- guardar ---

    def _ruta(self, clave: str) -> tuple[int, ...]:
        ruta: list[int] = []
        nodo = self.nodo(clave)
        while (padre := self.padre(nodo.clave)) is not None:
            ruta.insert(0, padre.hijos.index(nodo))
            nodo = padre
        return tuple(ruta)

    def _en_ruta(self, ruta: tuple[int, ...]) -> Nodo:
        nodo = self.esquema.raiz
        for i in ruta:
            nodo = nodo.hijos[i]
        return nodo

    def _reglas_vigentes(self) -> list[Regla]:
        claves = {n.clave for n in self.esquema.nodos()}
        vigentes: list[Regla] = []
        for regla in self.reglas:
            if not all(c in claves for c in regla.claves() if not _es_componente(regla, c)):
                continue
            if isinstance(regla, Eximicion):
                componentes = tuple(
                    h.clave for h in self.esquema.raiz.hijos if h.clave != regla.examen
                )
                regla = Eximicion(
                    regla.examen,
                    componentes,
                    regla.np_minima,
                    regla.minimo_componentes,
                    regla.activa,
                )
            vigentes.append(regla)
        return vigentes

    def _guardar(self, seleccion: str | None) -> str | None:
        ruta = None if seleccion is None else self._ruta(seleccion)
        self.esquema, self.reglas = servicio.guardar_esquema(
            self.con, self.curso_id, self.esquema, self._reglas_vigentes()
        )
        return None if ruta is None else self._en_ruta(ruta).clave

    # --- estructura ---

    def _destino(self, clave_seleccionada: str | None) -> Nodo:
        """Dónde se agrega: dentro del nodo seleccionado o, si es una nota, junto a ella."""
        if clave_seleccionada is None:
            return self.esquema.raiz
        nodo = self.nodo(clave_seleccionada)
        return nodo if not nodo.es_hoja else self.padre(clave_seleccionada) or self.esquema.raiz

    def _peso_sugerido(self, padre: Nodo) -> Decimal | None:
        if padre.tipo is not TipoNodo.PONDERACION:
            return None
        restante = CIEN - sum((h.peso or 0 for h in padre.hijos), Decimal(0))
        return restante if restante > 0 else None

    def agregar_nota(self, clave_seleccionada: str | None, nombre: str = "Nueva evaluación") -> str:
        padre = self._destino(clave_seleccionada)
        nuevo = self.esquema.agregar(padre.clave, nota(nombre, self._peso_sugerido(padre)))
        return self._guardar(nuevo.clave)

    def agregar_grupo(self, clave_seleccionada: str | None, nombre: str = "Nuevo grupo") -> str:
        padre = self._destino(clave_seleccionada)
        nuevo = self.esquema.agregar(padre.clave, promedio(nombre, [], self._peso_sugerido(padre)))
        return self._guardar(nuevo.clave)

    def quitar(self, clave: str) -> str | None:
        padre = self.padre(clave)
        self.esquema.quitar(clave)
        return self._guardar(padre.clave if padre else None)

    def desplazar(self, clave: str, paso: int) -> str:
        padre = self.padre(clave)
        if padre is None:
            return clave
        i = padre.hijos.index(self.nodo(clave))
        j = max(0, min(len(padre.hijos) - 1, i + paso))
        if i != j:
            self.esquema.mover(clave, padre.clave, j)
        return self._guardar(clave)

    def mover(self, clave: str, clave_destino: str) -> str:
        nodo, destino = self.nodo(clave), self.nodo(clave_destino)
        peso = self._peso_sugerido(destino) if nodo.peso is None else nodo.peso
        self.esquema.mover(clave, clave_destino)
        nodo.peso = peso if destino.tipo is TipoNodo.PONDERACION else None
        return self._guardar(clave)

    def destinos_para_mover(self, clave: str) -> list[Nodo]:
        """Nodos internos donde se puede mover (no dentro de sí mismo ni a su padre actual)."""
        propios = {n.clave for n in Esquema(self.nodo(clave)).nodos()}
        padre = self.padre(clave)
        return [
            n
            for n in self.esquema.nodos()
            if not n.es_hoja and n.clave not in propios and n is not padre
        ]

    # --- propiedades del nodo ---

    def renombrar(self, clave: str, nombre: str) -> str:
        nombre = " ".join(nombre.split())
        if not nombre:
            raise EsquemaInvalido("La evaluación necesita un nombre")
        self.nodo(clave).nombre = nombre
        return self._guardar(clave)

    def cambiar_tipo(self, clave: str, tipo: TipoNodo) -> str:
        nodo = self.nodo(clave)
        if tipo is TipoNodo.NOTA and nodo.hijos:
            raise EsquemaInvalido(
                f"«{nodo.nombre}» tiene evaluaciones dentro: quítalas antes de convertirla en nota"
            )
        if nodo is self.esquema.raiz and tipo is TipoNodo.NOTA:
            raise EsquemaInvalido("La nota final no puede ser una nota simple")
        nodo.tipo = tipo
        nodo.redondeo = Redondeo.AL_INGRESAR if tipo is TipoNodo.NOTA else Redondeo.AL_RESULTADO
        if tipo is TipoNodo.PONDERACION:
            # Al pasar a ponderación, reparte en partes iguales lo que no tenga peso.
            sin_peso = [h for h in nodo.hijos if h.peso is None]
            if sin_peso and len(sin_peso) == len(nodo.hijos):
                parte = (CIEN / len(sin_peso)).quantize(Decimal("0.01"))
                for h in sin_peso:
                    h.peso = parte
        return self._guardar(clave)

    def cambiar_peso(self, clave: str, peso: Decimal | None) -> str:
        self.nodo(clave).peso = peso
        return self._guardar(clave)

    def cambiar_modo(self, clave: str, modo: Modo, agrupacion: str | None = None) -> str:
        if modo is Modo.GRUPAL:
            self.esquema.marcar_grupal(clave, agrupacion or AGRUPACION_POR_DEFECTO)
            if self.es_recuperativa(clave):
                self.marcar_recuperativa(clave, False, guardar=False)
        else:
            self.esquema.marcar_individual(clave)
        return self._guardar(clave)

    def cambiar_redondeo(self, clave: str, redondeo: Redondeo, decimales: int) -> str:
        nodo = self.nodo(clave)
        nodo.redondeo = redondeo
        nodo.decimales = decimales
        return self._guardar(clave)

    # --- reglas ---

    def marcar_recuperativa(self, clave: str, activa: bool, *, guardar: bool = True) -> str:
        padre = self.padre(clave)
        self.reglas = [
            r
            for r in self.reglas
            if not (isinstance(r, Recuperativa) and padre is not None and r.nodo == padre.clave)
        ]
        if activa:
            self.reglas = [
                r for r in self.reglas if not (isinstance(r, PuntosExtra) and r.puntos == clave)
            ]
            if not self.puede_ser_recuperativa(clave):
                raise EsquemaInvalido(
                    "Solo una nota dentro de un promedio simple puede ser recuperativa"
                )
            if self.nodo(clave).modo is Modo.GRUPAL:
                raise EsquemaInvalido("La recuperativa debe ser individual")
            self.reglas.append(Recuperativa(padre.clave, clave))
        return self._guardar(clave) if guardar else clave

    def marcar_puntos_extra(
        self, clave: str, activa: bool, maximo: Decimal = PUNTOS_MAXIMO_POR_DEFECTO
    ) -> str:
        """Marca (o desmarca) una nota de un promedio como puntos extra que se suman a él."""
        padre = self.padre(clave)
        self.reglas = [
            r for r in self.reglas
            if not (isinstance(r, PuntosExtra) and (r.puntos == clave or
                    (padre is not None and r.nodo == padre.clave)))
        ]  # fmt: skip
        if activa:
            if not self.puede_ser_recuperativa(clave):
                raise EsquemaInvalido(
                    "Solo una nota dentro de un promedio simple puede ser de puntos extra"
                )
            if not Decimal(0) < maximo <= Decimal("6.0"):
                raise EsquemaInvalido("El máximo de puntos extra debe ser mayor que 0")
            mayores = self._notas_mayores_que(clave, maximo)
            if mayores:
                raise EsquemaInvalido(
                    f"«{self.nodo(clave).nombre}» ya tiene {mayores} notas sobre "
                    f"{formatear(maximo)}: bórralas o corrígelas antes"
                )
            self.reglas = [
                r for r in self.reglas
                if not (isinstance(r, Recuperativa) and r.recuperativa == clave)
            ]  # fmt: skip
            self.reglas.append(PuntosExtra(padre.clave, clave, maximo))
        return self._guardar(clave)

    def _notas_mayores_que(self, clave: str, maximo: Decimal) -> int:
        evaluacion_id = id_de_clave(clave)
        if evaluacion_id is None:
            return 0
        valores = [
            f[0]
            for tabla in ("nota", "nota_grupo")
            for f in self.con.execute(
                f"SELECT valor FROM {tabla} WHERE evaluacion_id = ?", (evaluacion_id,)
            )
        ]
        return sum(1 for v in valores if leer_decimal(v) > maximo)

    def configurar_examen(
        self,
        examen: str | None,
        *,
        eximicion: bool,
        nota_requerida: bool,
        np_minima: Decimal = NP_MINIMA_POR_DEFECTO,
        minimo_componentes: Decimal = MINIMO_COMPONENTES_POR_DEFECTO,
    ) -> None:
        self.reglas = [r for r in self.reglas if isinstance(r, Recuperativa | PuntosExtra)]
        if examen is not None:
            if eximicion:
                self.reglas.append(Eximicion(examen, (), np_minima, minimo_componentes))
            if nota_requerida:
                self.reglas.append(NotaRequerida(examen))
        self._guardar(None)

    # --- plantillas y copias ---

    def aplicar_plantilla(self, plantilla_id: int) -> None:
        self.esquema, self.reglas = servicio.aplicar_plantilla(
            self.con, plantilla_id, self.curso_id
        )

    def aplicar_incluida(self, plantilla: PlantillaIncluida) -> None:
        self.esquema, self.reglas = servicio.aplicar_esquema(
            self.con, self.curso_id, *plantilla.crear()
        )

    def plantillas_disponibles(self) -> list[tuple[str, int | PlantillaIncluida]]:
        """Las guardadas por el usuario y las que trae la aplicación (si no las tapa una propia)."""
        propias = self.plantillas()
        nombres = {p.nombre.casefold() for p in propias}
        opciones: list[tuple[str, int | PlantillaIncluida]] = [(p.nombre, p.id) for p in propias]
        opciones += [
            (f"{p.nombre} (incluida)", p)
            for p in PLANTILLAS_INCLUIDAS
            if p.nombre.casefold() not in nombres
        ]
        return opciones

    def aplicar(self, opcion: int | PlantillaIncluida) -> None:
        if isinstance(opcion, PlantillaIncluida):
            self.aplicar_incluida(opcion)
        else:
            self.aplicar_plantilla(opcion)

    def copiar_de(self, otro_curso_id: int) -> None:
        self.esquema, self.reglas = servicio.copiar_esquema_de(
            self.con, otro_curso_id, self.curso_id
        )

    def guardar_como_plantilla(self, nombre: str, *, sobrescribir: bool = False) -> int:
        return servicio.guardar_como_plantilla(
            self.con, self.curso_id, nombre, sobrescribir=sobrescribir
        )

    def nombre_de_plantilla_sugerido(self) -> str:
        """La plantilla propia con el nombre de la asignatura o, si no hay, la asignatura."""
        asignatura = cursos.obtener_curso(self.con, self.curso_id).asignatura
        for p in self.plantillas():
            if p.nombre.casefold() == asignatura.casefold():
                return p.nombre
        return asignatura

    def plantillas(self) -> list[plantillas.ResumenPlantilla]:
        return plantillas.listar_plantillas(self.con)

    def otros_cursos(self) -> list[cursos.Curso]:
        return [c for c in cursos.listar_cursos(self.con) if c.id != self.curso_id]


def _es_componente(regla: Regla, clave: str) -> bool:
    """Los componentes de la eximición se recalculan: no deciden si la regla sigue vigente."""
    return isinstance(regla, Eximicion) and clave in regla.componentes and clave != regla.examen
