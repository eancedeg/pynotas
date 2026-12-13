"""Las plantillas incluidas reproducen los esquemas del diseño."""

from ejemplos import electricidad, quimica, reglas_del_diseno

from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.reglas import validar_reglas


def test_son_los_esquemas_del_diseno():
    esperados = {"Introducción a la Electricidad": electricidad(), "Química": quimica()}
    for plantilla in PLANTILLAS_INCLUIDAS:
        esquema, reglas = plantilla.crear()
        esperado = esperados[plantilla.nombre]
        assert [n.nombre for n in esquema.nodos()] == [n.nombre for n in esperado.nodos()]
        assert [(n.peso, n.tipo, n.modo) for n in esquema.nodos()] == [
            (n.peso, n.tipo, n.modo) for n in esperado.nodos()
        ]
        assert esquema.validar() == []
        assert validar_reglas(esquema, reglas) == []
        assert len(reglas) == len(reglas_del_diseno(esperado))
