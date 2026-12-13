"""Pruebas de la lógica del editor de esquema (sin widgets). Datos ficticios."""

from decimal import Decimal

import pytest
from ejemplos import buscar, quimica, reglas_del_diseno

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.esquemas import cargar_esquema, cargar_reglas, id_de_clave
from pynotas.dominio.esquema import EsquemaInvalido, Gravedad, Modo, Redondeo, TipoNodo
from pynotas.dominio.reglas import Eximicion, NotaRequerida, Recuperativa
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.ui.editor_esquema import EditorEsquema

D = Decimal


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


def nuevo_curso(con, nrc="1001", asignatura="Química"):
    lista = Listado("l.xlsx", "W", [FilaListado(2, "123456785", "Soto", "Ana")], [])
    return servicio.crear_curso_con_listado(
        con, asignatura=asignatura, nrc=nrc, semestre="2026-2", listado=lista
    )


@pytest.fixture
def curso(con):
    return nuevo_curso(con)


@pytest.fixture
def editor(con, curso):
    return EditorEsquema(con, curso)


@pytest.fixture
def editor_quimica(con, curso):
    esquema = quimica()
    servicio.guardar_esquema(con, curso, esquema, reglas_del_diseno(esquema))
    return EditorEsquema(con, curso)


def nombres_hijos(nodo):
    return [h.nombre for h in nodo.hijos]


def poner_nota(con, curso, clave, valor="5.0"):
    est = con.execute("SELECT id FROM estudiante WHERE curso_id = ?", (curso,)).fetchone()["id"]
    with con:
        con.execute(
            "INSERT INTO nota (estudiante_id, evaluacion_id, valor) VALUES (?, ?, ?)",
            (est, id_de_clave(clave), valor),
        )


class TestArmarDesdeCero:
    def test_curso_nuevo_tiene_solo_la_raiz(self, editor):
        assert editor.esquema.raiz.nombre == "Nota final"
        assert editor.esquema.raiz.hijos == []

    def test_agregar_guarda_y_devuelve_la_clave_definitiva(self, con, curso, editor):
        clave = editor.agregar_nota(None, "Examen final")
        assert id_de_clave(clave) is not None
        assert editor.nodo(clave).nombre == "Examen final"
        assert nombres_hijos(cargar_esquema(con, curso).raiz) == ["Examen final"]

    def test_peso_sugerido_completa_el_100(self, editor):
        solemnes = editor.agregar_grupo(None, "Solemnes")
        editor.cambiar_peso(solemnes, D(36))
        examen = editor.agregar_nota(None, "Examen")
        assert editor.nodo(examen).peso == D(64)
        tercero = editor.agregar_nota(None, "Otro")
        assert editor.nodo(tercero).peso is None  # ya no queda peso por repartir

    def test_agregar_con_una_nota_seleccionada_va_junto_a_ella(self, editor):
        grupo = editor.agregar_grupo(None, "Solemnes")
        s1 = editor.agregar_nota(grupo, "Solemne 1")
        s2 = editor.agregar_nota(s1, "Solemne 2")
        assert editor.padre(s2).clave == grupo
        assert nombres_hijos(editor.nodo(grupo)) == ["Solemne 1", "Solemne 2"]
        assert editor.nodo(s2).peso is None  # dentro de un promedio simple

    def test_renombrar(self, editor):
        clave = editor.agregar_nota(None)
        assert editor.renombrar(clave, "  Examen   final ") == clave
        assert editor.nodo(clave).nombre == "Examen final"
        with pytest.raises(EsquemaInvalido):
            editor.renombrar(clave, "  ")


