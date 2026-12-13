"""Pruebas del árbol de evaluación, con los esquemas del diseño."""

import json
from decimal import Decimal

import pytest

from pynotas.dominio.esquema import (
    Esquema,
    EsquemaInvalido,
    Gravedad,
    Modo,
    Nodo,
    Redondeo,
    TipoNodo,
    grupal,
    nota,
    ponderacion,
    promedio,
)


def electricidad() -> Esquema:
    return Esquema(
        ponderacion(
            "Nota final",
            [
                promedio(
                    "Solemnes", [nota("Solemne 1"), nota("Solemne 2"), nota("Recuperativa")], 36
                ),
                promedio("Laboratorio", [nota("Minicontrol 1"), nota("Minicontrol 2")], 14),
                ponderacion(
                    "Proyecto",
                    [
                        grupal(
                            ponderacion(
                                "Entregas", [nota("Entrega 1", 30), nota("Entrega 2", 70)], 30
                            )
                        ),
                        nota("Presentación", 70),
                    ],
                    20,
                ),
                nota("Examen final", 30),
            ],
        )
    )


def laboratorio_quimica(numero: int) -> Nodo:
    return ponderacion(
        f"Laboratorio {numero}",
        [nota("Control de entrada", 50), grupal(nota("Informe", 50))],
    )


def quimica() -> Esquema:
    return Esquema(
        ponderacion(
            "Nota final",
            [
                promedio(
                    "Solemnes", [nota("Solemne 1"), nota("Solemne 2"), nota("Recuperativa")], 36
                ),
                promedio("Laboratorio", [laboratorio_quimica(1), laboratorio_quimica(2)], 14),
                ponderacion(
                    "Proyecto",
                    [
                        grupal(
                            ponderacion(
                                "Entregas", [nota("Entrega 1", 30), nota("Entrega 2", 70)], 30
                            )
                        ),
                        nota("Presentación", 70),
                    ],
                    20,
                ),
                nota("Examen final", 30),
            ],
        )
    )


def problemas(esquema, gravedad=None):
    return [p for p in esquema.validar() if gravedad is None or p.gravedad is gravedad]


class TestEsquemasDelDiseno:
    def test_electricidad_sin_problemas(self):
        assert electricidad().validar() == []

    def test_quimica_sin_problemas(self):
        assert quimica().validar() == []

    def test_hojas_en_orden(self):
        assert [h.nombre for h in electricidad().hojas()] == [
            "Solemne 1",
            "Solemne 2",
            "Recuperativa",
            "Minicontrol 1",
            "Minicontrol 2",
            "Entrega 1",
            "Entrega 2",
            "Presentación",
            "Examen final",
        ]

    def test_quimica_informe_grupal_y_control_individual(self):
        esquema = quimica()
        lab1 = next(n for n in esquema.nodos() if n.nombre == "Laboratorio 1")
        control, informe = lab1.hijos
        assert lab1.modo is Modo.INDIVIDUAL
        assert control.modo is Modo.INDIVIDUAL
        assert (informe.modo, informe.agrupacion) == (Modo.GRUPAL, "Grupos")
        assert esquema.agrupaciones_usadas() == {"Grupos"}

    def test_entregas_grupales_con_sus_hojas(self):
        entregas = next(n for n in electricidad().nodos() if n.nombre == "Entregas")
        assert all(n.modo is Modo.GRUPAL for n in [entregas, *entregas.hijos])

    def test_profundidad(self):
        prof = {u.nodo.nombre: u.profundidad for u in quimica().recorrer()}
        assert prof["Nota final"] == 0
        assert prof["Laboratorio"] == 1
        assert prof["Laboratorio 1"] == 2
        assert prof["Informe"] == 3


class TestValoresPorDefecto:
    def test_redondeo_segun_tipo(self):
        assert nota("X").redondeo is Redondeo.AL_INGRESAR
        assert promedio("X", []).redondeo is Redondeo.AL_RESULTADO
        assert ponderacion("X", []).redondeo is Redondeo.AL_RESULTADO

    def test_un_decimal(self):
        assert nota("X").decimales == 1

    def test_peso_con_coma(self):
        assert nota("X", "36,5").peso == Decimal("36.5")

    def test_peso_float_rechazado(self):
        with pytest.raises(TypeError):
            nota("X", 36.5)

    def test_esquema_vacio(self):
        esquema = Esquema.vacio()
        assert esquema.raiz.nombre == "Nota final"
        assert esquema.raiz.tipo is TipoNodo.PONDERACION
        assert [p.gravedad for p in esquema.validar()] == [Gravedad.AVISO]


