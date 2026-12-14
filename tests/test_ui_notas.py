"""Pestaña Notas: notas individuales, teclado y pegar desde Excel (datos ficticios)."""

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos import grupos, notas
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.esquema import Esquema
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.rut import digito_verificador
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import grupos as sg
from pynotas.servicios import notas as sn
from pynotas.ui.modelos.notas import (
    COLOR_APROBADO,
    COLOR_REPROBADO,
    COLOR_SUPUESTA,
    FIJAS,
    columnas_de,
)
from pynotas.ui.pestana_notas import PestanaNotas


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    filas = [
        FilaListado(i + 2, f"{n}{digito_verificador(str(n))}", f"Apellido {i}", f"Nombre {i}")
        for i, n in enumerate(range(14_000_000, 14_000_004))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    return curso_id, esquema


def clave(esquema, nombre):
    return next(n.clave for n in esquema.nodos() if n.nombre == nombre)


def nota_de(con, estudiante_id, esquema, nombre):
    guardada = notas.obtener_nota(con, estudiante_id, id_de_clave(clave(esquema, nombre)))
    return None if guardada is None else guardada.valor


@pytest.fixture
def pestana(qtbot, con, curso):
    p = PestanaNotas()
    qtbot.addWidget(p)
    p.cargar(con, curso[0], False)
    return p


def titulos(p):
    m = p.modelo
    return [m.headerData(c, Qt.Orientation.Horizontal) for c in range(m.columnCount())]


def texto(p, fila, titulo):
    m = p.modelo
    return m.data(m.index(fila, titulos(p).index(titulo)))


def indice(p, fila, titulo):
    return p.modelo.index(fila, titulos(p).index(titulo))


class TestColumnas:
    def test_por_defecto_la_primera_rama(self, pestana):
        assert titulos(pestana) == [*FIJAS, "Solemne 1", "Solemne 2", "Recuperativa", "Solemnes"]
        assert pestana.modelo.rowCount() == 4

    def test_resultados_intermedios_tras_sus_notas(self, pestana, curso):
        pestana.elegir_rama(clave(curso[1], "Proyecto"))
        assert titulos(pestana)[len(FIJAS):] == [
            "Entrega 1", "Entrega 2", "Entregas", "Presentación", "Proyecto",
        ]  # fmt: skip

    def test_nombres_repetidos_llevan_el_nodo_que_los_contiene(self):
        esquema = PLANTILLAS_INCLUIDAS[1].crear()[0]  # Química
        lab = next(n for n in esquema.nodos() if n.nombre == "Laboratorio")
        titulos_lab = [c.titulo for c in columnas_de(esquema, lab.clave)]
        assert "Laboratorio 1\nControl de entrada" in titulos_lab
        assert titulos_lab[-1] == "Laboratorio"

    def test_solo_las_hojas_individuales_se_editan(self, pestana, curso):
        pestana.elegir_rama(clave(curso[1], "Proyecto"))
        m = pestana.modelo
        editables = [t for t in titulos(pestana) if m.es_editable(indice(pestana, 0, t))]
        pegables = [t for t in titulos(pestana) if m.es_pegable(indice(pestana, 0, t))]
        assert editables == ["Entrega 1", "Entrega 2", "Presentación"]  # grupal: excepción
        assert pegables == ["Presentación"]  # las grupales se pegan por grupo

    def test_esquema_vacio(self, qtbot, con):
        curso_id = servicio.crear_curso_con_listado(
            con, asignatura="X", nrc="2", semestre="2026-2",
            listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
        )  # fmt: skip
        p = PestanaNotas()
        qtbot.addWidget(p)
        p.cargar(con, curso_id, False)
        assert "no tiene evaluaciones" in p.aviso.text()
        assert p.modelo.columnCount() == 0
        assert Esquema.vacio().raiz.hijos == []


class TestIngresar:
    def test_escribir_con_coma_y_recalcular(self, con, curso, pestana):
        est = pestana.modelo.fila(0).estudiante
        assert pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "4,3")
        assert pestana.modelo.setData(indice(pestana, 0, "Solemne 2"), "5.6")
        assert str(nota_de(con, est.id, curso[1], "Solemne 1")) == "4.3"
        assert texto(pestana, 0, "Solemne 2") == "5,60"
        assert texto(pestana, 0, "Solemnes") == "5,0"  # regresión: 4,3 y 5,6 dan 5,0

    def test_se_muestra_como_se_ingreso(self, pestana):
        pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "5,56")
        m = pestana.modelo
        i = indice(pestana, 0, "Solemne 1")
        assert m.data(i) == "5,56"
        assert "Se calcula como 5,6" in m.data(i, Qt.ItemDataRole.ToolTipRole)

    def test_fuera_de_rango(self, con, curso, pestana):
        avisos = []
        pestana.modificado.connect(lambda: avisos.append(1))
        assert not pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "8")
        assert "fuera del rango" in pestana.estado.text()
        assert avisos == []

    def test_borrar_deja_vacia(self, con, curso, pestana):
        i = indice(pestana, 1, "Solemne 1")
        pestana.modelo.setData(i, "6,0")
        pestana.tabla.setCurrentIndex(i)
        pestana.tabla.selectionModel().select(
            i, pestana.tabla.selectionModel().SelectionFlag.ClearAndSelect
        )
        pestana.borrar_seleccion()
        assert texto(pestana, 1, "Solemne 1") == ""
        assert "Se borró 1 nota" in pestana.estado.text()

    def test_faltantes_y_recuperativa(self, pestana):
        m = pestana.modelo
        m.setData(indice(pestana, 0, "Solemne 2"), "2,8")
        i = indice(pestana, 0, "Solemnes")
        assert m.data(i, Qt.ItemDataRole.BackgroundRole).color() == COLOR_SUPUESTA
        assert "Solemne 1 (vacía)" in m.data(i, Qt.ItemDataRole.ToolTipRole)
        m.setData(indice(pestana, 0, "Solemne 1"), "3,5")
        m.setData(indice(pestana, 0, "Recuperativa"), "4,0")
        tachada = m.data(indice(pestana, 0, "Solemne 2"), Qt.ItemDataRole.FontRole)
        assert tachada.strikeOut()
        assert texto(pestana, 0, "Solemnes") == "3,8"

    def test_solo_lectura(self, qtbot, con, curso):
        p = PestanaNotas()
        qtbot.addWidget(p)
        p.cargar(con, curso[0], True)
        assert not p.modelo.es_editable(indice(p, 0, "Solemne 1"))
        p.pegar("5,0")
        assert texto(p, 0, "Solemne 1") == ""


