"""Pruebas del arranque y la ventana principal, con diálogos falsos.

Dos equipos simulados («PC-CASA» y «PC-OFICINA») comparten una carpeta «Dropbox».
"""

from pathlib import Path

import pytest
from falsos import DialogosFalsos

from pynotas.config import NOMBRE_BASE, Configuracion
from pynotas.db.repos import cursos
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.sesion import Sesion, crear_base_nueva, leer_bloqueo
from pynotas.ui import arranque
from pynotas.ui.dialogos import Eleccion
from pynotas.ui.ventana_principal import VentanaPrincipal

CASA = {"equipo": "PC-CASA", "usuario": "profe"}
OFICINA = {"equipo": "PC-OFICINA", "usuario": "profe"}


@pytest.fixture
def entorno(tmp_path):
    local = tmp_path / "local"
    local.mkdir()
    dropbox = tmp_path / "Dropbox" / "PyNotas"
    dropbox.mkdir(parents=True)
    config = Configuracion(tmp_path / "config.ini", local)
    return config, local, dropbox


def configurar_otro_equipo(tmp_path, dropbox):
    local = tmp_path / "local-oficina"
    local.mkdir()
    config = Configuracion(tmp_path / "config-oficina.ini", local)
    config.cambiar_carpeta(dropbox, usar_existente=True)
    return config, local


def listado(*ruts):
    filas = [FilaListado(i + 2, r, f"Apellido{i}", "Nombre") for i, r in enumerate(ruts)]
    return Listado("lista.xlsx", "Worksheet", filas, [])


def crear_curso(con, nrc, semestre="2026-2", asignatura="Química"):
    return servicio.crear_curso_con_listado(
        con, asignatura=asignatura, nrc=nrc, semestre=semestre, listado=listado("123456785")
    )


def nrcs_en(ruta):
    import sqlite3

    con = sqlite3.connect(ruta)
    try:
        return sorted(f[0] for f in con.execute("SELECT nrc FROM curso"))
    finally:
        con.close()


# --- arranque ---------------------------------------------------------------------