class TestEditar:
    def test_quitar_selecciona_al_padre(self, editor_quimica):
        lab = buscar(editor_quimica.esquema, "Laboratorio")
        lab1 = buscar(editor_quimica.esquema, "Laboratorio 1")
        assert editor_quimica.quitar(lab1.clave) == lab.clave
        assert "Laboratorio 1" not in nombres_hijos(editor_quimica.nodo(lab.clave))

    def test_quitar_lleva_sus_reglas(self, con, curso, editor_quimica):
        editor_quimica.quitar(buscar(editor_quimica.esquema, "Laboratorio recuperativo").clave)
        recuperativas = [r for r in cargar_reglas(con, curso) if isinstance(r, Recuperativa)]
        assert len(recuperativas) == 1  # queda solo la de solemnes

    def test_quitar_el_examen_quita_eximicion_y_nota_requerida(self, editor_quimica):
        editor_quimica.quitar(editor_quimica.examen)
        assert editor_quimica.eximicion is None
        assert editor_quimica.nota_requerida is None

    def test_subir_y_bajar(self, editor_quimica):
        s2 = buscar(editor_quimica.esquema, "Solemne 2").clave
        assert editor_quimica.desplazar(s2, -1) == s2
        solemnes = buscar(editor_quimica.esquema, "Solemnes")
        assert nombres_hijos(solemnes) == ["Solemne 2", "Solemne 1", "Recuperativa"]
        editor_quimica.desplazar(s2, -1)  # ya es el primero: no cambia
        editor_quimica.desplazar(s2, +5)
        solemnes = buscar(editor_quimica.esquema, "Solemnes")  # cada guardado recarga el árbol
        assert nombres_hijos(solemnes) == ["Solemne 1", "Recuperativa", "Solemne 2"]

    def test_mover_a_una_ponderacion_pone_peso(self, editor_quimica):
        esquema = editor_quimica.esquema
        proyecto = buscar(esquema, "Proyecto")
        editor_quimica.cambiar_peso(buscar(esquema, "Presentación").clave, D(50))
        mc = editor_quimica.agregar_nota(buscar(esquema, "Solemnes").clave, "Control extra")
        editor_quimica.mover(mc, proyecto.clave)
        assert editor_quimica.nodo(mc).peso == D(20)  # 100 - 30 - 50

    def test_mover_a_un_promedio_quita_el_peso(self, editor_quimica):
        esquema = editor_quimica.esquema
        presentacion = buscar(esquema, "Presentación").clave
        editor_quimica.mover(presentacion, buscar(esquema, "Solemnes").clave)
        assert editor_quimica.nodo(presentacion).peso is None

    def test_destinos_para_mover(self, editor_quimica):
        esquema = editor_quimica.esquema
        lab = buscar(esquema, "Laboratorio")
        destinos = [n.nombre for n in editor_quimica.destinos_para_mover(lab.clave)]
        assert "Laboratorio 1" not in destinos  # no dentro de sí mismo
        assert "Nota final" not in destinos  # ya está ahí
        assert "Proyecto" in destinos

    def test_cambiar_tipo(self, editor_quimica):
        solemnes = buscar(editor_quimica.esquema, "Solemnes").clave
        editor_quimica.cambiar_tipo(solemnes, TipoNodo.PONDERACION)
        nodo = editor_quimica.nodo(solemnes)
        assert [h.peso for h in nodo.hijos] == [D("33.33")] * 3
        assert nodo.redondeo is Redondeo.AL_RESULTADO
        with pytest.raises(EsquemaInvalido, match="tiene evaluaciones dentro"):
            editor_quimica.cambiar_tipo(solemnes, TipoNodo.NOTA)

    def test_cambiar_modo(self, editor_quimica):
        control = buscar(editor_quimica.esquema, "Control de entrada").clave
        editor_quimica.cambiar_modo(control, Modo.GRUPAL)
        assert editor_quimica.nodo(control).agrupacion == "Grupos"
        editor_quimica.cambiar_modo(control, Modo.INDIVIDUAL)
        assert editor_quimica.nodo(control).agrupacion is None

    def test_no_se_marca_individual_dentro_de_un_grupal(self, editor_quimica):
        entrega = buscar(editor_quimica.esquema, "Entrega 1").clave
        with pytest.raises(EsquemaInvalido):
            editor_quimica.cambiar_modo(entrega, Modo.INDIVIDUAL)

    def test_redondeo(self, editor_quimica):
        clave = buscar(editor_quimica.esquema, "Solemne 1").clave
        editor_quimica.cambiar_redondeo(clave, Redondeo.NUNCA, 2)
        assert (editor_quimica.nodo(clave).redondeo, editor_quimica.nodo(clave).decimales) == (
            Redondeo.NUNCA,
            2,
        )

    def test_problemas_incluyen_esquema_y_reglas(self, editor_quimica):
        assert editor_quimica.problemas() == []
        editor_quimica.cambiar_peso(buscar(editor_quimica.esquema, "Examen final").clave, D(25))
        (problema,) = editor_quimica.problemas()
        assert problema.gravedad is Gravedad.AVISO
        assert "suman 95 %" in problema.mensaje


class TestNotasEnRiesgo:
    def test_cuenta_las_notas_de_la_rama(self, con, curso, editor_quimica):
        esquema = editor_quimica.esquema
        poner_nota(con, curso, buscar(esquema, "Control de entrada").clave)
        poner_nota(con, curso, buscar(esquema, "Solemne 1").clave)
        assert editor_quimica.notas_en(buscar(esquema, "Laboratorio").clave) == 1
        assert editor_quimica.notas_en(esquema.raiz.clave) == 2
        assert editor_quimica.notas_del_curso() == 2