class TestValidacion:
    def test_pesos_que_no_suman_100_avisan(self):
        esquema = electricidad()
        esquema.raiz.hijos[3].peso = Decimal("25")  # examen 25 % → total 95 %
        avisos = problemas(esquema, Gravedad.AVISO)
        assert len(avisos) == 1
        assert "suman 95 %" in avisos[0].mensaje
        assert esquema.es_valido  # es un aviso, no un error

    def test_pesos_con_decimales_exactos(self):
        esquema = Esquema(
            ponderacion("Nota final", [nota("A", "33.3"), nota("B", "33.3"), nota("C", "33.4")])
        )
        assert esquema.validar() == []

    def test_hijo_de_ponderacion_sin_peso(self):
        esquema = Esquema(ponderacion("Nota final", [nota("A", 100), nota("B")]))
        assert not esquema.es_valido
        assert "necesita un peso" in esquema.errores()[0].mensaje

    @pytest.mark.parametrize("peso", ["0", "120"])
    def test_peso_fuera_de_rango(self, peso):
        esquema = Esquema(ponderacion("Nota final", [nota("A", peso)]))
        assert any("entre 0 % y 100 %" in p.mensaje for p in esquema.errores())

    def test_peso_en_promedio_simple_avisa(self):
        esquema = Esquema(promedio("Nota final", [nota("A", 50), nota("B")]))
        assert esquema.es_valido
        assert "promedio simple" in problemas(esquema, Gravedad.AVISO)[0].mensaje

    def test_raiz_sin_peso(self):
        esquema = Esquema(ponderacion("Nota final", [nota("A", 100)], peso=100))
        assert "no lleva peso" in esquema.errores()[0].mensaje

    def test_nota_con_hijos(self):
        esquema = Esquema(
            ponderacion("Nota final", [Nodo("A", TipoNodo.NOTA, peso=100, hijos=[nota("B")])])
        )
        assert any("no puede tener evaluaciones" in p.mensaje for p in esquema.errores())

    def test_nodo_interno_vacio_avisa(self):
        esquema = Esquema(ponderacion("Nota final", [promedio("Solemnes", [], 100)]))
        assert esquema.es_valido
        assert "todavía no tiene evaluaciones" in problemas(esquema, Gravedad.AVISO)[0].mensaje

    def test_sin_nombre(self):
        esquema = Esquema(ponderacion("Nota final", [nota("  ", 100)]))
        assert "sin nombre" in esquema.errores()[0].mensaje

    def test_hermanos_con_el_mismo_nombre(self):
        esquema = Esquema(promedio("Nota final", [nota("Solemne"), nota("solemne ")]))
        assert "dos evaluaciones llamadas" in problemas(esquema, Gravedad.AVISO)[0].mensaje

    def test_grupal_sin_agrupacion(self):
        esquema = Esquema(promedio("Nota final", [nota("Informe", modo=Modo.GRUPAL)]))
        assert "no tiene agrupación" in esquema.errores()[0].mensaje

    def test_individual_con_agrupacion(self):
        esquema = Esquema(promedio("Nota final", [nota("Control", agrupacion="Grupos")]))
        assert "tiene agrupación" in esquema.errores()[0].mensaje

    def test_hijo_individual_de_un_grupal(self):
        esquema = electricidad()
        entregas = next(n for n in esquema.nodos() if n.nombre == "Entregas")
        entregas.hijos[0].modo, entregas.hijos[0].agrupacion = Modo.INDIVIDUAL, None
        assert "debe ser grupal" in esquema.errores()[0].mensaje

    def test_redondeo_que_no_corresponde(self):
        esquema = Esquema(promedio("Nota final", [nota("A")], redondeo=Redondeo.AL_INGRESAR))
        assert "no corresponde a su tipo" in esquema.errores()[0].mensaje

    def test_decimales_fuera_de_rango(self):
        esquema = Esquema(promedio("Nota final", [nota("A", decimales=5)]))
        assert "entre 0 y 4" in esquema.errores()[0].mensaje

    def test_el_problema_apunta_al_nodo(self):
        esquema = Esquema(ponderacion("Nota final", [nota("A", 100), nota("B")]))
        b = esquema.raiz.hijos[1]
        assert esquema.errores()[0].clave == b.clave


