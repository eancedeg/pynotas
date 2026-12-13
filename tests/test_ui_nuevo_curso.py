"""Pruebas del diálogo «Nuevo curso» con listados inventados (RUT ficticios)."""

from datetime import date

import pytest
from ejemplos import crear_listado, fila_real
from PyQt6.QtCore import Qt

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import cursos, estudiantes
from pynotas.ui.dialogo_nuevo_curso import DialogoNuevoCurso


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def dialogo(qtbot, con):
    d = DialogoNuevoCurso(con, hoy=date(2026, 12, 13))
    qtbot.addWidget(d)
    return d


@pytest.fixture
def listado_bueno(tmp_path):
    return crear_listado(
        tmp_path / "Lista-de-estudiantes.xlsx",
        [
            fila_real(123456785, "Soto", "Ana"),
            fila_real("10000013K", "Muñoz", "Luis"),
            fila_real(123456784, "Error", "Dígito"),
        ],
    )


def completar(dialogo, nrc="2345", nombre="Química General"):
    dialogo.nrc.setText(nrc)
    dialogo.nombre.setText(nombre)


def celdas(dialogo):
    modelo = dialogo.modelo
    return [
        [modelo.data(modelo.index(f, c)) for c in range(modelo.columnCount())]
        for f in range(modelo.rowCount())
    ]


class TestFormulario:
    def test_semestre_calculado(self, dialogo):
        assert dialogo.semestre.text() == "2026-2"

    def test_semestre_en_el_primer_semestre(self, qtbot, con):
        d = DialogoNuevoCurso(con, hoy=date(2027, 3, 10))
        qtbot.addWidget(d)
        assert d.semestre.text() == "2027-1"

    def test_crear_desactivado_hasta_tener_todo(self, dialogo, listado_bueno):
        assert not dialogo.boton_crear.isEnabled()
        completar(dialogo)
        assert not dialogo.boton_crear.isEnabled()  # falta el listado
        dialogo.cargar_listado(listado_bueno)
        assert dialogo.boton_crear.isEnabled()
        dialogo.nrc.setText("  ")
        assert not dialogo.boton_crear.isEnabled()

    def test_semestre_mal_escrito(self, dialogo, listado_bueno):
        completar(dialogo)
        dialogo.cargar_listado(listado_bueno)
        dialogo.semestre.setText("2026-")
        assert not dialogo.boton_crear.isEnabled()


class TestVistaPrevia:
    def test_validas_y_con_error(self, dialogo, listado_bueno):
        dialogo.cargar_listado(listado_bueno)
        assert dialogo.resumen.text() == (
            "2 estudiantes para importar · 1 fila con error (en rojo), que no se importan"
        )
        filas = celdas(dialogo)
        assert filas[0] == ["1", "Soto", "Ana", "12.345.678-5", "Se importa"]
        assert filas[1] == ["2", "Muñoz", "Luis", "10.000.013-K", "Se importa"]
        assert filas[2][:4] == ["—", "Error", "Dígito", "123456784"]  # no se numera
        assert "dígito verificador" in filas[2][4]
        modelo = dialogo.modelo
        assert modelo.data(modelo.index(0, 0), Qt.ItemDataRole.ToolTipRole) == "Fila 2 del Excel"
        assert modelo.data(modelo.index(2, 0), Qt.ItemDataRole.ToolTipRole).startswith(
            "Fila 4 del Excel. No se importa:"
        )

    def test_fila_con_error_en_rojo(self, dialogo, listado_bueno):
        dialogo.cargar_listado(listado_bueno)
        modelo = dialogo.modelo
        assert modelo.data(modelo.index(0, 0), Qt.ItemDataRole.BackgroundRole) is None
        assert modelo.data(modelo.index(2, 0), Qt.ItemDataRole.BackgroundRole) is not None

    def test_archivo_que_no_es_listado(self, dialogo, tmp_path):
        ruta = tmp_path / "otra.xlsx"
        crear_listado(ruta, [("x",)], encabezados=("Columna",))
        completar(dialogo)
        dialogo.cargar_listado(ruta)
        assert dialogo.error.isVisibleTo(dialogo)
        assert "No se encontraron las columnas" in dialogo.error.text()
        assert dialogo.modelo.rowCount() == 0
        assert not dialogo.boton_crear.isEnabled()

    def test_listado_solo_con_errores(self, dialogo, tmp_path):
        ruta = crear_listado(tmp_path / "l.xlsx", [fila_real(123456784)])
        completar(dialogo)
        dialogo.cargar_listado(ruta)
        assert "ningún estudiante" in dialogo.resumen.text()
        assert not dialogo.boton_crear.isEnabled()

    def test_corregir_el_archivo_quita_el_error(self, dialogo, tmp_path, listado_bueno):
        malo = tmp_path / "malo.xlsx"
        malo.write_text("no es excel")
        dialogo.cargar_listado(malo)
        dialogo.cargar_listado(listado_bueno)
        assert not dialogo.error.isVisibleTo(dialogo)


