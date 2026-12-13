"""Pruebas de la configuración local y de la carpeta de datos."""

import pytest
from PyQt6.QtCore import QByteArray, QStandardPaths

from pynotas.config import (
    NOMBRE_BASE,
    Configuracion,
    ErrorAlMover,
    EstadoCarpeta,
    ResultadoCambio,
    YaExisteBase,
    archivo_configuracion_del_sistema,
    carpeta_datos_del_sistema,
)
from pynotas.db.conexion import abrir


@pytest.fixture
def carpetas(tmp_path):
    defecto = tmp_path / "local"  # hace de ~/.local/share/pynotas
    dropbox = tmp_path / "Dropbox" / "PyNotas"
    defecto.mkdir()
    dropbox.mkdir(parents=True)
    return defecto, dropbox


@pytest.fixture
def config(tmp_path, carpetas):
    return Configuracion(tmp_path / "config" / "pynotas.ini", carpetas[0])


def crear_base(carpeta, nrc="1001"):
    con = abrir(carpeta / NOMBRE_BASE, crear=True)
    with con:
        con.execute(
            "INSERT INTO curso (asignatura, nrc, semestre) VALUES ('Electricidad', ?, '2026-2')",
            (nrc,),
        )
    con.close()


def nrc_en(carpeta):
    con = abrir(carpeta / NOMBRE_BASE)
    try:
        return con.execute("SELECT nrc FROM curso").fetchone()["nrc"]
    finally:
        con.close()


class TestCarpetasDelSistema:
    @pytest.fixture(autouse=True)
    def modo_prueba(self):
        QStandardPaths.setTestModeEnabled(True)
        yield
        QStandardPaths.setTestModeEnabled(False)

    def test_carpeta_de_datos_se_llama_pynotas(self):
        assert carpeta_datos_del_sistema().name == "pynotas"

    def test_configuracion_fuera_de_la_carpeta_de_datos(self):
        ini = archivo_configuracion_del_sistema()
        assert ini.name == "pynotas.ini"
        assert carpeta_datos_del_sistema() not in ini.parents


class TestEstado:
    def test_por_defecto_usa_la_carpeta_del_sistema(self, config, carpetas):
        assert config.carpeta_datos == carpetas[0]
        assert config.ruta_base == carpetas[0] / NOMBRE_BASE

    def test_sin_base(self, config):
        assert config.estado_carpeta() is EstadoCarpeta.SIN_BASE

    def test_lista(self, config, carpetas):
        crear_base(carpetas[0])
        assert config.estado_carpeta() is EstadoCarpeta.LISTA

    def test_carpeta_ausente(self, config, carpetas):
        _, dropbox = carpetas
        config.cambiar_carpeta(dropbox)
        dropbox.rmdir()  # Dropbox sin sincronizar o disco desconectado
        assert config.estado_carpeta() is EstadoCarpeta.AUSENTE
        assert config.carpeta_datos == dropbox.resolve()  # no vuelve sola a la carpeta por defecto


class TestCambiarCarpeta:
    def test_mueve_la_base_y_borra_la_original(self, config, carpetas):
        defecto, dropbox = carpetas
        crear_base(defecto, nrc="4321")

        assert config.cambiar_carpeta(dropbox) is ResultadoCambio.MOVIDA

        assert config.carpeta_datos == dropbox.resolve()
        assert not (defecto / NOMBRE_BASE).exists()
        assert nrc_en(dropbox) == "4321"
        assert [p.name for p in dropbox.iterdir()] == [NOMBRE_BASE]  # sin temporales

    def test_se_recuerda_al_reabrir(self, tmp_path, config, carpetas):
        _, dropbox = carpetas
        config.cambiar_carpeta(dropbox)
        otra = Configuracion(tmp_path / "config" / "pynotas.ini", carpetas[0])
        assert otra.carpeta_datos == dropbox.resolve()

    def test_misma_carpeta(self, config, carpetas):
        crear_base(carpetas[0])
        assert config.cambiar_carpeta(carpetas[0]) is ResultadoCambio.SIN_CAMBIOS
        assert (carpetas[0] / NOMBRE_BASE).exists()

    def test_sin_base_que_mover(self, config, carpetas):
        assert config.cambiar_carpeta(carpetas[1]) is ResultadoCambio.SOLO_CARPETA

    def test_carpeta_nueva_con_base_pregunta(self, config, carpetas):
        defecto, dropbox = carpetas
        crear_base(defecto, nrc="1111")
        crear_base(dropbox, nrc="2222")

        with pytest.raises(YaExisteBase):
            config.cambiar_carpeta(dropbox)
        assert config.carpeta_datos == defecto  # no cambió nada
        assert nrc_en(dropbox) == "2222"

    def test_usar_la_base_existente_no_borra_la_anterior(self, config, carpetas):
        defecto, dropbox = carpetas
        crear_base(defecto, nrc="1111")
        crear_base(dropbox, nrc="2222")

        resultado = config.cambiar_carpeta(dropbox, usar_existente=True)

        assert resultado is ResultadoCambio.USANDO_EXISTENTE
        assert config.carpeta_datos == dropbox.resolve()
        assert nrc_en(dropbox) == "2222"
        assert nrc_en(defecto) == "1111"

    def test_carpeta_inexistente(self, config, carpetas, tmp_path):
        crear_base(carpetas[0])
        with pytest.raises(ErrorAlMover):
            config.cambiar_carpeta(tmp_path / "no-existe")
        assert config.carpeta_datos == carpetas[0]

    def test_base_danada_no_se_mueve(self, config, carpetas):
        defecto, dropbox = carpetas
        (defecto / NOMBRE_BASE).write_bytes(b"no es una base")

        with pytest.raises(ErrorAlMover):
            config.cambiar_carpeta(dropbox)

        assert config.carpeta_datos == defecto
        assert (defecto / NOMBRE_BASE).exists()
        assert list(dropbox.iterdir()) == []


class TestCopiasEnConflicto:
    def test_detecta_copias_de_dropbox(self, config, carpetas):
        defecto = carpetas[0]
        crear_base(defecto)
        en_conflicto = [
            "notas (conflicted copy of PC-CASA 2026-12-13).db",
            "notas (copia en conflicto de PC-OFICINA 2026-12-13).db",
        ]
        for nombre in [*en_conflicto, "otra.db", "notas-respaldo.db"]:
            (defecto / nombre).write_bytes(b"")

        assert [p.name for p in config.copias_en_conflicto()] == sorted(en_conflicto)

    def test_carpeta_ausente(self, config, carpetas, tmp_path):
        config.cambiar_carpeta(carpetas[1])
        carpetas[1].rmdir()
        assert config.copias_en_conflicto() == []


class TestVentana:
    def test_ultimo_curso(self, tmp_path, config):
        assert config.ultimo_curso is None
        config.ultimo_curso = 7
        assert Configuracion(tmp_path / "config" / "pynotas.ini", tmp_path).ultimo_curso == 7
        config.ultimo_curso = None
        assert config.ultimo_curso is None

    def test_geometria(self, tmp_path, config):
        assert config.geometria is None
        config.geometria = QByteArray(b"\x01\x02\x03")
        otra = Configuracion(tmp_path / "config" / "pynotas.ini", tmp_path)
        assert bytes(otra.geometria) == b"\x01\x02\x03"