class TestTeclado:
    def test_enter_baja(self, qtbot, pestana):
        from PyQt6.QtWidgets import QLineEdit

        pestana.show()
        qtbot.waitExposed(pestana)
        i = indice(pestana, 0, "Solemne 1")
        pestana.tabla.setCurrentIndex(i)
        pestana.tabla.edit(i)
        editor = pestana.tabla.viewport().findChild(QLineEdit)
        qtbot.keyClicks(editor, "5,5")
        qtbot.keyClick(editor, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: pestana.tabla.currentIndex().row() == 1, timeout=1000)
        qtbot.wait(50)  # y no baja dos veces
        assert texto(pestana, 0, "Solemne 1") == "5,50"
        assert pestana.tabla.currentIndex().row() == 1

    def test_pegar_un_bloque(self, con, curso, pestana):
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Solemne 1"))
        pestana.pegar("4,3\t5,6\n6.0\t5,0\r\n")
        assert [texto(pestana, f, "Solemne 2") for f in (0, 1)] == ["5,60", "5,00"]
        assert texto(pestana, 1, "Solemne 1") == "6,00"
        assert "Se pegaron 4 notas" in pestana.estado.text()

    def test_pegar_mas_filas_que_estudiantes_no_pega(self, pestana):
        """Filas ocultas en la planilla se copian igual y correrían las notas."""
        pestana.tabla.setCurrentIndex(indice(pestana, 2, "Solemne 1"))
        pestana.pegar("5,0\n6,0\n7,0")  # desde la fila 3 solo quedan 2 estudiantes
        assert texto(pestana, 2, "Solemne 1") == ""
        assert "el bloque tiene 3 filas y desde aquí hay 2 estudiantes" in pestana.estado.text()
        assert "filas ocultas" in pestana.estado.text()

    def test_pegar_omite_resultados(self, pestana):
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Recuperativa"))
        pestana.pegar("4,0\t9,9")  # el 9,9 caería en la columna Solemnes
        assert texto(pestana, 0, "Recuperativa") == "4,00"
        assert "1 celdas omitidas" in pestana.estado.text()

    def test_pegar_con_error_no_guarda_nada(self, pestana):
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Solemne 1"))
        pestana.pegar("5,0\nabc\n9")
        assert texto(pestana, 0, "Solemne 1") == ""
        assert "No se guardó ninguna nota" in pestana.estado.text()
        assert "no es un número válido" in pestana.estado.text()

    def test_un_valor_en_varias_celdas(self, pestana):
        tabla = pestana.tabla
        modelo_sel = tabla.selectionModel()
        for f in range(3):
            modelo_sel.select(indice(pestana, f, "Solemne 2"), modelo_sel.SelectionFlag.Select)
        pestana.pegar("4,0")
        assert [texto(pestana, f, "Solemne 2") for f in range(4)] == ["4,00", "4,00", "4,00", ""]

    def test_copiar(self, pestana):
        pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "4,3")
        sel = pestana.tabla.selectionModel()
        sel.select(indice(pestana, 0, "Solemne 1"), sel.SelectionFlag.ClearAndSelect)
        sel.select(indice(pestana, 0, "Solemne 2"), sel.SelectionFlag.Select)
        pestana.tabla.copiar()
        assert QGuiApplication.clipboard().text() == "4,30\t"


