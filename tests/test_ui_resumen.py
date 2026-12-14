"""Pestaña Resumen con las notas anonimizadas de la planilla (sin nombres reales)."""

from decimal import Decimal

import pytest
from PyQt6.QtCore import Qt
from regresion_planilla import CASOS

from pynotas.db.conexion import EN_MEMORIA, abrir
from pynotas.db.repos.esquemas import id_de_clave
from pynotas.db.repos.estudiantes import estudiantes_activos
from pynotas.dominio.decimales import formatear
from pynotas.dominio.plantillas_incluidas import PLANTILLAS_INCLUIDAS
from pynotas.dominio.reglas import Eximicion, NotaRequerida
from pynotas.dominio.rut import digito_verificador
from pynotas.importacion.listado_uft import FilaListado, Listado
from pynotas.servicios import cursos as servicio
from pynotas.servicios import notas as sn
from pynotas.ui.modelos.notas import COLOR_SUPUESTA
from pynotas.ui.modelos.resumen import COLOR_IMPOSIBLE, contar
from pynotas.ui.pestana_resumen import PestanaResumen

HOJAS = {
    "s1": "Solemne 1", "s2": "Solemne 2", "recuperativa": "Recuperativa",
    "mc1": "Minicontrol 1", "mc2": "Minicontrol 2", "e1": "Entrega 1", "e2": "Entrega 2",
    "presentacion": "Presentación", "examen": "Examen final",
}  # fmt: skip
N = 12  # los primeros casos de la planilla


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


def crear_curso(con, n=N, plantilla=0):
    filas = [
        FilaListado(i + 2, f"{r}{digito_verificador(str(r))}", f"Apellido {i:02d}", "Nombre")
        for i, r in enumerate(range(15_000_000, 15_000_000 + n))
    ]
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="Electricidad", nrc="1001", semestre="2026-2",
        listado=Listado("l.xlsx", "W", filas, []),
    )  # fmt: skip
    esquema, reglas = servicio.aplicar_esquema(
        con, curso_id, *PLANTILLAS_INCLUIDAS[plantilla].crear()
    )
    return curso_id, esquema, reglas


@pytest.fixture
def curso(con):
    """Los primeros 12 casos de la planilla, en orden: el estudiante i tiene el caso i."""
    curso_id, esquema, _ = crear_curso(con)
    hojas = {n.nombre: id_de_clave(n.clave) for n in esquema.hojas()}
    for est, caso in zip(estudiantes_activos(con, curso_id), CASOS, strict=False):
        for k, v in caso["notas"].items():
            if v is not None:
                sn.ingresar_nota(con, est.id, hojas[HOJAS[k]], v)
    return curso_id, esquema


@pytest.fixture
def pestana(qtbot, con, curso):
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso[0])
    return p


def titulos(p):
    m = p.modelo
    return [m.headerData(c, Qt.Orientation.Horizontal) for c in range(m.columnCount())]


def texto(p, fila, titulo, rol=Qt.ItemDataRole.DisplayRole):
    m = p.modelo
    return m.data(m.index(fila, titulos(p).index(titulo)), rol)


def coma(valor: str) -> str:
    return formatear(Decimal(valor), 1)


def test_columnas(pestana):
    assert titulos(pestana) == [
        "N°", "Apellidos", "Nombres", "Solemnes", "Laboratorio", "Proyecto", "NP",
        "Eximido", "Examen final", "Requerida", "Nota final",
    ]  # fmt: skip


def test_igual_que_la_planilla(pestana):
    """NP, eximición y nota final de cada caso, como en la planilla."""
    for i, caso in enumerate(CASOS[:N]):
        planilla = caso["planilla"]
        assert texto(pestana, i, "NP") == coma(planilla["np"]), i
        assert texto(pestana, i, "Eximido") == ("Sí" if planilla["eximido"] else "No"), i
        assert texto(pestana, i, "Nota final") == coma(planilla["final"]), i
        assert texto(pestana, i, "Solemnes") == coma(planilla["solemnes"]), i


def test_nota_requerida(pestana):
    for i, caso in enumerate(CASOS[:N]):
        r = pestana.modelo.fila(i).resultado
        ayuda = texto(pestana, i, "Requerida", Qt.ItemDataRole.ToolTipRole) or ""
        if caso["planilla"]["eximido"]:
            assert texto(pestana, i, "Requerida") == "—"
        elif r.requerida.imposible:
            assert texto(pestana, i, "Requerida") == "Imposible"
            fondo = texto(pestana, i, "Requerida", Qt.ItemDataRole.BackgroundRole).color()
            assert fondo == COLOR_IMPOSIBLE
            assert "más que 7,0" in ayuda
        else:
            assert texto(pestana, i, "Requerida") == formatear(r.requerida.valor)
            assert ayuda.startswith("Valor exacto:")


def test_contadores(pestana):
    c = contar(pestana.calculo)
    eximidos = sum(caso["planilla"]["eximido"] for caso in CASOS[:N])
    assert c["activos"] == N and c["eximidos"] == eximidos
    assert c["examen"] == N - eximidos
    texto_contadores = pestana.contadores.text()
    assert f"Eximidos: <b>{eximidos}</b>" in texto_contadores
    assert f"Imposible: <b>{c['imposibles']}</b>" in texto_contadores


