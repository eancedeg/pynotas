"""Sugerencia de cantidad de grupos: mínimo de grupos, todos llenos, lo más parejo."""

import itertools

import pytest

from pynotas.dominio.reparto import describir, sugerir_grupos


@pytest.mark.parametrize(
    ("n", "minimo", "maximo", "esperado"),
    [
        (36, 4, 5, [(4, 5), (4, 4)]),  # el ejemplo: 8 grupos
        (20, 4, 6, [(4, 5)]),  # 4 grupos, el más parejo
        (42, 4, 6, [(7, 6)]),
        (41, 4, 6, [(6, 6), (1, 5)]),
        (40, 5, 5, [(8, 5)]),
        (25, 5, 6, [(5, 5)]),
        (0, 4, 5, []),
    ],
)
def test_casos(n, minimo, maximo, esperado):
    assert sugerir_grupos(n, minimo, maximo) == esperado


@pytest.mark.parametrize(("n", "minimo", "maximo"), [(7, 4, 5), (11, 4, 5), (3, 4, 6), (41, 5, 5)])
def test_sin_solucion_exacta(n, minimo, maximo):
    assert sugerir_grupos(n, minimo, maximo) is None


@pytest.mark.parametrize(("minimo", "maximo"), [(0, 4), (5, 4)])
def test_datos_invalidos(minimo, maximo):
    with pytest.raises(ValueError):
        sugerir_grupos(10, minimo, maximo)


@pytest.mark.parametrize(("minimo", "maximo"), [(4, 5), (4, 6), (3, 5), (5, 6)])
def test_es_el_optimo_por_fuerza_bruta(minimo, maximo):
    """Para cada n hasta 45, ninguna combinación usa menos grupos ni es más pareja."""
    tamanos = range(minimo, maximo + 1)
    for n in range(1, 46):
        mejor = None
        for cuantos in itertools.product(range(n // minimo + 1), repeat=len(tamanos)):
            if sum(c * s for c, s in zip(cuantos, tamanos, strict=True)) != n:
                continue
            clave = (sum(cuantos), sum(c * s * s for c, s in zip(cuantos, tamanos, strict=True)))
            mejor = clave if mejor is None or clave < mejor else mejor
        sugerido = sugerir_grupos(n, minimo, maximo)
        if mejor is None:
            assert sugerido is None, n
        else:
            assert sum(c * s for c, s in sugerido) == n
            assert (sum(c for c, _ in sugerido), sum(c * s * s for c, s in sugerido)) == mejor, n


def test_describir():
    assert describir([(4, 5), (4, 4)]) == "4 grupos de 5 y 4 grupos de 4"
    assert describir([(1, 6), (2, 5), (3, 4)]) == "1 grupo de 6, 2 grupos de 5 y 3 grupos de 4"
    assert describir([(7, 6)]) == "7 grupos de 6"