class TestArranque:
    def test_primera_vez_crea_la_base_si_se_pide(self, entorno):
        config, local, _ = entorno
        dialogos = DialogosFalsos(sin_base=Eleccion.CREAR)
        sesion = arranque.iniciar(config, local, dialogos, **CASA)
        assert sesion is not None and not sesion.solo_lectura
        assert config.ruta_base.exists()
        sesion.cerrar()

    def test_primera_vez_salir_no_crea_nada(self, entorno):
        config, local, _ = entorno
        assert arranque.iniciar(config, local, DialogosFalsos(), **CASA) is None
        assert not config.ruta_base.exists()

    def test_segundo_equipo_busca_la_carpeta_de_dropbox(self, entorno):
        config, local, dropbox = entorno
        crear_base_nueva(dropbox / NOMBRE_BASE)
        dialogos = DialogosFalsos(sin_base=Eleccion.BUSCAR, elegir_carpeta=dropbox)
        sesion = arranque.iniciar(config, local, dialogos, **CASA)
        assert config.carpeta_datos == dropbox.resolve()
        assert sesion.ruta_base == (dropbox / NOMBRE_BASE).resolve()
        sesion.cerrar()

    def test_carpeta_ausente(self, entorno):
        config, local, dropbox = entorno
        config.cambiar_carpeta(dropbox)
        dropbox.rmdir()
        dialogos = DialogosFalsos()
        assert arranque.iniciar(config, local, dialogos, **CASA) is None
        assert dialogos.llamadas == ["carpeta_ausente"]
        assert not dropbox.exists()  # no la creó

    def test_carpeta_ausente_y_luego_la_encuentra(self, entorno, tmp_path):
        config, local, dropbox = entorno
        config.cambiar_carpeta(dropbox)
        dropbox.rmdir()
        otra = tmp_path / "Dropbox-real"
        otra.mkdir()
        crear_base_nueva(otra / NOMBRE_BASE)
        dialogos = DialogosFalsos(carpeta_ausente=Eleccion.BUSCAR, elegir_carpeta=otra)
        sesion = arranque.iniciar(config, local, dialogos, **CASA)
        assert sesion.ruta_base == (otra / NOMBRE_BASE).resolve()
        sesion.cerrar()

    def test_avisa_copias_en_conflicto(self, entorno):
        config, local, _ = entorno
        crear_base_nueva(config.ruta_base)
        (config.carpeta_datos / "notas (conflicted copy of PC 2026-12-13).db").write_bytes(b"")
        dialogos = DialogosFalsos()
        sesion = arranque.iniciar(config, local, dialogos, **CASA)
        assert "aviso" in dialogos.llamadas
        assert "conflicted copy" in dialogos.ultimo_texto
        sesion.cerrar()

    @pytest.fixture
    def base_abierta_en_casa(self, entorno, tmp_path):
        config, local, dropbox = entorno
        config.cambiar_carpeta(dropbox)
        crear_base_nueva(config.ruta_base)
        sesion_casa = Sesion.abrir(config.ruta_base, local, **CASA)
        yield configurar_otro_equipo(tmp_path, dropbox)
        sesion_casa.cerrar(descartar=True)

    def test_bloqueada_cancelar(self, base_abierta_en_casa):
        config, local = base_abierta_en_casa
        dialogos = DialogosFalsos(bloqueada=Eleccion.CANCELAR)
        assert arranque.iniciar(config, local, dialogos, **OFICINA) is None
        assert dialogos.bloqueo_visto.equipo == "PC-CASA"

    def test_bloqueada_solo_lectura(self, base_abierta_en_casa):
        config, local = base_abierta_en_casa
        dialogos = DialogosFalsos(bloqueada=Eleccion.SOLO_LECTURA)
        sesion = arranque.iniciar(config, local, dialogos, **OFICINA)
        assert sesion.solo_lectura
        sesion.cerrar()
        assert leer_bloqueo(config.ruta_base).equipo == "PC-CASA"

    def test_bloqueada_tomar_el_control(self, base_abierta_en_casa):
        config, local = base_abierta_en_casa
        dialogos = DialogosFalsos(bloqueada=Eleccion.TOMAR_CONTROL)
        sesion = arranque.iniciar(config, local, dialogos, **OFICINA)
        assert leer_bloqueo(config.ruta_base).equipo == "PC-OFICINA"
        sesion.cerrar()

    @pytest.mark.parametrize(
        ("eleccion", "nrcs"),
        [(Eleccion.RECUPERAR, ["1001"]), (Eleccion.DESCARTAR, [])],
    )
    def test_recuperar_tras_una_caida(self, entorno, eleccion, nrcs):
        config, local, _ = entorno
        crear_base_nueva(config.ruta_base)
        sesion = Sesion.abrir(config.ruta_base, local, **CASA)
        crear_curso(sesion.con, "1001")
        sesion.con.close()  # caída

        dialogos = DialogosFalsos(recuperar_cambios=eleccion)
        sesion = arranque.iniciar(config, local, dialogos, **CASA)
        assert [c.nrc for c in cursos.listar_cursos(sesion.con)] == nrcs
        sesion.cerrar(descartar=True)


# --- ventana principal ---------------------------------------------------------------


@pytest.fixture
def abrir_ventana(qtbot, entorno):
    config, local, _ = entorno
    if not config.ruta_base.exists():
        crear_base_nueva(config.ruta_base)
    ventanas = []

    def abrir(dialogos=None, sesion=None, identidad=CASA):
        dialogos = dialogos or DialogosFalsos()
        sesion = sesion or Sesion.abrir(config.ruta_base, local, **identidad)
        ventana = VentanaPrincipal(config, sesion, dialogos, local, identidad=identidad)
        qtbot.addWidget(ventana)
        ventanas.append(ventana)
        return ventana

    yield abrir
    for ventana in ventanas:
        if ventana.sesion is not None:
            ventana.sesion.cerrar(descartar=True)
            ventana.sesion = None


def textos_barra(ventana):
    resultado = []
    for i in range(ventana.barra.topLevelItemCount()):
        semestre = ventana.barra.topLevelItem(i)
        hijos = [semestre.child(j).text(0) for j in range(semestre.childCount())]
        resultado.append((semestre.text(0), hijos))
    return resultado


