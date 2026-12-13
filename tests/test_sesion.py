"""Pruebas de la sesión: dos equipos simulados comparten una carpeta «Dropbox»."""

import sqlite3

import pytest

from pynotas.sesion import (
    BloqueadaPorOtroEquipo,
    BloqueoPerdido,
    CambiadaExternamente,
    CambiosSinGuardar,
    ErrorDeSesion,
    HayCambiosRecuperables,
    InstanciaUnica,
    Sesion,
    SoloLectura,
    crear_base_nueva,
    diagnosticar,
    firma,
    leer_bloqueo,
    ruta_bloqueo,
)


@pytest.fixture
def base(tmp_path):
    ruta = tmp_path / "Dropbox" / "notas.db"
    crear_base_nueva(ruta)
    return ruta


@pytest.fixture
def casa(tmp_path):
    return {"carpeta_local": tmp_path / "casa", "equipo": "PC-CASA", "usuario": "profe"}


@pytest.fixture
def oficina(tmp_path):
    return {"carpeta_local": tmp_path / "oficina", "equipo": "PC-OFICINA", "usuario": "profe"}


def agregar_curso(sesion, nrc):
    with sesion.con:
        sesion.con.execute(
            "INSERT INTO curso (asignatura, nrc, semestre) VALUES ('Química', ?, '2026-2')", (nrc,)
        )


def nrcs(ruta):
    con = sqlite3.connect(ruta)
    try:
        return [f[0] for f in con.execute("SELECT nrc FROM curso ORDER BY nrc")]
    finally:
        con.close()


def simular_caida(sesion):
    """La aplicación muere: la conexión se cierra pero no se limpia nada."""
    sesion.con.close()


class TestCrearBase:
    def test_crea_el_esquema(self, base):
        assert nrcs(base) == []

    def test_no_pisa_una_existente(self, base):
        with pytest.raises(FileExistsError):
            crear_base_nueva(base)


