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


def test_comparacion(qtbot, con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    p = abrir(qtbot, con, curso_id)
    t = p.comparacion
    filas = {t.item(r, 0).text(): r for r in range(t.rowCount())}
    assert list(filas)[-2:] == ["NP", "Nota final"]
    r = filas["Solemne 1"]
    assert [t.item(r, c).text() for c in range(1, 9)] == [
        "4",
        "",
        "",
        "4,23",
        "4,95",
        "1,0",
        "6,0",
        "75,0 %",
    ]
    assert t.item(filas["Solemne 2"], 2).text() == "1"  # sin nota
    assert t.item(filas["Nota final Solemne"], 3).text() == "1"  # incompleto
    t.itemClicked.emit(t.item(r, 3))
    assert p.clave_elegida() == clave(esquema, "Solemne 1")
    p.elegir(pub.FINAL)
    assert t.currentRow() == filas["Nota final"]


def test_examen(qtbot, con, curso):  # noqa: F811
    p = abrir(qtbot, con, curso[0])
    t = p.examen
    filas = {t.item(r, 0).text().strip(): t.item(r, 1).text() for r in range(t.rowCount())}
    assert filas["Se eximen: aprueban sin rendir examen"] == "1"
    assert filas["Rinden examen"] == "3"
    assert filas["necesitan una nota imposible (más de 7,0)"] == "1"
    assert "a 1 estudiantes les faltan notas" in p.nota_examen.text()


def test_grupos(qtbot, con, curso):  # noqa: F811
    p = abrir(qtbot, con, curso[0])
    t = p.grupos
    encabezados = [t.horizontalHeaderItem(c).text() for c in range(t.columnCount())]
    assert encabezados == ["Grupo", "Integrantes", "Entrega 1", "Entrega 2",
                           "Nota final Entrega", "Nota final Proyecto"]  # fmt: skip
    assert [t.item(0, c).text() for c in range(4)] == ["Grupo 1", "4", "5,50", "6,20"]
    assert p.secciones.isTabEnabled(p.secciones.indexOf(t))


def test_sin_grupos_ni_examen(qtbot, con):  # noqa: F811
    from pynotas.servicios import cursos as servicio
    from pynotas.ui.editor_esquema import EditorEsquema

    curso_id = nuevo_curso(con, "3003")
    editor = EditorEsquema(con, curso_id)
    examen = next(n.clave for n in editor.esquema.nodos() if n.nombre == "Examen final")
    editor.configurar_examen(examen, eximicion=False, nota_requerida=False)
    del servicio
    p = abrir(qtbot, con, curso_id)
    assert not p.secciones.isTabEnabled(p.secciones.indexOf(p.grupos))
    assert not p.secciones.isTabEnabled(p.secciones.indexOf(p.examen.parentWidget()))


def test_copiar_tabla(qtbot, con, curso):  # noqa: F811
    from PyQt6.QtGui import QGuiApplication

    p = abrir(qtbot, con, curso[0])
    p.copiar_tabla()
    datos = QGuiApplication.clipboard().mimeData()
    lineas = datos.text().splitlines()
    assert lineas[0].split("\t")[:2] == ["Evaluación", "Notas"]
    assert "Solemne 1\t4\t\t\t4,23\t4,95\t1,0\t6,0\t75,0 %" in lineas
    assert "<th>Evaluación</th>" in datos.html()
    p.secciones.setCurrentWidget(p.grupos)
    p.copiar_tabla()
    assert QGuiApplication.clipboard().text().startswith("Grupo\tIntegrantes")