class TestVentana:
    def test_sin_cursos(self, abrir_ventana):
        ventana = abrir_ventana()
        assert ventana.derecha.currentWidget() is ventana.sin_cursos
        assert not ventana.accion_eliminar.isEnabled()
        assert not ventana.isWindowModified()

    def test_cursos_por_semestre(self, abrir_ventana):
        ventana = abrir_ventana()
        crear_curso(ventana.con, "1001", "2026-2", "Química")
        crear_curso(ventana.con, "2002", "2026-2", "Electricidad")
        crear_curso(ventana.con, "3003", "2027-1", "Física")
        ventana.refrescar()
        assert textos_barra(ventana) == [
            ("Semestre 2027-1", ["Física (NRC 3003)"]),
            ("Semestre 2026-2", ["Electricidad (NRC 2002)", "Química (NRC 1001)"]),
        ]
        assert "Física (NRC 3003)" in ventana.titulo_curso.text()

    def test_asterisco_y_guardar(self, abrir_ventana, entorno):
        config = entorno[0]
        ventana = abrir_ventana()
        crear_curso(ventana.con, "1001")
        ventana.refrescar()
        assert ventana.isWindowModified()
        assert nrcs_en(config.ruta_base) == []

        ventana.accion_guardar.trigger()

        assert not ventana.isWindowModified()
        assert nrcs_en(config.ruta_base) == ["1001"]

    def test_recuerda_el_ultimo_curso(self, abrir_ventana):
        ventana = abrir_ventana()
        crear_curso(ventana.con, "1001")
        segundo = crear_curso(ventana.con, "2002", asignatura="Electricidad")
        ventana.refrescar()
        ventana.guardar()
        ventana.refrescar(seleccionar=segundo)
        ventana.close()

        otra = abrir_ventana()
        assert otra.barra.curso_actual() == segundo

    def test_eliminar_curso_con_confirmacion(self, abrir_ventana):
        dialogos = DialogosFalsos(confirmar_eliminar_curso=[False, True])
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()

        ventana.accion_eliminar.trigger()
        assert len(cursos.listar_cursos(ventana.con)) == 1
        assert (dialogos.resumen_visto.estudiantes, dialogos.resumen_visto.notas) == (1, 0)

        ventana.accion_eliminar.trigger()
        assert cursos.listar_cursos(ventana.con) == []
        assert ventana.derecha.currentWidget() is ventana.sin_cursos

    def test_guardar_excel_y_eliminar(self, abrir_ventana, tmp_path):
        dialogos = DialogosFalsos(
            confirmar_eliminar_curso="excel", elegir_ruta_para_guardar=tmp_path / "curso"
        )
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()
        ventana.accion_eliminar.trigger()
        assert (tmp_path / "curso.xlsx").exists()
        assert dialogos.ruta_inicial.name == "Curso-NRC1001-2026-2.xlsx"
        assert cursos.listar_cursos(ventana.con) == []

    def test_sin_elegir_donde_guardar_el_excel_no_se_elimina(self, abrir_ventana):
        dialogos = DialogosFalsos(confirmar_eliminar_curso="excel", elegir_ruta_para_guardar=None)
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()
        ventana.accion_eliminar.trigger()
        assert len(cursos.listar_cursos(ventana.con)) == 1

    def test_guardar_excel_desde_el_menu(self, abrir_ventana, tmp_path):
        dialogos = DialogosFalsos(elegir_ruta_para_guardar=tmp_path / "x.xlsx")
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()
        assert ventana.accion_excel.isEnabled()
        ventana.accion_excel.trigger()
        assert (tmp_path / "x.xlsx").exists()
        assert "Excel del curso guardado" in ventana.statusBar().currentMessage()


class TestCerrar:
    def test_sin_cambios_cierra_sin_preguntar(self, abrir_ventana):
        dialogos = DialogosFalsos()
        ventana = abrir_ventana(dialogos)
        assert ventana.close()
        assert "guardar_antes" not in dialogos.llamadas

    @pytest.mark.parametrize(
        ("eleccion", "cerro", "nrcs"),
        [
            (Eleccion.GUARDAR, True, ["1001"]),
            (Eleccion.DESCARTAR, True, []),
            (Eleccion.CANCELAR, False, []),
        ],
    )
    def test_con_cambios_pregunta(self, abrir_ventana, entorno, eleccion, cerro, nrcs):
        ventana = abrir_ventana(DialogosFalsos(guardar_antes=eleccion))
        crear_curso(ventana.con, "1001")
        ventana.refrescar()
        assert ventana.close() is cerro
        assert nrcs_en(entorno[0].ruta_base) == nrcs
        assert (ventana.sesion is None) is cerro


