"""Pruebas de los parámetros y la validación de las reglas."""

from decimal import Decimal

import pytest
from ejemplos import buscar, electricidad, quimica, reglas_del_diseno

from pynotas.dominio.esquema import Gravedad, nota
from pynotas.dominio.reglas import (
    Eximicion,
    NotaRequerida,
    Recuperativa,
    ReglaGuardada,
    ReglaInvalida,
    TipoRegla,
    a_guardada,
    desde_guardada,
    eximicion_por_defecto,
    validar_reglas,
)


def mensajes(esquema, reglas):
    return [p.mensaje for p in validar_reglas(esquema, reglas)]


class TestReglasDelDiseno:
    def test_electricidad_sin_problemas(self):
        esquema = electricidad()
        assert validar_reglas(esquema, reglas_del_diseno(esquema)) == []

    def test_quimica_con_laboratorio_recuperativo(self):
        esquema = quimica()
        reglas = reglas_del_diseno(esquema)
        assert validar_reglas(esquema, reglas) == []
        recup_lab = reglas[-1]
        assert recup_lab.nodo == buscar(esquema, "Laboratorio").clave
        assert recup_lab.recuperativa == buscar(esquema, "Laboratorio recuperativo").clave

    def test_eximicion_por_defecto(self):
        esquema = electricidad()
        regla = eximicion_por_defecto(esquema, buscar(esquema, "Examen final").clave)
        assert [buscar_por_clave(esquema, c) for c in regla.componentes] == [
            "Solemnes",
            "Laboratorio",
            "Proyecto",
        ]
        assert regla.np_minima == Decimal("5.0")
        assert regla.minimo_componentes == Decimal("4.0")


def buscar_por_clave(esquema, clave):
    return esquema.buscar(clave).nombre


class TestRecuperativa:
    def test_solo_en_promedio_simple(self):
        esquema = electricidad()
        proyecto = buscar(esquema, "Proyecto")
        regla = Recuperativa(proyecto.clave, buscar(esquema, "Presentación").clave)
        assert any("promedio simple" in m for m in mensajes(esquema, [regla]))

    def test_la_recuperativa_debe_estar_dentro_del_nodo(self):
        esquema = electricidad()
        regla = Recuperativa(
            buscar(esquema, "Solemnes").clave, buscar(esquema, "Minicontrol 1").clave
        )
        assert any("debe estar dentro de «Solemnes»" in m for m in mensajes(esquema, [regla]))

    def test_la_recuperativa_debe_ser_una_nota(self):
        esquema = quimica()
        lab = buscar(esquema, "Laboratorio")
        regla = Recuperativa(lab.clave, buscar(esquema, "Laboratorio 1").clave)
        assert any("debe ser una nota" in m for m in mensajes(esquema, [regla]))

    def test_la_recuperativa_debe_ser_individual(self):
        esquema = quimica()
        lab = buscar(esquema, "Laboratorio")
        recup = buscar(esquema, "Laboratorio recuperativo")
        esquema.marcar_grupal(recup.clave)
        assert any(
            "debe ser individual" in m
            for m in mensajes(esquema, [Recuperativa(lab.clave, recup.clave)])
        )

    def test_necesita_dos_evaluaciones_que_reemplazar(self):
        esquema = electricidad()
        solemnes = buscar(esquema, "Solemnes")
        esquema.quitar(buscar(esquema, "Solemne 2").clave)
        regla = Recuperativa(solemnes.clave, buscar(esquema, "Recuperativa").clave)
        assert any("al menos dos evaluaciones" in m for m in mensajes(esquema, [regla]))

    def test_una_por_nodo(self):
        esquema = electricidad()
        solemnes = buscar(esquema, "Solemnes")
        esquema.agregar(solemnes.clave, nota("Recuperativa 2"))
        reglas = [
            Recuperativa(solemnes.clave, buscar(esquema, "Recuperativa").clave),
            Recuperativa(solemnes.clave, buscar(esquema, "Recuperativa 2").clave),
        ]
        assert any("más de una recuperativa" in m for m in mensajes(esquema, reglas))

    def test_evaluacion_eliminada(self):
        esquema = electricidad()
        regla = reglas_del_diseno(esquema)[0]
        esquema.quitar(buscar(esquema, "Recuperativa").clave)
        problemas = validar_reglas(esquema, [regla])
        assert problemas[0].gravedad is Gravedad.ERROR
        assert "ya no está en el esquema" in problemas[0].mensaje

    def test_inactiva_no_se_valida(self):
        esquema = electricidad()
        regla = Recuperativa("no-existe", "tampoco", activa=False)
        assert validar_reglas(esquema, [regla]) == []


