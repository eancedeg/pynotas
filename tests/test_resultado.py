"""NP, eximición, nota requerida y nota final (notas ficticias)."""

import itertools
from decimal import Decimal

import pytest
from ejemplos import buscar, electricidad, reglas_del_diseno

from pynotas.dominio.motor import Ausencia, calcular
from pynotas.dominio.reglas import NotaRequerida, Recuperativa
from pynotas.dominio.resultado import calcular_final

D = Decimal


@pytest.fixture
def elec():
    return electricidad()


def notas(esquema, s, lab, proy, examen=None, **extra):
    """Solemnes, Laboratorio y Proyecto con todas sus notas iguales a ese valor."""
    hojas = {
        "Solemne 1": s, "Solemne 2": s, "Minicontrol 1": lab, "Minicontrol 2": lab,
        "Entrega 1": proy, "Entrega 2": proy, "Presentación": proy, "Examen final": examen,
    }  # fmt: skip
    hojas.update({k.replace("_", " "): v for k, v in extra.items()})
    return {
        buscar(esquema, n).clave: (v if isinstance(v, Ausencia) else D(v))
        for n, v in hojas.items()
        if v is not None
    }


def final(esquema, *args, reglas=None, **kw):
    reglas = reglas_del_diseno(esquema) if reglas is None else reglas
    return calcular_final(esquema, reglas, notas(esquema, *args, **kw))


class TestNP:
    def test_formula_del_diseno(self, elec):
        r = final(elec, "3.5", "4.0", "4.0")
        # (0,36·3,5 + 0,14·4,0 + 0,20·4,0) / 0,7 = 2,62 / 0,7 = 3,74 → 3,7
        assert r.np == D("3.7")

    def test_sin_examen_configurado_no_hay_np(self, elec):
        solo_recuperativa = [r for r in reglas_del_diseno(elec) if isinstance(r, Recuperativa)]
        r = final(elec, "5.0", "5.0", "5.0", "5.0", reglas=solo_recuperativa)
        assert (r.np, r.eximido, r.requerida) == (None, None, None)
        assert r.final == D("5.0")


class TestEximicion:
    def test_np_redondeada_alcanza(self, elec):
        # NP = (1,8 + 0,7 + 0,98) / 0,7 = 4,97 → 5,0: se exime
        r = final(elec, "5.0", "5.0", "4.9")
        assert (r.np, r.eximido, r.final) == (D("5.0"), True, D("5.0"))
        assert r.requerida is None

    def test_np_justo_debajo(self, elec):
        # NP = (1,8 + 0,7 + 0,96) / 0,7 = 4,94 → 4,9: no se exime
        r = final(elec, "5.0", "5.0", "4.8")
        assert r.eximido is False
        assert r.no_se_exime_por == ("NP 4,9 menor que 5,0",)

    def test_un_componente_bajo_4(self, elec):
        r = final(elec, "7.0", "3.0", "7.0")
        assert r.np == D("6.2")
        assert r.eximido is False
        assert r.no_se_exime_por == ("Laboratorio 3,0 menor que 4,0",)

    def test_eximido_no_necesita_examen(self, elec):
        r = final(elec, "6.0", "6.0", "6.0")
        assert r.eximido
        assert r.faltantes == ()  # el examen vacío no cuenta como faltante

    def test_eximido_ignora_el_examen_rendido(self, elec):
        r = final(elec, "6.0", "6.0", "6.0", "2.0")
        assert r.final == D("6.0")


class TestNotaRequerida:
    def test_sube_al_siguiente_decimo(self, elec):
        r = final(elec, "3.5", "4.0", "4.0")
        assert r.requerida.exacta.quantize(D("0.0001")) == D("4.4333")
        assert r.requerida.valor == D("4.5")  # con 4,4 da 3,94 → 3,9

    def test_imposible(self, elec):
        r = final(elec, "1.0", "1.0", "1.0")
        assert r.requerida.imposible
        assert r.requerida.valor is None

    def test_cualquier_nota_basta(self, elec):
        solo_requerida = [NotaRequerida(buscar(elec, "Examen final").clave)]
        r = final(elec, "7.0", "7.0", "7.0", reglas=solo_requerida)
        assert r.requerida.valor == D("1.0")
        assert r.eximido is None  # el curso no tiene eximición

    def test_marca_las_notas_supuestas(self, elec):
        r = final(elec, "4.0", "4.0", "4.0", Solemne_2=Ausencia.VACIA)
        assert [f.nombre for f in r.requerida.faltantes] == ["Solemne 2"]

    @pytest.mark.parametrize(
        ("s", "lab", "proy"),
        list(
            itertools.product(["2.0", "3.3", "3.9", "4.4"], ["2.5", "4.0", "5.7"], ["3.1", "4.6"])
        ),
    )
    def test_es_la_minima_que_aprueba(self, elec, s, lab, proy):
        """Comprobada con el motor: con la requerida aprueba; con una décima menos, no."""
        r = final(elec, s, lab, proy)
        if r.eximido:
            return
        examen = buscar(elec, "Examen final").clave
        reglas = reglas_del_diseno(elec)

        def nota_final(x):
            return calcular(elec, reglas, notas(elec, s, lab, proy, x)).final.valor

        if r.requerida.imposible:
            assert nota_final("7.0") < D("4.0")
            return
        assert nota_final(str(r.requerida.valor)) >= D("4.0")
        if r.requerida.valor > D("1.0"):
            assert nota_final(str(r.requerida.valor - D("0.1"))) < D("4.0")
        assert examen


class TestNotaFinal:
    def test_como_la_planilla(self, elec):
        # NP = (1,8 + 0,77 + 0,8) / 0,7 = 4,8: no se exime y rinde examen
        r = final(elec, "5.0", "5.5", "4.0", "4.0")
        assert r.eximido is False
        # 0,36·5 + 0,14·5,5 + 0,20·4 + 0,30·4 = 1,8 + 0,77 + 0,8 + 1,2 = 4,57 → 4,6
        assert r.final == D("4.6")
        assert r.faltantes == ()

    def test_sin_examen_cuenta_1(self, elec):
        r = final(elec, "3.5", "4.0", "4.0")
        assert r.final == D("2.9")  # 2,62 + 0,3·1,0 = 2,92
        assert [f.nombre for f in r.faltantes] == ["Examen final"]


def test_quimica_usa_el_laboratorio_completo():
    from ejemplos import quimica

    q = quimica()
    hojas = {n.clave: D("6.0") for n in q.hojas() if n.nombre != "Examen final"}
    hojas[buscar(q, "Laboratorio recuperativo").clave] = D("6.0")
    r = calcular_final(q, reglas_del_diseno(q), hojas)
    assert (r.np, r.eximido, r.final) == (D("6.0"), True, D("6.0"))
