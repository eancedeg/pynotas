"""Publicar notas: columnas elegibles, valores, desorden y anonimato (datos ficticios)."""

import random
from datetime import date

import pytest

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.rut import digito_verificador
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg
from pynotas.servicios import notas as sn
from pynotas.servicios import publicacion as pub


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


def crear(con, n=4, plantilla=0):
    filas = [
        FilaListado(i + 2, f"{r}{digito_verificador(str(r))}", f"Apellido{i}", f"Nombre{i}")
        for i, r in enumerate(range(16_000_000, 16_000_000 + n))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, reglas = servicio.aplicar_esquema(
        con, curso_id, *PLANTILLAS_INCLUIDAS[plantilla].crear()
    )
    return curso_id, esquema, reglas


@pytest.fixture
def curso(con):
    curso_id, esquema, _ = crear(con)
    hojas = {n.nombre: id_de_clave(n.clave) for n in esquema.hojas()}
    ests = estudiantes_activos(con, curso_id)
    notas = {
        # estudiante 0: eximido (todo alto, sin examen)
        0: {"Solemne 1": "6,0", "Solemne 2": "6,4", "Minicontrol 1": "6,0",
            "Minicontrol 2": "6,0", "Presentación": "6,0"},
        # estudiante 1: imposible
        1: {"Solemne 1": "1,0", "Solemne 2": "1,5", "Minicontrol 1": "1,0",
            "Minicontrol 2": "1,0", "Presentación": "1,0"},
        # estudiante 2: le falta la Solemne 2; Solemne 1 con dos decimales
        2: {"Solemne 1": "5,56", "Minicontrol 1": "5,0", "Minicontrol 2": "5,0",
            "Presentación": "5,0"},
        # estudiante 3: completo, debe rendir examen
        3: {"Solemne 1": "4,3", "Solemne 2": "5,6", "Minicontrol 1": "4,0",
            "Minicontrol 2": "4,0", "Presentación": "4,5"},
    }  # fmt: skip
    for i, notas_i in notas.items():
        for hoja, valor in notas_i.items():
            sn.ingresar_nota(con, ests[i].id, hojas[hoja], valor)
    # Entregas grupales: un grupo con todos, 5,5 y 6,2 → 5,99
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    (g,) = sg.crear_estructura(con, agr, [(1, 4)])
    sg.mover(con, [e.id for e in ests], agr, g.id)
    sn.ingresar_nota_grupo(con, g.id, hojas["Entrega 1"], "5,5")
    sn.ingresar_nota_grupo(con, g.id, hojas["Entrega 2"], "6,2")
    return curso_id, esquema, ests


def clave(esquema, nombre):
    return next(n.clave for n in esquema.nodos() if n.nombre == nombre)


def por_rut(publicacion):
    return {f.rut: f.valores for f in publicacion.filas}


def rut(estudiante):
    from pynotas.dominio.rut import formatear

    return formatear(estudiante.rut)


class TestColumnasElegibles:
    def test_arbol_sin_raiz_y_luego_especiales(self, con):
        _, esquema, reglas = crear(con)
        titulos = [c.titulo for c in pub.columnas_elegibles(esquema, reglas)]
        assert titulos[:4] == ["Solemne 1", "Solemne 2", "Recuperativa", "Nota final Solemne"]
        assert "Nota final" in titulos and titulos.count("Nota final") == 1
        assert titulos[-4:] == ["NP", "Eximido", "Nota requerida", "Nota final"]

    def test_nombres_repetidos_llevan_el_padre(self, con):
        _, esquema, reglas = crear(con, plantilla=1)  # Química
        titulos = [c.titulo for c in pub.columnas_elegibles(esquema, reglas)]
        assert "Laboratorio 1 · Informe" in titulos

    def test_sin_reglas_de_examen_solo_nota_final(self, con):
        _, esquema, _ = crear(con)
        especiales = [c.titulo for c in pub.columnas_elegibles(esquema, []) if c.nodo is None]
        assert especiales == ["Nota final"]


class TestArmar:
    def test_solo_rut_y_columnas_sin_nombres(self, con, curso):
        curso_id, esquema, ests = curso
        p = pub.armar_publicacion(con, curso_id, [clave(esquema, "Solemne 1")])
        assert p.encabezados == ["RUT", "Solemne 1"]
        assert sorted(f.rut for f in p.filas) == sorted(rut(e) for e in ests)
        texto = repr(p.textos())
        assert not any(e.apellidos in texto or e.nombres in texto for e in ests)

    def test_columnas_en_orden_del_arbol(self, con, curso):
        curso_id, esquema, _ = curso
        p = pub.armar_publicacion(
            con, curso_id, [pub.FINAL, clave(esquema, "Solemnes"), clave(esquema, "Solemne 2")]
        )
        assert p.encabezados == ["RUT", "Solemne 2", "Nota final Solemne", "Nota final"]

    def test_notas_con_dos_decimales_y_vacias(self, con, curso):
        curso_id, esquema, ests = curso
        p = pub.armar_publicacion(
            con, curso_id, [clave(esquema, "Solemne 1"), clave(esquema, "Solemne 2")]
        )
        valores = por_rut(p)
        assert [v.texto for v in valores[rut(ests[2])]] == ["5,56", ""]  # como se ingresó
        assert [v.texto for v in valores[rut(ests[0])]] == ["6,00", "6,40"]

    def test_resultado_sin_redondear_y_notas_de_grupo(self, con, curso):
        curso_id, esquema, ests = curso
        p = pub.armar_publicacion(
            con, curso_id, [clave(esquema, "Entrega 1"), clave(esquema, "Entregas")]
        )
        assert [v.texto for v in por_rut(p)[rut(ests[0])]] == ["5,50", "5,99"]

    def test_provisorios_vacios_por_defecto(self, con, curso):
        curso_id, esquema, ests = curso
        p = pub.armar_publicacion(con, curso_id, [clave(esquema, "Solemnes")])
        sin_s2 = por_rut(p)[rut(ests[2])][0]
        assert sin_s2.texto == "" and sin_s2.provisorio and sin_s2.omitido
        assert por_rut(p)[rut(ests[3])][0].texto == "5,0"  # 4,3 y 5,6 dan 5,0
        assert p.provisorios() == {"Nota final Solemne": 1}

    def test_provisorios_si_se_piden(self, con, curso):
        curso_id, esquema, ests = curso
        p = pub.armar_publicacion(
            con, curso_id, [clave(esquema, "Solemnes")], incluir_provisorios=True
        )
        valor = por_rut(p)[rut(ests[2])][0]
        assert valor.texto == "3,3" and valor.provisorio and not valor.omitido  # (5,6+1)/2

    def test_np_eximido_requerida_y_final(self, con, curso):
        curso_id, _, ests = curso
        p = pub.armar_publicacion(con, curso_id, [pub.NP, pub.EXIMIDO, pub.REQUERIDA, pub.FINAL])
        v = {r: [x.texto for x in vals] for r, vals in por_rut(p).items()}
        eximido, imposible = v[rut(ests[0])], v[rut(ests[1])]
        assert eximido[1:3] == ["Sí", "Eximido"] and eximido[3] == eximido[0]
        assert imposible[1:3] == ["No", "Imposible"]
        # sin examen, la nota final de quien debe rendirlo es provisoria: vacía
        assert v[rut(ests[3])][3] == ""

    def test_examen_con_dos_decimales(self, con, curso):
        curso_id, esquema, ests = curso
        examen = id_de_clave(clave(esquema, "Examen final"))
        sn.ingresar_nota(con, ests[3].id, examen, "4,98")
        p = pub.armar_publicacion(
            con, curso_id, [clave(esquema, "Examen final"), pub.NP, pub.REQUERIDA, pub.FINAL]
        )
        examen_txt, np_txt, requerida, final = (v.texto for v in por_rut(p)[rut(ests[3])])
        assert examen_txt == "4,98"  # como se ingresó; en el cálculo cuenta 5,0
        assert all(len(x.split(",")[1]) == 1 for x in (np_txt, requerida, final))

    def test_examen_de_un_eximido_no_se_publica(self, con, curso):
        curso_id, esquema, ests = curso
        examen = id_de_clave(clave(esquema, "Examen final"))
        sn.ingresar_nota(con, ests[0].id, examen, "2,0")
        p = pub.armar_publicacion(con, curso_id, [clave(esquema, "Examen final")])
        assert por_rut(p)[rut(ests[0])][0].texto == ""

    def test_sin_eximidos_y_solo_eximidos(self, con, curso):
        curso_id, _, ests = curso
        claves = [pub.REQUERIDA]
        todos = pub.armar_publicacion(con, curso_id, claves)
        sin = pub.armar_publicacion(con, curso_id, claves, eximidos=pub.SIN_EXIMIDOS)
        solo = pub.armar_publicacion(con, curso_id, claves, eximidos=pub.SOLO_EXIMIDOS)
        assert rut(ests[0]) in por_rut(solo) and rut(ests[0]) not in por_rut(sin)
        assert len(sin.filas) + len(solo.filas) == len(todos.filas)
        assert all(v[0].texto == "Eximido" for v in por_rut(solo).values())
        assert "Estudiantes eximidos" in solo.subtitulo
        assert "eximidos" not in sin.subtitulo and "eximidos" not in todos.subtitulo

    def test_opcion_de_eximidos_desconocida(self, con, curso):
        with pytest.raises(ValueError, match="eximidos"):
            pub.armar_publicacion(con, curso[0], [pub.FINAL], eximidos="algunos")

    def test_retirados_no_aparecen(self, con, curso):
        curso_id, esquema, ests = curso
        servicio.retirar_estudiante(con, ests[1].id)
        p = pub.armar_publicacion(con, curso_id, [clave(esquema, "Solemne 1")])
        assert rut(ests[1]) not in por_rut(p) and len(p.filas) == 3

    def test_titulo_y_subtitulo(self, con, curso):
        curso_id, esquema, _ = curso
        p = pub.armar_publicacion(
            con, curso_id, [clave(esquema, "Solemne 1"), pub.FINAL], fecha=date(2026, 12, 14)
        )
        assert p.titulo == "Electricidad (NRC 1001)"
        assert p.subtitulo == "Semestre 2026-2 · Solemne 1, Nota final · 14-12-2026"

    def test_sin_columnas(self, con, curso):
        with pytest.raises(pub.SinColumnas):
            pub.armar_publicacion(con, curso[0], [])

    def test_esquema_que_no_se_calcula(self, con):
        curso_id = servicio.crear_curso_con_listado(
            con, asignatura="X", nrc="9", semestre="2026-2",
            listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
        )  # fmt: skip
        with pytest.raises(pub.EsquemaSinCalcular):
            pub.armar_publicacion(con, curso_id, [pub.FINAL])


class TestDesorden:
    def test_usa_system_random_por_defecto(self, con, curso, monkeypatch):
        usados = []

        class Registro(random.Random):
            def shuffle(self, x):
                usados.append(len(x))
                x.reverse()

        monkeypatch.setattr(pub.random, "SystemRandom", Registro)
        pub.armar_publicacion(con, curso[0], [pub.FINAL])
        assert usados == [4]

    def test_cada_publicacion_en_otro_orden(self, con):
        curso_id, _, _ = crear(con, n=30)
        ordenes = {
            tuple(f.rut for f in pub.armar_publicacion(con, curso_id, [pub.FINAL]).filas)
            for _ in range(5)
        }
        assert len(ordenes) > 1  # 30! órdenes posibles: repetir uno es casi imposible

    def test_reproducible_con_semilla(self, con, curso):
        a = pub.armar_publicacion(con, curso[0], [pub.FINAL], azar=random.Random(7))
        b = pub.armar_publicacion(con, curso[0], [pub.FINAL], azar=random.Random(7))
        assert [f.rut for f in a.filas] == [f.rut for f in b.filas]


class TestHistorial:
    def test_registrar_y_listar(self, con, curso):
        from datetime import datetime

        curso_id, esquema, _ = curso
        s1 = clave(esquema, "Solemne 1")
        p = pub.armar_publicacion(con, curso_id, [s1, pub.FINAL])
        pub.registrar(con, curso_id, p, "chamilo")
        p2 = pub.armar_publicacion(con, curso_id, [pub.NP], incluir_provisorios=True)
        pub.registrar(con, curso_id, p2, "pdf")
        historial = pub.historial(con, curso_id)
        assert [r.formato for r in historial] == ["pdf", "chamilo"]  # la más reciente primero
        assert historial[1].columnas == [(s1, "Solemne 1"), (pub.FINAL, "Nota final")]
        assert historial[1].estudiantes == len(p.filas) and not historial[1].provisorios
        assert historial[0].provisorios
        assert isinstance(historial[0].fecha, datetime)
        ultimas = pub.ultima_por_columna(con, curso_id)
        assert set(ultimas) == {s1, pub.FINAL, pub.NP}

    def test_quitar_del_historial(self, con, curso):
        curso_id = curso[0]
        p = pub.armar_publicacion(con, curso_id, [pub.FINAL])
        id_ = pub.registrar(con, curso_id, p, "csv")
        pub.quitar_del_historial(con, id_)
        assert pub.historial(con, curso_id) == []

    def test_formato_desconocido(self, con, curso):
        from pynotas.db.repos import publicaciones

        with pytest.raises(ValueError, match="Formato desconocido"):
            publicaciones.registrar(con, curso[0], [], "docx", 0, False)

    def test_lee_registros_de_la_version_2(self, con, curso):
        con.execute(
            "INSERT INTO publicacion (curso_id, fecha, evaluaciones, formato) "
            "VALUES (?, '2026-10-01 10:00:00', '[\"e1\"]', 'pdf')",
            (curso[0],),
        )
        (registro,) = pub.historial(con, curso[0])
        assert registro.columnas == [("e1", "e1")]


@pytest.mark.parametrize(
    ("nombre", "esperado"),
    [
        ("Solemnes", "Solemne"),
        ("Entregas", "Entrega"),
        ("Informes", "Informe"),
        ("Laboratorio", "Laboratorio"),
        ("Controles", "Controles"),  # Control-es: no se adivina
        ("Evaluaciones", "Evaluaciones"),
        ("Notas de tareas", "Notas de tarea"),
        ("Gas", "Gas"),
    ],
)
def test_singular(nombre, esperado):
    assert pub.singular(nombre) == esperado
