"""Pruebas del servicio de cursos, estudiantes, esquemas y plantillas. Datos ficticios."""

from datetime import date

import pytest
from ejemplos import buscar, electricidad, quimica, reglas_del_diseno
from openpyxl import Workbook

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import cursos, esquemas, estudiantes, plantillas
from pynotas.db.repos.cursos import NrcRepetido
from pynotas.db.repos.estudiantes import RutRepetido
from pynotas.db.repos.plantillas import PlantillaExistente
from pynotas.dominio.esquema import Esquema, TipoNodo, nota
from pynotas.dominio.reglas import validar_reglas
from pynotas.dominio.rut import RutInvalido
from pynotas.importacion.listado_uft import FilaConError, FilaListado, Listado, leer_listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios.cursos import ListadoVacio, semestre_de


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


def listado(*filas, errores=0, archivo="Lista-de-estudiantes.xlsx"):
    validas = [FilaListado(i + 2, rut, ape, nom) for i, (rut, ape, nom) in enumerate(filas)]
    con_error = [FilaConError(100 + i, "x", "X", "Y", "RUT vacío") for i in range(errores)]
    return Listado(archivo, "Worksheet", validas, con_error)


TRES = listado(
    ("123456785", "Soto", "Ana"),
    ("111111111", "Araya", "Luis"),
    ("10000013K", "Muñoz", "Camila"),
    errores=1,
)


def crear(con, nrc="1001", asignatura="Química", lista=TRES):
    return servicio.crear_curso_con_listado(
        con, asignatura=asignatura, nrc=nrc, semestre="2026-2", listado=lista
    )


def contar(con, tabla):
    return con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]


def estructura(nodo):
    return (nodo.nombre, nodo.tipo, nodo.peso, nodo.modo, nodo.agrupacion,
            tuple(estructura(h) for h in nodo.hijos))  # fmt: skip


@pytest.mark.parametrize(
    ("fecha", "esperado"),
    [
        (date(2026, 1, 15), "2026-1"),
        (date(2026, 3, 1), "2026-1"),
        (date(2026, 7, 31), "2026-1"),
        (date(2026, 8, 1), "2026-2"),
        (date(2026, 12, 13), "2026-2"),
    ],
)
def test_semestre_de(fecha, esperado):
    assert semestre_de(fecha) == esperado


class TestCrearCurso:
    def test_crea_todo_lo_necesario(self, con):
        curso_id = crear(con)

        curso = cursos.obtener_curso(con, curso_id)
        assert (curso.asignatura, curso.nrc, curso.semestre) == ("Química", "1001", "2026-2")
        assert [e.apellidos for e in estudiantes.listar_estudiantes(con, curso_id)] == [
            "Araya",
            "Muñoz",
            "Soto",
        ]
        assert all(e.activo for e in estudiantes.listar_estudiantes(con, curso_id))
        agrupaciones = con.execute("SELECT nombre FROM agrupacion").fetchall()
        assert [a["nombre"] for a in agrupaciones] == ["Grupos"]
        esquema, reglas = servicio.obtener_esquema(con, curso_id)
        assert (esquema.raiz.nombre, esquema.raiz.tipo, esquema.raiz.hijos) == (
            "Nota final",
            TipoNodo.PONDERACION,
            [],
        )
        assert reglas == []

    def test_registra_la_importacion(self, con):
        curso_id = crear(con)
        fila = con.execute("SELECT * FROM importacion WHERE curso_id = ?", (curso_id,)).fetchone()
        assert (fila["archivo"], fila["importadas"], fila["omitidas"]) == (
            "Lista-de-estudiantes.xlsx",
            3,
            1,
        )

    def test_desde_un_excel(self, con, tmp_path):
        ruta = tmp_path / "Lista-de-estudiantes.xlsx"
        libro = Workbook()
        libro.active.title = "Worksheet"
        libro.active.append(("id", "Apellidos", "Nombres", "Nombre de usuario", "activo"))
        libro.active.append((1, "Soto", "Ana", 123456785, 1))
        libro.active.append((2, "Muñoz", "Luis", "10000013K", 1))
        libro.save(ruta)

        curso_id = crear(con, lista=leer_listado(ruta))
        assert [e.rut for e in estudiantes.listar_estudiantes(con, curso_id)] == [
            "10000013K",
            "123456785",
        ]

    def test_nrc_repetido_no_deja_nada(self, con):
        crear(con)
        with pytest.raises(NrcRepetido):
            crear(con, asignatura="Otra")
        assert contar(con, "curso") == 1
        assert contar(con, "estudiante") == 3

    def test_listado_sin_estudiantes_validos(self, con):
        with pytest.raises(ListadoVacio):
            crear(con, lista=listado(errores=2))
        assert contar(con, "curso") == 0

    def test_falla_a_mitad_y_no_queda_nada(self, con):
        repetido = listado(("123456785", "Soto", "Ana"), ("123456785", "Soto", "Ana"))
        with pytest.raises(RutRepetido):
            crear(con, lista=repetido)
        for tabla in ("curso", "estudiante", "agrupacion", "evaluacion", "importacion"):
            assert contar(con, tabla) == 0

    def test_el_mismo_estudiante_en_dos_cursos(self, con):
        quim = crear(con, nrc="1001", asignatura="Química")
        elec = crear(con, nrc="2002", asignatura="Electricidad")
        assert len(estudiantes.listar_estudiantes(con, quim)) == 3
        assert len(estudiantes.listar_estudiantes(con, elec)) == 3

    def test_eliminar(self, con):
        quim = crear(con, nrc="1001")
        elec = crear(con, nrc="2002")
        servicio.eliminar_curso(con, quim)
        assert [c.id for c in cursos.listar_cursos(con)] == [elec]
        assert contar(con, "estudiante") == 3