class TestDosEquipos:
    def test_solo_lectura(self, abrir_ventana, entorno, tmp_path):
        config, _local, dropbox = entorno
        config.cambiar_carpeta(dropbox)  # la base que creó abrir_ventana se mueve a Dropbox
        casa = abrir_ventana()
        crear_curso(casa.con, "1001")
        casa.guardar()

        config_of, local_of = configurar_otro_equipo(tmp_path, dropbox)
        sesion = Sesion.abrir(config_of.ruta_base, local_of, solo_lectura=True, **OFICINA)
        oficina = VentanaPrincipal(config_of, sesion, DialogosFalsos(), local_of, identidad=OFICINA)
        try:
            assert oficina.aviso_solo_lectura.isVisibleTo(oficina)
            assert "solo lectura" in oficina.windowTitle()
            assert "PC-CASA" in oficina.aviso_solo_lectura.text()
            assert not oficina.accion_guardar.isEnabled()
            assert not oficina.accion_eliminar.isEnabled()
            assert not oficina.accion_nuevo.isEnabled()
            assert textos_barra(oficina) == [("Semestre 2026-2", ["Química (NRC 1001)"])]
        finally:
            oficina.sesion.cerrar()
            oficina.sesion = None

    def test_guardar_tras_perder_el_control_ofrece_una_copia(
        self, abrir_ventana, entorno, tmp_path
    ):
        config, _, dropbox = entorno
        config.cambiar_carpeta(dropbox)  # la base que creó abrir_ventana se mueve a Dropbox
        copia = tmp_path / "mis-cambios.db"
        dialogos = DialogosFalsos(elegir_archivo_guardar_como=copia)
        casa = abrir_ventana(dialogos)
        crear_curso(casa.con, "1001")

        config_of, local_of = configurar_otro_equipo(tmp_path, dropbox)
        oficina = Sesion.abrir(config_of.ruta_base, local_of, tomar_control=True, **OFICINA)

        assert casa.guardar() is False
        assert "error" in dialogos.llamadas
        assert "tomó el control" in dialogos.ultimo_texto
        assert nrcs_en(copia) == ["1001"]
        assert nrcs_en(config.ruta_base) == []
        assert casa.isWindowModified()
        oficina.cerrar()


class TestCambiarCarpeta:
    def test_mueve_la_base_y_sigue_trabajando(self, abrir_ventana, entorno):
        _config, local, dropbox = entorno
        dialogos = DialogosFalsos(elegir_carpeta=dropbox, guardar_antes=Eleccion.GUARDAR)
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()

        ventana.accion_carpeta.trigger()

        assert not (local / NOMBRE_BASE).exists()
        assert nrcs_en(dropbox / NOMBRE_BASE) == ["1001"]
        assert ventana.sesion.ruta_base == (dropbox / NOMBRE_BASE).resolve()
        assert str(dropbox) in ventana.windowTitle()
        assert textos_barra(ventana) == [("Semestre 2026-2", ["Química (NRC 1001)"])]
        assert leer_bloqueo(dropbox / NOMBRE_BASE).equipo == "PC-CASA"

    def test_cancelar_no_cambia_nada(self, abrir_ventana, entorno):
        config, local, _ = entorno
        ventana = abrir_ventana(DialogosFalsos(elegir_carpeta=None))
        sesion = ventana.sesion
        ventana.accion_carpeta.trigger()
        assert ventana.sesion is sesion
        assert config.carpeta_datos == local

    def test_carpeta_con_otra_base(self, abrir_ventana, entorno):
        config, local, dropbox = entorno
        crear_base_nueva(dropbox / NOMBRE_BASE)
        ventana = abrir_ventana(DialogosFalsos(elegir_carpeta=dropbox, usar_base_existente=True))
        ventana.accion_carpeta.trigger()
        assert config.carpeta_datos == Path(dropbox).resolve()
        assert (local / NOMBRE_BASE).exists()  # la anterior no se borra


class TestNuevoCurso:
    def test_crea_y_selecciona_el_curso(self, abrir_ventana):
        dialogos = DialogosFalsos(
            nuevo_curso=lambda con: crear_curso(con, "7007", "2026-2", "Física")
        )
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        ventana.refrescar()

        ventana.accion_nuevo.trigger()

        assert ventana.titulo_curso.text().startswith("Física (NRC 7007)")
        assert ventana.isWindowModified()

    def test_cancelar(self, abrir_ventana):
        ventana = abrir_ventana(DialogosFalsos(nuevo_curso=None))
        ventana.accion_nuevo.trigger()
        assert cursos.listar_cursos(ventana.con) == []
        assert not ventana.isWindowModified()