class TestGrupalesYRetirados:
    def test_nota_del_grupo_se_ve_en_cada_integrante(self, con, curso, pestana):
        curso_id, esquema = curso
        agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
        (g,) = sg.crear_estructura(con, agr, [(1, 4)])
        ests = [e.id for e in estudiantes_activos(con, curso_id)]
        sg.mover(con, ests[:2], agr, g.id)
        sn.ingresar_nota_grupo(con, g.id, id_de_clave(clave(esquema, "Entrega 1")), "5,5")
        pestana.cargar(con, curso_id, False)
        pestana.elegir_rama(clave(esquema, "Entregas"))
        m = pestana.modelo
        assert texto(pestana, 0, "Entrega 1") == "5,50"
        assert m.data(indice(pestana, 0, "Entrega 1"), Qt.ItemDataRole.ToolTipRole) == (
            "Nota del Grupo 1"
        )
        assert texto(pestana, 2, "Entrega 1") == "sin grupo"

    def test_retirados_en_gris_y_ocultables(self, con, curso, pestana):
        est = pestana.modelo.fila(3).estudiante
        servicio.retirar_estudiante(con, est.id)
        pestana.cargar(con, curso[0], False)
        assert pestana.modelo.rowCount() == 4
        m = pestana.modelo
        assert m.data(m.index(3, 1), Qt.ItemDataRole.FontRole).italic()
        pestana.mostrar_retirados.setChecked(False)
        assert pestana.modelo.rowCount() == 3

    def test_conserva_la_rama_al_recargar(self, con, curso, pestana):
        pestana.elegir_rama(clave(curso[1], "Laboratorio"))
        pestana.cargar(con, curso[0], False)
        assert titulos(pestana)[-1] == "Laboratorio"


def test_servicio_ingresar_varias_todo_o_nada(con, curso):
    curso_id, esquema = curso
    est = estudiantes_activos(con, curso_id)[0].id
    s1 = id_de_clave(clave(esquema, "Solemne 1"))
    s2 = id_de_clave(clave(esquema, "Solemne 2"))
    with pytest.raises(sn.NotasInvalidas) as error:
        sn.ingresar_varias(con, [sn.Cambio(est, s1, "5,0"), sn.Cambio(est, s2, "7,5")])
    assert [p for p, _ in error.value.errores] == [1]
    assert notas.obtener_nota(con, est, s1) is None
    assert sn.ingresar_varias(con, [sn.Cambio(est, s1, "5,0"), sn.Cambio(est, s2, "")]) == 2
    assert str(notas.obtener_nota(con, est, s1).valor) == "5.0"


