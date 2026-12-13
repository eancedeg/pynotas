"""Pruebas del RUT. Todos los RUT son ficticios (cuerpos 10000xxx, 12345678, 11111111)."""

import pytest

from pynotas.dominio.rut import RutInvalido, digito_verificador, es_valido, formatear, normalizar


@pytest.mark.parametrize(
    ("cuerpo", "dv"),
    [
        ("12345678", "5"),
        ("11111111", "1"),
        ("22222222", "2"),
        ("10000013", "K"),
        ("10000004", "0"),
        ("10000000", "8"),
    ],
)
def test_digito_verificador(cuerpo, dv):
    assert digito_verificador(cuerpo) == dv


class TestNormalizar:
    @pytest.mark.parametrize(
        "valor",
        [
            123456785,  # como lo entrega Excel en «Nombre de usuario»
            123456785.0,
            "123456785",
            "12345678-5",
            "12.345.678-5",
            " 12.345.678 - 5 ",
            "012345678-5",
        ],
    )
    def test_formas_del_mismo_rut(self, valor):
        assert normalizar(valor) == "123456785"

    @pytest.mark.parametrize("valor", ["10000013K", "10000013k", "10.000.013-k", "10000013-K"])
    def test_k_mayuscula(self, valor):
        assert normalizar(valor) == "10000013K"

    def test_dv_cero(self):
        assert normalizar(100000040) == "100000040"

    def test_rut_corto(self):
        assert normalizar("1-9") == "19"

    @pytest.mark.parametrize("valor", [None, "", "   ", ".-"])
    def test_vacio(self, valor):
        with pytest.raises(RutInvalido, match="vacío"):
            normalizar(valor)

    @pytest.mark.parametrize(
        "valor", ["abc", "12345678-X", "K", "5", "0-0", "1234567890-1", "12,345,678-5", 1.5]
    )
    def test_formato_invalido(self, valor):
        with pytest.raises(RutInvalido):
            normalizar(valor)

    @pytest.mark.parametrize("valor", [123456784, "12.345.678-K", "10000013-0", 100000138])
    def test_dv_incorrecto(self, valor):
        with pytest.raises(RutInvalido, match="dígito verificador"):
            normalizar(valor)

    @pytest.mark.parametrize("valor", [True, ["123456785"]])
    def test_tipo_no_admitido(self, valor):
        with pytest.raises(TypeError):
            normalizar(valor)


def test_es_valido():
    assert es_valido(123456785)
    assert es_valido("10.000.013-k")
    assert not es_valido(123456784)
    assert not es_valido(None)
    assert not es_valido(True)


@pytest.mark.parametrize(
    ("rut", "esperado"),
    [
        ("123456785", "12.345.678-5"),
        ("10000013K", "10.000.013-K"),
        ("12.345.678-5", "12.345.678-5"),
        ("19", "1-9"),
        ("1000004", "100.000-4"),
    ],
)
def test_formatear(rut, esperado):
    assert formatear(rut) == esperado
