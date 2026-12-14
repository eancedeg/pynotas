"""Excel del curso: todas sus pestañas en un archivo, como respaldo para el profesor.

Hojas: Estudiantes, Grupos, Notas y Resumen. A diferencia de la publicación,
lleva nombres e incluye a los retirados (en gris, marcados como tales): no se
entrega a los estudiantes. Las notas van como números (Excel las muestra con
la coma de su configuración): las ingresadas con dos decimales y los
resultados con uno (dos si el esquema no los redondea).
"""

import sqlite3
from decimal import Decimal
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from pynotas.db.repos import cursos, grupos
from pynotas.db.repos.estudiantes import Estudiante, listar_estudiantes
from pynotas.dominio.decimales import redondear
from pynotas.dominio.rut import formatear as formatear_rut
from pynotas.exportacion.listado_grupos import COLOR_ENCABEZADO, color_de
from pynotas.servicios import grupos as servicio_grupos
from pynotas.servicios import publicacion as pub
from pynotas.servicios.notas import CalculoCurso, FilaCurso, Fuente, calcular_curso

APROBADO = "A8DCB0"
REPROBADO = "F4A6A6"
SUPUESTA = "FFE69C"  # resultado calculado con notas faltantes (1,0)
RESULTADO = "EEF1F4"
GRIS = "8A8A8A"

_LINEA = Side(style="thin", color="B0B0B0")
_BORDE = Border(left=_LINEA, right=_LINEA, top=_LINEA, bottom=_LINEA)
_ENCABEZADO = PatternFill("solid", fgColor=COLOR_ENCABEZADO.lstrip("#"))
_CENTRO = Alignment(horizontal="center", vertical="center")
_FILA_TITULOS = 3


def _fuente(**opciones) -> Font:
    """Calibri 11 explícita: sin nombre, LibreOffice usa otra fuente para las celdas con estilo."""
    return Font(name="Calibri", size=11, **opciones)


def _relleno(color: str) -> PatternFill:
    return PatternFill("solid", fgColor=color)


def _formato_resultado(valor: Decimal) -> str:
    return "0.0" if redondear(valor, 1) == valor else "0.00"


class _Hoja:
    """Ayuda a escribir una hoja: título, encabezados y filas con estilo."""

    def __init__(self, libro: Workbook, nombre: str, titulo: str, encabezados: list[str]):
        self.hoja = libro.create_sheet(nombre)
        self.hoja["A1"] = titulo
        self.hoja["A1"].font = Font(name="Calibri", bold=True, size=13)
        self.fila = _FILA_TITULOS
        self.encabezados = encabezados
        for c, texto in enumerate(encabezados, start=1):
            celda = self.hoja.cell(self.fila, c, texto)
            celda.font, celda.fill, celda.border = _fuente(bold=True), _ENCABEZADO, _BORDE
            celda.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        self.hoja.freeze_panes = self.hoja.cell(self.fila + 1, 1)

    def agregar(self, valores: list, retirado: bool = False):
        self.fila += 1
        celdas = []
        for c, valor in enumerate(valores, start=1):
            celda = self.hoja.cell(self.fila, c, valor)
            celda.border = _BORDE
            if retirado:
                celda.font = _fuente(italic=True, color=GRIS)
            celdas.append(celda)
        return celdas

    def anchos(self, anchos: dict[int, float], por_defecto: float = 9) -> None:
        for c in range(1, len(self.encabezados) + 1):
            self.hoja.column_dimensions[get_column_letter(c)].width = anchos.get(c, por_defecto)


def _estado(e: Estudiante) -> str:
    return "Activo" if e.activo else "Retirado"


# --- hojas ---------------------------------------------------------------------


def _hoja_estudiantes(libro, titulo: str, estudiantes: list[Estudiante]) -> None:
    h = _Hoja(libro, "Estudiantes", titulo, ["N°", "Apellidos", "Nombres", "RUT", "Estado"])
    for n, e in enumerate(estudiantes, start=1):
        h.agregar([n, e.apellidos, e.nombres, formatear_rut(e.rut), _estado(e)], not e.activo)
    h.anchos({1: 5, 2: 28, 3: 28, 4: 14, 5: 10})


