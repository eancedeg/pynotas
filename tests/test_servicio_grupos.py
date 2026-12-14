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


def curso_grande(con, n):
    from pynotas.dominio.rut import digito_verificador

    ruts = [f"{10_000_000 + i}{digito_verificador(str(10_000_000 + i))}" for i in range(n)]
    filas = [FilaListado(i + 2, r, f"Apellido {i:02d}", "N") for i, r in enumerate(ruts)]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="5005", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    return curso_id, [e.id for e in estudiantes_activos(con, curso_id)], agr


class TestEstructura:
    def test_cinco_de_cinco_y_cuatro_de_cuatro(self, con):
        curso_id, _, agr = curso_grande(con, 1)
        creados = sg.crear_estructura(con, agr, [(5, 5), (4, 4)])
        assert [g.numero for g in creados] == list(range(1, 10))
        assert [g.capacidad for g in creados] == [5] * 5 + [4] * 4
        assert [g.grupo.capacidad for g in sg.grupos_de(con, curso_id, agr)] == [5] * 5 + [4] * 4

    def test_se_agrega_despues_de_los_existentes(self, con):
        _, _, agr = curso_grande(con, 1)
        sg.crear_estructura(con, agr, [(2, 5)])
        assert [g.numero for g in sg.crear_estructura(con, agr, [(1, 3)])] == [3]

    @pytest.mark.parametrize("bloques", [[], [(0, 5)], [(2, 0)]])
    def test_datos_invalidos(self, con, bloques):
        _, _, agr = curso_grande(con, 1)
        with pytest.raises(ValueError):
            sg.crear_estructura(con, agr, bloques)

    def test_cambiar_cupo(self, con):
        curso_id, _, agr = curso_grande(con, 1)
        (g,) = sg.crear_estructura(con, agr, [(1, 5)])
        sg.cambiar_capacidad(con, g.id, 6)
        assert sg.grupos_de(con, curso_id, agr)[0].grupo.capacidad == 6
        with pytest.raises(ValueError):
            sg.cambiar_capacidad(con, g.id, 0)


class TestRelleno:
    def test_completa_los_grupos_armados_por_los_estudiantes(self, con):
        curso_id, ests, agr = curso_grande(con, 13)
        g1, g2, g3 = sg.crear_estructura(con, agr, [(2, 5), (1, 3)])
        sg.mover(con, ests[:3], agr, g1.id)  # se armaron solos: 3 de 5
        sg.mover(con, ests[3:4], agr, g2.id)  # 1 de 5
        # g3 vacío: 0 de 3. Cupos libres: 2 + 4 + 3 = 9; quedan 9 sin grupo.
        propuesta = sg.proponer_relleno(con, curso_id, agr, random.Random(7))
        assert propuesta.total == 9 and propuesta.sin_cupo == []
        assert {g: len(e) for g, e in propuesta.asignaciones.items()} == {
            g1.id: 2,
            g2.id: 4,
            g3.id: 3,
        }
        # nada se guardó todavía
        assert len(sg.sin_grupo(con, curso_id, agr)) == 9

        assert sg.confirmar_relleno(con, agr, propuesta.asignaciones) == 9
        assert sg.sin_grupo(con, curso_id, agr) == []
        tamanos = [len(g.integrantes) for g in sg.grupos_de(con, curso_id, agr)]
        assert tamanos == [5, 5, 3]

    def test_si_sobran_cupos_quedan_parejos(self, con):
        curso_id, _ests, agr = curso_grande(con, 9)
        sg.crear_estructura(con, agr, [(3, 5)])  # 15 cupos para 9
        propuesta = sg.proponer_relleno(con, curso_id, agr, random.Random(3))
        assert sorted(len(e) for e in propuesta.asignaciones.values()) == [3, 3, 3]

    def test_si_faltan_cupos_avisa(self, con):
        curso_id, _, agr = curso_grande(con, 7)
        sg.crear_estructura(con, agr, [(1, 5)])
        propuesta = sg.proponer_relleno(con, curso_id, agr)
        assert propuesta.total == 5
        assert len(propuesta.sin_cupo) == 2

    def test_grupos_sin_cupo_no_se_rellenan(self, con):
        curso_id, _, agr = curso_grande(con, 3)
        sg.crear_grupo(con, agr)  # creado a mano, sin cupo
        propuesta = sg.proponer_relleno(con, curso_id, agr)
        assert propuesta.total == 0
        assert propuesta.grupos_sin_cupo_definido == 1
        assert len(propuesta.sin_cupo) == 3

    def test_los_retirados_no_ocupan_cupo(self, con):
        curso_id, ests, agr = curso_grande(con, 4)
        (g,) = sg.crear_estructura(con, agr, [(1, 3)])
        sg.mover(con, ests[:2], agr, g.id)
        servicio.retirar_estudiante(con, ests[0])  # queda 1 activo en el grupo
        propuesta = sg.proponer_relleno(con, curso_id, agr)
        assert propuesta.total == 2  # caben 2 de los 2 activos sin grupo

    def test_al_azar_de_verdad(self, con):
        curso_id, _, agr = curso_grande(con, 12)
        sg.crear_estructura(con, agr, [(3, 4)])
        repartos = {
            tuple(sorted(tuple(sorted(e.id for e in v))
                         for v in sg.proponer_relleno(con, curso_id, agr).asignaciones.values()))
            for _ in range(5)
        }  # fmt: skip
        assert len(repartos) > 1


def test_sugerir_estructura_para_el_curso(con):
    curso_id, ests, agr = curso_grande(con, 37)
    servicio.retirar_estudiante(con, ests[0])  # quedan 36 activos
    n, bloques = sg.sugerir_estructura(con, curso_id, 4, 5)
    assert (n, bloques) == (36, [(4, 5), (4, 4)])
    creados = sg.crear_estructura(con, agr, bloques)
    assert sum(g.capacidad for g in creados) == 36
