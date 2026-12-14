"""Pestaña Estadísticas (datos ficticios)."""

from test_publicacion import clave, con, crear, curso  # noqa: F401 (fixtures)

from pynotas.servicios import publicacion as pub
from pynotas.ui.pestana_estadisticas import PestanaEstadisticas


def nuevo_curso(con, nrc):  # noqa: F811
    from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
    from pynotas.importacion.listado_uft import FilaListado, Listado
    from pynotas.servicios import cursos as servicio

    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc=nrc, semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    return curso_id


def abrir(qtbot, con, curso_id):  # noqa: F811
    p = PestanaEstadisticas()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    return p


def test_parte_en_la_nota_final(qtbot, con, curso):  # noqa: F811
    p = abrir(qtbot, con, curso[0])
    assert p.clave_elegida() == pub.FINAL
    assert "Nota final" in p.titulo.text() and "4 estudiantes activos" in p.titulo.text()


def test_solemne_1(qtbot, con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    p = abrir(qtbot, con, curso_id)
    p.elegir(clave(esquema, "Solemne 1"))
    assert "Aprobados:</b> 3 (75,0 %)" in p.resumen.text()
    assert p.valores_indicadores["Notas"].text() == "4"
    assert p.valores_indicadores["Promedio"].text() == "4,23"
    assert p.valores_indicadores["Mínima"].text() == "1,0"
    barras = p.barras.chart().series()[0]
    reprueban, aprueban = barras.barSets()
    assert sum(reprueban.at(i) for i in range(reprueban.count())) == 1
    assert sum(aprueban.at(i) for i in range(aprueban.count())) == 3
    assert p.torta.chart().series()[0].count() == 2


def test_vacias_e_incompletos(qtbot, con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    p = abrir(qtbot, con, curso_id)
    p.elegir(clave(esquema, "Solemne 2"))
    assert "1 sin nota" in p.resumen.text()
    p.elegir(clave(esquema, "Solemnes"))
    assert "1 con notas faltantes" in p.resumen.text()
    p.incluir.setChecked(True)
    assert p.clave_elegida() == clave(esquema, "Solemnes")  # se mantiene al recalcular
    assert p.valores_indicadores["Notas"].text() == "4"
    assert "Incluye 1 resultados provisorios" in p.resumen.text()


def test_examen_con_eximidos(qtbot, con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    p = abrir(qtbot, con, curso_id)
    p.elegir(clave(esquema, "Examen final"))
    assert "1 eximidos" in p.resumen.text()
    assert p.valores_indicadores["Promedio"].text() == "—"
    assert "todavía no hay notas" in p.torta.chart().title()


def test_recuerda_la_columna_por_curso(qtbot, con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    otro = nuevo_curso(con, "2002")
    p = abrir(qtbot, con, curso_id)
    p.elegir(clave(esquema, "Solemne 1"))
    p.cargar(con, otro)
    assert p.clave_elegida() == pub.FINAL
    p.cargar(con, curso_id)
    assert p.clave_elegida() == clave(esquema, "Solemne 1")


def test_esquema_sin_calcular(qtbot, con):  # noqa: F811
    from pynotas.importacion.listado_uft import FilaListado, Listado
    from pynotas.servicios import cursos as servicio

    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc="9", semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    p = abrir(qtbot, con, curso_id)
    assert not p.error.isHidden() and "No hay estadísticas" in p.error.text()
