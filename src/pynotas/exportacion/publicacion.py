"""Salidas de una publicación de notas: HTML para Chamilo, HTML, PDF, Excel y CSV.

El HTML para Chamilo es un fragmento (título, subtítulo y tabla) con los
estilos en cada etiqueta (``style="…"``), porque el editor de los anuncios
quita los bloques ``<style>``; también lleva ``border``/``cellpadding`` por si
el editor quitara los estilos. Todas las salidas tienen exactamente lo mismo:
RUT y las columnas elegidas, en el orden ya desordenado de la publicación.
"""

import csv
from html import escape
from pathlib import Path

from pynotas.exportacion.tabla_pdf import (
    COLOR_ENCABEZADO,
    COLOR_FILA_IMPAR,
    COLOR_FILA_PAR,
    TablaImprimible,
)
from pynotas.servicios.publicacion import Publicacion

FORMATOS = {"html": "HTML", "pdf": "PDF", "xlsx": "Excel", "csv": "CSV"}

_BORDE = "1px solid #7f7f7f"
_TABLA = (
    "border-collapse: collapse; border: 2px solid #000000; "
    "font-family: Arial, Helvetica, sans-serif; font-size: 13px;"
)
_TH = f"background-color: {COLOR_ENCABEZADO}; border: {_BORDE}; padding: 4px 10px;"
_TD = f"border: {_BORDE}; padding: 3px 10px;"


def html_chamilo(p: Publicacion) -> str:
    """Fragmento HTML para pegar en un anuncio de Chamilo (o en su «Código fuente»)."""
    encabezado = "".join(
        f'<th style="{_TH} text-align: {"left" if i == 0 else "center"};">{escape(t)}</th>'
        for i, t in enumerate(p.encabezados)
    )
    filas = []
    for n, textos in enumerate(p.textos()):
        fondo = COLOR_FILA_IMPAR if n % 2 else COLOR_FILA_PAR
        celdas = "".join(
            f'<td style="{_TD} text-align: {"left" if i == 0 else "center"}; '
            f'white-space: nowrap;">{escape(t)}</td>'
            for i, t in enumerate(textos)
        )
        filas.append(f'<tr style="background-color: {fondo};">{celdas}</tr>')
    cuerpo = "\n".join(filas)
    return (
        f'<p style="margin: 0 0 4px 0;"><strong>{escape(p.titulo)}</strong></p>\n'
        f'<p style="margin: 0 0 10px 0; color: #444444;">{escape(p.subtitulo)}</p>\n'
        f'<table border="1" cellpadding="4" cellspacing="0" style="{_TABLA}">\n'
        f"<thead><tr>{encabezado}</tr></thead>\n<tbody>\n{cuerpo}\n</tbody>\n</table>\n"
    )


def html_documento(p: Publicacion) -> str:
    """Página HTML completa (para guardar y abrir en un navegador)."""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>{escape(p.titulo)} · Notas</title>
</head>
<body style="margin: 24px;">
{html_chamilo(p)}</body>
</html>
"""


def tabla_imprimible(p: Publicacion) -> TablaImprimible:
    n = len(p.encabezados)
    return TablaImprimible(
        p.titulo, p.subtitulo, p.encabezados, p.textos(),
        pesos=[1.4] + [1.0] * (n - 1),
        centradas=set(range(1, n)),
        titulo_pdf=f"{p.titulo} · Notas",
    )  # fmt: skip


def guardar_html(p: Publicacion, ruta: Path) -> None:
    Path(ruta).write_text(html_documento(p), encoding="utf-8")


def guardar_pdf(p: Publicacion, ruta: Path) -> None:
    """Requiere una QApplication (el PDF se dibuja con Qt)."""
    tabla_imprimible(p).guardar_pdf(ruta)


def guardar_csv(p: Publicacion, ruta: Path) -> None:
    """CSV con «;» (las notas llevan coma decimal) y BOM, para que Excel lo abra bien."""
    with Path(ruta).open("w", encoding="utf-8-sig", newline="") as archivo:
        escritor = csv.writer(archivo, delimiter=";")
        escritor.writerow(p.encabezados)
        escritor.writerows(p.textos())


def guardar_xlsx(p: Publicacion, ruta: Path) -> None:
    """Excel con título, subtítulo y la tabla. Las notas van como texto, tal como se publican."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Notas"
    hoja["A1"] = p.titulo
    hoja["A1"].font = Font(bold=True, size=14)
    hoja["A2"] = p.subtitulo
    hoja["A2"].font = Font(color="444444")
    fila0 = 4
    linea = Side(style="thin", color="7F7F7F")
    borde = Border(left=linea, right=linea, top=linea, bottom=linea)
    gris = PatternFill("solid", fgColor=COLOR_ENCABEZADO.lstrip("#"))
    impar = PatternFill("solid", fgColor=COLOR_FILA_IMPAR.lstrip("#"))
    for c, titulo in enumerate(p.encabezados, start=1):
        celda = hoja.cell(fila0, c, titulo)
        celda.font, celda.fill, celda.border = Font(bold=True), gris, borde
        celda.alignment = Alignment(horizontal="left" if c == 1 else "center")
    for n, textos in enumerate(p.textos(), start=1):
        for c, texto in enumerate(textos, start=1):
            celda = hoja.cell(fila0 + n, c, texto)
            celda.border = borde
            celda.alignment = Alignment(horizontal="left" if c == 1 else "center")
            if n % 2 == 0:
                celda.fill = impar
    hoja.column_dimensions["A"].width = 15
    for c in range(2, len(p.encabezados) + 1):
        letra = hoja.cell(fila0, c).column_letter
        hoja.column_dimensions[letra].width = max(10, len(p.encabezados[c - 1]) + 4)
    hoja.freeze_panes = hoja.cell(fila0 + 1, 1)
    libro.save(ruta)


def guardar(p: Publicacion, formato: str, ruta: Path) -> Path:
    """Guarda en el formato pedido; agrega la extensión si falta. Devuelve la ruta final."""
    if formato not in FORMATOS:
        raise ValueError(f"Formato desconocido: {formato}")
    ruta = Path(ruta)
    if ruta.suffix.lower() != f".{formato}":
        ruta = ruta.with_name(ruta.name + f".{formato}")
    {"html": guardar_html, "pdf": guardar_pdf, "csv": guardar_csv, "xlsx": guardar_xlsx}[formato](
        p, ruta
    )
    return ruta
