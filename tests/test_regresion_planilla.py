"""Regresión: el motor contra la planilla actual, con 34 casos anonimizados.

Los casos están en ``regresion_planilla.py`` (sin RUT ni nombres, en orden al
azar). La aplicación debe dar lo mismo que la planilla, salvo las diferencias
decididas en el diseño, anotadas aquí caso por caso.
"""

from decimal import ROUND_CEILING, Decimal

import pytest
from regresion_planilla import CASOS

from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.resultado import calcular_final

D = Decimal

HOJAS = {
    "s1": "Solemne 1", "s2": "Solemne 2", "recuperativa": "Recuperativa",
    "mc1": "Minicontrol 1", "mc2": "Minicontrol 2", "e1": "Entrega 1", "e2": "Entrega 2",
    "presentacion": "Presentación", "examen": "Examen final",
}  # fmt: skip

# La planilla promedia los minicontroles sin redondearlos (5,88 en vez de 5,9);
# la aplicación usa cada nota redondeada a 1 decimal. Cambia el Laboratorio en
# una décima, y con él el despeje de la nota requerida; nunca la nota final.
LABORATORIO_DISTINTO = {
    8: {"laboratorio": "6.5"},  # (5,9 + 7) / 2 = 6,45 → 6,5; planilla (5,88 + 7) / 2 → 6,4
    11: {"laboratorio": "3.2", "requerida": "4.98"},  # 3,25 → 3,3; planilla 3,1 y 5,0267
    12: {"laboratorio": "6.5", "requerida": "1.7333"},  # 5,88 → 5,9; planilla 6,4 y 1,78
    15: {"laboratorio": "5.2"},  # 3,25 → 3,3; planilla 5,1
    21: {"laboratorio": "5.5"},  # 4,38 → 4,4; planilla 5,4
}


@pytest.fixture(scope="module")
def electricidad():
    esquema, reglas = PLANTILLAS_INCLUIDAS[0].crear()
    assert PLANTILLAS_INCLUIDAS[0].nombre == "Introducción a la Electricidad"
    return esquema, reglas, {n.nombre: n.clave for n in esquema.nodos()}


def calcular_caso(electricidad, caso):
    esquema, reglas, clave = electricidad
    notas = {clave[HOJAS[k]]: D(v) for k, v in caso["notas"].items() if v is not None}
    return calcular_final(esquema, reglas, notas), clave


@pytest.mark.parametrize("numero", range(1, len(CASOS) + 1))
def test_caso(electricidad, numero):
    caso = CASOS[numero - 1]
    esperado = {**caso["planilla"], **LABORATORIO_DISTINTO.get(numero, {})}
    r, clave = calcular_caso(electricidad, caso)

    for componente in ("solemnes", "laboratorio", "proyecto"):
        assert r.calculo[clave[componente.capitalize()]].valor == D(esperado[componente])
    assert r.np == D(esperado["np"])
    assert r.eximido is esperado["eximido"]
    assert r.final == D(esperado["final"])
    assert r.faltantes == ()

    if esperado["requerida"] is None:  # eximido
        assert r.requerida is None
    elif esperado["requerida"] == "Imposible":
        assert r.requerida.imposible
    else:
        # El despeje es el de la planilla; la nota mostrada se sube al siguiente
        # décimo (y nunca baja de 1,0), porque con la planilla redondeada no se aprueba.
        exacta = D(esperado["requerida"])
        assert abs(r.requerida.exacta - exacta) < D("0.0001")
        assert r.requerida.valor == max(D("1.0"), exacta.quantize(D("0.1"), ROUND_CEILING))


def test_resumen_de_los_casos(electricidad):
    """Que la muestra siga cubriendo lo importante."""
    resultados = [calcular_caso(electricidad, c)[0] for c in CASOS]
    assert len(CASOS) == 34
    assert sum(r.eximido for r in resultados) == 16
    assert sum(1 for c in CASOS if c["notas"]["recuperativa"]) == 11
    assert sum(1 for r in resultados if r.requerida and r.requerida.imposible) == 6
    distintas = [
        n for n, c in enumerate(CASOS, 1)
        if c["planilla"]["requerida"] not in (None, "Imposible")
        and D(c["planilla"]["requerida"]).quantize(D("0.1"))
        != calcular_caso(electricidad, c)[0].requerida.valor
    ]  # fmt: skip
    # Casos en que la planilla mostraba una nota requerida con la que no se aprueba.
    assert len(distintas) >= 1
