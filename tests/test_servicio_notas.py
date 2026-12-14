"""Servicio de notas: ingresar, notas efectivas y cálculo del curso (datos ficticios)."""

from decimal import Decimal

import pytest

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.db.repos.notas import EvaluacionNoCalificable, obtener_nota
from pynotas.dominio.decimales import NotaFueraDeRango, ValorDecimalInvalido
from pynotas.dominio.motor import Ausencia
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import notas as sn
from pynotas.servicios.notas import Fuente

D = Decimal
RUTS = ["111111111", "222222222", "123456785"]


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    """Electricidad con tres estudiantes: A, B (mismo grupo) y C (sin grupo)."""
    filas = [FilaListado(i + 2, r, f"Apellido {'ABC'[i]}", "N") for i, r in enumerate(RUTS)]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    a, b, c = (e.id for e in estudiantes_activos(con, curso_id))
    agrupacion = grupos.agrupacion_por_nombre(con, curso_id, "Grupos")
    with con:
        g = grupos.crear_grupo(con, agrupacion.id)
        grupos.asignar(con, g.id, a)
        grupos.asignar(con, g.id, b)

    def ev(nombre):
        return id_de_clave(next(n for n in esquema.nodos() if n.nombre == nombre).clave)

    def clave(nombre):
        return next(n for n in esquema.nodos() if n.nombre == nombre).clave

    return curso_id, (a, b, c), g, ev, clave


def fila(calculo, estudiante_id):
    return next(f for f in calculo.filas if f.estudiante.id == estudiante_id)


class TestIngresar:
    def test_con_coma(self, con, curso):
        _, (a, _, _), _, ev, _ = curso
        sn.ingresar_nota(con, a, ev("Solemne 1"), " 5,56 ")
        assert obtener_nota(con, a, ev("Solemne 1")).valor == D("5.56")

    def test_vacio_borra(self, con, curso):
        _, (a, _, _), _, ev, _ = curso
        sn.ingresar_nota(con, a, ev("Solemne 1"), "5,0")
        sn.ingresar_nota(con, a, ev("Solemne 1"), "  ")
        assert obtener_nota(con, a, ev("Solemne 1")) is None

    @pytest.mark.parametrize(
        ("texto", "error"), [("8", NotaFueraDeRango), ("0,5", NotaFueraDeRango),
                             ("cinco", ValorDecimalInvalido)],
    )  # fmt: skip
    def test_invalida_no_guarda(self, con, curso, texto, error):
        _, (a, _, _), _, ev, _ = curso
        with pytest.raises(error):
            sn.ingresar_nota(con, a, ev("Solemne 1"), texto)
        assert obtener_nota(con, a, ev("Solemne 1")) is None

    def test_se_guarda_de_inmediato(self, con, curso):
        _, (a, _, _), _, ev, _ = curso
        sn.ingresar_nota(con, a, ev("Solemne 1"), "5")
        assert not con.in_transaction

    def test_volver_a_la_nota_del_grupo(self, con, curso):
        _, (a, _, _), g, ev, clave = curso
        sn.ingresar_nota_grupo(con, g.id, ev("Entrega 1"), "6,0")
        sn.ingresar_nota(con, a, ev("Entrega 1"), "2,0")
        assert fila(sn.calcular_curso(con, curso[0]), a).celdas[clave("Entrega 1")].fuente is (
            Fuente.EXCEPCION
        )
        sn.volver_a_nota_del_grupo(con, a, ev("Entrega 1"))
        celda = fila(sn.calcular_curso(con, curso[0]), a).celdas[clave("Entrega 1")]
        assert (celda.valor, celda.fuente) == (D("6.0"), Fuente.GRUPO)

    def test_volver_al_grupo_solo_en_grupales(self, con, curso):
        _, (a, _, _), _, ev, _ = curso
        with pytest.raises(EvaluacionNoCalificable):
            sn.volver_a_nota_del_grupo(con, a, ev("Solemne 1"))


