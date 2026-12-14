"""Pruebas del motor de cálculo (notas ficticias)."""

from decimal import Decimal

import pytest
from ejemplos import buscar, electricidad, quimica, reglas_del_diseno

from pynotas.dominio.esquema import Esquema, EsquemaInvalido, Redondeo, nota, ponderacion, promedio
from pynotas.dominio.motor import Ausencia, calcular
from pynotas.dominio.reglas import Recuperativa

D = Decimal


def con_notas(esquema, **por_nombre):
    """Notas por nombre de hoja (``Solemne_1="4.3"``) → por clave."""
    return {buscar(esquema, n.replace("_", " ")).clave: (v if isinstance(v, Ausencia) else D(v))
            for n, v in por_nombre.items()}  # fmt: skip


def valor(calculo, esquema, nombre):
    return calculo[buscar(esquema, nombre).clave].valor


@pytest.fixture
def elec():
    return electricidad()


def calcular_elec(esquema, **notas):
    return calcular(esquema, reglas_del_diseno(esquema), con_notas(esquema, **notas))


COMPLETAS = dict(
    Solemne_1="4.3", Solemne_2="5.6", Minicontrol_1="5.0", Minicontrol_2="6.0",
    Entrega_1="5.5", Entrega_2="6.2", Presentación="6.0", Examen_final="4.0",
)  # fmt: skip


class TestArbol:
    def test_caso_del_diseno_solemnes(self, elec):
        c = calcular_elec(elec, Solemne_1="4.3", Solemne_2="5.6")
        assert valor(c, elec, "Solemnes") == D("5.0")  # 4,95 → 5,0

    def test_nota_se_calcula_redondeada(self, elec):
        c = calcular_elec(elec, Solemne_1="5.56", Solemne_2="4.0")
        assert valor(c, elec, "Solemne 1") == D("5.6")
        assert valor(c, elec, "Solemnes") == D("4.8")  # (5,6 + 4,0) / 2

    def test_proyecto_como_la_planilla(self, elec):
        c = calcular_elec(elec, Entrega_1="5.5", Entrega_2="6.2", Presentación="6.0")
        # Entregas = 0,3·5,5 + 0,7·6,2 = 5,99, sin redondear (como la planilla)
        assert valor(c, elec, "Entregas") == D("5.99")
        # Proyecto = 0,3·5,99 + 0,7·6,0 = 5,997 → 6,0
        assert valor(c, elec, "Proyecto") == D("6.0")

    def test_nota_final(self, elec):
        c = calcular_elec(elec, **COMPLETAS)
        # 0,36·5,0 + 0,14·5,5 + 0,20·6,0 + 0,30·4,0 = 1,8 + 0,77 + 1,2 + 1,2 = 4,97 → 5,0
        assert valor(c, elec, "Laboratorio") == D("5.5")
        assert c.final.valor == D("5.0")
        assert c.final.completo

    def test_redondeo_nunca_y_decimales(self):
        e = Esquema(promedio("Final", [nota("A", redondeo=Redondeo.NUNCA), nota("B")],
                             redondeo=Redondeo.AL_RESULTADO, decimales=2))  # fmt: skip
        c = calcular(e, [], con_notas(e, A="5.56", B="4.0"))
        assert c.final.valor == D("4.78")  # (5,56 + 4,0) / 2

    def test_esquema_con_errores(self):
        with pytest.raises(EsquemaInvalido, match="no tiene evaluaciones"):
            calcular(Esquema(ponderacion("Final", [])), [], {})


class TestFaltantes:
    def test_faltante_cuenta_como_1(self, elec):
        c = calcular_elec(elec, Solemne_1="5.0")
        assert valor(c, elec, "Solemnes") == D("3.0")  # (5,0 + 1,0) / 2
        solemnes = c[buscar(elec, "Solemnes").clave]
        assert [(f.nombre, f.motivo) for f in solemnes.faltantes] == [("Solemne 2", Ausencia.VACIA)]

    def test_los_faltantes_suben_hasta_la_raiz(self, elec):
        notas = dict(COMPLETAS)
        del notas["Examen_final"]
        notas["Entrega_1"] = Ausencia.SIN_GRUPO
        c = calcular_elec(elec, **notas)
        assert [(f.nombre, f.motivo) for f in c.final.faltantes] == [
            ("Entrega 1", Ausencia.SIN_GRUPO),
            ("Examen final", Ausencia.VACIA),
        ]

    def test_sin_notas_todo_es_1(self, elec):
        c = calcular_elec(elec)
        assert c.final.valor == D("1.0")
        assert len(c.final.faltantes) == 8  # todas las hojas menos la recuperativa