class TestEstudiantes:
    def test_estudiante_tardio(self, con):
        curso_id = crear(con)
        eid = servicio.agregar_estudiante_tardio(
            con, curso_id, rut="22.222.222-2", apellidos="Bravo", nombres="Pía"
        )
        e = estudiantes.obtener_estudiante(con, eid)
        assert (e.rut, e.activo) == ("222222222", True)
        sin_grupo = con.execute("SELECT count(*) FROM grupo_miembro").fetchone()[0]
        assert sin_grupo == 0

    def test_tardio_repetido_o_invalido(self, con):
        curso_id = crear(con)
        with pytest.raises(RutRepetido):
            servicio.agregar_estudiante_tardio(
                con, curso_id, rut="12.345.678-5", apellidos="Soto", nombres="Ana"
            )
        with pytest.raises(RutInvalido):
            servicio.agregar_estudiante_tardio(
                con, curso_id, rut="12.345.678-0", apellidos="X", nombres="Y"
            )
        assert len(estudiantes.listar_estudiantes(con, curso_id)) == 3

    def test_retirar_y_reactivar(self, con):
        curso_id = crear(con)
        soto = next(
            e for e in estudiantes.listar_estudiantes(con, curso_id) if e.apellidos == "Soto"
        )
        servicio.retirar_estudiante(con, soto.id)
        assert [e.apellidos for e in estudiantes.estudiantes_activos(con, curso_id)] == [
            "Araya",
            "Muñoz",
        ]
        servicio.reactivar_estudiante(con, soto.id)
        assert len(estudiantes.estudiantes_activos(con, curso_id)) == 3

    def test_queda_confirmado(self, con):
        curso_id = crear(con)
        soto = estudiantes.listar_estudiantes(con, curso_id)[-1]
        servicio.retirar_estudiante(con, soto.id)
        con.rollback()  # no hay nada pendiente: el servicio ya confirmó
        assert not estudiantes.obtener_estudiante(con, soto.id).activo


