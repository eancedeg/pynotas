"""Puntos extra de punta a punta: esquema, base, ingreso, Notas, Publicar y Excel (ficticios)."""

from decimal import Decimal

import pytest
from falsos import DialogosFalsos

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.decimales import NotaFueraDeRango
from pynotas.dominio.esquema import EsquemaInvalido
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.reglas import PuntosExtra
from pynotas.dominio.rut import digito_verificador
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import notas as sn
from pynotas.servicios import publicacion as pub
from pynotas.ui.editor_esquema import EditorEsquema


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    filas = [
        FilaListado(i + 2, f"{r}{digito_verificador(str(r))}", f"Apellido{i}", f"Nombre{i}")
        for i, r in enumerate(range(16_000_000, 16_000_003))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Química", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    return curso_id


def clave_de(editor, nombre):
    return next(n.clave for n in editor.esquema.nodos() if n.nombre == nombre)


@pytest.fixture
def editor(con, curso):
    """Solemnes con una columna «Puntos extra» (máximo 0,8)."""
    e = EditorEsquema(con, curso)
    nueva = e.agregar_nota(clave_de(e, "Solemne 2"), "Puntos extra")
    assert e.padre(nueva).nombre == "Solemnes"
    e.marcar_puntos_extra(nueva, True, Decimal("0.8"))
    return e


class TestEditor:
    def test_marcar(self, editor):
        regla = editor.puntos_extra(clave_de(editor, "Puntos extra"))
        assert isinstance(regla, PuntosExtra) and regla.maximo == Decimal("0.8")
        assert regla.nodo == clave_de(editor, "Solemnes")
        assert editor.problemas() == []

    def test_cambiar_maximo_y_desmarcar(self, editor):
        puntos = clave_de(editor, "Puntos extra")
        editor.marcar_puntos_extra(puntos, True, Decimal("0.5"))
        assert editor.puntos_extra(puntos).maximo == Decimal("0.5")
        editor.marcar_puntos_extra(puntos, False)
        assert not editor.es_puntos_extra(puntos)

    def test_no_fuera_de_un_promedio(self, editor):
        with pytest.raises(EsquemaInvalido, match="promedio simple"):
            editor.marcar_puntos_extra(clave_de(editor, "Presentación"), True)

    def test_no_si_ya_hay_notas_mayores(self, con, curso):
        e = EditorEsquema(con, curso)
        nueva = e.agregar_nota(clave_de(e, "Solemne 2"), "Bonus")
        est = estudiantes_activos(con, curso)[0]
        sn.ingresar_nota(con, est.id, id_de_clave(nueva), "5,0")
        with pytest.raises(EsquemaInvalido, match="notas sobre 0,8"):
            e.marcar_puntos_extra(nueva, True)

    def test_sobrevive_a_configurar_el_examen(self, editor):
        editor.configurar_examen(
            clave_de(editor, "Examen final"), eximicion=True, nota_requerida=True
        )
        assert editor.es_puntos_extra(clave_de(editor, "Puntos extra"))

    def test_recuperativa_y_puntos_se_excluyen(self, editor):
        puntos = clave_de(editor, "Puntos extra")
        editor.marcar_recuperativa(puntos, True)
        assert not editor.es_puntos_extra(puntos) and editor.es_recuperativa(puntos)


class TestIngreso:
    def test_rango_de_cero_al_maximo(self, con, curso, editor):
        est = estudiantes_activos(con, curso)[0]
        puntos = id_de_clave(clave_de(editor, "Puntos extra"))
        sn.ingresar_nota(con, est.id, puntos, "0,5")
        sn.ingresar_nota(con, est.id, puntos, "0")
        with pytest.raises(NotaFueraDeRango, match="entre 0,0 y 0,8"):
            sn.ingresar_nota(con, est.id, puntos, "0,9")
        with pytest.raises(sn.NotasInvalidas):
            sn.ingresar_varias(con, [sn.Cambio(est.id, puntos, "1,5")])

    def test_las_demas_notas_siguen_de_1_a_7(self, con, curso, editor):
        est = estudiantes_activos(con, curso)[0]
        with pytest.raises(NotaFueraDeRango):
            sn.ingresar_nota(con, est.id, id_de_clave(clave_de(editor, "Solemne 1")), "0,5")

    def test_calculo_del_curso(self, con, curso, editor):
        est = estudiantes_activos(con, curso)[0]
        h = {
            n: id_de_clave(clave_de(editor, n)) for n in ("Solemne 1", "Solemne 2", "Puntos extra")
        }
        sn.ingresar_nota(con, est.id, h["Solemne 1"], "4,3")
        sn.ingresar_nota(con, est.id, h["Solemne 2"], "5,6")
        sn.ingresar_nota(con, est.id, h["Puntos extra"], "0,5")
        calculo = sn.calcular_curso(con, curso)
        fila = next(f for f in calculo.filas if f.estudiante.id == est.id)
        solemnes = fila.resultado.calculo[clave_de(editor, "Solemnes")]
        assert solemnes.valor == Decimal("5.5") and solemnes.completo


def test_publicar_con_un_decimal(con, curso, editor):
    est = estudiantes_activos(con, curso)[0]
    sn.ingresar_nota(con, est.id, id_de_clave(clave_de(editor, "Puntos extra")), "0,5")
    p = pub.armar_publicacion(con, curso, [clave_de(editor, "Puntos extra")])
    textos = sorted(f.valores[0].texto for f in p.filas)
    assert textos == ["", "", "0,5"]


def test_excel_sin_colores(con, curso, editor, tmp_path):
    from openpyxl import load_workbook

    from pynotas.exportacion.excel_curso import guardar_excel_curso

    est = estudiantes_activos(con, curso)[0]
    sn.ingresar_nota(con, est.id, id_de_clave(clave_de(editor, "Puntos extra")), "0,5")
    hoja = load_workbook(guardar_excel_curso(con, curso, tmp_path / "c.xlsx"))["Notas"]
    columna = [c.value for c in hoja[3]].index("Puntos extra") + 1
    celda = hoja.cell(4, columna)
    assert celda.number_format == "0.0" and celda.fill.fgColor.rgb in (None, "00000000")


def test_pestana_notas(qtbot, con, curso, editor):
    from pynotas.ui.pestana_notas import PestanaNotas

    est = estudiantes_activos(con, curso)[0]
    sn.ingresar_nota(con, est.id, id_de_clave(clave_de(editor, "Puntos extra")), "0,5")
    p = PestanaNotas()
    qtbot.addWidget(p)
    p.cargar(con, curso, False)
    p.elegir_rama(clave_de(editor, "Solemnes"))
    m = p.modelo
    c = m.columna_de(clave_de(editor, "Puntos extra"))
    from PyQt6.QtCore import Qt

    assert m.data(m.index(0, c)) == "0,5"
    assert m.data(m.index(0, c), Qt.ItemDataRole.BackgroundRole) is None  # sin rojo
    assert "Puntos extra (0,0 a 0,8)" in m.data(m.index(0, c), Qt.ItemDataRole.ToolTipRole)


def test_pestana_esquema(qtbot, con, curso, editor):
    from pynotas.ui.pestana_esquema import PestanaEsquema

    p = PestanaEsquema(DialogosFalsos())
    qtbot.addWidget(p)
    p.cargar(con, curso, False)
    p.seleccionar(clave_de(editor, "Solemne 1"))
    assert not p.fila_puntos.isHidden() and not p.puntos_extra.isChecked()
    p.seleccionar(clave_de(editor, "Puntos extra"))
    assert p.puntos_extra.isChecked() and p.maximo_puntos.text() == "0,8"
    p.maximo_puntos.setText("0,5")
    p._al_marcar_puntos_extra()
    assert p.editor.puntos_extra(clave_de(p.editor, "Puntos extra")).maximo == Decimal("0.5")
    p.seleccionar(clave_de(p.editor, "Presentación"))
    assert p.fila_puntos.isHidden()
