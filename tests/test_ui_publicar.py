"""Pestaña Publicar (datos ficticios, diálogos falsos)."""

import pytest
from falsos import DialogosFalsos
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.rut import digito_verificador
from pynotas.dominio.rut import formatear as formatear_rut
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import notas as sn
from pynotas.servicios import publicacion as pub
from pynotas.ui.pestana_publicar import PestanaPublicar, nombre_de_archivo


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


@pytest.fixture
def curso(con):
    filas = [
        FilaListado(i + 2, f"{r}{digito_verificador(str(r))}", f"Apellido{i}", f"Nombre{i}")
        for i, r in enumerate(range(17_000_000, 17_000_006))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, _ = servicio.aplicar_esquema(con, curso_id, *PLANTILLAS_INCLUIDAS[0].crear())
    hojas = {n.nombre: id_de_clave(n.clave) for n in esquema.hojas()}
    ests = estudiantes_activos(con, curso_id)
    for i, e in enumerate(ests):
        sn.ingresar_nota(con, e.id, hojas["Solemne 1"], f"{4 + i * 0.25:.2f}".replace(".", ","))
        if i:  # al primero le falta la Solemne 2
            sn.ingresar_nota(con, e.id, hojas["Solemne 2"], "5,0")
    return curso_id, esquema, ests


def clave(esquema, nombre):
    return next(n.clave for n in esquema.nodos() if n.nombre == nombre)


@pytest.fixture
def abrir_pestana(qtbot, con, curso):
    def abrir(dialogos=None):
        p = PestanaPublicar(dialogos or DialogosFalsos())
        qtbot.addWidget(p)
        p.cargar(con, curso[0])
        return p

    return abrir


def encabezados(p):
    return [p.tabla.horizontalHeaderItem(c).text() for c in range(p.tabla.columnCount())]


def columna(p, titulo):
    c = encabezados(p).index(titulo)
    return [p.tabla.item(f, c).text() for f in range(p.tabla.rowCount())]


class TestElegir:
    def test_sin_marcar_no_hay_nada_que_publicar(self, abrir_pestana):
        p = abrir_pestana()
        assert p.tabla.rowCount() == 0 and not p.boton_copiar.isEnabled()
        assert "Marca a la izquierda" in p.titulo.text()

    def test_arbol_con_evaluaciones_y_notas_del_curso(self, abrir_pestana):
        p = abrir_pestana()
        textos = [i.text(0) for i in p._items()]
        assert textos[:4] == ["Solemnes", "Solemne 1", "Solemne 2", "Recuperativa"]
        assert textos[-4:] == ["NP", "Eximido", "Nota requerida", "Nota final"]

    def test_marcar_columnas(self, abrir_pestana, curso):
        _, esquema, ests = curso
        p = abrir_pestana()
        p.marcar(clave(esquema, "Solemnes"), clave(esquema, "Solemne 1"))
        assert encabezados(p) == ["RUT", "Solemne 1", "Nota final Solemne"]
        assert p.tabla.rowCount() == len(ests)
        assert sorted(columna(p, "RUT")) == sorted(formatear_rut(e.rut) for e in ests)
        assert "4,00" in columna(p, "Solemne 1")  # notas ingresadas con dos decimales
        assert p.boton_copiar.isEnabled()

    def test_marcar_un_padre_no_marca_a_los_hijos(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemnes"))
        assert encabezados(p) == ["RUT", "Nota final Solemne"]

    def test_desmarcar_todo(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemne 1"), pub.FINAL)
        p.desmarcar_todo()
        assert p.claves_marcadas() == [] and p.tabla.rowCount() == 0

    def test_recuerda_lo_marcado_al_volver(self, abrir_pestana, con, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemne 1"))
        p.cargar(con, curso[0])
        assert encabezados(p) == ["RUT", "Solemne 1"]


class TestOrden:
    def test_el_orden_no_cambia_al_marcar_otra_columna(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemne 1"))
        antes = columna(p, "RUT")
        p.marcar(clave(curso[1], "Solemne 2"))
        assert columna(p, "RUT") == antes

    def test_desordenar_de_nuevo(self, abrir_pestana, curso, monkeypatch):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemne 1"))
        antes = columna(p, "RUT")
        monkeypatch.setattr(pub.random, "SystemRandom", lambda: _Invertir())
        p.desordenar()
        assert columna(p, "RUT") != antes
        assert "Nuevo orden" in p.estado.text()


class _Invertir:
    def shuffle(self, filas):
        filas.sort(key=lambda f: f.rut, reverse=True)


class TestProvisorios:
    def test_aviso_y_celda_marcada(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemnes"))
        assert "Nota final Solemne: 1" in p.aviso.text() and "quedan vacíos" in p.aviso.text()
        assert not p.aviso.isHidden()
        vacias = [t for t in columna(p, "Nota final Solemne") if t == ""]
        assert len(vacias) == 1

    def test_incluirlos(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemnes"))
        p.incluir.setChecked(True)
        assert "" not in columna(p, "Nota final Solemne")
        assert "se publican calculados con 1,0" in p.aviso.text()


class TestCopiarYGuardar:
    def test_copiar_para_chamilo(self, abrir_pestana, curso):
        p = abrir_pestana()
        avisos = []
        p.publicado.connect(lambda: avisos.append(1))
        p.marcar(clave(curso[1], "Solemne 1"))
        p.copiar()
        datos = QGuiApplication.clipboard().mimeData()
        assert datos.hasHtml() and "<table" in datos.html()
        assert datos.text().startswith("<p")  # el código, para «Código fuente»
        assert "Apellido" not in datos.html()  # sin nombres
        assert avisos == [1] and "Copiada" in p.estado.text()

    @pytest.mark.parametrize("formato", ["html", "pdf", "xlsx", "csv"])
    def test_guardar(self, abrir_pestana, curso, tmp_path, formato):
        dialogos = DialogosFalsos(elegir_ruta_para_guardar=tmp_path / "publicacion")
        p = abrir_pestana(dialogos)
        p.marcar(clave(curso[1], "Solemne 1"), pub.FINAL)
        destino = p.guardar(formato)
        assert destino == tmp_path / f"publicacion.{formato}" and destino.exists()
        assert dialogos.ruta_inicial.name == f"Notas-NRC1001-Solemne-1-Nota-final.{formato}"
        assert "Guardado en" in p.estado.text()

    def test_guardar_cancelado(self, abrir_pestana, curso):
        p = abrir_pestana(DialogosFalsos(elegir_ruta_para_guardar=None))
        p.marcar(pub.FINAL)
        assert p.guardar("pdf") is None


def test_nombre_de_archivo_sin_caracteres_raros(con, curso):
    publicacion = pub.armar_publicacion(con, curso[0], [clave(curso[1], "Solemne 1"), pub.NP])
    assert nombre_de_archivo(publicacion, "1001") == "Notas-NRC1001-Solemne-1-NP"


def test_curso_sin_esquema(qtbot, con):
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc="9", semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    p = PestanaPublicar(DialogosFalsos())
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    p.marcar(pub.FINAL)
    assert "No se puede publicar" in p.estado.text()
    assert p.tabla.rowCount() == 0


def test_items_marcables(abrir_pestana):
    p = abrir_pestana()
    assert all(i.flags() & Qt.ItemFlag.ItemIsUserCheckable for i in p._items())


class TestHistorial:
    def test_copiar_y_guardar_quedan_en_el_historial(self, abrir_pestana, curso, tmp_path):
        dialogos = DialogosFalsos(elegir_ruta_para_guardar=tmp_path / "x")
        p = abrir_pestana(dialogos)
        avisos = []
        p.modificado.connect(lambda: avisos.append(1))
        p.marcar(clave(curso[1], "Solemne 1"))
        p.copiar()
        p.guardar("pdf")
        assert p.historial.topLevelItemCount() == 2
        assert [p.historial.topLevelItem(i).text(1) for i in range(2)] == ["PDF", "Chamilo"]
        assert p.historial.topLevelItem(0).text(2) == "Solemne 1"
        assert avisos == [1, 1]
        assert p.item_de(clave(curso[1], "Solemne 1")).text(1).startswith("✔")
        assert p.item_de(clave(curso[1], "Solemne 2")).text(1) == ""

    def test_solo_lectura_no_registra(self, qtbot, con, curso):
        p = PestanaPublicar(DialogosFalsos())
        qtbot.addWidget(p)
        p.cargar(con, curso[0], solo_lectura=True)
        p.marcar(pub.FINAL)
        p.copiar()
        assert p.historial.topLevelItemCount() == 0

    def test_repetir_una_publicacion(self, abrir_pestana, curso):
        p = abrir_pestana()
        p.marcar(clave(curso[1], "Solemne 1"), pub.FINAL)
        p.incluir.setChecked(True)
        p.copiar()
        p.desmarcar_todo()
        p.incluir.setChecked(False)
        p.repetir(p.historial.topLevelItem(0))
        assert encabezados(p) == ["RUT", "Solemne 1", "Nota final"]
        assert p.incluir.isChecked()

    def test_quitar_del_historial(self, abrir_pestana, curso):
        dialogos = DialogosFalsos(confirmar=True)
        p = abrir_pestana(dialogos)
        p.marcar(pub.FINAL)
        p.copiar()
        p.quitar(p.historial.topLevelItem(0))
        assert p.historial.topLevelItemCount() == 0
        assert p.item_de(pub.FINAL).text(1) == ""

    def test_quitar_cancelado(self, abrir_pestana, curso):
        p = abrir_pestana(DialogosFalsos(confirmar=False))
        p.marcar(pub.FINAL)
        p.copiar()
        p.quitar(p.historial.topLevelItem(0))
        assert p.historial.topLevelItemCount() == 1


class TestEximidos:
    def test_filtrar_eximidos(self, abrir_pestana, con, curso):
        p = abrir_pestana()
        assert p.eximidos.isEnabled()
        p.marcar(pub.FINAL)
        todos = p.tabla.rowCount()
        p.eximidos.setCurrentIndex(p.eximidos.findData(pub.SOLO_EXIMIDOS))
        solo = p.tabla.rowCount()
        p.eximidos.setCurrentIndex(p.eximidos.findData(pub.SIN_EXIMIDOS))
        sin = p.tabla.rowCount()
        assert solo + sin == todos
        assert "sin los eximidos" in p.titulo.text()

    def test_sin_regla_de_eximicion_no_se_elige(self, qtbot, con):
        curso_id = servicio.crear_curso_con_listado(
            con, asignatura="X", nrc="9", semestre="2026-2",
            listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
        )  # fmt: skip
        p = PestanaPublicar(DialogosFalsos())
        qtbot.addWidget(p)
        p.cargar(con, curso_id)
        assert not p.eximidos.isEnabled()
        assert p.eximidos.currentData() == pub.TODOS
