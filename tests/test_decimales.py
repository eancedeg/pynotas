from decimal import Decimal

import pytest

from pynotas.dominio.decimales import (
    NotaFueraDeRango,
    ValorDecimalInvalido,
    a_texto_db,
    formatear,
    leer_decimal,
    leer_nota,
    redondear,
    validar_nota,
)

D = Decimal


class TestLeerDecimal:
    @pytest.mark.parametrize("texto", ["5,56", "5.56", " 5,56 ", "\t5.56\n"])
    def test_acepta_coma_y_punto(self, texto):
        assert leer_decimal(texto) == D("5.56")

    def test_conserva_los_decimales_ingresados(self):
        assert str(leer_decimal("5,50")) == "5.50"

    def test_entero(self):
        assert leer_decimal(7) == D("7")
        assert leer_decimal("7") == D("7")

    def test_decimal_pasa_tal_cual(self):
        assert leer_decimal(D("4.3")) == D("4.3")

    @pytest.mark.parametrize("valor", [5.6, 0.1, True])
    def test_rechaza_float_y_bool(self, valor):
        with pytest.raises(TypeError):
            leer_decimal(valor)

    @pytest.mark.parametrize(
        "texto", ["", " ", "abc", "5,5,5", "1.234,5", "5.", ",5", "-4", "NaN", "inf", "1e2"]
    )
    def test_rechaza_texto_invalido(self, texto):
        with pytest.raises(ValorDecimalInvalido):
            leer_decimal(texto)

    def test_rechaza_decimal_no_finito(self):
        with pytest.raises(ValorDecimalInvalido):
            leer_decimal(D("NaN"))


class TestRedondear:
    @pytest.mark.parametrize(
        ("entrada", "esperado"),
        [
            ("4.95", "5.0"),
            ("4.94", "4.9"),
            ("4.45", "4.5"),  # round() de Python daría 4,4 (redondeo al par)
            ("4.25", "4.3"),
            ("5.56", "5.6"),
            ("5.88", "5.9"),
            ("4.12", "4.1"),
            ("6.999", "7.0"),
        ],
    )
    def test_half_up_a_un_decimal(self, entrada, esperado):
        resultado = redondear(D(entrada))
        assert resultado == D(esperado)
        assert str(resultado) == esperado

    def test_cero_decimales(self):
        assert redondear(D("2.5"), 0) == D("3")

    def test_dos_decimales(self):
        assert redondear(D("3.945"), 2) == D("3.95")

    def test_rechaza_float(self):
        with pytest.raises(TypeError):
            redondear(4.95)


def test_suma_exacta_del_caso_de_las_solemnes():
    s1, s2 = leer_nota("4,3"), leer_nota("5,6")
    assert s1 + s2 == D("9.9")
    assert redondear((s1 + s2) / 2) == D("5.0")


class TestFormatear:
    def test_coma_tal_como_esta(self):
        assert formatear(D("5.56")) == "5,56"

    def test_con_decimales_redondea(self):
        assert formatear(D("5.56"), 1) == "5,6"
        assert formatear(D("4.95"), 1) == "5,0"
        assert formatear(D("5"), 1) == "5,0"

    def test_sin_notacion_exponencial(self):
        assert formatear(D("1E+1")) == "10"

    def test_rechaza_float(self):
        with pytest.raises(TypeError):
            formatear(5.6)


class TestTextoDB:
    def test_usa_punto(self):
        assert a_texto_db(D("5.56")) == "5.56"

    @pytest.mark.parametrize("texto", ["4,3", "5,56", "7", "1,0"])
    def test_ida_y_vuelta(self, texto):
        valor = leer_decimal(texto)
        assert leer_decimal(a_texto_db(valor)) == valor
        assert str(leer_decimal(a_texto_db(valor))) == str(valor)


class TestNotas:
    @pytest.mark.parametrize("texto", ["1", "1,0", "4", "7,0", "6,95"])
    def test_rango_valido(self, texto):
        assert leer_nota(texto) == leer_decimal(texto)

    @pytest.mark.parametrize("texto", ["0,9", "7,1", "0", "70"])
    def test_fuera_de_rango(self, texto):
        with pytest.raises(NotaFueraDeRango):
            leer_nota(texto)

    def test_mensaje_con_coma(self):
        with pytest.raises(NotaFueraDeRango, match="7,1"):
            validar_nota(D("7.1"))

    def test_no_redondea_al_leer(self):
        assert leer_nota("5,56") == D("5.56")


class TestTextos:
    def test_nota_ingresada_con_al_menos_dos_decimales(self):
        from pynotas.dominio.decimales import texto_ingresada

        assert texto_ingresada(Decimal("7")) == "7,00"
        assert texto_ingresada(Decimal("5.5")) == "5,50"
        assert texto_ingresada(Decimal("5.56")) == "5,56"
        assert texto_ingresada(Decimal("5.567")) == "5,567"  # no oculta lo escrito

    def test_resultado_con_un_decimal_o_dos_si_no_se_redondea(self):
        from pynotas.dominio.decimales import texto_resultado

        assert texto_resultado(Decimal("5.0")) == "5,0"
        assert texto_resultado(Decimal("6")) == "6,0"
        assert texto_resultado(Decimal("5.99")) == "5,99"


def test_validar_puntos():
    from pynotas.dominio.decimales import NotaFueraDeRango, validar_puntos

    assert validar_puntos(Decimal("0.8"), Decimal("0.8")) == Decimal("0.8")
    assert validar_puntos(Decimal("0"), Decimal("0.8")) == Decimal("0")
    with pytest.raises(NotaFueraDeRango, match="entre 0,0 y 0,8"):
        validar_puntos(Decimal("0.9"), Decimal("0.8"))