def test_pestana_grupos_ve_los_retiros(abrir_ventana):
    """Un retiro hecho en Estudiantes se ve al volver a la pestaña Grupos."""
    ventana = abrir_ventana()
    curso_id = crear_curso(ventana.con, "1001")
    ventana.refrescar(seleccionar=curso_id)
    pestanas = [ventana.pestanas.tabText(i) for i in range(ventana.pestanas.count())]
    assert pestanas[:3] == ["Esquema", "Estudiantes", "Grupos"]
    ventana.pestanas.setCurrentWidget(ventana.pestana_grupos)
    assert ventana.pestana_grupos.titulo_sin_grupo.text() == "<b>Sin grupo</b> (1)"
    estudiante = ventana.pestana_estudiantes.modelo.estudiante(0)
    servicio.retirar_estudiante(ventana.con, estudiante.id)
    ventana.pestanas.setCurrentWidget(ventana.pestana_estudiantes)
    ventana.pestanas.setCurrentWidget(ventana.pestana_grupos)
    assert ventana.pestana_grupos.titulo_sin_grupo.text() == "<b>Sin grupo</b> (0)"


def test_editar_datos_del_curso(abrir_ventana):
    def editar(con, curso_id):
        servicio.actualizar_curso(con, curso_id, nrc="2672")
        return True

    ventana = abrir_ventana(DialogosFalsos(editar_curso=editar))
    curso_id = crear_curso(ventana.con, "1001")
    ventana.refrescar(seleccionar=curso_id)
    assert ventana.accion_editar.isEnabled()
    ventana.accion_editar.trigger()
    assert textos_barra(ventana) == [("Semestre 2026-2", ["Química (NRC 2672)"])]
    assert ventana.isWindowModified()


def test_pestana_notas_en_la_ventana(abrir_ventana):
    ventana = abrir_ventana()
    curso_id = crear_curso(ventana.con, "1001")
    ventana.refrescar(seleccionar=curso_id)
    assert ventana.pestanas.tabText(3) == "Notas"
    ventana.pestanas.setCurrentWidget(ventana.pestana_notas)
    assert "no tiene evaluaciones" in ventana.pestana_notas.aviso.text()


def test_pestana_resumen_en_la_ventana(abrir_ventana):
    ventana = abrir_ventana()
    curso_id = crear_curso(ventana.con, "1001")
    ventana.refrescar(seleccionar=curso_id)
    assert ventana.pestanas.tabText(4) == "Resumen"
    ventana.pestanas.setCurrentWidget(ventana.pestana_resumen)
    assert "no tiene evaluaciones" in ventana.pestana_resumen.aviso.text()


class TestRespaldo:
    def test_sin_carpeta_no_respalda_y_el_menu_lo_dice(self, abrir_ventana, entorno):
        ventana = abrir_ventana()
        assert "sin elegir" in ventana.accion_respaldo.text()
        crear_curso(ventana.con, "1001")
        assert ventana.guardar()
        assert "Sin respaldo" in ventana.statusBar().currentMessage()

    def test_elegir_carpeta_y_respaldar_al_guardar(self, abrir_ventana, entorno, tmp_path):
        from pynotas.respaldo import respaldos

        config, _, _ = entorno
        carpeta = tmp_path / "Respaldos"
        carpeta.mkdir()
        ventana = abrir_ventana(DialogosFalsos(elegir_carpeta=carpeta))
        ventana.accion_respaldo.trigger()
        assert config.carpeta_respaldo == carpeta
        assert "sin elegir" not in ventana.accion_respaldo.text()
        crear_curso(ventana.con, "1001")
        ventana.accion_guardar.trigger()
        (copia,) = respaldos(carpeta)
        assert nrcs_en(copia) == ["1001"]  # la copia es la base recién guardada
        assert copia.name in ventana.statusBar().currentMessage()

    def test_si_falla_el_respaldo_igual_queda_guardado(self, abrir_ventana, entorno, tmp_path):
        config, _, _ = entorno
        config.carpeta_respaldo = tmp_path / "desconectado"  # p. ej. un disco que no está
        dialogos = DialogosFalsos()
        ventana = abrir_ventana(dialogos)
        crear_curso(ventana.con, "1001")
        assert ventana.guardar()
        assert nrcs_en(config.ruta_base) == ["1001"]
        assert not ventana.isWindowModified()
        assert "aviso" in dialogos.llamadas
        assert "no se hizo el respaldo" in dialogos.ultimo_texto