class TestCrear:
    def test_crea_el_curso_con_sus_estudiantes(self, dialogo, con, listado_bueno):
        completar(dialogo, nrc=" 2345 ", nombre="Química General")
        dialogo.cargar_listado(listado_bueno)

        dialogo.boton_crear.click()

        assert dialogo.result() == DialogoNuevoCurso.DialogCode.Accepted
        curso = cursos.obtener_curso(con, dialogo.curso_id)
        assert (curso.nrc, curso.asignatura, curso.semestre) == (
            "2345",
            "Química General",
            "2026-2",
        )
        assert [e.apellidos for e in estudiantes.listar_estudiantes(con, curso.id)] == [
            "Muñoz",
            "Soto",
        ]

    def test_nrc_repetido_deja_el_dialogo_abierto(self, dialogo, con, listado_bueno):
        with con:  # ya confirmado, como lo deja cualquier servicio
            cursos.crear_curso(con, asignatura="Otra", nrc="2345", semestre="2026-2")
        completar(dialogo)
        dialogo.cargar_listado(listado_bueno)

        dialogo.boton_crear.click()

        assert dialogo.result() != DialogoNuevoCurso.DialogCode.Accepted
        assert dialogo.curso_id is None
        assert "NRC 2345" in dialogo.error.text()
        assert len(cursos.listar_cursos(con)) == 1
        assert con.execute("SELECT count(*) FROM estudiante").fetchone()[0] == 0


class TestDatosCurso:
    @pytest.fixture
    def creado(self, con, dialogo, listado_bueno):
        completar(dialogo, nrc="9999")
        dialogo.cargar_listado(listado_bueno)
        dialogo.crear()
        return dialogo.curso_id

    def abrir(self, qtbot, con, curso_id):
        from pynotas.ui.dialogo_nuevo_curso import DialogoDatosCurso

        d = DialogoDatosCurso(con, curso_id)
        qtbot.addWidget(d)
        return d

    def test_corrige_el_nrc_sin_tocar_estudiantes(self, qtbot, con, creado):
        antes = estudiantes.listar_estudiantes(con, creado)
        d = self.abrir(qtbot, con, creado)
        assert d.nrc.text() == "9999"
        d.nrc.setText("2672")
        d.boton_guardar.click()
        assert d.cambiado
        assert cursos.obtener_curso(con, creado).nrc == "2672"
        assert estudiantes.listar_estudiantes(con, creado) == antes

    def test_nrc_repetido(self, qtbot, con, creado):
        cursos.crear_curso(con, asignatura="Otro", nrc="1234", semestre="2026-2")
        d = self.abrir(qtbot, con, creado)
        d.nrc.setText("1234")
        d.boton_guardar.click()
        assert not d.cambiado
        assert "Ya existe un curso con NRC 1234" in d.error.text()

    def test_campos_vacios(self, qtbot, con, creado):
        d = self.abrir(qtbot, con, creado)
        d.nombre.setText("  ")
        assert not d.boton_guardar.isEnabled()
