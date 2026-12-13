"""Servicio de grupos: mover, eliminar y armar al azar sin alterar notas puestas."""

import random
from decimal import Decimal

import pytest

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.db.repos.notas import Origen, obtener_nota
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg
from pynotas.servicios import notas as sn
from pynotas.servicios.notas import Fuente

D = Decimal


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    from pynotas.dominio.rut import digito_verificador

    ruts = [f"{n}{digito_verificador(str(n))}" for n in (11111111, 22222222, 12345678, 9999999)]
    filas = [FilaListado(i + 2, r, f"Apellido {'ABCD'[i]}", "N") for i, r in enumerate(ruts)]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    ests = [e.id for e in estudiantes_activos(con, curso_id)]
    agrupacion = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id

    def ev(nombre):
        return id_de_clave(next(n for n in esquema.nodos() if n.nombre == nombre).clave)

    def clave(nombre):
        return next(n for n in esquema.nodos() if n.nombre == nombre).clave

    return curso_id, ests, agrupacion, ev, clave


def celda(con, curso_id, est, clave):
    fila = next(f for f in sn.calcular_curso(con, curso_id).filas if f.estudiante.id == est)
    c = fila.celdas[clave]
    return c.valor, c.fuente


class TestMover:
    def test_mover_varios_y_sin_grupo(self, con, curso):
        curso_id, (a, b, c, d), agr, _, _ = curso
        g = sg.crear_grupo(con, agr)
        assert sg.mover(con, [a, b], agr, g.id) == 0
        assert [e.id for e in sg.sin_grupo(con, curso_id, agr)] == [c, d]
        sg.mover(con, [a], agr, None)
        (gi,) = sg.grupos_de(con, curso_id, agr)
        assert [e.id for e in gi.integrantes] == [b]

    def test_cambiar_de_grupo_conserva_las_notas_puestas(self, con, curso):
        curso_id, (a, b, _, _), agr, ev, clave = curso
        g1, g2 = sg.crear_grupo(con, agr), sg.crear_grupo(con, agr)
        sg.mover(con, [a, b], agr, g1.id)
        sn.ingresar_nota_grupo(con, g1.id, ev("Entrega 1"), "6,0")
        sn.ingresar_nota_grupo(con, g2.id, ev("Entrega 1"), "3,0")

        assert sg.notas_que_se_conservan(con, [a], agr) == 1
        assert sg.mover(con, [a], agr, g2.id) == 1

        # Entrega 1 ya calificada: conserva el 6,0 de su grupo anterior
        assert celda(con, curso_id, a, clave("Entrega 1")) == (D("6.0"), Fuente.EXCEPCION)
        assert obtener_nota(con, a, ev("Entrega 1")).origen is Origen.EXCEPCION_GRUPO
        # Entrega 2, calificada después: viene de su grupo nuevo
        sn.ingresar_nota_grupo(con, g2.id, ev("Entrega 2"), "5,0")
        assert celda(con, curso_id, a, clave("Entrega 2")) == (D("5.0"), Fuente.GRUPO)
        # A su excompañero no le cambia nada
        assert celda(con, curso_id, b, clave("Entrega 1")) == (D("6.0"), Fuente.GRUPO)

    def test_no_pisa_una_excepcion_existente(self, con, curso):
        _, (a, _, _, _), agr, ev, _ = curso
        g1 = sg.crear_grupo(con, agr)
        sg.mover(con, [a], agr, g1.id)
        sn.ingresar_nota_grupo(con, g1.id, ev("Entrega 1"), "6,0")
        sn.ingresar_nota(con, a, ev("Entrega 1"), "2,0")
        assert sg.mover(con, [a], agr, None) == 0
        nota = obtener_nota(con, a, ev("Entrega 1"))
        assert (nota.valor, nota.origen) == (D("2.0"), Origen.MANUAL)

    def test_moverse_al_mismo_grupo_no_hace_nada(self, con, curso):
        _, (a, _, _, _), agr, ev, _ = curso
        g = sg.crear_grupo(con, agr)
        sg.mover(con, [a], agr, g.id)
        sn.ingresar_nota_grupo(con, g.id, ev("Entrega 1"), "6,0")
        assert sg.mover(con, [a], agr, g.id) == 0
        assert obtener_nota(con, a, ev("Entrega 1")) is None

    def test_grupo_de_otra_agrupacion(self, con, curso):
        curso_id, (a, *_), agr, _, _ = curso
        with con:
            otra = grupos.agrupacion_por_nombre(con, curso_id, "Otra").id
        g = sg.crear_grupo(con, otra)
        with pytest.raises(ValueError, match="otra agrupación"):
            sg.mover(con, [a], agr, g.id)


def test_eliminar_grupo_conserva_las_notas(con, curso):
    curso_id, (a, b, _, _), agr, ev, clave = curso
    g = sg.crear_grupo(con, agr)
    sg.mover(con, [a, b], agr, g.id)
    sn.ingresar_nota_grupo(con, g.id, ev("Entrega 1"), "6,0")
    assert sg.notas_que_se_conservan_al_eliminar(con, g.id) == 2
    assert sg.eliminar_grupo(con, g.id) == 2
    assert sg.grupos_de(con, curso_id, agr) == []
    assert celda(con, curso_id, a, clave("Entrega 1")) == (D("6.0"), Fuente.EXCEPCION)


def test_retirados_conservan_su_grupo_pero_no_aparecen_sin_grupo(con, curso):
    curso_id, (a, b, _, _), agr, _, _ = curso
    g = sg.crear_grupo(con, agr)
    sg.mover(con, [a], agr, g.id)
    servicio.retirar_estudiante(con, a)
    servicio.retirar_estudiante(con, b)
    assert [e.id for e in sg.grupos_de(con, curso_id, agr)[0].integrantes] == [a]
    assert b not in [e.id for e in sg.sin_grupo(con, curso_id, agr)]


class TestAlAzar:
    @pytest.mark.parametrize(
        ("n", "tamano", "tamanos"),
        [(10, 3, [3, 3, 2, 2]), (9, 3, [3, 3, 3]), (4, 5, [4]), (7, 2, [2, 2, 2, 1])],
    )
    def test_reparto_parejo(self, n, tamano, tamanos):
        propuesta = sg.proponer_al_azar(list(range(n)), tamano, random.Random(1))
        assert sorted((len(g) for g in propuesta), reverse=True) == tamanos
        assert sorted(x for g in propuesta for x in g) == list(range(n))

    def test_tamano_invalido(self):
        with pytest.raises(ValueError):
            sg.proponer_al_azar([1], 0)

    def test_crear_la_propuesta(self, con, curso):
        curso_id, ests, agr, _, _ = curso
        propuesta = sg.proponer_al_azar(sg.sin_grupo(con, curso_id, agr), 2)
        creados = sg.crear_grupos_propuestos(con, agr, propuesta)
        assert [g.numero for g in creados] == [1, 2]
        assert sg.sin_grupo(con, curso_id, agr) == []
        assert sorted(
            e.id for g in sg.grupos_de(con, curso_id, agr) for e in g.integrantes
        ) == sorted(ests)