class TestRecuperativa:
    def test_reemplaza_a_la_mas_baja(self, elec):
        c = calcular_elec(elec, Solemne_1="3.0", Solemne_2="5.0", Recuperativa="4.6")
        solemnes = c[buscar(elec, "Solemnes").clave]
        assert solemnes.valor == D("4.8")  # (5,0 + 4,6) / 2
        assert solemnes.reemplazada == buscar(elec, "Solemne 1").clave

    def test_reemplaza_aunque_sea_mas_baja(self, elec):
        c = calcular_elec(elec, Solemne_1="3.0", Solemne_2="5.0", Recuperativa="2.0")
        assert valor(c, elec, "Solemnes") == D("3.5")  # (5,0 + 2,0) / 2

    def test_vacia_no_reemplaza_ni_falta(self, elec):
        c = calcular_elec(elec, Solemne_1="3.0", Solemne_2="5.0")
        solemnes = c[buscar(elec, "Solemnes").clave]
        assert solemnes.valor == D("4.0")
        assert solemnes.completo and solemnes.reemplazada is None
        assert c[buscar(elec, "Recuperativa").clave].sin_rendir

    def test_reemplaza_a_la_que_falta(self, elec):
        c = calcular_elec(elec, Solemne_1="5.0", Recuperativa="4.0")
        solemnes = c[buscar(elec, "Solemnes").clave]
        assert solemnes.valor == D("4.5")
        assert solemnes.completo  # la Solemne 2 ya no hace falta

    def test_empate_reemplaza_a_la_primera(self, elec):
        c = calcular_elec(elec, Solemne_1="4.0", Solemne_2="4.0", Recuperativa="6.0")
        solemnes = c[buscar(elec, "Solemnes").clave]
        assert solemnes.reemplazada == buscar(elec, "Solemne 1").clave
        assert solemnes.valor == D("5.0")

    def test_se_compara_con_la_nota_redondeada(self, elec):
        # 3,96 se usa como 4,0, igual que 4,0: empate, reemplaza a la primera.
        c = calcular_elec(elec, Solemne_1="4.0", Solemne_2="3.96", Recuperativa="7.0")
        assert c[buscar(elec, "Solemnes").clave].reemplazada == buscar(elec, "Solemne 1").clave

    def test_regla_inactiva(self, elec):
        reglas = [Recuperativa(buscar(elec, "Solemnes").clave,
                               buscar(elec, "Recuperativa").clave, activa=False)]  # fmt: skip
        c = calcular(elec, reglas, con_notas(elec, Solemne_1="3.0", Solemne_2="5.0",
                                             Recuperativa="7.0"))  # fmt: skip
        assert valor(c, elec, "Solemnes") == D("5.0")  # promedio simple de las tres

    def test_laboratorio_completo_de_quimica(self):
        q = quimica()
        labs = [n for n in q.nodos() if n.nombre in ("Control de entrada", "Informe")]
        notas = {labs[0].clave: D("6.0"), labs[1].clave: D("6.0"),  # Laboratorio 1: 6,0
                 labs[2].clave: D("3.0"), labs[3].clave: D("4.0"),  # Laboratorio 2: 3,5
                 buscar(q, "Laboratorio recuperativo").clave: D("5.0")}  # fmt: skip
        c = calcular(q, reglas_del_diseno(q), notas)
        laboratorio = c[buscar(q, "Laboratorio").clave]
        assert laboratorio.reemplazada == buscar(q, "Laboratorio 2").clave
        assert laboratorio.valor == D("5.5")  # (6,0 + 5,0) / 2


class TestPuntosExtra:
    """Como la planilla de Química: REDONDEAR(PROMEDIO(...) + Puntos extra; 1), con tope 7,0."""

    @pytest.fixture
    def con_puntos(self, elec):
        solemnes = buscar(elec, "Solemnes")
        puntos = nota("Puntos extra")
        solemnes.hijos.append(puntos)
        from pynotas.dominio.reglas import PuntosExtra

        reglas = [*reglas_del_diseno(elec), PuntosExtra(solemnes.clave, puntos.clave)]
        return elec, reglas

    def calcular(self, con_puntos, **notas):
        esquema, reglas = con_puntos
        return calcular(esquema, reglas, con_notas(esquema, **notas))

    def test_se_suman_antes_de_redondear(self, con_puntos):
        c = self.calcular(con_puntos, Solemne_1="4.3", Solemne_2="5.6", Puntos_extra="0.5")
        assert valor(c, con_puntos[0], "Solemnes") == D("5.5")  # 4,95 + 0,5 = 5,45 → 5,5

    def test_con_recuperativa(self, con_puntos):
        c = self.calcular(
            con_puntos, Solemne_1="3.0", Solemne_2="5.0", Recuperativa="4.0", Puntos_extra="0.3"
        )
        assert valor(c, con_puntos[0], "Solemnes") == D("4.8")  # (5,0 + 4,0)/2 + 0,3

    def test_tope_siete(self, con_puntos):
        c = self.calcular(con_puntos, Solemne_1="6.8", Solemne_2="6.8", Puntos_extra="0.8")
        assert valor(c, con_puntos[0], "Solemnes") == D("7.0")

    def test_vacios_valen_cero_y_no_faltan(self, con_puntos):
        esquema, _ = con_puntos
        c = self.calcular(con_puntos, Solemne_1="4.3", Solemne_2="5.6")
        solemnes = c[buscar(esquema, "Solemnes").clave]
        assert solemnes.valor == D("5.0") and solemnes.completo
        assert valor(c, esquema, "Puntos extra") == D("0")

    def test_entran_a_la_nota_final(self, con_puntos):
        esquema, _ = con_puntos
        sin = self.calcular(con_puntos, **COMPLETAS)
        con = self.calcular(con_puntos, **COMPLETAS, Puntos_extra="0.8")
        assert valor(con, esquema, "Solemnes") == valor(sin, esquema, "Solemnes") + D("0.8")
        assert con.final.valor > sin.final.valor
