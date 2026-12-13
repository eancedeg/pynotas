"""Pestaña Grupos y sus diálogos (datos ficticios, diálogos falsos)."""

import pytest
from falsos import DialogosFalsos
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QDropEvent

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.reparto import sugerir_grupos
from pynotas.dominio.rut import digito_verificador
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg
from pynotas.servicios import notas as sn
from pynotas.ui.dialogos_grupos import DialogoCrearGrupos, DialogoListadoGrupos
from pynotas.ui.pestana_grupos import PestanaGrupos


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    filas = [
        FilaListado(i + 2, f"{n}{digito_verificador(str(n))}", f"Apellido {i:02d}", f"Nombre {i}")
        for i, n in enumerate(range(13_000_000, 13_000_010))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    ests = [e.id for e in estudiantes_activos(con, curso_id)]
    return curso_id, agr, ests, esquema


@pytest.fixture
def abrir_pestana(qtbot, con, curso):
    def abrir(dialogos=None, solo_lectura=False):
        p = PestanaGrupos(dialogos or DialogosFalsos())
        qtbot.addWidget(p)
        p.cargar(con, curso[0], solo_lectura)
        return p

    return abrir


def textos(lista):
    return [lista.item(i).text() for i in range(lista.count())]


class TestMostrar:
    def test_curso_sin_grupos(self, abrir_pestana):
        p = abrir_pestana()
        assert p.titulo_sin_grupo.text() == "<b>Sin grupo</b> (10)"
        assert p.tarjetas == []
        assert not p.sin_grupos.isHidden()
        assert p.agrupacion.isHidden()  # una sola agrupación

    def test_tarjetas_con_cupo(self, con, curso, abrir_pestana):
        _, agr, ests, _ = curso
        g1, _ = sg.crear_estructura(con, agr, [(1, 5), (1, 4)])
        sg.mover(con, ests[:3], agr, g1.id)
        servicio.retirar_estudiante(con, ests[2])
        p = abrir_pestana()
        t1, t2 = p.tarjetas
        assert "3/5" not in t1.titulo.text() and "2/5" in t1.titulo.text()  # el retirado no cuenta
        assert "0/4" in t2.titulo.text()
        assert textos(t1.lista)[2] == "Apellido 02, Nombre 2"  # sigue en su grupo, en gris
        assert p.resumen.text() == "2 grupos · 2 con grupo · 7 sin grupo · 9 cupos"

    def test_varias_agrupaciones(self, con, curso, abrir_pestana):
        with con:
            grupos.agrupacion_por_nombre(con, curso[0], "Grupos de proyecto")
        p = abrir_pestana()
        assert not p.agrupacion.isHidden()
        p.agrupacion.setCurrentIndex(1)
        assert p.agrupacion_id != curso[1]


class TestMover:
    def test_arrastrar_y_soltar(self, con, curso, abrir_pestana):
        _, agr, ests, _ = curso
        (g,) = sg.crear_estructura(con, agr, [(1, 5)])
        p = abrir_pestana()
        avisos = []
        p.modificado.connect(lambda: avisos.append(1))
        origen = p.sin_grupo
        datos = origen.mimeData([origen.item(0), origen.item(1)])
        destino = p.tarjetas[0].lista
        evento = QDropEvent(QPointF(5, 5), Qt.DropAction.MoveAction, datos,
                            Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)  # fmt: skip
        destino.dropEvent(evento)
        assert grupos.integrantes(con, g.id) == ests[:2]
        assert avisos == [1]
        assert p.titulo_sin_grupo.text() == "<b>Sin grupo</b> (8)"

    def test_mover_seleccionados(self, con, curso, abrir_pestana):
        _, agr, ests, _ = curso
        sg.crear_estructura(con, agr, [(2, 5)])
        dialogos = DialogosFalsos(elegir_de_lista=2)  # [Sin grupo, Grupo 1, Grupo 2]
        p = abrir_pestana(dialogos)
        p.sin_grupo.item(0).setSelected(True)
        p.sin_grupo.item(3).setSelected(True)
        p.boton_mover.click()
        assert grupos.integrantes(con, p.tarjetas[1].grupo.id) == [ests[0], ests[3]]

    def test_sin_seleccion(self, abrir_pestana):
        p = abrir_pestana()
        p.boton_mover.click()
        assert "Selecciona" in p.estado.text()

    def test_avisa_las_notas_conservadas(self, con, curso, abrir_pestana):
        _, agr, ests, esquema = curso
        g1, g2 = sg.crear_estructura(con, agr, [(2, 5)])
        sg.mover(con, ests[:2], agr, g1.id)
        entrega = id_de_clave(next(n for n in esquema.nodos() if n.nombre == "Entrega 1").clave)
        sn.ingresar_nota_grupo(con, g1.id, entrega, "6,0")
        p = abrir_pestana()
        p.mover_ids([ests[0]], g2.id)
        assert "Se conservaron 1 nota grupal" in p.estado.text()


class TestGrupos:
    def test_crear_grupos(self, con, curso, abrir_pestana):
        dialogos = DialogosFalsos(pedir_estructura_grupos=[[(1, 6), (1, 4)]])
        p = abrir_pestana(dialogos)
        p.boton_crear.click()
        assert dialogos.estudiantes_vistos == 10
        assert dialogos.sugerencia_vista == [(2, 5)]  # 10 en grupos de 4 a 5
        assert [t.grupo.capacidad for t in p.tarjetas] == [6, 4]
        assert "Se crearon 2 grupos" in p.estado.text()

    def test_nuevo_grupo_con_cupo(self, abrir_pestana):
        p = abrir_pestana(DialogosFalsos(pedir_numero=3))
        p.boton_nuevo.click()
        assert p.tarjetas[0].grupo.capacidad == 3

    def test_renombrar_cambiar_cupo_y_eliminar(self, con, curso, abrir_pestana):
        _, agr, ests, _ = curso
        (g,) = sg.crear_estructura(con, agr, [(1, 5)])
        sg.mover(con, ests[:2], agr, g.id)
        dialogos = DialogosFalsos(pedir_texto="Los del fondo", pedir_numero=6, confirmar=True)
        p = abrir_pestana(dialogos)
        p.renombrar(g.id)
        assert "Grupo 1 · Los del fondo" in p.tarjetas[0].titulo.text()
        p.cambiar_cupo(g.id)
        assert dialogos.numero_inicial == 5
        assert "2/6" in p.tarjetas[0].titulo.text()
        p.eliminar(g.id)
        assert "Sus 2 integrantes quedan sin grupo" in dialogos.ultimo_texto
        assert p.tarjetas == []

    def test_eliminar_cancelado(self, con, curso, abrir_pestana):
        sg.crear_estructura(con, curso[1], [(1, 5)])
        p = abrir_pestana(DialogosFalsos(confirmar=False))
        p.eliminar(p.tarjetas[0].grupo.id)
        assert len(p.tarjetas) == 1


class TestRellenar:
    def test_completa_los_cupos(self, con, curso, abrir_pestana):
        _, agr, ests, _ = curso
        g1, _ = sg.crear_estructura(con, agr, [(2, 5)])
        sg.mover(con, ests[:3], agr, g1.id)
        dialogos = DialogosFalsos(confirmar=True)
        p = abrir_pestana(dialogos)
        p.boton_rellenar.click()
        assert "Se asignarán 7 estudiantes al azar" in dialogos.ultimo_texto
        assert "Grupo 1 (+2)" in dialogos.ultimo_texto and "Grupo 2 (+5)" in dialogos.ultimo_texto
        assert p.titulo_sin_grupo.text() == "<b>Sin grupo</b> (0)"

    def test_cancelar_no_asigna(self, con, curso, abrir_pestana):
        sg.crear_estructura(con, curso[1], [(2, 5)])
        p = abrir_pestana(DialogosFalsos(confirmar=False))
        p.boton_rellenar.click()
        assert p.titulo_sin_grupo.text() == "<b>Sin grupo</b> (10)"

    def test_avisa_los_que_no_caben(self, con, curso, abrir_pestana):
        sg.crear_estructura(con, curso[1], [(1, 8)])
        dialogos = DialogosFalsos(confirmar=True)
        p = abrir_pestana(dialogos)
        p.boton_rellenar.click()
        assert "2 quedan sin grupo" in dialogos.ultimo_texto

    def test_sin_cupos(self, abrir_pestana):
        dialogos = DialogosFalsos()
        p = abrir_pestana(dialogos)
        p.boton_rellenar.click()
        assert "aviso" in dialogos.llamadas


def test_ver_listado(abrir_pestana):
    dialogos = DialogosFalsos()
    p = abrir_pestana(dialogos)
    p.boton_listado.click()
    assert dialogos.nombre_listado == "Grupos-NRC1001"
    assert len(dialogos.listado_visto.filas) == 10


def test_solo_lectura(con, curso, abrir_pestana):
    sg.crear_estructura(con, curso[1], [(1, 5)])
    p = abrir_pestana(solo_lectura=True)
    for b in (p.boton_crear, p.boton_nuevo, p.boton_rellenar, p.boton_mover):
        assert not b.isEnabled()
    assert p.boton_listado.isEnabled()  # ver y guardar el listado sí se puede
    assert not p.tarjetas[0].menu.isEnabled()
    p.mover_ids([curso[2][0]], p.tarjetas[0].grupo.id)
    assert grupos.integrantes(con, p.tarjetas[0].grupo.id) == []


class TestDialogoCrearGrupos:
    def test_sugiere_al_abrir(self, qtbot):
        d = DialogoCrearGrupos(36, lambda a, b: sugerir_grupos(36, a, b))
        qtbot.addWidget(d)
        assert d.bloques() == [(4, 5), (4, 4)]
        assert "4 grupos de 5 y 4 grupos de 4" in d.mensaje.text()
        assert d.resumen.text() == "8 grupos · 36 cupos para 36 estudiantes activos"

    def test_sin_solucion_y_bloques_a_mano(self, qtbot):
        d = DialogoCrearGrupos(7, lambda a, b: sugerir_grupos(7, a, b))
        qtbot.addWidget(d)
        assert "no hay forma" in d.mensaje.text()
        assert not d.boton_crear.isEnabled()
        d.boton_agregar.click()
        d.bloques_widgets[0].integrantes.setValue(4)
        d.bloques_widgets[0].cantidad.setValue(2)
        assert d.bloques() == [(2, 4)]
        assert "sobran 1" in d.resumen.text()

    def test_otro_rango(self, qtbot):
        d = DialogoCrearGrupos(20, lambda a, b: sugerir_grupos(20, a, b))
        qtbot.addWidget(d)
        d.maximo.setValue(6)
        d.boton_sugerir.click()
        assert d.bloques() == [(4, 5)]


def test_dialogo_listado_guarda(qtbot, tmp_path, con, curso):
    listado = sg.listado_para_publicar(con, curso[0], curso[1])
    d = DialogoListadoGrupos(listado, "Grupos-NRC1001")
    qtbot.addWidget(d)
    pdf = d.guardar("pdf", str(tmp_path / "grupos"))  # sin extensión: se agrega
    assert pdf.name == "grupos.pdf" and pdf.read_bytes().startswith(b"%PDF")
    html = d.guardar("html", str(tmp_path / "grupos.html"))
    assert "<table" in html.read_text(encoding="utf-8")
    assert "Guardado en" in d.estado.text()
