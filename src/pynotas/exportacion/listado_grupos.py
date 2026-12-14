"""Listado de estudiantes por grupo, cada grupo con su color (HTML y PDF).

Es para publicarlo a los estudiantes: solo incluye a los activos (los
retirados nunca aparecen al entregar), con apellidos, nombres, RUT y grupo;
nunca correos. Se guarda como .html (con su CSS, para el navegador) o como
PDF, que se dibuja con QPainter para controlar exactamente colores y bordes;
la vista previa de la aplicación muestra ese mismo dibujo.
"""

from dataclasses import dataclass
from datetime import date
from html import escape
from pathlib import Path

from pynotas.db.repos.estudiantes import Estudiante
from pynotas.dominio.rut import formatear

# Colores claros, distintos entre grupos vecinos y legibles con texto negro.
COLORES = (
    "#8fd19e",  # verde
    "#ffd86b",  # ámbar
    "#8ab6e8",  # azul
    "#f19a9a",  # rojo
    "#c3a6e6",  # violeta
    "#7fd6cf",  # turquesa
    "#f5b27a",  # naranjo
    "#b8d977",  # lima
    "#e8a3cc",  # rosado
    "#a8b5c4",  # gris azulado
    "#d9c58a",  # arena
    "#9ad0f0",  # celeste
)
COLOR_ENCABEZADO = "#bfbfbf"
COLOR_SIN_GRUPO = "#ffffff"


@dataclass(frozen=True)
class GrupoListado:
    titulo: str  # «1», o «1 · Los del fondo»
    integrantes: list[Estudiante]


def color_de(indice: int) -> str:
    return COLORES[indice % len(COLORES)]