class TestReglas:
    def test_marcar_recuperativa(self, editor):
        grupo = editor.agregar_grupo(None, "Solemnes")
        editor.agregar_nota(grupo, "Solemne 1")
        editor.agregar_nota(grupo, "Solemne 2")
        recup = editor.agregar_nota(grupo, "Recuperativa")
        assert editor.puede_ser_recuperativa(recup)

        editor.marcar_recuperativa(recup, True)
        assert editor.es_recuperativa(recup)
        assert editor.recuperativa_del_nodo(grupo) == recup
        assert editor.problemas() == []

        editor.marcar_recuperativa(recup, False)
        assert not editor.es_recuperativa(recup)

    def test_una_recuperativa_por_nodo(self, editor_quimica):
        esquema = editor_quimica.esquema
        s2 = buscar(esquema, "Solemne 2").clave
        editor_quimica.marcar_recuperativa(s2, True)
        assert editor_quimica.es_recuperativa(s2)
        assert not editor_quimica.es_recuperativa(buscar(esquema, "Recuperativa").clave)

    def test_recuperativa_solo_en_promedio_simple(self, editor_quimica):
        presentacion = buscar(editor_quimica.esquema, "Presentación").clave
        assert not editor_quimica.puede_ser_recuperativa(presentacion)
        with pytest.raises(EsquemaInvalido, match="promedio simple"):
            editor_quimica.marcar_recuperativa(presentacion, True)

    def test_hacer_grupal_quita_la_marca_de_recuperativa(self, editor_quimica):
        recup = buscar(editor_quimica.esquema, "Recuperativa").clave
        editor_quimica.cambiar_modo(recup, Modo.GRUPAL)
        assert not editor_quimica.es_recuperativa(recup)

    def test_configurar_examen(self, con, curso, editor):
        for nombre, peso in [("Solemnes", 36), ("Laboratorio", 14), ("Proyecto", 20)]:
            clave = editor.agregar_nota(None, nombre)
            editor.cambiar_peso(clave, D(peso))
        examen = editor.agregar_nota(None, "Examen final")
        assert [n.nombre for n in editor.candidatos_a_examen()][-1] == "Examen final"

        editor.configurar_examen(examen, eximicion=True, nota_requerida=True)

        assert editor.examen == examen
        exi = editor.eximicion
        assert [editor.nodo(c).nombre for c in exi.componentes] == [
            "Solemnes",
            "Laboratorio",
            "Proyecto",
        ]
        assert (exi.np_minima, exi.minimo_componentes) == (D("5.0"), D("4.0"))
        assert isinstance(editor.nota_requerida, NotaRequerida)
        assert editor.problemas() == []
        assert len(cargar_reglas(con, curso)) == 2

    def test_componentes_se_actualizan_solos(self, editor_quimica):
        esquema = editor_quimica.esquema
        editor_quimica.quitar(buscar(esquema, "Laboratorio").clave)
        nombres = [editor_quimica.nodo(c).nombre for c in editor_quimica.eximicion.componentes]
        assert nombres == ["Solemnes", "Proyecto"]

    def test_desactivar_eximicion(self, editor_quimica):
        examen = editor_quimica.examen
        editor_quimica.configurar_examen(examen, eximicion=False, nota_requerida=True)
        assert editor_quimica.eximicion is None
        assert editor_quimica.nota_requerida is not None
        # las recuperativas no se tocan
        assert sum(isinstance(r, Recuperativa) for r in editor_quimica.reglas) == 2

    def test_umbrales_propios(self, editor_quimica):
        editor_quimica.configurar_examen(
            editor_quimica.examen,
            eximicion=True,
            nota_requerida=False,
            np_minima=D("5.5"),
            minimo_componentes=D("4.5"),
        )
        assert isinstance(editor_quimica.eximicion, Eximicion)
        assert editor_quimica.eximicion.np_minima == D("5.5")


class TestPlantillasYCopias:
    def test_guardar_y_aplicar_plantilla(self, con, editor_quimica):
        pid = editor_quimica.guardar_como_plantilla("Química")
        otro = EditorEsquema(con, nuevo_curso(con, "2002"))
        assert [p.nombre for p in otro.plantillas()] == ["Química"]
        otro.aplicar_plantilla(pid)
        assert "Laboratorio recuperativo" in [n.nombre for n in otro.esquema.nodos()]
        assert len(otro.reglas) == 4

    def test_copiar_de_otro_curso(self, con, curso, editor_quimica):
        otro = EditorEsquema(con, nuevo_curso(con, "2002", "Electricidad"))
        assert [c.id for c in otro.otros_cursos()] == [curso]
        otro.copiar_de(curso)
        assert otro.problemas() == []
        assert len(otro.reglas) == 4
