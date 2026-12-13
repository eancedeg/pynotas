"""Pruebas de guardar y cargar el esquema y sus reglas en la base."""

import sqlite3

import pytest
from ejemplos import buscar, electricidad, quimica, reglas_del_diseno

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import cursos, estudiantes
from pynotas.db.repos.esquemas import cargar_esquema, cargar_reglas, guardar_esquema, id_de_clave
from pynotas.dominio.esquema import Esquema, Modo, nota, promedio
from pynotas.dominio.reglas import NotaRequerida, Recuperativa, validar_reglas


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    return cursos.crear_curso(con, asignatura="Química", nrc="2002", semestre="2026-2")


def estructura(nodo):
    """El árbol sin claves, para comparar esquemas guardados y recargados."""
    return (
        nodo.nombre,
        nodo.tipo,
        nodo.peso,
        nodo.modo,
        nodo.agrupacion,
        nodo.redondeo,
        nodo.decimales,
        tuple(estructura(h) for h in nodo.hijos),
    )


def guardar(con, curso, esquema, reglas=None):
    with con:
        return guardar_esquema(con, curso, esquema, reglas or [])


def poner_nota(con, curso, evaluacion_clave, valor="5.0", rut="123456785"):
    fila = con.execute(
        "SELECT id FROM estudiante WHERE curso_id = ? AND rut = ?", (curso, rut)
    ).fetchone()
    est = (
        fila["id"]
        if fila
        else estudiantes.agregar_estudiante(
            con, curso, rut=rut, apellidos="Ficticio", nombres="Estudiante"
        )
    )
    con.execute(
        "INSERT INTO nota (estudiante_id, evaluacion_id, valor) VALUES (?, ?, ?)",
        (est, id_de_clave(evaluacion_clave), valor),
    )


def contar(con, tabla):
    return con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0]


class TestIdaYVuelta:
    def test_curso_sin_esquema(self, con, curso):
        assert cargar_esquema(con, curso) is None
        assert cargar_reglas(con, curso) == []

    def test_quimica_con_sus_reglas(self, con, curso):
        original = quimica()
        reglas = reglas_del_diseno(original)

        esquema, reglas_guardadas = guardar(con, curso, original, reglas)

        assert estructura(esquema.raiz) == estructura(original.raiz)
        assert all(id_de_clave(n.clave) is not None for n in esquema.nodos())
        assert len(reglas_guardadas) == 4
        assert validar_reglas(esquema, reglas_guardadas) == []
        assert esquema.validar() == []

        recargado = cargar_esquema(con, curso)
        assert estructura(recargado.raiz) == estructura(original.raiz)
        assert cargar_reglas(con, curso) == reglas_guardadas

    def test_las_reglas_apuntan_a_las_mismas_evaluaciones(self, con, curso):
        original = quimica()
        esquema, reglas = guardar(con, curso, original, reglas_del_diseno(original))
        recup_lab = reglas[-1]
        assert esquema.buscar(recup_lab.nodo).nombre == "Laboratorio"
        assert esquema.buscar(recup_lab.recuperativa).nombre == "Laboratorio recuperativo"

    def test_una_sola_agrupacion_grupos(self, con, curso):
        esquema, _ = guardar(con, curso, quimica())
        assert contar(con, "agrupacion") == 1
        informe = buscar(esquema, "Informe")
        assert (informe.modo, informe.agrupacion) == (Modo.GRUPAL, "Grupos")

    def test_regla_inactiva(self, con, curso):
        original = electricidad()
        examen = buscar(original, "Examen final").clave
        _, reglas = guardar(con, curso, original, [NotaRequerida(examen, activa=False)])
        assert reglas[0].activa is False

    def test_no_toca_otros_cursos(self, con, curso):
        otro = cursos.crear_curso(con, asignatura="Electricidad", nrc="1001", semestre="2026-2")
        esquema_otro, _ = guardar(con, otro, electricidad())
        guardar(con, curso, quimica())
        guardar(con, curso, Esquema.vacio())
        assert estructura(cargar_esquema(con, otro).raiz) == estructura(esquema_otro.raiz)


