"""Pruebas de los repositorios de curso y estudiante. Datos ficticios."""

from datetime import date
from decimal import Decimal

import pytest

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import cursos, estudiantes
from pynotas.db.repos.cursos import CursoNoEncontrado, NrcRepetido
from pynotas.db.repos.estudiantes import EstudianteNoEncontrado, RutRepetido
from pynotas.dominio.decimales import NotaFueraDeRango
from pynotas.dominio.rut import RutInvalido


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    return cursos.crear_curso(con, asignatura="Electricidad", nrc="1001", semestre="2026-2")


def agregar(con, curso, rut, apellidos="Apellido", nombres="Nombre"):
    return estudiantes.agregar_estudiante(con, curso, rut=rut, apellidos=apellidos, nombres=nombres)


class TestCursos:
    def test_crear_y_obtener(self, con, curso):
        c = cursos.obtener_curso(con, curso)
        assert (c.asignatura, c.nrc, c.semestre, c.institucion) == (
            "Electricidad",
            "1001",
            "2026-2",
            "UFT",
        )
        assert c.nota_aprobacion == Decimal("4.0")
        assert c.decimales == 1
        assert c.titulo == "Electricidad (NRC 1001)"

    def test_limpia_espacios(self, con):
        cid = cursos.crear_curso(con, asignatura="  Química ", nrc=" 2002 ", semestre=" 2026-2")
        c = cursos.obtener_curso(con, cid)
        assert (c.asignatura, c.nrc, c.semestre) == ("Química", "2002", "2026-2")

    @pytest.mark.parametrize(
        "datos",
        [
            {"asignatura": "", "nrc": "1", "semestre": "2026-1"},
            {"asignatura": "X", "nrc": "  ", "semestre": "2026-1"},
            {"asignatura": "X", "nrc": "1", "semestre": "2026-3"},
            {"asignatura": "X", "nrc": "1", "semestre": "26-1"},
        ],
    )
    def test_datos_obligatorios(self, con, datos):
        with pytest.raises(ValueError):
            cursos.crear_curso(con, **datos)

    def test_nota_de_aprobacion_en_rango(self, con):
        with pytest.raises(NotaFueraDeRango):
            cursos.crear_curso(
                con, asignatura="X", nrc="1", semestre="2026-1", nota_aprobacion=Decimal("8")
            )

    def test_nrc_repetido_en_el_semestre(self, con, curso):
        with pytest.raises(NrcRepetido, match="1001"):
            cursos.crear_curso(con, asignatura="Otra", nrc="1001", semestre="2026-2")
        cursos.crear_curso(con, asignatura="Otra", nrc="1001", semestre="2027-1")

    def test_listar_del_semestre_mas_reciente(self, con, curso):
        cursos.crear_curso(con, asignatura="química", nrc="3", semestre="2026-1")
        cursos.crear_curso(con, asignatura="Álgebra", nrc="4", semestre="2027-1")
        cursos.crear_curso(con, asignatura="Física", nrc="5", semestre="2026-2")
        assert [(c.semestre, c.asignatura) for c in cursos.listar_cursos(con)] == [
            ("2027-1", "Álgebra"),
            ("2026-2", "Electricidad"),
            ("2026-2", "Física"),
            ("2026-1", "química"),
        ]

    def test_actualizar(self, con, curso):
        cursos.actualizar_curso(
            con, curso, asignatura="Electricidad y Magnetismo", semestre="2027-1"
        )
        c = cursos.obtener_curso(con, curso)
        assert (c.asignatura, c.semestre) == ("Electricidad y Magnetismo", "2027-1")

    def test_actualizar_a_nrc_repetido(self, con, curso):
        otro = cursos.crear_curso(con, asignatura="Química", nrc="2002", semestre="2026-2")
        with pytest.raises(NrcRepetido):
            cursos.actualizar_curso(con, otro, nrc="1001")

    def test_actualizar_campo_no_editable(self, con, curso):
        with pytest.raises(ValueError, match="no editables"):
            cursos.actualizar_curso(con, curso, id=5)

    def test_curso_inexistente(self, con):
        with pytest.raises(CursoNoEncontrado):
            cursos.obtener_curso(con, 99)
        with pytest.raises(CursoNoEncontrado):
            cursos.eliminar_curso(con, 99)


