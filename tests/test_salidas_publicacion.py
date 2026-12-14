"""Salidas de una publicación: HTML para Chamilo, HTML, PDF, Excel y CSV (datos ficticios)."""

import csv
import re
from datetime import date

import pytest

from pynotas.exportacion import publicacion as salida
from pynotas.exportacion.tabla_pdf import TablaImprimible
from pynotas.servicios.publicacion import Columna, FilaPublicada, Publicacion, Valor


@pytest.fixture
def p():
    return Publicacion(
        titulo="Electricidad (NRC 1001)",
        semestre="2026-2",
        columnas=[Columna("e1", "Solemne 1"), Columna("e2", "Solemnes <prom>")],
        filas=[
            FilaPublicada("12.345.678-5", [Valor("4,30"), Valor("5,0")]),
            FilaPublicada("10.000.013-K", [Valor(""), Valor("", provisorio=True, omitido=True)]),
        ],
        incluir_provisorios=False,
        fecha=date(2026, 12, 14),
    )


class TestChamilo:
    def test_fragmento_con_estilos_en_linea(self, p):
        html = salida.html_chamilo(p)
        assert "<style" not in html and "<html" not in html  # el editor quita <style>
        assert html.count("<tr") == 3
        assert all('style="' in etiqueta for etiqueta in re.findall(r"<t[dh](?:\s[^>]*)?>", html))
        assert 'border="1"' in html  # por si el editor quita los estilos

    def test_contenido_y_escape(self, p):
        html = salida.html_chamilo(p)
        assert "<strong>Electricidad (NRC 1001)</strong>" in html
        assert "Semestre 2026-2 · Solemne 1, Solemnes &lt;prom&gt; · 14-12-2026" in html
        assert ">12.345.678-5</td>" in html and ">4,30</td>" in html
        assert "Solemnes &lt;prom&gt;" in html

    def test_documento_completo(self, p, tmp_path):
        ruta = salida.guardar(p, "html", tmp_path / "notas")
        assert ruta.name == "notas.html"
        texto = ruta.read_text(encoding="utf-8")
        assert texto.startswith("<!DOCTYPE html>") and salida.html_chamilo(p) in texto


def test_csv_con_punto_y_coma_y_bom(p, tmp_path):
    ruta = salida.guardar(p, "csv", tmp_path / "notas.csv")
    assert ruta.read_bytes().startswith(b"\xef\xbb\xbf")
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        filas = list(csv.reader(f, delimiter=";"))
    assert filas == [
        ["RUT", "Solemne 1", "Solemnes <prom>"],
        ["12.345.678-5", "4,30", "5,0"],
        ["10.000.013-K", "", ""],
    ]


def test_excel(p, tmp_path):
    from openpyxl import load_workbook

    ruta = salida.guardar(p, "xlsx", tmp_path / "notas")
    hoja = load_workbook(ruta).active
    assert hoja["A1"].value == "Electricidad (NRC 1001)"
    assert [c.value for c in hoja[4]] == ["RUT", "Solemne 1", "Solemnes <prom>"]
    assert [c.value for c in hoja[5]] == ["12.345.678-5", "4,30", "5,0"]  # texto, como se publica
    assert hoja[4][0].font.bold


def test_pdf(qapp, p, tmp_path):
    ruta = salida.guardar(p, "pdf", tmp_path / "notas.PDF".lower())
    assert ruta.read_bytes().startswith(b"%PDF")


def test_formato_desconocido(p, tmp_path):
    with pytest.raises(ValueError, match="Formato desconocido"):
        salida.guardar(p, "docx", tmp_path / "x")


class TestTablaImprimible:
    def test_una_pagina_hasta_42_filas(self):
        t = TablaImprimible("T", "S", ["RUT", "N"], [["1", "2"]] * 42)
        assert t.paginas == 1 and not t.horizontal

    def test_varias_paginas_si_no_cabe(self):
        t = TablaImprimible("T", "S", ["RUT", "N"], [["1", "2"]] * 120)
        assert t.paginas > 1

    def test_horizontal_con_muchas_columnas(self):
        t = TablaImprimible("T", "S", [f"C{i}" for i in range(10)], [["x"] * 10])
        assert t.horizontal and t.ancho > t.alto

    def test_imagen_para_la_vista_previa(self, qapp):
        t = TablaImprimible("T", "S", ["RUT", "N"], [["12.345.678-5", "4,30"]] * 5)
        imagen = t.imagen(0, 400)
        assert imagen.width() == 400 and imagen.height() > 400
