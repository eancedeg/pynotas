"""Listado de grupos para publicar (HTML y PDF), con datos ficticios."""

import re

import pytest

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.estudiantes import Estudiante, estudiantes_activos
from pynotas.dominio.rut import digito_verificador
from pynotas.exportacion.listado_grupos import (
    COLOR_SIN_GRUPO,
    COLORES,
    GrupoListado,
    ListadoGrupos,
)
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg


def est(i, apellidos=None):
    n = 20_000_000 + i
    rut = f"{n}{digito_verificador(str(n))}"
    return Estudiante(i, 1, rut, apellidos or f"APELLIDO {i}", f"NOMBRE {i}", "activo", None)


def listado(n_grupos=3, por_grupo=4, sin=1):
    lista = [GrupoListado(str(g + 1), [est(g * 10 + k) for k in range(por_grupo)])
             for g in range(n_grupos)]  # fmt: skip
    return ListadoGrupos("Curso X (NRC 1)", "Semestre 2026-2 · Grupos", lista,
                         [est(900 + k) for k in range(sin)])  # fmt: skip


class TestHtml:
    def test_un_color_por_grupo(self):
        html = listado().html()
        colores = re.findall(r'<tr style="background-color: (#[0-9a-f]{6});', html)
        assert colores == [COLORES[0]] * 4 + [COLORES[1]] * 4 + [COLORES[2]] * 4 + [COLOR_SIN_GRUPO]
        assert "Sin grupo" in html
        assert "13 estudiantes" in html

    def test_columnas_y_rut_formateado(self):
        html = listado(1, 1, 0).html()
        assert "<th>Apellidos</th><th>Nombres</th><th>RUT</th>" in html
        assert "20.000.000-" in html
        assert "@" not in html.split("<body>")[1]  # nunca correos

    def test_escapa_el_texto(self):
        lista = ListadoGrupos("A & B", "s", [GrupoListado("1", [est(1, "<O'Higgins>")])])
        html = lista.html()
        assert "&lt;O&#x27;Higgins&gt;" in html and "A &amp; B" in html

    def test_grupos_vacios_no_gastan_color(self):
        lista = ListadoGrupos("C", "s", [GrupoListado("1", []), GrupoListado("2", [est(1)])])
        assert f"background-color: {COLORES[0]};" in lista.html()

    def test_los_colores_se_repiten_despues_del_ultimo(self):
        lista = listado(len(COLORES) + 1, 1, 0)
        assert lista.filas[-1].color == COLORES[0]


class TestPaginas:
    def test_42_estudiantes_en_una_hoja(self):
        assert listado(7, 6, 0).paginas == 1  # 42

    def test_muchos_se_reparten(self):
        lista = listado(20, 5, 0)  # 100
        assert lista.paginas == 3
        assert lista.alto_fila == pytest.approx(17.0)


def test_pdf_e_imagen(qapp, tmp_path):
    lista = listado()
    ruta = tmp_path / "grupos.pdf"
    lista.guardar_pdf(ruta)
    datos = ruta.read_bytes()
    assert datos.startswith(b"%PDF")
    assert len(re.findall(rb"/Type\s*/Page\b", datos)) == 1
    imagen = lista.imagen(0, 600)
    assert (imagen.width(), imagen.height()) == (600, 776)
    # la primera fila del grupo 1 queda pintada con su color
    from PyQt6.QtGui import QColor

    y = round((lista._y_tabla + lista.alto_fila * 1.5) * 600 / lista.ANCHO)
    assert imagen.pixelColor(300, y).name() in (QColor(COLORES[0]).name(), "#000000")


def test_servicio_solo_activos(con_curso):
    con, curso_id = con_curso
    ests = estudiantes_activos(con, curso_id)
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    (g,) = sg.crear_estructura(con, agr, [(1, 3)])
    sg.mover(con, [ests[0].id, ests[1].id], agr, g.id)
    servicio.retirar_estudiante(con, ests[1].id)
    servicio.retirar_estudiante(con, ests[3].id)
    lista = sg.listado_para_publicar(con, curso_id, agr)
    apellidos = [f.textos[0] for f in lista.filas]
    assert apellidos == [ests[0].apellidos, ests[2].apellidos]  # sin retirados
    assert [f.textos[3] for f in lista.filas] == ["1", "Sin grupo"]
    assert lista.titulo == "Electricidad (NRC 1001)"
    assert "Semestre 2026-2 · Grupos" in lista.subtitulo


@pytest.fixture
def con_curso():
    con = abrir(EN_MEMORIA)
    filas = [
        FilaListado(i + 2, f"{n}{digito_verificador(str(n))}", f"Apellido {'ABCD'[i]}", "N")
        for i, n in enumerate(range(11_000_000, 11_000_004))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    yield con, curso_id
    con.close()