def _hoja_grupos(libro, con, curso_id: int, titulo: str) -> None:
    agrupaciones = grupos.listar_agrupaciones(con, curso_id)
    varias = len(agrupaciones) > 1
    encabezados = ["Grupo", "Apellidos", "Nombres", "RUT", "Estado"]
    if varias:
        encabezados.insert(0, "Agrupación")
    h = _Hoja(libro, "Grupos", titulo, encabezados)
    for agr in agrupaciones:
        prefijo = [agr.nombre] if varias else []
        con_integrantes = [
            g for g in servicio_grupos.grupos_de(con, curso_id, agr.id) if g.integrantes
        ]
        for i, g in enumerate(con_integrantes):
            for e in g.integrantes:
                celdas = h.agregar(
                    [*prefijo, _grupo(g.grupo), e.apellidos, e.nombres,
                     formatear_rut(e.rut), _estado(e)],
                    not e.activo,
                )  # fmt: skip
                celdas[len(prefijo)].alignment = _CENTRO
                for celda in celdas:
                    celda.fill = _relleno(color_de(i).lstrip("#"))
        for e in servicio_grupos.sin_grupo(con, curso_id, agr.id):
            h.agregar([*prefijo, "Sin grupo", e.apellidos, e.nombres, formatear_rut(e.rut),
                       _estado(e)])  # fmt: skip
    base = 2 if varias else 1
    h.anchos({1: 16 if varias else 10, base: 10, base + 1: 28, base + 2: 28, base + 3: 14})


def _grupo(g: grupos.Grupo) -> int | str:
    return g.numero if not g.nombre else f"{g.numero} · {g.nombre}"


def _color_nota(valor: Decimal, aprobacion: Decimal) -> str:
    return APROBADO if redondear(valor, 1) >= aprobacion else REPROBADO


def _escribir_valor(
    celda, fila: FilaCurso, col: pub.Columna, examen: str | None, aprobacion: Decimal,
    puntos: set[str] = frozenset(),
) -> None:  # fmt: skip
    """Pone el valor de una columna (nota, resultado, NP, eximido, requerida o final)."""
    r = fila.resultado
    activo = fila.estudiante.activo
    celda.alignment = _CENTRO

    def numero(valor: Decimal | None, formato: str, faltantes=(), resultado=False) -> None:
        if valor is None:
            return
        celda.value = valor
        celda.number_format = formato
        if not activo:
            return
        if faltantes:
            celda.fill = _relleno(SUPUESTA)
        else:
            celda.fill = _relleno(_color_nota(valor, aprobacion))
        if resultado:
            celda.font = _fuente(bold=True)

    if col.nodo is not None and col.es_hoja:
        c = fila.celdas[col.clave]
        if col.clave in puntos:  # puntos extra: no son nota, sin colores
            if c.valor is not None:
                celda.value, celda.number_format = c.valor, "0.0"
            return
        if c.fuente is Fuente.SIN_GRUPO:
            celda.value = "sin grupo"
        elif r is not None and r.eximido and col.clave == examen:
            celda.value = c.valor
            if c.valor is not None:
                celda.number_format = "0.00"
                celda.font = _fuente(italic=True, color=GRIS)  # no se considera
        else:
            numero(c.valor, "0.00")
        return
    if r is None:
        return
    if col.nodo is not None:
        res = r.calculo[col.clave]
        numero(res.valor, _formato_resultado(res.valor), res.faltantes, resultado=True)
        return
    faltantes_np = tuple(
        f for h in r.calculo.esquema.raiz.hijos if h.clave != examen
        for f in r.calculo[h.clave].faltantes
    )  # fmt: skip
    if col.clave == pub.NP:
        numero(r.np, _formato_resultado(r.np), faltantes_np, resultado=True)
    elif col.clave == pub.EXIMIDO:
        celda.value = "Sí" if r.eximido else "No"
    elif col.clave == pub.REQUERIDA:
        q = r.requerida
        if r.eximido:
            celda.value = "Eximido"
        elif q is not None:
            if q.imposible:
                celda.value = "Imposible"
            else:
                celda.value, celda.number_format = q.valor, "0.0"
    else:  # FINAL
        numero(r.final, _formato_resultado(r.final), r.faltantes, resultado=True)