class TestEsquemasYPlantillas:
    @pytest.fixture
    def quim(self, con):
        curso_id = crear(con, nrc="1001", asignatura="Química")
        esquema = quimica()
        servicio.guardar_esquema(con, curso_id, esquema, reglas_del_diseno(esquema))
        return curso_id

    def test_guardar_y_obtener(self, con, quim):
        esquema, reglas = servicio.obtener_esquema(con, quim)
        assert estructura(esquema.raiz) == estructura(quimica().raiz)
        assert len(reglas) == 4

    def test_copiar_esquema_de_otro_curso(self, con, quim):
        otro = crear(con, nrc="3003")
        copia, reglas = servicio.copiar_esquema_de(con, quim, otro)
        original, _ = servicio.obtener_esquema(con, quim)

        assert estructura(copia.raiz) == estructura(original.raiz)
        assert not {n.clave for n in copia.nodos()} & {n.clave for n in original.nodos()}
        assert validar_reglas(copia, reglas) == []
        assert len(estudiantes.listar_estudiantes(con, otro)) == 3  # no toca los estudiantes

    def test_plantilla_ida_y_vuelta(self, con, quim):
        pid = servicio.guardar_como_plantilla(con, quim, "Química")
        nuevo = crear(con, nrc="4004")
        esquema, reglas = servicio.aplicar_plantilla(con, pid, nuevo)

        assert estructura(esquema.raiz) == estructura(quimica().raiz)
        assert len(reglas) == 4
        assert validar_reglas(esquema, reglas) == []
        assert esquema.validar() == []

    def test_editar_el_curso_no_cambia_la_plantilla(self, con, quim):
        pid = servicio.guardar_como_plantilla(con, quim, "Química")
        esquema, reglas = servicio.obtener_esquema(con, quim)
        buscar(esquema, "Solemnes").nombre = "Pruebas"
        servicio.guardar_esquema(con, quim, esquema, reglas)

        plantilla = plantillas.obtener_plantilla(con, pid)
        assert buscar(plantilla.esquema, "Solemnes").peso == 36

    def test_nombre_repetido(self, con, quim):
        servicio.guardar_como_plantilla(con, quim, "Química")
        with pytest.raises(PlantillaExistente):
            servicio.guardar_como_plantilla(con, quim, " Química ")

        esquema, reglas = servicio.obtener_esquema(con, quim)
        esquema.agregar(buscar(esquema, "Solemnes").clave, nota("Solemne 3"))
        servicio.guardar_esquema(con, quim, esquema, reglas)
        servicio.guardar_como_plantilla(con, quim, "Química", sobrescribir=True)

        (resumen,) = plantillas.listar_plantillas(con)
        plantilla = plantillas.obtener_plantilla(con, resumen.id)
        assert "Solemne 3" in [n.nombre for n in plantilla.esquema.nodos()]

    def test_listar_y_eliminar(self, con, quim):
        servicio.guardar_como_plantilla(con, quim, "Química")
        servicio.guardar_como_plantilla(con, quim, "electricidad")
        nombres = [p.nombre for p in plantillas.listar_plantillas(con)]
        assert nombres == ["electricidad", "Química"]

        servicio.eliminar_plantilla(con, plantillas.listar_plantillas(con)[0].id)
        assert [p.nombre for p in plantillas.listar_plantillas(con)] == ["Química"]

    def test_plantilla_sin_nombre(self, con, quim):
        with pytest.raises(ValueError, match="nombre"):
            servicio.guardar_como_plantilla(con, quim, "   ")

    def test_aplicar_plantilla_reemplaza_el_esquema(self, con, quim):
        pid = servicio.guardar_como_plantilla(con, quim, "Química")
        elec = crear(con, nrc="5005")
        esquema = electricidad()
        servicio.guardar_esquema(con, elec, esquema, reglas_del_diseno(esquema))

        nuevo, _ = servicio.aplicar_plantilla(con, pid, elec)

        assert "Laboratorio recuperativo" in [n.nombre for n in nuevo.nodos()]
        assert "Minicontrol 1" not in [n.nombre for n in nuevo.nodos()]
        assert len(esquemas.cargar_reglas(con, elec)) == 4

    def test_esquema_de_curso_nuevo(self, con):
        curso_id = crear(con)
        esquema, _ = servicio.obtener_esquema(con, curso_id)
        assert estructura(esquema.raiz) == estructura(Esquema.vacio().raiz)
