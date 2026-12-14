"""Respaldo automático al Guardar: copias con fecha y hora, se conservan las últimas 30."""

from datetime import datetime, timedelta

import pytest

from pynotas.respaldo import CONSERVAR, RespaldoFallido, respaldar, respaldos


@pytest.fixture
def base(tmp_path):
    ruta = tmp_path / "datos" / "notas.db"
    ruta.parent.mkdir()
    ruta.write_bytes(b"contenido de la base")
    return ruta


@pytest.fixture
def carpeta(tmp_path):
    ruta = tmp_path / "respaldo"
    ruta.mkdir()
    return ruta


INICIO = datetime(2026, 12, 13, 20, 5, 9)


def test_copia_con_fecha_y_hora(base, carpeta):
    copia = respaldar(base, carpeta, ahora=INICIO)
    assert copia.name == "notas-2026-12-13-200509.db"
    assert copia.read_bytes() == b"contenido de la base"
    assert not list(carpeta.glob(".*"))  # sin temporales


def test_dos_en_el_mismo_segundo(base, carpeta):
    a = respaldar(base, carpeta, ahora=INICIO)
    b = respaldar(base, carpeta, ahora=INICIO)
    assert b.name == "notas-2026-12-13-200509-2.db"
    assert respaldos(carpeta) == [a, b]


def test_conserva_las_ultimas_30(base, carpeta):
    for i in range(CONSERVAR + 5):
        respaldar(base, carpeta, ahora=INICIO + timedelta(minutes=i))
    quedan = respaldos(carpeta)
    assert len(quedan) == CONSERVAR
    assert quedan[0].name == "notas-2026-12-13-201009.db"  # las 5 primeras se borraron
    assert quedan[-1].name == "notas-2026-12-13-203909.db"


def test_no_toca_otros_archivos(base, carpeta):
    otros = [carpeta / "notas.db", carpeta / "notas-viejo.db", carpeta / "apuntes.txt"]
    for o in otros:
        o.write_text("x")
    for i in range(3):
        respaldar(base, carpeta, ahora=INICIO + timedelta(seconds=i), conservar=1)
    assert all(o.exists() for o in otros)
    assert len(respaldos(carpeta)) == 1


def test_carpeta_inexistente(base, tmp_path):
    with pytest.raises(RespaldoFallido, match="no existe"):
        respaldar(base, tmp_path / "no-existe")


def test_base_inexistente(carpeta, tmp_path):
    with pytest.raises(RespaldoFallido, match="No se pudo copiar"):
        respaldar(tmp_path / "falta.db", carpeta)
    assert respaldos(carpeta) == [] and not list(carpeta.iterdir())