class TestEximicionYNotaRequerida:
    def test_examen_directo_en_la_nota_final(self):
        esquema = electricidad()
        regla = NotaRequerida(buscar(esquema, "Solemne 1").clave)
        assert any("directamente en la nota final" in m for m in mensajes(esquema, [regla]))

    def test_examen_no_es_componente(self):
        esquema = electricidad()
        examen = buscar(esquema, "Examen final").clave
        regla = Eximicion(examen, (examen, buscar(esquema, "Solemnes").clave))
        assert any("no puede ser un componente" in m for m in mensajes(esquema, [regla]))

    def test_componente_directo_en_la_nota_final(self):
        esquema = electricidad()
        examen = buscar(esquema, "Examen final").clave
        regla = Eximicion(examen, (buscar(esquema, "Entregas").clave,))
        assert any("«Entregas» debe estar directamente" in m for m in mensajes(esquema, [regla]))

    def test_sin_componentes(self):
        esquema = electricidad()
        regla = Eximicion(buscar(esquema, "Examen final").clave, ())
        assert any("al menos un componente" in m for m in mensajes(esquema, [regla]))

    @pytest.mark.parametrize("campo", ["np_minima", "minimo_componentes"])
    def test_umbrales_en_escala(self, campo):
        esquema = electricidad()
        regla = eximicion_por_defecto(esquema, buscar(esquema, "Examen final").clave)
        regla = Eximicion(**{**regla.__dict__, campo: Decimal("7.5")})
        assert any("7,5" in m and "entre 1,0 y 7,0" in m for m in mensajes(esquema, [regla]))

    def test_una_sola_de_cada_tipo(self):
        esquema = electricidad()
        examen = buscar(esquema, "Examen final").clave
        dos = [NotaRequerida(examen), NotaRequerida(examen)]
        assert any("más de una regla de nota requerida" in m for m in mensajes(esquema, dos))

    def test_mismo_examen(self):
        esquema = electricidad()
        examen = buscar(esquema, "Examen final").clave
        otro = buscar(esquema, "Proyecto").clave
        reglas = [eximicion_por_defecto(esquema, examen), NotaRequerida(otro)]
        assert any("exámenes distintos" in m for m in mensajes(esquema, reglas))


class TestGuardar:
    def test_ida_y_vuelta(self):
        esquema = quimica()
        for regla in reglas_del_diseno(esquema):
            assert desde_guardada(a_guardada(regla)) == regla

    def test_umbrales_como_texto(self):
        esquema = electricidad()
        regla = eximicion_por_defecto(esquema, buscar(esquema, "Examen final").clave)
        guardada = a_guardada(regla)
        assert guardada.tipo == "eximicion"
        assert guardada.nodo == regla.examen
        assert guardada.parametros["np_minima"] == "5.0"
        assert guardada.parametros["minimo_componentes"] == "4.0"

    def test_umbrales_con_coma(self):
        regla = desde_guardada(
            ReglaGuardada("eximicion", "ex", {"componentes": ["a"], "np_minima": "5,5"})
        )
        assert regla.np_minima == Decimal("5.5")
        assert regla.minimo_componentes == Decimal("4.0")  # por defecto

    def test_inactiva(self):
        regla = desde_guardada(ReglaGuardada("nota_requerida", "ex", {}, activa=False))
        assert regla == NotaRequerida("ex", activa=False)

    @pytest.mark.parametrize(
        "guardada",
        [
            ReglaGuardada("bonificacion", "x", {}),
            ReglaGuardada("recuperativa", "x", {}),
            ReglaGuardada("recuperativa", "x", {"recuperativa": "y", "reemplaza": "todas"}),
            ReglaGuardada("eximicion", "x", {}),
            ReglaGuardada("eximicion", "x", {"componentes": ["a"], "np_minima": 5.0}),
            ReglaGuardada("eximicion", "x", {"componentes": ["a"], "np_minima": "cinco"}),
        ],
    )
    def test_parametros_danados(self, guardada):
        with pytest.raises(ReglaInvalida):
            desde_guardada(guardada)

    def test_remapear_claves(self):
        """Para pasar de claves del esquema a ids de la base y de vuelta."""
        esquema = quimica()
        mapa = {n.clave: f"id{i}" for i, n in enumerate(esquema.nodos())}
        inverso = {v: k for k, v in mapa.items()}
        for regla in reglas_del_diseno(esquema):
            ida = regla.remapear(mapa.__getitem__)
            assert all(c.startswith("id") for c in ida.claves())
            assert ida.remapear(inverso.__getitem__) == regla

    def test_tipos(self):
        esquema = electricidad()
        assert [r.tipo for r in reglas_del_diseno(esquema)] == [
            TipoRegla.RECUPERATIVA,
            TipoRegla.EXIMICION,
            TipoRegla.NOTA_REQUERIDA,
        ]


class TestPuntosExtra:
    def _esquema(self):
        from ejemplos import buscar, electricidad

        from pynotas.dominio.esquema import nota

        e = electricidad()
        puntos = nota("Puntos extra")
        buscar(e, "Solemnes").hijos.append(puntos)
        return e, buscar(e, "Solemnes"), puntos

    def test_guardar_y_leer(self):
        from decimal import Decimal

        from pynotas.dominio.reglas import PuntosExtra, a_guardada, desde_guardada

        r = PuntosExtra("n1", "n2", Decimal("0.5"))
        g = a_guardada(r)
        assert g.tipo == "puntos_extra" and g.parametros == {"puntos": "n2", "maximo": "0.5"}
        assert desde_guardada(g) == r

    def test_valida(self):
        from pynotas.dominio.reglas import PuntosExtra, validar_reglas

        e, solemnes, puntos = self._esquema()
        assert validar_reglas(e, [PuntosExtra(solemnes.clave, puntos.clave)]) == []

    def test_solo_en_un_promedio(self):
        from ejemplos import buscar

        from pynotas.dominio.reglas import PuntosExtra, validar_reglas

        e, _, puntos = self._esquema()
        proyecto = buscar(e, "Proyecto")
        problemas = validar_reglas(e, [PuntosExtra(proyecto.clave, puntos.clave)])
        textos = " ".join(p.mensaje for p in problemas)
        assert "promedio simple" in textos and "debe estar dentro" in textos

    def test_no_puede_ser_tambien_recuperativa(self):
        from ejemplos import buscar

        from pynotas.dominio.reglas import PuntosExtra, Recuperativa, validar_reglas

        e, solemnes, _ = self._esquema()
        rec = buscar(e, "Recuperativa").clave
        problemas = validar_reglas(
            e, [Recuperativa(solemnes.clave, rec), PuntosExtra(solemnes.clave, rec)]
        )
        assert any("recuperativa y puntos extra" in p.mensaje for p in problemas)
