"""Servicio de estadísticas: valores por columna, examen y grupos (datos ficticios)."""

from decimal import Decimal

import pytest
from test_publicacion import clave, con, crear, curso  # noqa: F401 (fixtures)

from pynotas.servicios import cursos as servicio
from pynotas.servicios import estadisticas as se
from pynotas.servicios import notas as sn
from pynotas.servicios import publicacion as pub

D = Decimal


@pytest.fixture
def datos(con, curso):  # noqa: F811
    curso_id, esquema, ests = curso
    return se.del_curso(con, curso_id), esquema, ests


def col(stats, esquema, nombre):
    return stats.por_columna[clave(esquema, nombre)]


def test_columnas_sin_eximido_ni_requerida(datos):
    stats, _, _ = datos
    titulos = [c.titulo for c in stats.columnas]
    assert titulos[:4] == ["Solemne 1", "Solemne 2", "Recuperativa", "Nota final Solemne"]
    assert titulos[-2:] == ["NP", "Nota final"]
    assert "Eximido" not in titulos and "Nota requerida" not in titulos
    assert stats.activos == 4 and stats.nota_aprobacion == D("4.0")


def test_nota_ingresada(datos):
    stats, esquema, _ = datos
    s1 = col(stats, esquema, "Solemne 1")
    assert (s1.aprobacion.aprobados, s1.aprobacion.reprobados) == (3, 1)  # 5,56 cuenta 5,6
    assert s1.indicadores.promedio == D("4.23")  # (6,0 + 1,0 + 5,6 + 4,3) / 4 = 4,225
    assert s1.aprobacion.porcentaje_aprobados == D("75.0")


def test_vacia_no_es_reprobado(datos):
    stats, esquema, _ = datos
    s2 = col(stats, esquema, "Solemne 2")
    assert s2.valores.sin_nota == 1
    assert (s2.aprobacion.aprobados, s2.aprobacion.reprobados) == (2, 1)
    assert s2.aprobacion.porcentaje_aprobados == D("66.7")


def test_resultado_incompleto_aparte(datos, con, curso):  # noqa: F811
    stats, esquema, _ = datos
    solemnes = col(stats, esquema, "Solemnes")
    assert solemnes.valores.incompletos == 1 and solemnes.aprobacion.incompletos == 1
    assert sorted(solemnes.valores.notas) == [D("1.3"), D("5.0"), D("6.2")]
    con_incompletos = se.del_curso(con, curso[0], incluir_incompletos=True)
    s = con_incompletos.por_columna[clave(esquema, "Solemnes")]
    assert len(s.valores.notas) == 4 and s.aprobacion.incompletos == 0
    assert D("3.3") in s.valores.notas  # (5,6 + 1,0) / 2


def test_examen_de_eximidos_no_cuenta(datos):
    stats, esquema, _ = datos
    examen = col(stats, esquema, "Examen final")
    assert examen.valores.eximidos == 1 and examen.valores.sin_nota == 3
    assert examen.indicadores.cantidad == 0


def test_situacion_examen(datos):
    stats, _, _ = datos
    s = stats.examen
    assert (s.eximidos, s.rinden, s.imposibles) == (1, 3, 1)
    assert s.provisorios == 1  # al estudiante 2 le falta la Solemne 2
    assert s.tiene_eximicion and s.tiene_requerida


def test_retirados_no_cuentan(con, curso):  # noqa: F811
    curso_id, esquema, ests = curso
    servicio.retirar_estudiante(con, ests[1].id)
    stats = se.del_curso(con, curso_id)
    assert stats.activos == 3
    assert stats.por_columna[clave(esquema, "Solemne 1")].aprobacion.reprobados == 0


def test_promedios_por_grupo(con, curso):  # noqa: F811
    curso_id, esquema, _ = curso
    calculo = sn.calcular_curso(con, curso_id)
    entrega = next(c for c in se.columnas(calculo) if c.clave == clave(esquema, "Entrega 1"))
    grupos = se.promedios_por_grupo(calculo, entrega, sn.numeros_de_grupo(con, curso_id))
    assert [(g.numero, g.integrantes, g.indicadores.promedio) for g in grupos] == [
        (1, 4, D("5.50"))
    ]


def test_sin_grupos(con):  # noqa: F811
    curso_id, _, _ = crear(con)
    calculo = sn.calcular_curso(con, curso_id)
    assert se.promedios_por_grupo(calculo, se.columnas(calculo)[0], {}) == []


def test_puntos_extra_no_son_columna(con, curso):  # noqa: F811
    from pynotas.ui.editor_esquema import EditorEsquema

    curso_id = curso[0]
    editor = EditorEsquema(con, curso_id)
    nueva = editor.agregar_nota(clave(editor.esquema, "Solemne 2"), "Puntos extra")
    editor.marcar_puntos_extra(nueva, True)
    stats = se.del_curso(con, curso_id)
    assert "Puntos extra" not in [c.titulo for c in stats.columnas]


def test_esquema_sin_calcular(con):  # noqa: F811
    from pynotas.importacion.listado_uft import FilaListado, Listado

    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc="9", semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    with pytest.raises(se.EsquemaSinCalcular):
        se.del_curso(con, curso_id)


def test_nota_final_y_np(datos):
    stats = datos[0]
    final = stats.por_columna[pub.FINAL]
    np = stats.por_columna[pub.NP]
    assert final.valores.incompletos >= 1 and np.valores.incompletos == 1