class TestColores:
    def fondo(self, p, fila, titulo):
        brocha = p.modelo.data(indice(p, fila, titulo), Qt.ItemDataRole.BackgroundRole)
        return None if brocha is None else brocha.color()

    def test_verde_si_aprueba_rojo_si_no(self, pestana):
        m = pestana.modelo
        m.setData(indice(pestana, 0, "Solemne 1"), "3,95")  # se calcula como 4,0
        m.setData(indice(pestana, 0, "Solemne 2"), "3,94")
        m.setData(indice(pestana, 1, "Solemne 1"), "6,0")
        m.setData(indice(pestana, 1, "Solemne 2"), "2,0")
        assert self.fondo(pestana, 0, "Solemne 1") == COLOR_APROBADO
        assert self.fondo(pestana, 0, "Solemne 2") == COLOR_REPROBADO
        assert self.fondo(pestana, 1, "Solemnes") == COLOR_APROBADO  # 4,0
        assert self.fondo(pestana, 2, "Solemne 1") is None  # vacía: sin color
        assert self.fondo(pestana, 2, "Solemnes") == COLOR_SUPUESTA  # faltantes

    def test_se_pueden_apagar(self, pestana):
        pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "6,0")
        pestana.colorear.setChecked(False)
        assert self.fondo(pestana, 0, "Solemne 1") is None

    def test_retirados_sin_color(self, con, curso, pestana):
        pestana.modelo.setData(indice(pestana, 0, "Solemne 1"), "6,0")
        servicio.retirar_estudiante(con, pestana.modelo.fila(0).estudiante.id)
        pestana.cargar(con, curso[0], False)
        fila = pestana.modelo.fila_de(pestana.calculo.filas[0].estudiante.id)
        retirado = next(
            i
            for i in range(pestana.modelo.rowCount())
            if not pestana.modelo.fila(i).estudiante.activo
        )
        assert fila is not None
        assert self.fondo(pestana, retirado, "Solemne 1") is None


class TestPegarPorRut:
    def rut(self, pestana, fila):
        return pestana.modelo.fila(fila).estudiante.rut

    def test_en_cualquier_orden_y_con_filas_que_no_estan(self, pestana):
        r0, r3 = self.rut(pestana, 0), self.rut(pestana, 3)
        ajeno = "20001507K"  # no está en el curso (fila oculta en la planilla)
        pestana.tabla.setCurrentIndex(indice(pestana, 1, "Solemne 1"))  # cualquier fila
        pestana.pegar(f"{r3}\t6,0\t5,0\n{ajeno}\t1,0\t1,0\n\n{int(r0[:-1])}{r0[-1]}\t4,3\t5,6\n")
        assert texto(pestana, 0, "Solemne 1") == "4,30"
        assert texto(pestana, 0, "Solemne 2") == "5,60"
        assert texto(pestana, 3, "Solemne 1") == "6,00"
        assert texto(pestana, 1, "Solemne 1") == ""  # no venía en el bloque
        estado = pestana.estado.text()
        assert "Se pegaron 4 notas" in estado and "Pegado por RUT" in estado
        assert "1 RUT no está en este curso" in estado and "20.001.507-K" in estado

    def test_rut_con_formato(self, pestana):
        from pynotas.dominio.rut import formatear as formatear_rut

        r1 = self.rut(pestana, 1)
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Solemne 2"))
        pestana.pegar(f"{formatear_rut(r1)}\t3,9")
        assert texto(pestana, 1, "Solemne 2") == "3,90"

    def test_hay_que_estar_en_una_columna_de_notas(self, pestana):
        pestana.tabla.setCurrentIndex(pestana.modelo.index(0, 1))  # Apellidos
        pestana.pegar(f"{self.rut(pestana, 0)}\t5,0")
        assert "ubícate en la columna de la primera nota" in pestana.estado.text()

    def test_rut_repetido(self, pestana):
        r0 = self.rut(pestana, 0)
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Solemne 1"))
        pestana.pegar(f"{r0}\t5,0\n{r0}\t6,0")
        assert "repite el RUT" in pestana.estado.text()
        assert texto(pestana, 0, "Solemne 1") == ""

    def test_notas_no_se_confunden_con_rut(self):
        from pynotas.ui.pestana_notas import ruts_del_bloque

        assert ruts_del_bloque([["1.60", "5,0"], ["7.00", "4,0"]]) is None
        assert ruts_del_bloque([["123456785"]]) is None  # una sola columna: notas
        assert ruts_del_bloque([["123456785", "5,0"], ["", ""]]) == ["123456785", ""]


