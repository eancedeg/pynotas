"""Excel del curso (datos ficticios)."""

from decimal import Decimal

import pytest
from openpyxl import load_workbook

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.rut import digito_verificador
from pynotas.exportacion.excel_curso import guardar_excel_curso, nombre_sugerido
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg
from pynotas.servicios import notas as sn


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    filas = [
        FilaListado(i + 2, f"{r}{digito_verificador(str(r))}", f"Apellido{i}", f"Nombre{i}")
        for i, r in enumerate(range(17_000_000, 17_000_004))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    hojas = {n.nombre: id_de_clave(n.clave) for n in esquema.hojas()}
    ests = estudiantes_activos(con, curso_id)
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    (g1,) = sg.crear_estructura(con, agr, [(1, 2)])
    sg.mover(con, [ests[0].id, ests[1].id], agr, g1.id)
    sn.ingresar_nota(con, ests[0].id, hojas["Solemne 1"], "4,3")
    sn.ingresar_nota(con, ests[0].id, hojas["Solemne 2"], "5,6")
    sn.ingresar_nota(con, ests[1].id, hojas["Solemne 1"], "7")
    sn.ingresar_nota_grupo(con, g1.id, hojas["Entrega 1"], "6,5")
    servicio.retirar_estudiante(con, ests[3].id)
    return curso_id, ests


def hoja(libro, nombre):
    h = libro[nombre]
    titulos = [c.value for c in h[3]]
    filas = [[c.value for c in fila] for fila in h.iter_rows(min_row=4)]
    return h, titulos, filas


@pytest.fixture
def libro(con, curso, tmp_path):
    ruta = guardar_excel_curso(con, curso[0], tmp_path / "curso")
    assert ruta.name == "curso.xlsx"
    return load_workbook(ruta)


def test_hojas(libro):
    assert libro.sheetnames == ["Estudiantes", "Grupos", "Notas", "Resumen"]
    assert libro["Notas"]["A1"].value == "Electricidad (NRC 1001) · Semestre 2026-2"


def test_estudiantes_con_retirados(libro):
    _, titulos, filas = hoja(libro, "Estudiantes")
    assert titulos == ["N°", "Apellidos", "Nombres", "RUT", "Estado"]
    assert len(filas) == 4
    assert filas[3][1:] == ["Apellido3", "Nombre3", "17.000.003-K", "Retirado"]


def test_grupos(libro):
    _, titulos, filas = hoja(libro, "Grupos")
    assert titulos == ["Grupo", "Apellidos", "Nombres", "RUT", "Estado"]
    assert [f[0] for f in filas] == [1, 1, "Sin grupo"]  # el retirado no queda «sin grupo»


def test_notas_como_numeros_con_formato(libro):
    h, titulos, filas = hoja(libro, "Notas")
    assert titulos[:6] == ["N°", "Apellidos", "Nombres", "RUT", "Estado", "Grupo"]
    assert titulos[-4:] == ["NP", "Eximido", "Nota requerida", "Nota final"]
    s1, s2, solemnes = (titulos.index(t) for t in ("Solemne 1", "Solemne 2", "Nota final Solemnes"))
    assert Decimal(str(filas[0][s1])) == Decimal("4.3")  # se guarda como número
    assert h.cell(4, s1 + 1).number_format == "0.00"
    assert Decimal(str(filas[0][solemnes])) == Decimal("5.0")
    assert h.cell(4, solemnes + 1).number_format == "0.0"
    assert filas[1][s2] is None  # vacía
    assert h.cell(5, solemnes + 1).fill.fgColor.rgb.endswith("FFE69C")  # con faltantes
    assert filas[0][titulos.index("Grupo")] == "1" and filas[2][titulos.index("Grupo")] == "—"
    assert len(filas) == 4 and filas[3][4] == "Retirado"
    assert h.cell(7, 2).font.italic


def test_resumen_solo_activos(libro):
    _, titulos, filas = hoja(libro, "Resumen")
    assert titulos[6:] == [
        "Nota final Solemnes", "Nota final Laboratorio", "Nota final Proyecto",
        "NP", "Eximido", "Examen final", "Nota requerida", "Nota final",
    ]  # fmt: skip
    assert len(filas) == 3


def test_nombre_sugerido(con, curso):
    assert nombre_sugerido(con, curso[0]) == "Curso-NRC1001-2026-2.xlsx"


def test_curso_sin_esquema(con, tmp_path):
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc="9", semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    libro = load_workbook(guardar_excel_curso(con, curso_id, tmp_path / "x.xlsx"))
    assert libro.sheetnames == ["Estudiantes", "Grupos"]