class TestNotasEfectivas:
    def test_fuentes(self, con, curso):
        curso_id, (a, b, c), g, ev, clave = curso
        sn.ingresar_nota(con, a, ev("Solemne 1"), "4,3")
        sn.ingresar_nota_grupo(con, g.id, ev("Entrega 1"), "6,0")
        sn.ingresar_nota(con, b, ev("Entrega 1"), "3,0")  # excepción
        calculo = sn.calcular_curso(con, curso_id)

        def celda(est, nombre):
            x = fila(calculo, est).celdas[clave(nombre)]
            return x.valor, x.fuente

        assert celda(a, "Solemne 1") == (D("4.3"), Fuente.INDIVIDUAL)
        assert celda(b, "Solemne 1") == (None, Fuente.VACIA)
        assert celda(a, "Entrega 1") == (D("6.0"), Fuente.GRUPO)
        assert celda(b, "Entrega 1") == (D("3.0"), Fuente.EXCEPCION)
        assert celda(c, "Entrega 1") == (None, Fuente.SIN_GRUPO)
        assert celda(a, "Entrega 2") == (None, Fuente.VACIA)  # el grupo aún no tiene nota
        assert fila(calculo, a).celdas[clave("Entrega 1")].grupo_id == g.id

    def test_sin_grupo_con_excepcion(self, con, curso):
        curso_id, (_, _, c), _, ev, clave = curso
        sn.ingresar_nota(con, c, ev("Entrega 1"), "5,0")
        celda = fila(sn.calcular_curso(con, curso_id), c).celdas[clave("Entrega 1")]
        assert (celda.valor, celda.fuente, celda.grupo_id) == (D("5.0"), Fuente.EXCEPCION, None)


class TestCalcularCurso:
    def test_resultado_por_estudiante(self, con, curso):
        curso_id, (a, _, c), g, ev, clave = curso
        ingresadas = [
            ("Solemne 1", "4,3"), ("Solemne 2", "5,6"), ("Minicontrol 1", "5"),
            ("Minicontrol 2", "6"), ("Presentación", "6"), ("Examen final", "4"),
        ]  # fmt: skip
        for nombre, nota in ingresadas:
            sn.ingresar_nota(con, a, ev(nombre), nota)
        sn.ingresar_nota_grupo(con, g.id, ev("Entrega 1"), "5,5")
        sn.ingresar_nota_grupo(con, g.id, ev("Entrega 2"), "6,2")
        calculo = sn.calcular_curso(con, curso_id)
        assert calculo.error is None
        r = fila(calculo, a).resultado
        assert r.calculo[clave("Solemnes")].valor == D("5.0")
        # NP = (1,8 + 0,77 + 1,2) / 0,7 = 5,39 → 5,4: se exime y su final es la NP
        assert (r.np, r.eximido, r.final) == (D("5.4"), True, D("5.4"))
        assert r.faltantes == ()
        # C no tiene nada: todo cuenta 1,0 y las entregas, «sin grupo»
        rc = fila(calculo, c).resultado
        assert rc.final == D("1.0")
        assert {f.nombre: f.motivo for f in rc.faltantes}["Entrega 1"] is Ausencia.SIN_GRUPO

    def test_retirados_fuera(self, con, curso):
        curso_id, (a, b, c), _, _, _ = curso
        servicio.retirar_estudiante(con, b)
        assert [f.estudiante.id for f in sn.calcular_curso(con, curso_id).filas] == [a, c]
        todos = sn.calcular_curso(con, curso_id, incluir_retirados=True)
        assert [f.estudiante.id for f in todos.filas] == [a, b, c]

    def test_esquema_vacio(self, con):
        lista = Listado("l.xlsx", "W", [FilaListado(2, RUTS[0], "A", "N")], [])
        curso_id = servicio.crear_curso_con_listado(
            con, asignatura="X", nrc="9", semestre="2026-2", listado=lista
        )
        calculo = sn.calcular_curso(con, curso_id)
        assert "no tiene evaluaciones" in calculo.error
        assert calculo.filas[0].resultado is None
