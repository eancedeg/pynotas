"""Pruebas de la pestaña Esquema con widgets (datos ficticios, diálogos falsos)."""

from decimal import Decimal

import pytest
from ejemplos import buscar, quimica, reglas_del_diseno
from falsos import DialogosFalsos

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.esquemas import cargar_esquema, id_de_clave
from pynotas.db.repos.plantillas import obtener_plantilla
from pynotas.dominio.esquema import Modo, Redondeo, TipoNodo
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.ui.pestana_esquema import PestanaEsquema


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
def abrir_pestana(qtbot, con, curso):
    def abrir(dialogos=None, solo_lectura=False, con_quimica=False):
        if con_quimica:
            esquema = quimica()
            servicio.guardar_esquema(con, curso, esquema, reglas_del_diseno(esquema))
        pestana = PestanaEsquema(dialogos or DialogosFalsos())
        qtbot.addWidget(pestana)
        pestana.cargar(con, curso, solo_lectura)
        return pestana

    return abrir


def textos_arbol(pestana):
    return [(item.text(0), item.text(1), item.text(2), item.text(3)) for item in pestana._items()]


def elegir(pestana, nombre):
    pestana.seleccionar(buscar(pestana.editor.esquema, nombre).clave)


def editar(campo, texto):
    campo.setText(texto)
    campo.editingFinished.emit()


