"""Repos de grupos y notas (RUT ficticios, sin nombres reales)."""

from decimal import Decimal

import pytest
from ejemplos import buscar, quimica, reglas_del_diseno

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos, notas
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.decimales import NotaFueraDeRango
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio

D = Decimal
RUTS = ["111111111", "222222222", "123456785"]


def nuevo_curso(con, nrc):
    filas = [FilaListado(i + 2, r, f"Apellido {i}", f"Nombre {i}") for i, r in enumerate(RUTS)]
    curso = servicio.crear_curso_con_listado(
        con, asignatura="Química", nrc=nrc, semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema = quimica()
    esquema, _ = servicio.guardar_esquema(con, curso, esquema, reglas_del_diseno(esquema))
    return curso, esquema


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    curso_id, esquema = nuevo_curso(con, "1001")
    ests = [e.id for e in estudiantes_activos(con, curso_id)]
    agrupacion = grupos.agrupacion_por_nombre(con, curso_id, "Grupos")

    def hoja(nombre, n=0):
        return id_de_clave([x for x in esquema.nodos() if x.nombre == nombre][n].clave)

    return curso_id, esquema, ests, agrupacion, hoja


class TestGrupos:
    def test_la_agrupacion_por_defecto_ya_existe(self, con, curso):
        curso_id, _, _, agrupacion, _ = curso
        assert [a.nombre for a in grupos.listar_agrupaciones(con, curso_id)] == ["Grupos"]
        assert grupos.agrupacion_por_nombre(con, curso_id, "Grupos") == agrupacion

    def test_numeros_correlativos_y_titulo(self, con, curso):
        agrupacion = curso[3]
        g1 = grupos.crear_grupo(con, agrupacion.id)
        g2 = grupos.crear_grupo(con, agrupacion.id, "  Los   del fondo ")
        assert (g1.numero, g2.numero) == (1, 2)
        assert g2.titulo == "Grupo 2 · Los del fondo"
        grupos.eliminar_grupo(con, g2.id)
        assert grupos.crear_grupo(con, agrupacion.id).numero == 2

    def test_un_grupo_por_agrupacion(self, con, curso):
        _, _, ests, agrupacion, _ = curso
        g1 = grupos.crear_grupo(con, agrupacion.id)
        g2 = grupos.crear_grupo(con, agrupacion.id)
        grupos.asignar(con, g1.id, ests[0])
        grupos.asignar(con, g2.id, ests[0])  # se cambia, no se duplica
        assert grupos.grupo_de(con, agrupacion.id, ests[0]) == g2
        assert grupos.integrantes(con, g1.id) == []

    def test_eliminar_deja_sin_grupo(self, con, curso):
        _, _, ests, agrupacion, _ = curso
        g = grupos.crear_grupo(con, agrupacion.id)
        grupos.asignar(con, g.id, ests[0])
        grupos.eliminar_grupo(con, g.id)
        assert grupos.grupo_de(con, agrupacion.id, ests[0]) is None

    def test_no_mezcla_cursos(self, con, curso):
        agrupacion = curso[3]
        otro, _ = nuevo_curso(con, "2002")
        ajeno = estudiantes_activos(con, otro)[0].id
        g = grupos.crear_grupo(con, agrupacion.id)
        with pytest.raises(grupos.OtroCurso):
            grupos.asignar(con, g.id, ajeno)

    def test_mapa_de_grupos(self, con, curso):
        curso_id, _, ests, agrupacion, _ = curso
        g = grupos.crear_grupo(con, agrupacion.id)
        grupos.asignar(con, g.id, ests[1])
        assert grupos.mapa_de_grupos(con, curso_id) == {(agrupacion.id, ests[1]): g.id}


class TestNotas:
    def test_se_guarda_tal_como_se_ingreso(self, con, curso):
        _curso_id, _, ests, _, hoja = curso
        notas.poner_nota(con, ests[0], hoja("Solemne 1"), D("5.56"))
        guardada = notas.obtener_nota(con, ests[0], hoja("Solemne 1"))
        assert guardada.valor == D("5.56")
        assert guardada.origen is notas.Origen.MANUAL
        assert con.execute("SELECT valor FROM nota").fetchone()[0] == "5.56"

    def test_corregir_y_borrar(self, con, curso):
        _curso_id, _, ests, _, hoja = curso
        notas.poner_nota(con, ests[0], hoja("Solemne 1"), D("4.0"))
        notas.poner_nota(con, ests[0], hoja("Solemne 1"), D("4.5"))
        assert notas.obtener_nota(con, ests[0], hoja("Solemne 1")).valor == D("4.5")
        notas.borrar_nota(con, ests[0], hoja("Solemne 1"))
        assert notas.obtener_nota(con, ests[0], hoja("Solemne 1")) is None

    def test_fuera_de_rango(self, con, curso):
        _, _, ests, _, hoja = curso
        with pytest.raises(NotaFueraDeRango):
            notas.poner_nota(con, ests[0], hoja("Solemne 1"), D("7.5"))

    def test_no_en_nodos_calculados(self, con, curso):
        _, _, ests, _, hoja = curso
        with pytest.raises(notas.EvaluacionNoCalificable, match="se calcula"):
            notas.poner_nota(con, ests[0], hoja("Solemnes"), D("5.0"))

    def test_no_mezcla_cursos(self, con, curso):
        hoja = curso[4]
        otro, _ = nuevo_curso(con, "2002")
        ajeno = estudiantes_activos(con, otro)[0].id
        with pytest.raises(grupos.OtroCurso):
            notas.poner_nota(con, ajeno, hoja("Solemne 1"), D("5.0"))

    def test_notas_del_curso(self, con, curso):
        curso_id, _, ests, _, hoja = curso
        notas.poner_nota(con, ests[0], hoja("Solemne 1"), D("5.0"))
        otro, _ = nuevo_curso(con, "2002")
        assert list(notas.notas_del_curso(con, curso_id)) == [(ests[0], hoja("Solemne 1"))]
        assert notas.notas_del_curso(con, otro) == {}


class TestNotasDeGrupo:
    def test_nota_de_grupo_y_excepcion(self, con, curso):
        curso_id, _, ests, agrupacion, hoja = curso
        g = grupos.crear_grupo(con, agrupacion.id)
        informe = hoja("Informe")
        notas.poner_nota_grupo(con, g.id, informe, D("6.0"))
        notas.poner_nota(con, ests[0], informe, D("2.0"), notas.Origen.EXCEPCION_GRUPO)
        assert notas.notas_de_grupo_del_curso(con, curso_id) == {(g.id, informe): D("6.0")}
        assert notas.obtener_nota(con, ests[0], informe).origen is notas.Origen.EXCEPCION_GRUPO

    def test_solo_en_evaluaciones_grupales(self, con, curso):
        agrupacion, hoja = curso[3], curso[4]
        g = grupos.crear_grupo(con, agrupacion.id)
        with pytest.raises(notas.EvaluacionNoCalificable, match="es individual"):
            notas.poner_nota_grupo(con, g.id, hoja("Control de entrada"), D("5.0"))

    def test_con_la_agrupacion_de_la_evaluacion(self, con, curso):
        curso_id, _, _, _, hoja = curso
        otra = grupos.agrupacion_por_nombre(con, curso_id, "Grupos de proyecto")
        g = grupos.crear_grupo(con, otra.id)
        with pytest.raises(notas.EvaluacionNoCalificable, match="otra agrupación"):
            notas.poner_nota_grupo(con, g.id, hoja("Informe"), D("5.0"))

    def test_eliminar_el_grupo_borra_sus_notas(self, con, curso):
        curso_id, _, _, agrupacion, hoja = curso
        g = grupos.crear_grupo(con, agrupacion.id)
        notas.poner_nota_grupo(con, g.id, hoja("Informe"), D("6.0"))
        grupos.eliminar_grupo(con, g.id)
        assert notas.notas_de_grupo_del_curso(con, curso_id) == {}


def test_quitar_la_evaluacion_borra_sus_notas(con, curso):
    curso_id, esquema, ests, _, hoja = curso
    notas.poner_nota(con, ests[0], hoja("Solemne 2"), D("5.0"))
    esquema.quitar(buscar(esquema, "Solemne 2").clave)
    servicio.guardar_esquema(con, curso_id, esquema, [])
    assert notas.notas_del_curso(con, curso_id) == {}