class TestEdicion:
    def test_agregar_y_buscar(self):
        esquema = Esquema.vacio()
        solemnes = esquema.agregar(esquema.raiz.clave, promedio("Solemnes", [], 36))
        esquema.agregar(solemnes.clave, nota("Solemne 1"))
        assert esquema.buscar(solemnes.clave) is solemnes
        assert esquema.padre_de(solemnes.hijos[0].clave) is solemnes

    def test_agregar_en_posicion(self):
        esquema = Esquema(promedio("Nota final", [nota("A"), nota("C")]))
        esquema.agregar(esquema.raiz.clave, nota("B"), posicion=1)
        assert [h.nombre for h in esquema.raiz.hijos] == ["A", "B", "C"]

    def test_no_se_agrega_dentro_de_una_nota(self):
        esquema = Esquema(promedio("Nota final", [nota("A")]))
        with pytest.raises(EsquemaInvalido, match="es una nota"):
            esquema.agregar(esquema.raiz.hijos[0].clave, nota("B"))

    def test_agregar_a_un_grupal_lo_hace_grupal(self):
        esquema = electricidad()
        entregas = next(n for n in esquema.nodos() if n.nombre == "Entregas")
        nueva = esquema.agregar(entregas.clave, nota("Entrega 3", 10))
        assert (nueva.modo, nueva.agrupacion) == (Modo.GRUPAL, "Grupos")

    def test_no_se_agrega_dos_veces_el_mismo_nodo(self):
        esquema = Esquema(promedio("Nota final", [nota("A")]))
        with pytest.raises(EsquemaInvalido):
            esquema.agregar(esquema.raiz.clave, esquema.raiz.hijos[0])

    def test_quitar(self):
        esquema = electricidad()
        lab = esquema.raiz.hijos[1]
        esquema.quitar(lab.clave)
        assert lab not in esquema.nodos()
        assert "Minicontrol 1" not in [n.nombre for n in esquema.nodos()]

    def test_no_se_quita_la_raiz(self):
        esquema = electricidad()
        with pytest.raises(EsquemaInvalido):
            esquema.quitar(esquema.raiz.clave)

    def test_mover_reordena(self):
        esquema = Esquema(promedio("Nota final", [nota("A"), nota("B"), nota("C")]))
        esquema.mover(esquema.raiz.hijos[2].clave, esquema.raiz.clave, posicion=0)
        assert [h.nombre for h in esquema.raiz.hijos] == ["C", "A", "B"]

    def test_mover_a_otra_rama(self):
        esquema = electricidad()
        solemnes, lab = esquema.raiz.hijos[0], esquema.raiz.hijos[1]
        recuperativa = solemnes.hijos[2]
        esquema.mover(recuperativa.clave, lab.clave)
        assert lab.hijos[-1] is recuperativa
        assert len(solemnes.hijos) == 2

    def test_no_se_mueve_dentro_de_si_mismo(self):
        esquema = electricidad()
        proyecto = esquema.raiz.hijos[2]
        entregas = proyecto.hijos[0]
        with pytest.raises(EsquemaInvalido):
            esquema.mover(proyecto.clave, entregas.clave)

    def test_marcar_grupal_alcanza_a_los_descendientes(self):
        esquema = quimica()
        lab = esquema.raiz.hijos[1]
        esquema.marcar_grupal(lab.clave, "Grupos de laboratorio")
        rama = Esquema(lab).nodos()  # Laboratorio y todo lo que contiene
        assert len(rama) == 7
        assert all((n.modo, n.agrupacion) == (Modo.GRUPAL, "Grupos de laboratorio") for n in rama)
        assert esquema.es_valido

    def test_marcar_individual(self):
        esquema = quimica()
        informe = esquema.raiz.hijos[1].hijos[0].hijos[1]
        esquema.marcar_individual(informe.clave)
        assert (informe.modo, informe.agrupacion) == (Modo.INDIVIDUAL, None)

    def test_no_se_marca_individual_dentro_de_un_grupal(self):
        esquema = electricidad()
        entregas = esquema.raiz.hijos[2].hijos[0]
        with pytest.raises(EsquemaInvalido, match="es grupal"):
            esquema.marcar_individual(entregas.hijos[0].clave)

    def test_copiar_es_independiente(self):
        original = electricidad()
        copia = original.copiar()
        copia.raiz.hijos[0].nombre = "Pruebas"
        assert original.raiz.hijos[0].nombre == "Solemnes"
        assert [n.clave for n in copia.nodos()] == [n.clave for n in original.nodos()]


class TestJSON:
    @pytest.mark.parametrize("fabrica", [electricidad, quimica])
    def test_ida_y_vuelta(self, fabrica):
        original = fabrica()
        vuelta = Esquema.desde_json(original.a_json())
        assert vuelta.a_dict() == original.a_dict()
        assert vuelta.validar() == []

    def test_pesos_como_texto_decimal(self):
        datos = json.loads(Esquema(ponderacion("Nota final", [nota("A", "33.33")])).a_json())
        assert datos["raiz"]["hijos"][0]["peso"] == "33.33"
        assert datos["raiz"]["peso"] is None

    def test_conserva_tildes(self):
        assert "Presentación" in electricidad().a_json()

    @pytest.mark.parametrize(
        "texto",
        [
            "{no es json",
            '{"version": 1}',
            '{"version": 2, "raiz": {}}',
            '{"version": 1, "raiz": {"clave": "a"}}',
        ],
    )
    def test_json_danado(self, texto):
        with pytest.raises(EsquemaInvalido):
            Esquema.desde_json(texto)

    def test_tipo_desconocido(self):
        datos = electricidad().a_dict()
        datos["raiz"]["tipo"] = "suma"
        with pytest.raises(EsquemaInvalido):
            Esquema.desde_dict(datos)

    def test_peso_numerico_rechazado(self):
        datos = electricidad().a_dict()
        datos["raiz"]["hijos"][0]["peso"] = 36.0
        with pytest.raises(EsquemaInvalido, match="texto decimal"):
            Esquema.desde_dict(datos)