class TestGuardar:
    def test_abrir_crea_el_bloqueo_y_cerrar_lo_borra(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        bloqueo = leer_bloqueo(base)
        assert (bloqueo.equipo, bloqueo.usuario) == ("PC-CASA", "profe")

        sesion.cerrar()
        assert not ruta_bloqueo(base).exists()
        assert list((casa["carpeta_local"] / "trabajo").iterdir()) == []

    def test_notas_db_solo_cambia_al_guardar(self, base, casa):
        antes = firma(base)
        sesion = Sesion.abrir(base, **casa)
        assert not sesion.hay_cambios

        agregar_curso(sesion, "1001")
        assert sesion.hay_cambios
        assert firma(base) == antes

        sesion.guardar()
        assert not sesion.hay_cambios
        assert nrcs(base) == ["1001"]
        sesion.cerrar()

    def test_guardar_no_deja_temporales(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        sesion.guardar()
        assert sorted(p.name for p in base.parent.iterdir()) == ["notas.db", "notas.db.lock"]
        sesion.cerrar()

    def test_guardar_varias_veces(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        sesion.guardar()
        agregar_curso(sesion, "1002")
        sesion.guardar()
        assert nrcs(base) == ["1001", "1002"]
        sesion.cerrar()

    def test_cerrar_con_cambios_pide_decidir(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        with pytest.raises(CambiosSinGuardar):
            sesion.cerrar()
        sesion.cerrar(descartar=True)
        assert nrcs(base) == []
        assert not ruta_bloqueo(base).exists()

    def test_transaccion_abierta(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        sesion.con.execute(
            "INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '1', '2026-2')"
        )
        with pytest.raises(ErrorDeSesion):
            sesion.guardar()
        sesion.con.rollback()
        sesion.cerrar()

    def test_guardar_como(self, base, casa, tmp_path):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        otra = tmp_path / "copia.db"
        sesion.guardar_como(otra)
        assert nrcs(otra) == ["1001"]
        assert nrcs(base) == []
        sesion.cerrar(descartar=True)

    def test_base_inexistente(self, tmp_path, casa):
        with pytest.raises(FileNotFoundError):
            Sesion.abrir(tmp_path / "no" / "notas.db", **casa)


class TestDosEquipos:
    def test_el_segundo_ve_el_bloqueo(self, base, casa, oficina):
        sesion = Sesion.abrir(base, **casa)

        diag = diagnosticar(base, **oficina)
        assert diag.bloqueo_ajeno.equipo == "PC-CASA"
        assert "PC-CASA" in diag.bloqueo_ajeno.descripcion()
        with pytest.raises(BloqueadaPorOtroEquipo) as error:
            Sesion.abrir(base, **oficina)
        assert error.value.bloqueo.equipo == "PC-CASA"
        sesion.cerrar()

    def test_el_mismo_equipo_no_se_ve_como_ajeno(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        assert diagnosticar(base, **casa).bloqueo_ajeno is None
        sesion.cerrar()

    def test_solo_lectura(self, base, casa, oficina):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        sesion.guardar()

        lectura = Sesion.abrir(base, solo_lectura=True, **oficina)
        assert [f["nrc"] for f in lectura.con.execute("SELECT nrc FROM curso")] == ["1001"]
        with pytest.raises(sqlite3.OperationalError):
            lectura.con.execute(
                "INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '2', '2026-2')"
            )
        with pytest.raises(SoloLectura):
            lectura.guardar()
        assert not lectura.hay_cambios

        lectura.cerrar()
        assert leer_bloqueo(base).equipo == "PC-CASA"  # no toca el bloqueo ajeno
        sesion.cerrar()

    def test_tomar_el_control(self, base, casa, oficina, tmp_path):
        sesion_casa = Sesion.abrir(base, **casa)
        agregar_curso(sesion_casa, "1001")

        sesion_oficina = Sesion.abrir(base, tomar_control=True, **oficina)
        assert leer_bloqueo(base).equipo == "PC-OFICINA"

        with pytest.raises(BloqueoPerdido):
            sesion_casa.guardar()
        rescate = tmp_path / "rescate.db"
        sesion_casa.guardar_como(rescate)
        assert nrcs(rescate) == ["1001"]

        sesion_casa.cerrar(descartar=True)
        assert leer_bloqueo(base).equipo == "PC-OFICINA"  # no borra el bloqueo del otro
        sesion_oficina.cerrar()

    def test_no_pisa_lo_que_guardo_otro_equipo(self, base, casa, oficina):
        sesion_casa = Sesion.abrir(base, **casa)
        # Llega por Dropbox una versión guardada en la oficina (sincronización tardía).
        sesion_oficina = Sesion.abrir(base, tomar_control=True, **oficina)
        agregar_curso(sesion_oficina, "2002")
        sesion_oficina.guardar()
        sesion_oficina.cerrar()
        sesion_casa._escribir_bloqueo()  # el bloqueo de la casa sigue en su lugar

        agregar_curso(sesion_casa, "1001")
        with pytest.raises(CambiadaExternamente):
            sesion_casa.guardar()
        assert nrcs(base) == ["2002"]
        sesion_casa.cerrar(descartar=True)

    def test_bloqueo_danado_se_trata_como_ajeno(self, base, oficina):
        ruta_bloqueo(base).write_text("")  # Dropbox a medio sincronizar
        assert diagnosticar(base, **oficina).bloqueo_ajeno.equipo == "equipo desconocido"
        with pytest.raises(BloqueadaPorOtroEquipo):
            Sesion.abrir(base, **oficina)


class TestRecuperacion:
    def test_caida_con_cambios(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        simular_caida(sesion)

        diag = diagnosticar(base, **casa)
        assert diag.cambios_recuperables
        assert diag.bloqueo_ajeno is None  # el bloqueo que quedó es de este equipo
        with pytest.raises(HayCambiosRecuperables):
            Sesion.abrir(base, **casa)

        recuperada = Sesion.abrir(base, recuperar=True, **casa)
        assert recuperada.hay_cambios
        recuperada.guardar()
        assert nrcs(base) == ["1001"]
        recuperada.cerrar()

    def test_descartar_lo_recuperable(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        simular_caida(sesion)

        nueva = Sesion.abrir(base, recuperar=False, **casa)
        assert not nueva.hay_cambios
        assert [f[0] for f in nueva.con.execute("SELECT nrc FROM curso")] == []
        nueva.cerrar()
        assert not diagnosticar(base, **casa).cambios_recuperables

    def test_caida_sin_cambios(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        simular_caida(sesion)
        assert not diagnosticar(base, **casa).cambios_recuperables
        Sesion.abrir(base, **casa).cerrar()

    def test_caida_despues_de_guardar(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        sesion.guardar()
        simular_caida(sesion)
        assert not diagnosticar(base, **casa).cambios_recuperables

    def test_segunda_caida_sigue_siendo_recuperable(self, base, casa):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        simular_caida(sesion)
        simular_caida(Sesion.abrir(base, recuperar=True, **casa))
        assert diagnosticar(base, **casa).cambios_recuperables

    def test_recuperar_despues_de_que_otro_equipo_guardo(self, base, casa, oficina):
        sesion = Sesion.abrir(base, **casa)
        agregar_curso(sesion, "1001")
        simular_caida(sesion)

        oficina_sesion = Sesion.abrir(base, tomar_control=True, **oficina)
        agregar_curso(oficina_sesion, "2002")
        oficina_sesion.guardar()
        oficina_sesion.cerrar()

        recuperada = Sesion.abrir(base, recuperar=True, **casa)
        with pytest.raises(CambiadaExternamente):
            recuperada.guardar()
        assert nrcs(base) == ["2002"]
        recuperada.cerrar(descartar=True)


class TestInstanciaUnica:
    def test_una_sola_por_equipo(self, tmp_path):
        primera = InstanciaUnica(tmp_path / "local")
        segunda = InstanciaUnica(tmp_path / "local")
        assert primera.adquirir()
        assert not segunda.adquirir()
        primera.liberar()
        assert segunda.adquirir()
        segunda.liberar()


def test_deshacer_no_cuenta_como_cambio(base, casa):
    sesion = Sesion.abrir(base, **casa)
    sesion.con.execute("INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '1', '2026-2')")
    sesion.con.rollback()
    assert not sesion.hay_cambios
    sesion.cerrar()