class TestMostrar:
    def test_curso_nuevo(self, abrir_pestana):
        pestana = abrir_pestana()
        assert textos_arbol(pestana) == [("Nota final", "", "Ponderación", "Individual")]
        assert "todavía no tiene evaluaciones" in pestana.problemas.item(0).text()

    def test_esquema_de_quimica(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        filas = {f[0]: f for f in textos_arbol(pestana)}
        assert filas["Solemnes"][1:3] == ("36 %", "Promedio simple")
        assert filas["Recuperativa"][2] == "Nota · recuperativa"
        assert filas["Laboratorio recuperativo"][2] == "Nota · recuperativa"
        assert filas["Examen final"][1:3] == ("30 %", "Nota · examen")
        assert filas["Informe"][3] == "Grupal"
        assert filas["Solemne 1"][1] == ""  # dentro de un promedio simple no lleva peso
        assert pestana.problemas.item(0).text().startswith("✔")

    def test_reglas_del_examen(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        assert pestana.examen.currentText() == "Examen final"
        assert pestana.eximicion.isChecked()
        assert pestana.nota_requerida.isChecked()
        assert (pestana.np_minima.text(), pestana.minimo_componentes.text()) == ("5,0", "4,0")

    def test_formulario_de_la_seleccion(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Solemnes")
        assert pestana.nombre.text() == "Solemnes"
        assert pestana.tipo.currentData() is TipoNodo.PROMEDIO
        assert (pestana.peso.text(), pestana.peso.isEnabled()) == ("36", True)
        assert pestana.recuperativa.isHidden()

        elegir(pestana, "Recuperativa")
        assert not pestana.peso.isEnabled()
        assert not pestana.recuperativa.isHidden()
        assert pestana.recuperativa.isChecked()
        assert "«Solemnes»" in pestana.recuperativa.text()

        elegir(pestana, "Entrega 1")
        assert pestana.modo.currentData() is Modo.GRUPAL
        assert not pestana.modo.isEnabled()  # dentro de Entregas, que es grupal


class TestEditar:
    def test_armar_un_esquema(self, con, curso, abrir_pestana):
        dialogos = DialogosFalsos()
        pestana = abrir_pestana(dialogos)
        avisos = []
        pestana.modificado.connect(lambda: avisos.append(1))

        pestana.boton_grupo.click()  # dentro de la raíz
        editar(pestana.nombre, "Solemnes")
        editar(pestana.peso, "36")
        pestana.boton_nota.click()  # dentro de Solemnes
        editar(pestana.nombre, "Solemne 1")

        raiz = cargar_esquema(con, curso).raiz
        assert [h.nombre for h in raiz.hijos] == ["Solemnes"]
        assert [h.nombre for h in raiz.hijos[0].hijos] == ["Solemne 1"]
        assert raiz.hijos[0].peso == 36
        assert len(avisos) == 5  # cada cambio avisa a la ventana
        assert pestana.nombre.text() == "Solemne 1"  # queda seleccionada la nueva

    def test_peso_con_coma_y_por_ciento(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Examen final")
        editar(pestana.peso, "29,5 %")
        assert buscar(pestana.editor.esquema, "Examen final").peso == pytest.approx(29.5)
        assert any("suman 99,5 %" in pestana.problemas.item(i).text()
                   for i in range(pestana.problemas.count()))  # fmt: skip

    def test_peso_invalido(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Examen final")
        editar(pestana.peso, "treinta")
        assert "no es un peso válido" in pestana.error.text()
        assert buscar(pestana.editor.esquema, "Examen final").peso == 30

    def test_cambiar_tipo_con_hijos_a_nota_muestra_el_error(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Solemnes")
        pestana.tipo.setCurrentIndex(pestana.tipo.findData(TipoNodo.NOTA))
        pestana.tipo.activated.emit(pestana.tipo.currentIndex())
        assert "tiene evaluaciones dentro" in pestana.error.text()
        assert pestana.tipo.currentData() is TipoNodo.PROMEDIO  # vuelve a mostrar lo guardado

    def test_hacer_grupal(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Control de entrada")
        pestana.modo.setCurrentIndex(pestana.modo.findData(Modo.GRUPAL))
        pestana.modo.activated.emit(pestana.modo.currentIndex())
        assert buscar(pestana.editor.esquema, "Control de entrada").modo is Modo.GRUPAL

    def test_desmarcar_recuperativa(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Recuperativa")
        pestana.recuperativa.click()
        recup = buscar(pestana.editor.esquema, "Recuperativa").clave
        assert not pestana.editor.es_recuperativa(recup)

    def test_subir(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Solemne 2")
        pestana.boton_subir.click()
        solemnes = buscar(pestana.editor.esquema, "Solemnes")
        assert [h.nombre for h in solemnes.hijos] == ["Solemne 2", "Solemne 1", "Recuperativa"]
        assert pestana.nombre.text() == "Solemne 2"

    def test_mover_a(self, abrir_pestana):
        dialogos = DialogosFalsos()
        pestana = abrir_pestana(dialogos, con_quimica=True)
        elegir(pestana, "Presentación")
        destinos = [n.nombre for n in pestana.editor.destinos_para_mover(pestana._clave())]
        dialogos.respuestas["elegir_de_lista"] = destinos.index("Solemnes")
        pestana.boton_mover.click()
        assert "Presentación" in [
            h.nombre for h in buscar(pestana.editor.esquema, "Solemnes").hijos
        ]


class TestQuitar:
    def test_una_nota_sin_notas_no_pregunta(self, abrir_pestana):
        dialogos = DialogosFalsos()
        pestana = abrir_pestana(dialogos, con_quimica=True)
        elegir(pestana, "Solemne 2")
        pestana.boton_quitar.click()
        assert "confirmar" not in dialogos.llamadas
        assert "Solemne 2" not in [n.nombre for n in pestana.editor.esquema.nodos()]

    def test_avisa_las_notas_que_se_pierden(self, con, curso, abrir_pestana):
        dialogos = DialogosFalsos(confirmar=False)
        pestana = abrir_pestana(dialogos, con_quimica=True)
        est = con.execute("SELECT id FROM estudiante").fetchone()["id"]
        lab1 = buscar(pestana.editor.esquema, "Control de entrada")
        with con:
            con.execute(
                "INSERT INTO nota (estudiante_id, evaluacion_id, valor) VALUES (?, ?, '5.0')",
                (est, id_de_clave(lab1.clave)),
            )
        elegir(pestana, "Laboratorio")
        pestana.boton_quitar.click()
        assert "Se borrará 1 nota ingresada" in dialogos.ultimo_texto
        assert "Laboratorio" in [n.nombre for n in pestana.editor.esquema.nodos()]  # canceló

    def test_la_raiz_no_se_quita(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        elegir(pestana, "Nota final")
        assert not pestana.boton_quitar.isEnabled()


class TestReglasDelExamen:
    def test_activar_eximicion_y_nota_requerida(self, abrir_pestana):
        pestana = abrir_pestana()
        pestana.boton_nota.click()
        editar(pestana.nombre, "Examen final")
        pestana.examen.setCurrentIndex(pestana.examen.findText("Examen final"))
        pestana.examen.activated.emit(pestana.examen.currentIndex())
        pestana.eximicion.click()
        pestana.nota_requerida.click()
        assert pestana.editor.eximicion is not None
        assert pestana.editor.nota_requerida is not None
        assert pestana.editor.examen == buscar(pestana.editor.esquema, "Examen final").clave

    def test_cambiar_umbral(self, abrir_pestana):
        pestana = abrir_pestana(con_quimica=True)
        editar(pestana.np_minima, "5,5")
        assert str(pestana.editor.eximicion.np_minima) == "5.5"
        assert pestana.np_minima.text() == "5,5"


class TestPlantillasYCopias:
    def test_guardar_y_aplicar_plantilla(self, con, abrir_pestana):
        dialogos = DialogosFalsos(pedir_texto="Química", elegir_de_lista=0)
        pestana = abrir_pestana(dialogos, con_quimica=True)
        pestana.boton_guardar_plantilla.click()

        otro = nuevo_curso(con, "2002")
        pestana.cargar(con, otro, False)
        pestana.boton_plantilla.click()

        assert dialogos.opciones_vistas == ["Química", "Introducción a la Electricidad (incluida)"]
        assert "Laboratorio recuperativo" in [n.nombre for n in pestana.editor.esquema.nodos()]

    def test_actualizar_una_plantilla_eligiendola_de_la_lista(self, con, abrir_pestana):
        dialogos = DialogosFalsos(pedir_texto="Química", confirmar=[True])
        pestana = abrir_pestana(dialogos, con_quimica=True)
        pestana.boton_guardar_plantilla.click()
        assert dialogos.sugerencias == []  # todavía no hay plantillas propias
        assert dialogos.texto_inicial == "Química"  # la asignatura del curso
        assert "Plantilla «Química» guardada" in pestana.error.text()

        pestana.editor.cambiar_peso(
            buscar(pestana.editor.esquema, "Examen final").clave, Decimal(25)
        )
        pestana.boton_guardar_plantilla.click()
        assert dialogos.sugerencias == ["Química"]
        assert dialogos.texto_inicial == "Química"  # preseleccionada para actualizarla
        assert "¿Actualizar la plantilla «Química»" in dialogos.ultimo_texto
        assert [p.nombre for p in pestana.editor.plantillas()] == ["Química"]
        plantilla = obtener_plantilla(con, pestana.editor.plantillas()[0].id)
        assert buscar(plantilla.esquema, "Examen final").peso == 25

    def test_sugerencia_respeta_el_nombre_guardado(self, con, abrir_pestana):
        dialogos = DialogosFalsos(pedir_texto="QUÍMICA general")
        pestana = abrir_pestana(dialogos, con_quimica=True)
        pestana.boton_guardar_plantilla.click()  # otro nombre: no se sugiere
        dialogos.respuestas["pedir_texto"] = None
        pestana.boton_guardar_plantilla.click()
        assert dialogos.sugerencias == ["QUÍMICA general"]
        assert dialogos.texto_inicial == "Química"

    def test_plantillas_incluidas(self, abrir_pestana):
        dialogos = DialogosFalsos(elegir_de_lista=0)
        pestana = abrir_pestana(dialogos)
        pestana.boton_plantilla.click()
        assert dialogos.opciones_vistas == [
            "Introducción a la Electricidad (incluida)",
            "Química (incluida)",
        ]
        assert "confirmar" not in dialogos.llamadas  # curso vacío: nada que perder
        nombres = [n.nombre for n in pestana.editor.esquema.nodos()]
        assert "Minicontrol 1" in nombres
        assert len(pestana.editor.reglas) == 3
        assert pestana.problemas.item(0).text().startswith("✔")

    def test_copiar_de_otro_curso(self, con, curso, abrir_pestana):
        dialogos = DialogosFalsos(elegir_de_lista=0)
        pestana = abrir_pestana(dialogos, con_quimica=True)
        otro = nuevo_curso(con, "3003", "Electricidad")
        pestana.cargar(con, otro, False)
        pestana.boton_copiar.click()
        assert dialogos.opciones_vistas == ["Química (NRC 1001) · 2026-2"]
        assert len(pestana.editor.reglas) == 4

    def test_reemplazar_cancelado(self, con, abrir_pestana):
        dialogos = DialogosFalsos(elegir_de_lista=0, confirmar=False)
        pestana = abrir_pestana(dialogos, con_quimica=True)
        otro = nuevo_curso(con, "3003", "Electricidad")
        pestana.cargar(con, otro, False)
        pestana.boton_nota.click()  # ya tiene algo propio
        pestana.boton_copiar.click()
        assert "se reemplazará completo" in dialogos.ultimo_texto
        assert [h.nombre for h in pestana.editor.esquema.raiz.hijos] == ["Nueva evaluación"]


def test_solo_lectura(abrir_pestana):
    pestana = abrir_pestana(solo_lectura=True, con_quimica=True)
    elegir(pestana, "Solemnes")
    assert not pestana.formulario.isEnabled()
    assert not pestana.reglas.isEnabled()
    for boton in (pestana.boton_nota, pestana.boton_grupo, pestana.boton_quitar,
                  pestana.boton_plantilla, pestana.boton_copiar):  # fmt: skip
        assert not boton.isEnabled()


def firma(nodo):
    """Estructura comparable de un árbol, sin claves."""
    return (
        nodo.nombre,
        nodo.tipo,
        nodo.peso,
        nodo.modo,
        nodo.redondeo,
        tuple(firma(h) for h in nodo.hijos),
    )


def test_armar_electricidad_desde_cero(con, curso, abrir_pestana):
    """Sigue, clic a clic, la guía para armar el esquema de Electricidad a mano."""
    from pynotas.dominio.plantillas_incluidas import esquema_electricidad
    from pynotas.dominio.reglas import Eximicion, NotaRequerida, Recuperativa

    dialogos = DialogosFalsos(pedir_texto="Introducción a la Electricidad")
    p = abrir_pestana(dialogos)

    def raiz():
        p.seleccionar(p.editor.esquema.raiz.clave)

    def tipo(t):
        p.tipo.setCurrentIndex(p.tipo.findData(t))
        p.tipo.activated.emit(p.tipo.currentIndex())

    def nueva(boton, nombre, peso=None):
        boton.click()
        editar(p.nombre, nombre)
        if peso is not None:
            editar(p.peso, peso)

    # 1. Solemnes 36 %: promedio de Solemne 1, Solemne 2 y la Recuperativa
    raiz()
    nueva(p.boton_grupo, "Solemnes", "36")
    nueva(p.boton_nota, "Solemne 1")
    nueva(p.boton_nota, "Solemne 2")
    nueva(p.boton_nota, "Recuperativa")
    p.recuperativa.click()
    # 2. Laboratorio 14 %: promedio de los dos minicontroles
    raiz()
    nueva(p.boton_grupo, "Laboratorio", "14")
    nueva(p.boton_nota, "Minicontrol 1")
    nueva(p.boton_nota, "Minicontrol 2")
    # 3. Proyecto 20 %: ponderación de Entregas (grupal, 30 %) y Presentación (70 %)
    raiz()
    nueva(p.boton_grupo, "Proyecto", "20")
    tipo(TipoNodo.PONDERACION)
    nueva(p.boton_grupo, "Entregas", "30")
    tipo(TipoNodo.PONDERACION)
    p.modo.setCurrentIndex(p.modo.findData(Modo.GRUPAL))
    p.modo.activated.emit(p.modo.currentIndex())
    p.redondeo.setCurrentIndex(p.redondeo.findData(Redondeo.NUNCA))  # como la planilla
    p.redondeo.activated.emit(p.redondeo.currentIndex())
    nueva(p.boton_nota, "Entrega 1", "30")
    nueva(p.boton_nota, "Entrega 2")  # el peso sugerido ya es 70
    elegir(p, "Proyecto")
    nueva(p.boton_nota, "Presentación")  # sugerido: 70
    # 4. Examen final 30 % (sugerido) y sus reglas
    raiz()
    nueva(p.boton_nota, "Examen final")
    assert p.examen.currentText() == "Examen final"  # se preselecciona solo
    p.eximicion.click()
    p.nota_requerida.click()

    assert p.error.isHidden()
    assert p.problemas.item(0).text().startswith("✔")
    assert firma(cargar_esquema(con, curso).raiz) == firma(esquema_electricidad().raiz)
    tipos = sorted(type(r).__name__ for r in p.editor.reglas)
    assert tipos == sorted(c.__name__ for c in (Recuperativa, Eximicion, NotaRequerida))

    # 5. Guardarlo como plantilla para el próximo semestre
    p.boton_guardar_plantilla.click()
    assert [x.nombre for x in p.editor.plantillas()] == ["Introducción a la Electricidad"]


def test_proyecto_grupal_por_error(abrir_pestana):
    """Caso real: se marcó Proyecto como grupal y Presentación quedó bloqueada en Grupal."""
    p = abrir_pestana(con_quimica=True)

    def modo(nombre, m):
        elegir(p, nombre)
        p.modo.setCurrentIndex(p.modo.findData(m))
        p.modo.activated.emit(p.modo.currentIndex())

    modo("Proyecto", Modo.GRUPAL)
    elegir(p, "Presentación")
    assert not p.modo.isEnabled()
    assert p.nota_modo.text() == "ⓘ Grupal por «Proyecto»"  # corto; el detalle, al pasar el mouse
    assert "dentro de «Proyecto», que es grupal" in p.nota_modo.toolTip()
    assert p.modo.toolTip() == p.nota_modo.toolTip()
    assert not p.nota_modo.isHidden()

    modo("Proyecto", Modo.INDIVIDUAL)  # sus hijos conservan su modo
    modo("Presentación", Modo.INDIVIDUAL)
    esquema = p.editor.esquema
    modos = {n: buscar(esquema, n).modo for n in ("Proyecto", "Entregas", "Presentación")}
    assert modos == {
        "Proyecto": Modo.INDIVIDUAL,
        "Entregas": Modo.GRUPAL,
        "Presentación": Modo.INDIVIDUAL,
    }
    assert p.nota_modo.isHidden()
    assert p.problemas.item(0).text().startswith("✔")