class TestEliminarCurso:
    def test_resumen_para_confirmar(self, con, curso):
        e1 = agregar(con, curso, "123456785")
        agregar(con, curso, "111111111")
        raiz = con.execute(
            "INSERT INTO evaluacion (curso_id, nombre, tipo, orden) "
            "VALUES (?, 'Nota final', 'ponderacion', 0)",
            (curso,),
        ).lastrowid
        hoja = con.execute(
            "INSERT INTO evaluacion (curso_id, padre_id, nombre, tipo, orden) "
            "VALUES (?, ?, 'Examen', 'nota', 0)",
            (curso, raiz),
        ).lastrowid
        con.execute(
            "INSERT INTO nota (estudiante_id, evaluacion_id, valor) VALUES (?, ?, '5.0')",
            (e1, hoja),
        )
        agr = con.execute(
            "INSERT INTO agrupacion (curso_id, nombre) VALUES (?, 'Grupos')", (curso,)
        ).lastrowid
        grupo = con.execute(
            "INSERT INTO grupo (agrupacion_id, numero) VALUES (?, 1)", (agr,)
        ).lastrowid
        con.execute(
            "INSERT INTO nota_grupo (grupo_id, evaluacion_id, valor) VALUES (?, ?, '6.0')",
            (grupo, hoja),
        )

        resumen = cursos.resumen_para_eliminar(con, curso)
        assert (resumen.estudiantes, resumen.notas) == (2, 2)

    def test_no_toca_otros_cursos(self, con, curso):
        otro = cursos.crear_curso(con, asignatura="Química", nrc="2002", semestre="2026-2")
        agregar(con, curso, "123456785")
        agregar(con, otro, "123456785")  # el mismo estudiante en otro curso

        cursos.eliminar_curso(con, curso)

        assert [c.id for c in cursos.listar_cursos(con)] == [otro]
        assert [e.rut for e in estudiantes.listar_estudiantes(con, otro)] == ["123456785"]


class TestEstudiantes:
    def test_agregar_normaliza_el_rut(self, con, curso):
        eid = agregar(con, curso, "12.345.678-5", apellidos=" Soto  Pérez ", nombres="Ana  María")
        e = estudiantes.obtener_estudiante(con, eid)
        assert (e.rut, e.apellidos, e.nombres) == ("123456785", "Soto Pérez", "Ana María")
        assert e.activo
        assert e.nombre_completo == "Soto Pérez, Ana María"

    def test_rut_como_lo_entrega_excel(self, con, curso):
        eid = agregar(con, curso, 123456785)
        assert estudiantes.obtener_estudiante(con, eid).rut == "123456785"

    def test_rut_invalido(self, con, curso):
        with pytest.raises(RutInvalido):
            agregar(con, curso, "12.345.678-0")

    def test_rut_repetido_en_el_curso(self, con, curso):
        agregar(con, curso, "123456785")
        with pytest.raises(RutRepetido):
            agregar(con, curso, "12.345.678-5")

    def test_mismo_rut_en_otro_curso(self, con, curso):
        otro = cursos.crear_curso(con, asignatura="Química", nrc="2002", semestre="2026-2")
        agregar(con, curso, "123456785", nombres="Ana")
        agregar(con, otro, "123456785", nombres="Ana María")
        assert estudiantes.listar_estudiantes(con, curso)[0].nombres == "Ana"

    @pytest.mark.parametrize(("apellidos", "nombres"), [("", "Ana"), ("Soto", "  ")])
    def test_nombres_obligatorios(self, con, curso, apellidos, nombres):
        with pytest.raises(ValueError):
            agregar(con, curso, "123456785", apellidos=apellidos, nombres=nombres)

    def test_orden_alfabetico_en_espanol(self, con, curso):
        for rut, apellidos in [
            ("111111111", "Zúñiga"),
            ("222222222", "Ávila"),
            ("123456785", "Nuñez"),
            ("100000008", "Nazar"),
            ("100000016", "álvarez"),
            ("100000024", "Ojeda"),
        ]:
            agregar(con, curso, rut, apellidos=apellidos)
        orden = [e.apellidos for e in estudiantes.listar_estudiantes(con, curso)]
        assert orden == ["álvarez", "Ávila", "Nazar", "Nuñez", "Ojeda", "Zúñiga"]

    def test_ene_despues_de_ene(self):
        from pynotas.db.repos.estudiantes import clave_orden

        assert sorted(["Ñandú", "Nuñez", "Oyarzún", "Nz"], key=clave_orden) == [
            "Nuñez",
            "Nz",
            "Ñandú",
            "Oyarzún",
        ]

    def test_inexistente(self, con):
        with pytest.raises(EstudianteNoEncontrado):
            estudiantes.obtener_estudiante(con, 99)
        with pytest.raises(EstudianteNoEncontrado):
            estudiantes.retirar(con, 99)

    def test_corregir_nombre(self, con, curso):
        eid = agregar(con, curso, "123456785")
        estudiantes.corregir_nombre(con, eid, apellidos="Rojas", nombres="Luis")
        e = estudiantes.obtener_estudiante(con, eid)
        assert (e.apellidos, e.nombres) == ("Rojas", "Luis")