def _html(titulo: str, subtitulo: str, filas: list["_Fila"]) -> str:
    """HTML completo y autónomo, con su CSS, para abrirlo en un navegador."""
    cuerpo = "".join(
        f'<tr style="background-color: {f.color};">'
        f"<td>{escape(f.textos[0])}</td><td>{escape(f.textos[1])}</td>"
        f'<td class="rut">{escape(f.textos[2])}</td><td class="num">{escape(f.textos[3])}</td>'
        "</tr>\n"
        for f in filas
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<title>{escape(titulo)} · Grupos</title>
<style>
  body {{ font-size: 10pt; font-family: "Liberation Serif", "Times New Roman", serif;
         color: #000; margin: 24px; }}
  h1 {{ font-size: 16pt; margin: 0 0 2px 0; }}
  p.sub {{ font-size: 10pt; color: #444; margin: 0 0 12px 0; }}
  table.grupos {{ border-collapse: collapse; width: 100%; font-size: 11pt;
                  border: 2px solid #000; }}
  table.grupos thead th {{ border-bottom: 1px solid #000; }}
  table.grupos th {{ background-color: {COLOR_ENCABEZADO}; text-align: left; padding: 4px 8px; }}
  table.grupos td {{ padding: 2px 8px; }}
  table.grupos th.num, table.grupos td.num {{ text-align: center; width: 5em;
                                            font-variant-numeric: tabular-nums; }}
  td.rut {{ white-space: nowrap; }}
  @media print {{ body {{ margin: 0; }} tr {{ break-inside: avoid; }}
                 * {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }} }}
</style>
</head>
<body>
<h1>{escape(titulo)}</h1>
<p class="sub">{escape(subtitulo)}</p>
<table class="grupos">
<thead><tr><th>Apellidos</th><th>Nombres</th><th>RUT</th><th class="num">Grupo</th></tr></thead>
<tbody>
{cuerpo}</tbody>
</table>
</body>
</html>
"""


# --- PDF y vista previa: se dibuja con QPainter para controlar colores y bordes ----------

PUNTOS_POR_MM = 72 / 25.4
MARGEN_MM = 15
PROPORCIONES = (0.34, 0.34, 0.19, 0.13)  # Apellidos, Nombres, RUT, Grupo
ENCABEZADOS = ("Apellidos", "Nombres", "RUT", "Grupo")
ALTO_FILA_MAXIMO = 17.0  # puntos
ALTO_FILA_MINIMO = 12.5  # bajo esto, mejor otra página


@dataclass(frozen=True)
class _Fila:
    textos: tuple[str, str, str, str]
    color: str


class ListadoGrupos:
    """El listado en páginas carta verticales, listo para dibujar en PDF o en pantalla."""

    ANCHO = 8.5 * 72  # carta, en puntos
    ALTO = 11 * 72

    def __init__(
        self,
        titulo: str,
        subtitulo: str,
        grupos: list[GrupoListado],
        sin_grupo: list[Estudiante] = (),
        fecha: date | None = None,
    ):
        self.titulo = titulo
        fecha = fecha or date.today()
        self.filas: list[_Fila] = []
        con_integrantes = [g for g in grupos if g.integrantes]
        for i, grupo in enumerate(con_integrantes):
            for e in grupo.integrantes:
                self.filas.append(_Fila(_textos(e, grupo.titulo), color_de(i)))
        for e in sin_grupo:
            self.filas.append(_Fila(_textos(e, "Sin grupo"), COLOR_SIN_GRUPO))
        self.subtitulo = (
            f"{subtitulo} · {len(self.filas)} estudiantes · {fecha.strftime('%d-%m-%Y')}"
        )

        margen = MARGEN_MM * PUNTOS_POR_MM
        self._x, self._ancho = margen, self.ANCHO - 2 * margen
        self._y_tabla = margen + 44
        disponible = self.ALTO - margen - self._y_tabla
        # Una sola página si cabe con filas legibles; si no, se reparte en varias.
        filas_totales = len(self.filas) + 1
        self.alto_fila = min(ALTO_FILA_MAXIMO, disponible / filas_totales)
        if self.alto_fila >= ALTO_FILA_MINIMO:
            self.filas_por_pagina = max(1, len(self.filas))  # todo en una hoja
        else:
            self.alto_fila = ALTO_FILA_MAXIMO
            self.filas_por_pagina = int(disponible // self.alto_fila) - 1

    @property
    def paginas(self) -> int:
        return max(1, -(-len(self.filas) // self.filas_por_pagina))

    def dibujar_pagina(self, pintor, pagina: int) -> None:
        """Dibuja la página en ``pintor``, cuyas unidades deben ser puntos (1/72 pulgada)."""
        from PyQt6.QtCore import QRectF, Qt
        from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPen

        familia = "Liberation Serif"
        # Las coordenadas están en puntos, pero QFont convierte puntos con los ppp del
        # dispositivo (1200 en el PDF): se compensa para que 10 pt midan 10 puntos.
        factor = 72 / pintor.device().logicalDpiY()

        def fuente_de(tamano_pt: float, negrita: bool = False) -> QFont:
            f = QFont(familia)
            f.setPointSizeF(tamano_pt * factor)
            f.setBold(negrita)
            return f

        pintor.fillRect(QRectF(0, 0, self.ANCHO, self.ALTO), QColor("white"))
        pintor.setPen(QColor("black"))
        margen = MARGEN_MM * PUNTOS_POR_MM

        pintor.setFont(fuente_de(16, negrita=True))
        pintor.drawText(
            QRectF(self._x, margen, self._ancho, 22), Qt.AlignmentFlag.AlignLeft, self.titulo
        )
        pintor.setFont(fuente_de(9))
        pintor.setPen(QColor("#444444"))
        sub = self.subtitulo + (
            f" · página {pagina + 1} de {self.paginas}" if self.paginas > 1 else ""
        )
        pintor.drawText(
            QRectF(self._x, margen + 22, self._ancho, 14), Qt.AlignmentFlag.AlignLeft, sub
        )

        filas = self.filas[pagina * self.filas_por_pagina : (pagina + 1) * self.filas_por_pagina]
        alto = self.alto_fila
        tamano = max(8.0, min(11.0, alto * 0.66))
        anchos = [self._ancho * p for p in PROPORCIONES]
        relleno = 6.0

        def celda_textos(y, textos, negrita=False):
            fuente = fuente_de(tamano, negrita)
            pintor.setFont(fuente)
            medidas = QFontMetricsF(fuente)
            pintor.setPen(QColor("black"))
            x = self._x
            for i, (texto, ancho) in enumerate(zip(textos, anchos, strict=True)):
                rect = QRectF(x + relleno, y, ancho - 2 * relleno, alto)
                alineacion = Qt.AlignmentFlag.AlignVCenter | (
                    Qt.AlignmentFlag.AlignHCenter if i == 3 else Qt.AlignmentFlag.AlignLeft
                )
                visible = medidas.elidedText(texto, Qt.TextElideMode.ElideRight, rect.width())
                pintor.drawText(rect, alineacion, visible)
                x += ancho

        y = self._y_tabla
        pintor.fillRect(QRectF(self._x, y, self._ancho, alto), QColor(COLOR_ENCABEZADO))
        celda_textos(y, ENCABEZADOS, negrita=True)
        y += alto
        for fila in filas:
            pintor.fillRect(QRectF(self._x, y, self._ancho, alto), QColor(fila.color))
            celda_textos(y, fila.textos)
            y += alto

        pintor.setPen(QPen(QColor("black"), 0.6))
        encabezado = QRectF(self._x, self._y_tabla, self._ancho, alto)
        pintor.drawLine(encabezado.bottomLeft(), encabezado.bottomRight())
        pintor.setPen(QPen(QColor("black"), 1.5))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawRect(QRectF(self._x, self._y_tabla, self._ancho, y - self._y_tabla))

    def html(self) -> str:
        """El mismo listado como HTML con CSS, para abrirlo en un navegador."""
        return _html(self.titulo, self.subtitulo, self.filas)

    def guardar_html(self, ruta: Path) -> None:
        Path(ruta).write_text(self.html(), encoding="utf-8")

    def guardar_pdf(self, ruta: Path) -> None:
        """Guarda el PDF (carta, vertical) con los colores. Requiere una QApplication."""
        from PyQt6.QtCore import QMarginsF
        from PyQt6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

        escritor = QPdfWriter(str(ruta))
        escritor.setPageLayout(
            QPageLayout(
                QPageSize(QPageSize.PageSizeId.Letter),
                QPageLayout.Orientation.Portrait,
                QMarginsF(0, 0, 0, 0),
            )
        )
        escritor.setTitle(f"{self.titulo} · Grupos")
        escritor.setCreator("PyNotas")
        pintor = QPainter(escritor)
        try:
            escala = escritor.resolution() / 72
            for pagina in range(self.paginas):
                if pagina:
                    escritor.newPage()
                pintor.save()
                pintor.scale(escala, escala)
                self.dibujar_pagina(pintor, pagina)
                pintor.restore()
        finally:
            pintor.end()

    def imagen(self, pagina: int, ancho_px: int):
        """La página como QImage, para la vista previa."""
        from PyQt6.QtGui import QImage, QPainter

        escala = ancho_px / self.ANCHO
        imagen = QImage(ancho_px, round(self.ALTO * escala), QImage.Format.Format_RGB32)
        pintor = QPainter(imagen)
        try:
            pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
            pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            pintor.scale(escala, escala)
            self.dibujar_pagina(pintor, pagina)
        finally:
            pintor.end()
        return imagen


def _textos(e: Estudiante, grupo: str) -> tuple[str, str, str, str]:
    return (e.apellidos, e.nombres, formatear(e.rut), grupo)