def test_examen_vacio_deja_la_final_provisoria(con, curso, qtbot):
    curso_id, esquema = curso
    examen = id_de_clave(next(n.clave for n in esquema.hojas() if n.nombre == "Examen final"))
    no_eximido = next(i for i, c in enumerate(CASOS[:N]) if not c["planilla"]["eximido"])
    est = estudiantes_activos(con, curso_id)[no_eximido]
    sn.ingresar_nota(con, est.id, examen, "")
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    fondo = texto(p, no_eximido, "Nota final", Qt.ItemDataRole.BackgroundRole).color()
    assert fondo == COLOR_SUPUESTA
    assert "Examen final (vacía)" in texto(p, no_eximido, "Nota final", Qt.ItemDataRole.ToolTipRole)
    assert "1 sin nota aún" in p.contadores.text()
    p.tabla.selectRow(no_eximido)
    assert "provisoria: Examen final cuenta como 1,0" in p.conclusion.text()


def test_detalle_del_estudiante(pestana):
    con_recuperativa = next(
        i for i, c in enumerate(CASOS[:N]) if c["notas"]["recuperativa"] is not None
    )
    pestana.tabla.selectRow(con_recuperativa)
    raiz = pestana.detalle.topLevelItem(0)
    assert raiz.text(0) == "Nota final"
    solemnes = raiz.child(0)
    assert solemnes.text(0) == "Solemnes" and "pesa 36 %" in solemnes.text(2)
    tachadas = [
        solemnes.child(j).text(0)
        for j in range(solemnes.childCount())
        if solemnes.child(j).font(1).strikeOut()
    ]
    assert len(tachadas) == 1  # la que reemplazó la recuperativa
    assert "reemplazada por la recuperativa" in "".join(
        solemnes.child(j).text(2) for j in range(solemnes.childCount())
    )
    assert "NP:" in pestana.conclusion.text()


def test_eximido_explica_y_no_considera_el_examen(pestana):
    i = next(i for i, c in enumerate(CASOS[:N]) if c["planilla"]["eximido"])
    pestana.tabla.selectRow(i)
    assert "Se exime" in pestana.conclusion.text()
    raiz = pestana.detalle.topLevelItem(0)
    examen = raiz.child(3)
    assert "no se considera: eximido" in examen.text(2)
    # La raíz muestra la nota final real (la NP), no la ponderación con el examen.
    assert raiz.text(1) == coma(CASOS[i]["planilla"]["final"])
    assert "eximido: la nota final es la NP" in raiz.text(2)


def test_eximido_sin_examen_no_tiene_notas_supuestas(con, curso, qtbot):
    """Caso real: eximido sin examen rendido mostraba 4,7 y «1 nota supuesta»."""
    curso_id, esquema = curso
    examen = id_de_clave(next(n.clave for n in esquema.hojas() if n.nombre == "Examen final"))
    i = next(i for i, c in enumerate(CASOS[:N]) if c["planilla"]["eximido"])
    sn.ingresar_nota(con, estudiantes_activos(con, curso_id)[i].id, examen, "")
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    p.tabla.selectRow(i)
    raiz = p.detalle.topLevelItem(0)
    assert raiz.text(1) == coma(CASOS[i]["planilla"]["np"])
    assert "supuesta" not in raiz.text(2)
    assert raiz.background(1).style() == Qt.BrushStyle.NoBrush
    examen_item = raiz.child(3)
    assert examen_item.text(1) == "" and "vacía" not in examen_item.text(2)
    assert examen_item.background(1).style() == Qt.BrushStyle.NoBrush
    assert "provisoria" not in p.conclusion.text()


def test_no_eximido_dice_por_que(pestana):
    i = next(i for i, c in enumerate(CASOS[:N]) if not c["planilla"]["eximido"])
    assert texto(pestana, i, "Eximido", Qt.ItemDataRole.ToolTipRole).startswith("No se exime: ")
    pestana.tabla.selectRow(i)
    assert "menor que" in pestana.conclusion.text()


def test_retirados_no_aparecen(con, curso, qtbot):
    curso_id, _ = curso
    servicio.retirar_estudiante(con, estudiantes_activos(con, curso_id)[0].id)
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    assert p.modelo.rowCount() == N - 1
    assert contar(p.calculo)["activos"] == N - 1


def test_sin_reglas_de_examen(con, qtbot):
    curso_id, esquema, reglas = crear_curso(con, n=2)
    sin_examen = [r for r in reglas if not isinstance(r, Eximicion | NotaRequerida)]
    servicio.aplicar_esquema(con, curso_id, esquema, sin_examen)
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    assert "NP" not in titulos(p) and titulos(p)[-1] == "Nota final"
    assert "Sin examen configurado" in p.aviso.text()


def test_curso_sin_esquema(con, qtbot):
    curso_id = servicio.crear_curso_con_listado(
        con, asignatura="X", nrc="9", semestre="2026-2",
        listado=Listado("l", "W", [FilaListado(2, "123456785", "A", "B")], []),
    )  # fmt: skip
    p = PestanaResumen()
    qtbot.addWidget(p)
    p.cargar(con, curso_id)
    assert p.modelo.rowCount() == 0
    assert "no tiene evaluaciones" in p.aviso.text()


def test_conserva_al_estudiante_al_recargar(con, curso, pestana):
    pestana.tabla.selectRow(5)
    pestana.cargar(con, curso[0])
    assert pestana.tabla.currentIndex().row() == 5


def test_examen_con_dos_decimales_y_ayuda():
    from decimal import Decimal

    from pynotas.dominio.decimales import formatear, redondear, texto_ingresada

    valor = Decimal("4.98")
    assert texto_ingresada(valor) == "4,98"
    assert formatear(redondear(valor, 1)) == "5,0"