class TestRetirados:
    @pytest.fixture
    def tres(self, con, curso):
        return [
            agregar(con, curso, "111111111", apellidos="Araya"),
            agregar(con, curso, "222222222", apellidos="Bravo"),
            agregar(con, curso, "123456785", apellidos="Castro"),
        ]

    def test_retirar_registra_la_fecha(self, con, tres):
        estudiantes.retirar(con, tres[1], date(2026, 10, 1))
        e = estudiantes.obtener_estudiante(con, tres[1])
        assert (e.estado, e.fecha_retiro, e.activo) == ("retirado", "2026-10-01", False)

    def test_por_defecto_la_fecha_de_hoy(self, con, tres):
        estudiantes.retirar(con, tres[0])
        assert estudiantes.obtener_estudiante(con, tres[0]).fecha_retiro == date.today().isoformat()

    def test_retirar_dos_veces_conserva_la_primera_fecha(self, con, tres):
        estudiantes.retirar(con, tres[0], date(2026, 9, 1))
        estudiantes.retirar(con, tres[0], date(2026, 11, 1))
        assert estudiantes.obtener_estudiante(con, tres[0]).fecha_retiro == "2026-09-01"

    def test_activos_excluye_retirados(self, con, curso, tres):
        estudiantes.retirar(con, tres[1])
        assert [e.apellidos for e in estudiantes.estudiantes_activos(con, curso)] == [
            "Araya",
            "Castro",
        ]
        assert len(estudiantes.listar_estudiantes(con, curso)) == 3

    def test_reactivar(self, con, curso, tres):
        estudiantes.retirar(con, tres[1])
        estudiantes.reactivar(con, tres[1])
        e = estudiantes.obtener_estudiante(con, tres[1])
        assert (e.estado, e.fecha_retiro) == ("activo", None)
        assert len(estudiantes.estudiantes_activos(con, curso)) == 3

    def test_retirar_no_borra_notas_ni_grupo(self, con, curso, tres):
        hoja = con.execute(
            "INSERT INTO evaluacion (curso_id, nombre, tipo, orden) "
            "VALUES (?, 'Examen', 'nota', 0)",
            (curso,),
        ).lastrowid
        con.execute(
            "INSERT INTO nota (estudiante_id, evaluacion_id, valor) VALUES (?, ?, '5.6')",
            (tres[1], hoja),
        )
        agr = con.execute(
            "INSERT INTO agrupacion (curso_id, nombre) VALUES (?, 'Grupos')", (curso,)
        ).lastrowid
        grupo = con.execute(
            "INSERT INTO grupo (agrupacion_id, numero) VALUES (?, 1)", (agr,)
        ).lastrowid
        con.execute(
            "INSERT INTO grupo_miembro (grupo_id, agrupacion_id, estudiante_id) VALUES (?, ?, ?)",
            (grupo, agr, tres[1]),
        )

        estudiantes.retirar(con, tres[1])

        nota = con.execute("SELECT valor FROM nota WHERE estudiante_id = ?", (tres[1],)).fetchone()
        assert nota["valor"] == "5.6"
        miembros = con.execute(
            "SELECT count(*) FROM grupo_miembro WHERE estudiante_id = ?", (tres[1],)
        ).fetchone()[0]
        assert miembros == 1
