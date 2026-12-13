"""Pruebas de la pestaña Estudiantes (RUT ficticios, sin nombres reales)."""

import pytest
from falsos import DialogosFalsos
from PyQt6.QtCore import Qt

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.estudiantes import estudiantes_activos, listar_estudiantes
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.ui.modelos.estudiantes import COLOR_RETIRADO
from pynotas.ui.pestana_estudiantes import PestanaEstudiantes

FILAS = [
    FilaListado(2, "123456785", "Apellido B", "Nombre B"),
    FilaListado(3, "111111111", "Apellido A", "Nombre A"),
    FilaListado(4, "222222222", "Apellido C", "Nombre C"),
]


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    return servicio.crear_curso_con_listado(
        con, asignatura="Curso X", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", FILAS, []),
    )  # fmt: skip


@pytest.fixture
def abrir_pestana(qtbot, con, curso):
    def abrir(dialogos=None, solo_lectura=False):
        pestana = PestanaEstudiantes(dialogos or DialogosFalsos())
        qtbot.addWidget(pestana)
        pestana.cargar(con, curso, solo_lectura)
        return pestana

    return abrir


def filas(pestana):
    m = pestana.modelo
    return [
        tuple(m.data(m.index(f, c)) for c in range(m.columnCount())) for f in range(m.rowCount())
    ]


def elegir(pestana, apellidos):
    for f in range(pestana.modelo.rowCount()):
        if pestana.modelo.estudiante(f).apellidos == apellidos:
            pestana.tabla.selectRow(f)
            return
    raise AssertionError(apellidos)


def test_lista_ordenada_por_apellido(abrir_pestana):
    pestana = abrir_pestana()
    assert filas(pestana) == [
        ("1", "11.111.111-1", "Apellido A", "Nombre A", "Activo"),
        ("2", "12.345.678-5", "Apellido B", "Nombre B", "Activo"),
        ("3", "22.222.222-2", "Apellido C", "Nombre C", "Activo"),
    ]
    assert pestana.resumen.text() == "3 estudiantes activos"
    assert not pestana.boton_retirar.isEnabled()  # sin selección


class TestRetirar:
    def test_retirar_con_confirmacion(self, con, curso, abrir_pestana):
        dialogos = DialogosFalsos()
        pestana = abrir_pestana(dialogos)
        avisos = []
        pestana.modificado.connect(lambda: avisos.append(1))
        elegir(pestana, "Apellido B")
        pestana.boton_retirar.click()

        assert "no aparecerá al entregar notas" in dialogos.ultimo_texto
        assert [e.apellidos for e in estudiantes_activos(con, curso)] == [
            "Apellido A",
            "Apellido C",
        ]
        assert filas(pestana)[1][4].startswith("Retirado el ")
        m = pestana.modelo
        assert m.data(m.index(1, 2), Qt.ItemDataRole.ForegroundRole).color() == COLOR_RETIRADO
        assert pestana.resumen.text() == "2 estudiantes activos · 1 retirado"
        assert pestana.boton_retirar.text() == "Volver a activo"
        assert avisos == [1]

    def test_cancelar_no_retira(self, con, curso, abrir_pestana):
        pestana = abrir_pestana(DialogosFalsos(confirmar=False))
        elegir(pestana, "Apellido B")
        pestana.boton_retirar.click()
        assert len(estudiantes_activos(con, curso)) == 3

    def test_volver_a_activo(self, con, curso, abrir_pestana):
        pestana = abrir_pestana()
        elegir(pestana, "Apellido B")
        pestana.boton_retirar.click()
        pestana.boton_retirar.click()  # ahora dice «Volver a activo», sin preguntar
        assert len(estudiantes_activos(con, curso)) == 3
        assert pestana.boton_retirar.text() == "Retirar"

    def test_ocultar_retirados(self, abrir_pestana):
        pestana = abrir_pestana()
        elegir(pestana, "Apellido B")
        pestana.boton_retirar.click()
        pestana.mostrar_retirados.setChecked(False)
        assert [f[2] for f in filas(pestana)] == ["Apellido A", "Apellido C"]
        pestana.mostrar_retirados.setChecked(True)
        assert len(filas(pestana)) == 3


class TestAgregar:
    def test_agregar_tardio(self, con, curso, abrir_pestana):
        pestana = abrir_pestana(
            DialogosFalsos(pedir_estudiante=("9.999.999-3", "Apellido D", "Nombre D"))
        )
        pestana.boton_agregar.click()
        assert [e.rut for e in listar_estudiantes(con, curso)][-1] == "99999993"
        assert pestana.seleccionado().apellidos == "Apellido D"
        assert pestana.error.isHidden()

    def test_rut_invalido(self, con, curso, abrir_pestana):
        pestana = abrir_pestana(DialogosFalsos(pedir_estudiante=("9.999.999-0", "X", "Y")))
        pestana.boton_agregar.click()
        assert "No se agregó" in pestana.error.text()
        assert len(listar_estudiantes(con, curso)) == 3

    def test_rut_repetido(self, abrir_pestana):
        pestana = abrir_pestana(DialogosFalsos(pedir_estudiante=("11111111-1", "X", "Y")))
        pestana.boton_agregar.click()
        assert "No se agregó" in pestana.error.text()


def test_corregir_nombre(con, curso, abrir_pestana):
    dialogos = DialogosFalsos(pedir_estudiante=("12.345.678-5", "Apellido Bb", "Nombre Bb"))
    pestana = abrir_pestana(dialogos)
    elegir(pestana, "Apellido B")
    pestana.boton_corregir.click()
    assert dialogos.estudiante_visto == ("12.345.678-5", "Apellido B", "Nombre B")
    assert pestana.seleccionado().nombres == "Nombre Bb"


def test_solo_lectura(abrir_pestana):
    pestana = abrir_pestana(solo_lectura=True)
    elegir(pestana, "Apellido A")
    for b in (pestana.boton_agregar, pestana.boton_retirar, pestana.boton_corregir):
        assert not b.isEnabled()