class TestEditarSinPerderNotas:
    @pytest.fixture
    def guardado(self, con, curso):
        original = electricidad()
        return guardar(con, curso, original, reglas_del_diseno(original))

    def test_ids_estables_al_editar(self, con, curso, guardado):
        esquema, reglas = guardado
        ids_antes = {n.nombre: n.clave for n in esquema.nodos()}

        buscar(esquema, "Laboratorio").nombre = "Laboratorios"
        solemnes = buscar(esquema, "Solemnes")
        solemnes.hijos.reverse()  # reordenar hermanos
        esquema.agregar(buscar(esquema, "Laboratorios").clave, nota("Minicontrol 3"))
        nuevo, _ = guardar(con, curso, esquema, reglas)

        assert buscar(nuevo, "Laboratorios").clave == ids_antes["Laboratorio"]
        assert [h.nombre for h in buscar(nuevo, "Solemnes").hijos] == [
            "Recuperativa",
            "Solemne 2",
            "Solemne 1",
        ]
        assert buscar(nuevo, "Solemne 1").clave == ids_antes["Solemne 1"]
        assert id_de_clave(buscar(nuevo, "Minicontrol 3").clave) is not None

    def test_las_notas_sobreviven_a_la_edicion(self, con, curso, guardado):
        esquema, reglas = guardado
        poner_nota(con, curso, buscar(esquema, "Solemne 1").clave, "4.3")

        buscar(esquema, "Solemne 1").nombre = "Prueba 1"
        guardar(con, curso, esquema, reglas)

        assert con.execute("SELECT valor FROM nota").fetchone()["valor"] == "4.3"

    def test_mover_a_otra_rama_conserva_el_id_y_la_nota(self, con, curso, guardado):
        esquema, _ = guardado
        presentacion = buscar(esquema, "Presentación")
        poner_nota(con, curso, presentacion.clave, "6.0")

        esquema.mover(presentacion.clave, esquema.raiz.clave)
        presentacion.peso = None
        nuevo, _ = guardar(con, curso, esquema, [])

        assert buscar(nuevo, "Presentación").clave == presentacion.clave
        assert contar(con, "nota") == 1

    def test_quitar_borra_la_evaluacion_y_sus_notas(self, con, curso, guardado):
        esquema, reglas = guardado
        poner_nota(con, curso, buscar(esquema, "Minicontrol 2").clave)
        poner_nota(con, curso, buscar(esquema, "Solemne 1").clave)

        esquema.quitar(buscar(esquema, "Laboratorio").clave)
        nuevo, _ = guardar(con, curso, esquema, [r for r in reglas if r.tipo.value != "eximicion"])

        assert "Minicontrol 2" not in [n.nombre for n in nuevo.nodos()]
        assert contar(con, "evaluacion") == len(nuevo.nodos())
        assert contar(con, "nota") == 1

    def test_mover_una_rama_y_quitar_su_padre(self, con, curso, guardado):
        """Un hijo que se saca de un nodo que se borra no debe borrarse con él."""
        esquema, _ = guardado
        lab = buscar(esquema, "Laboratorio")
        mc1 = buscar(esquema, "Minicontrol 1")
        esquema.mover(mc1.clave, buscar(esquema, "Solemnes").clave)
        esquema.quitar(lab.clave)
        nuevo, _ = guardar(con, curso, esquema, [])
        assert buscar(nuevo, "Minicontrol 1").clave == mc1.clave

    def test_otra_raiz_reemplaza_todo(self, con, curso, guardado):
        esquema, _ = guardado
        poner_nota(con, curso, buscar(esquema, "Solemne 1").clave)

        nuevo, reglas = guardar(con, curso, quimica())

        assert estructura(nuevo.raiz) == estructura(quimica().raiz)
        assert reglas == []
        assert contar(con, "nota") == 0
        assert contar(con, "evaluacion") == len(nuevo.nodos())


class TestErrores:
    def test_regla_con_evaluacion_ajena_no_guarda_nada(self, con, curso):
        esquema, _ = guardar(con, curso, electricidad())
        otra = Recuperativa("n-no-existe", buscar(esquema, "Solemne 1").clave)
        buscar(esquema, "Solemnes").nombre = "Cambiado"
        with pytest.raises(ValueError, match="no están en el esquema"):
            guardar(con, curso, esquema, [otra])
        assert buscar(cargar_esquema(con, curso), "Solemnes").nombre == "Solemnes"

    def test_falla_a_mitad_y_no_queda_nada_a_medias(self, con, curso):
        guardar(con, curso, electricidad())
        antes = estructura(cargar_esquema(con, curso).raiz)

        roto = Esquema(promedio("Nota final", [nota("A"), nota("B", modo=Modo.GRUPAL)]))
        with pytest.raises(sqlite3.IntegrityError):
            guardar(con, curso, roto)

        assert estructura(cargar_esquema(con, curso).raiz) == antes