def _hoja_notas(
    libro, nombre: str, titulo: str, calculo: CalculoCurso, columnas: list[pub.Columna],
    filas: list[FilaCurso], grupo_de, aprobacion: Decimal,
) -> None:  # fmt: skip
    fijas = ["N°", "Apellidos", "Nombres", "RUT", "Estado", "Grupo"]
    h = _Hoja(libro, nombre, titulo, [*fijas, *(c.titulo for c in columnas)])
    examen = pub._examen(calculo.reglas)
    puntos = pub.claves_de_puntos(calculo.reglas)
    for c, col in enumerate(columnas, start=len(fijas) + 1):
        if col.nodo is None or not col.es_hoja:
            h.hoja.cell(_FILA_TITULOS, c).fill = _relleno(RESULTADO)
    for n, fila in enumerate(filas, start=1):
        e = fila.estudiante
        celdas = h.agregar(
            [n, e.apellidos, e.nombres, formatear_rut(e.rut), _estado(e), grupo_de(fila)],
            not e.activo,
        )
        celdas[0].alignment = celdas[5].alignment = _CENTRO
        for c, col in enumerate(columnas, start=len(fijas) + 1):
            celda = h.hoja.cell(h.fila, c)
            celda.border = _BORDE
            if not e.activo:
                celda.font = _fuente(italic=True, color=GRIS)
            _escribir_valor(celda, fila, col, examen, aprobacion, puntos)
    h.anchos({1: 5, 2: 24, 3: 24, 4: 14, 5: 10, 6: 8}, por_defecto=11)
    h.hoja.row_dimensions[_FILA_TITULOS].height = 30
    if calculo.error:
        h.hoja["A2"] = f"No se pudieron calcular los resultados: {calculo.error}"
        h.hoja["A2"].font = _fuente(color="B02A37")


def _numeros_de_grupo(con, curso_id: int):
    numeros = {
        g.id: g.numero
        for agr in grupos.listar_agrupaciones(con, curso_id)
        for g in grupos.listar_grupos(con, agr.id)
    }

    def grupo_de(fila: FilaCurso) -> str:
        textos = []
        for celda in fila.celdas.values():
            if celda.grupo_id is not None or celda.fuente is Fuente.SIN_GRUPO:
                n = numeros.get(celda.grupo_id)
                texto = "—" if n is None else str(n)
                if texto not in textos:
                    textos.append(texto)
        return " / ".join(textos)

    return grupo_de


# --- entrada -------------------------------------------------------------------


def nombre_sugerido(con: sqlite3.Connection, curso_id: int) -> str:
    curso = cursos.obtener_curso(con, curso_id)
    return f"Curso-NRC{curso.nrc}-{curso.semestre}.xlsx"


def guardar_excel_curso(con: sqlite3.Connection, curso_id: int, ruta: Path) -> Path:
    """Escribe el Excel del curso; agrega «.xlsx» si falta. Devuelve la ruta final."""
    ruta = Path(ruta)
    if ruta.suffix.lower() != ".xlsx":
        ruta = ruta.with_name(ruta.name + ".xlsx")
    curso = cursos.obtener_curso(con, curso_id)
    titulo = f"{curso.titulo} · Semestre {curso.semestre}"
    libro = Workbook()
    libro.remove(libro.active)

    estudiantes = listar_estudiantes(con, curso_id)
    _hoja_estudiantes(libro, titulo, estudiantes)
    _hoja_grupos(libro, con, curso_id, titulo)

    calculo = calcular_curso(con, curso_id, incluir_retirados=True)
    grupo_de = _numeros_de_grupo(con, curso_id)
    if calculo.esquema.raiz.hijos:
        elegibles = pub.columnas_elegibles(calculo.esquema, calculo.reglas)
        if calculo.error:  # sin resultados: solo las notas ingresadas
            elegibles = [c for c in elegibles if c.nodo is not None and c.es_hoja]
        _hoja_notas(libro, "Notas", titulo, calculo, elegibles, calculo.filas, grupo_de,
                    curso.nota_aprobacion)  # fmt: skip
        if not calculo.error:
            examen = pub._examen(calculo.reglas)
            raiz = {h.clave for h in calculo.esquema.raiz.hijos}
            resumen = [
                c for c in elegibles
                if c.nodo is None or c.clave in raiz
            ]  # fmt: skip
            # El examen, después de NP y Eximido, como en la pestaña Resumen.
            if examen is not None:
                columna_examen = next(c for c in resumen if c.clave == examen)
                resumen.remove(columna_examen)
                posicion = next(
                    (i for i, c in enumerate(resumen) if c.clave in (pub.REQUERIDA, pub.FINAL)),
                    len(resumen),
                )
                resumen.insert(posicion, columna_examen)
            activos = [f for f in calculo.filas if f.estudiante.activo]
            _hoja_notas(libro, "Resumen", titulo, calculo, resumen, activos, grupo_de,
                        curso.nota_aprobacion)  # fmt: skip
    libro.save(ruta)
    return ruta