@pytest.fixture
def con_grupos(con, curso, pestana):
    """Grupo 1: los dos primeros estudiantes; Grupo 2: el tercero; el cuarto, sin grupo."""
    curso_id, esquema = curso
    agr = grupos.agrupacion_por_nombre(con, curso_id, "Grupos").id
    g1, g2 = sg.crear_estructura(con, agr, [(2, 4)])
    ests = [pestana.modelo.fila(i).estudiante.id for i in range(4)]
    sg.mover(con, ests[:2], agr, g1.id)
    sg.mover(con, ests[2:3], agr, g2.id)
    pestana.cargar(con, curso_id, False)
    pestana.elegir_rama(clave(esquema, "Proyecto"))
    return g1, g2, ests


def titulos_grupos(p):
    m = p.modelo_grupos
    return [m.headerData(c, Qt.Orientation.Horizontal) for c in range(m.columnCount())]


def indice_grupo(p, fila, titulo):
    return p.modelo_grupos.index(fila, titulos_grupos(p).index(titulo))


class TestNotasPorGrupo:
    def test_tabla_de_grupos_solo_con_ramas_grupales(self, pestana, curso, con_grupos):
        assert not pestana.panel_grupos.isHidden()
        assert titulos_grupos(pestana) == ["Grupo", "Integrantes", "Entrega 1", "Entrega 2"]
        m = pestana.modelo_grupos
        assert [m.data(m.index(f, 1)) for f in range(2)] == ["Apellido, Apellido", "Apellido"]
        assert "Apellido 0, Nombre 0" in m.data(m.index(0, 1), Qt.ItemDataRole.ToolTipRole)
        pestana.elegir_rama(clave(curso[1], "Solemnes"))
        assert pestana.panel_grupos.isHidden()

    def test_columna_grupo_en_la_tabla_de_estudiantes(self, pestana, curso, con_grupos):
        assert [texto(pestana, f, "Grupo") for f in range(4)] == ["1", "1", "2", "—"]
        pestana.elegir_rama(clave(curso[1], "Solemnes"))  # también fuera de la rama grupal
        assert [texto(pestana, f, "Grupo") for f in range(4)] == ["1", "1", "2", "—"]

    def test_nota_del_grupo_llega_a_cada_integrante(self, con, pestana, con_grupos):
        avisos = []
        pestana.modificado.connect(lambda: avisos.append(1))
        assert pestana.modelo_grupos.setData(indice_grupo(pestana, 0, "Entrega 1"), "5,5")
        assert [texto(pestana, f, "Entrega 1") for f in range(4)] == [
            "5,50",
            "5,50",
            "",
            "sin grupo",
        ]
        assert avisos == [1]

    def test_excepcion_y_volver_al_grupo(self, con, curso, pestana, con_grupos):
        pestana.modelo_grupos.setData(indice_grupo(pestana, 0, "Entrega 1"), "5,5")
        m = pestana.modelo
        i = indice(pestana, 1, "Entrega 1")
        assert m.setData(i, "6,5")
        assert texto(pestana, 1, "Entrega 1") == "6,50"
        assert texto(pestana, 0, "Entrega 1") == "5,50"  # el resto del grupo, igual
        assert m.data(i, Qt.ItemDataRole.DecorationRole) is not None  # ✎
        assert "reemplaza a la del Grupo 1" in m.data(i, Qt.ItemDataRole.ToolTipRole)
        assert "nota individual" in pestana.estado.text()
        sel = pestana.tabla.selectionModel()
        sel.select(i, sel.SelectionFlag.ClearAndSelect)
        assert pestana._excepciones_seleccionadas() == [i]
        pestana.volver_al_grupo()
        assert texto(pestana, 1, "Entrega 1") == "5,50"
        assert m.data(i, Qt.ItemDataRole.DecorationRole) is None
        assert "Vuelven a tener la nota de su grupo" in pestana.estado.text()

    def test_supr_en_excepcion_vuelve_al_grupo(self, pestana, con_grupos):
        pestana.modelo_grupos.setData(indice_grupo(pestana, 0, "Entrega 1"), "5,5")
        i = indice(pestana, 0, "Entrega 1")
        pestana.modelo.setData(i, "2,0")
        otra = indice(pestana, 1, "Entrega 1")  # nota del grupo: Supr no la toca
        sel = pestana.tabla.selectionModel()
        sel.select(i, sel.SelectionFlag.ClearAndSelect)
        sel.select(otra, sel.SelectionFlag.Select)
        pestana.borrar_seleccion()
        assert [texto(pestana, f, "Entrega 1") for f in (0, 1)] == ["5,50", "5,50"]

    def test_pegar_en_columna_grupal_de_estudiantes_se_omite(self, pestana, con_grupos):
        pestana.tabla.setCurrentIndex(indice(pestana, 0, "Entrega 1"))
        pestana.pegar("6,0\n6,0")
        assert texto(pestana, 0, "Entrega 1") == ""
        assert "tabla de grupos" in pestana.estado.text()

    def test_pegar_en_la_tabla_de_grupos(self, pestana, con_grupos):
        pestana.tabla_grupos.setCurrentIndex(indice_grupo(pestana, 0, "Entrega 1"))
        pestana.pegar_grupos("5,0\t6,0\n4,0\t3,5\n")
        assert [texto(pestana, f, "Entrega 2") for f in range(3)] == ["6,00", "6,00", "3,50"]
        assert "Se pegaron 4 notas de grupo" in pestana.estado.text()

    def test_pegar_en_grupos_valida_todo(self, pestana, con_grupos):
        pestana.tabla_grupos.setCurrentIndex(indice_grupo(pestana, 0, "Entrega 1"))
        pestana.pegar_grupos("5,0\n9,0")
        assert "No se guardó ninguna nota" in pestana.estado.text()
        assert "Grupo 2" in pestana.estado.text()
        pestana.pegar_grupos("5,0\n4,0\n3,0")
        assert "el bloque tiene 3 filas y desde aquí hay 2 grupos" in pestana.estado.text()

    def test_borrar_en_la_tabla_de_grupos(self, pestana, con_grupos):
        i = indice_grupo(pestana, 1, "Entrega 2")
        pestana.modelo_grupos.setData(i, "4,0")
        sel = pestana.tabla_grupos.selectionModel()
        sel.select(i, sel.SelectionFlag.ClearAndSelect)
        pestana.borrar_grupos()
        assert texto(pestana, 2, "Entrega 2") == ""

    def test_nota_de_grupo_invalida(self, pestana, con_grupos):
        assert not pestana.modelo_grupos.setData(indice_grupo(pestana, 0, "Entrega 1"), "0,5")
        assert "No se guardó la nota del Grupo 1" in pestana.estado.text()

    def test_colores_en_la_tabla_de_grupos(self, pestana, con_grupos):
        i = indice_grupo(pestana, 0, "Entrega 1")
        pestana.modelo_grupos.setData(i, "3,0")
        fondo = pestana.modelo_grupos.data(i, Qt.ItemDataRole.BackgroundRole).color()
        assert fondo == COLOR_REPROBADO
        pestana.colorear.setChecked(False)
        assert pestana.modelo_grupos.data(i, Qt.ItemDataRole.BackgroundRole) is None

    def test_sin_grupos_formados(self, con, curso, pestana):
        pestana.elegir_rama(clave(curso[1], "Entregas"))
        assert not pestana.panel_grupos.isHidden()
        assert "fórmalos en la pestaña Grupos" in pestana.titulo_grupos.text()

    def test_solo_lectura(self, qtbot, con, curso, con_grupos):
        p = PestanaNotas()
        qtbot.addWidget(p)
        p.cargar(con, curso[0], True)
        p.elegir_rama(clave(curso[1], "Proyecto"))
        assert not p.modelo_grupos.es_editable(indice_grupo(p, 0, "Entrega 1"))
        assert not p.modelo.es_editable(indice(p, 0, "Entrega 1"))


def test_primer_apellido():
    from pynotas.ui.modelos.notas_grupo import primer_apellido, resumen_integrantes

    assert primer_apellido("Rojas Pérez") == "Rojas"
    assert primer_apellido("De la Fuente Soto") == "De la Fuente"
    assert primer_apellido("Muñoz") == "Muñoz"
    assert resumen_integrantes([]) == "—"
