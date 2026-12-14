"""Cálculos estadísticos con Decimal (sin base ni Qt)."""

from decimal import Decimal

import pytest

from pynotas.dominio import estadisticas as est


def notas(*textos: str) -> list[Decimal]:
    return [Decimal(t) for t in textos]


class TestIndicadores:
    def test_sin_notas(self):
        i = est.indicadores([])
        assert i.cantidad == 0 and i.promedio is None and i.desviacion is None

    def test_una_nota(self):
        i = est.indicadores(notas("5.5"))
        assert (i.promedio, i.mediana, i.minima, i.maxima) == (
            Decimal("5.50"), Decimal("5.50"), Decimal("5.5"), Decimal("5.5"),
        )  # fmt: skip
        assert i.desviacion == Decimal("0.00")

    def test_cantidad_impar(self):
        i = est.indicadores(notas("4.0", "7.0", "1.0"))
        assert i.cantidad == 3
        assert i.promedio == Decimal("4.00")
        assert i.mediana == Decimal("4.00")
        assert (i.minima, i.maxima) == (Decimal("1.0"), Decimal("7.0"))
        assert i.desviacion == Decimal("2.45")  # √6 = 2,449…

    def test_cantidad_par_mediana_promedio_de_las_centrales(self):
        i = est.indicadores(notas("3.0", "4.0", "5.0", "6.5"))
        assert i.mediana == Decimal("4.50")
        assert i.promedio == Decimal("4.63")  # 18,5 / 4 = 4,625 → 4,63 (ROUND_HALF_UP)

    def test_cada_nota_a_un_decimal(self):
        i = est.indicadores(notas("5.56", "4.44"))  # cuentan 5,6 y 4,4
        assert (i.minima, i.maxima) == (Decimal("4.4"), Decimal("5.6"))
        assert i.promedio == Decimal("5.00")

    def test_rechaza_float(self):
        with pytest.raises(TypeError, match="Decimal"):
            est.indicadores([4.5])


class TestAprobacion:
    def test_cuenta_y_porcentajes(self):
        a = est.aprobacion(notas("4.0", "3.9", "6.0"), Decimal("4.0"), sin_nota=2, incompletos=1)
        assert (a.aprobados, a.reprobados, a.con_nota) == (2, 1, 3)
        assert (a.sin_nota, a.incompletos) == (2, 1)
        assert a.porcentaje_aprobados == Decimal("66.7")
        assert a.porcentaje_reprobados == Decimal("33.3")  # suman 100,0

    def test_redondeo_a_un_decimal_antes_de_comparar(self):
        a = est.aprobacion(notas("3.95", "3.94"), Decimal("4.0"))
        assert (a.aprobados, a.reprobados) == (1, 1)

    def test_sin_notas_no_hay_porcentaje(self):
        a = est.aprobacion([], Decimal("4.0"), sin_nota=5)
        assert a.porcentaje_aprobados is None and a.porcentaje_reprobados is None

    def test_otra_nota_de_aprobacion(self):
        a = est.aprobacion(notas("4.0", "4.5"), Decimal("4.5"))
        assert (a.aprobados, a.reprobados) == (1, 1)


def test_porcentaje():
    assert est.porcentaje(1, 3) == Decimal("33.3")
    assert est.porcentaje(2, 3) == Decimal("66.7")
    assert est.porcentaje(0, 0) is None


class TestDistribucion:
    def test_tramos(self):
        tramos = est.distribucion(notas("1.0", "1.94", "1.96", "3.9", "4.0", "6.0", "7.0"))
        assert [t.cantidad for t in tramos] == [2, 1, 1, 1, 0, 2]  # 1,96 cuenta como 2,0
        assert [t.etiqueta for t in tramos] == [f"{d},0{est.RAYA}{d},9" for d in range(1, 6)] + [
            f"6,0{est.RAYA}7,0"
        ]

    def test_vacia(self):
        assert [t.cantidad for t in est.distribucion([])] == [0] * 6

    def test_fuera_de_rango(self):
        with pytest.raises(ValueError, match="fuera de rango"):
            est.distribucion(notas("0.5"))


def test_tramos_con_aprobados():
    tramos = est.distribucion(notas("4.0", "4.4", "4.6", "3.9"), Decimal("4.5"))
    assert [(t.aprobados, t.reprobados) for t in tramos[2:4]] == [(0, 1), (1, 2)]
