"""Tabla con título para PDF (carta) y vista previa, dibujada con QPainter.

Columnas con anchos proporcionales, encabezado gris, filas alternadas y borde
negro. Vertical si las columnas caben; horizontal si son muchas. Si las filas
no caben en una hoja con un tamaño legible, se reparten en varias páginas
repitiendo el encabezado.
"""

from dataclasses import dataclass, field
from pathlib import Path

PUNTOS_POR_MM = 72 / 25.4
MARGEN_MM = 15
ALTO_FILA_MAXIMO = 17.0  # puntos
ALTO_FILA_MINIMO = 12.5  # bajo esto, mejor otra página
COLOR_ENCABEZADO = "#bfbfbf"
COLOR_FILA_PAR = "#ffffff"
COLOR_FILA_IMPAR = "#efefef"
FAMILIA = "Liberation Serif"


@dataclass
class TablaImprimible:
    titulo: str
    subtitulo: str
    encabezados: list[str]
    filas: list[list[str]]
    pesos: list[float] | None = None  # ancho relativo de cada columna
    centradas: set[int] = field(default_factory=set)  # columnas con texto centrado
    titulo_pdf: str = ""

    def __post_init__(self) -> None:
        n = len(self.encabezados)
        self.pesos = self.pesos or [1.0] * n
        self.horizontal = n > 7
        self.ancho = (11 if self.horizontal else 8.5) * 72
        self.alto = (8.5 if self.horizontal else 11) * 72
        margen = MARGEN_MM * PUNTOS_POR_MM
        self._x, self._ancho_tabla = margen, self.ancho - 2 * margen
        self._y_tabla = margen + 44
        disponible = self.alto - margen - self._y_tabla
        self.alto_fila = min(ALTO_FILA_MAXIMO, disponible / (len(self.filas) + 1))
        if self.alto_fila >= ALTO_FILA_MINIMO:
            self.filas_por_pagina = max(1, len(self.filas))
        else:
            self.alto_fila = ALTO_FILA_MAXIMO
            self.filas_por_pagina = int(disponible // self.alto_fila) - 1

    @property
    def paginas(self) -> int:
        return max(1, -(-len(self.filas) // self.filas_por_pagina))

    def dibujar_pagina(self, pintor, pagina: int) -> None:
        """Dibuja la página en ``pintor``, cuyas unidades deben ser puntos (1/72 pulgada)."""
        from PyQt6.QtCore import QPointF, QRectF, Qt
        from PyQt6.QtGui import QColor, QFont, QFontMetricsF, QPen

        factor = 72 / pintor.device().logicalDpiY()  # ver listado_grupos.dibujar_pagina

        def fuente_de(tamano_pt: float, negrita: bool = False) -> QFont:
            f = QFont(FAMILIA)
            f.setPointSizeF(tamano_pt * factor)
            f.setBold(negrita)
            return f

        pintor.fillRect(QRectF(0, 0, self.ancho, self.alto), QColor("white"))
        margen = MARGEN_MM * PUNTOS_POR_MM
        pintor.setPen(QColor("black"))
        pintor.setFont(fuente_de(16, negrita=True))
        pintor.drawText(
            QRectF(self._x, margen, self._ancho_tabla, 22), Qt.AlignmentFlag.AlignLeft, self.titulo
        )
        pintor.setFont(fuente_de(9))
        pintor.setPen(QColor("#444444"))
        sub = self.subtitulo
        if self.paginas > 1:
            sub += f" · página {pagina + 1} de {self.paginas}"
        medidas = QFontMetricsF(fuente_de(9))
        sub = medidas.elidedText(sub, Qt.TextElideMode.ElideRight, self._ancho_tabla)
        pintor.drawText(
            QRectF(self._x, margen + 22, self._ancho_tabla, 14), Qt.AlignmentFlag.AlignLeft, sub
        )

        inicio = pagina * self.filas_por_pagina
        filas = self.filas[inicio : inicio + self.filas_por_pagina]
        alto = self.alto_fila
        tamano = max(8.0, min(11.0, alto * 0.66))
        total = sum(self.pesos)
        anchos = [self._ancho_tabla * p / total for p in self.pesos]
        relleno = 5.0

        def textos_en(y, textos, negrita=False):
            fuente = fuente_de(tamano, negrita)
            pintor.setFont(fuente)
            metricas = QFontMetricsF(fuente)
            pintor.setPen(QColor("black"))
            x = self._x
            for i, (texto, ancho) in enumerate(zip(textos, anchos, strict=True)):
                rect = QRectF(x + relleno, y, ancho - 2 * relleno, alto)
                horizontal = (
                    Qt.AlignmentFlag.AlignHCenter if i in self.centradas
                    else Qt.AlignmentFlag.AlignLeft
                )  # fmt: skip
                visible = metricas.elidedText(texto, Qt.TextElideMode.ElideRight, rect.width())
                pintor.drawText(rect, Qt.AlignmentFlag.AlignVCenter | horizontal, visible)
                x += ancho

        y = self._y_tabla
        pintor.fillRect(QRectF(self._x, y, self._ancho_tabla, alto), QColor(COLOR_ENCABEZADO))
        textos_en(y, self.encabezados, negrita=True)
        y += alto
        for i, fila in enumerate(filas):
            color = COLOR_FILA_IMPAR if (inicio + i) % 2 else COLOR_FILA_PAR
            pintor.fillRect(QRectF(self._x, y, self._ancho_tabla, alto), QColor(color))
            textos_en(y, fila)
            y += alto

        # Líneas verticales finas entre columnas, para seguir cada nota.
        pintor.setPen(QPen(QColor("#9a9a9a"), 0.4))
        x = self._x
        for ancho in anchos[:-1]:
            x += ancho
            pintor.drawLine(QPointF(x, self._y_tabla), QPointF(x, y))
        pintor.setPen(QPen(QColor("black"), 0.6))
        encabezado = QRectF(self._x, self._y_tabla, self._ancho_tabla, alto)
        pintor.drawLine(encabezado.bottomLeft(), encabezado.bottomRight())
        pintor.setPen(QPen(QColor("black"), 1.5))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawRect(QRectF(self._x, self._y_tabla, self._ancho_tabla, y - self._y_tabla))

    def guardar_pdf(self, ruta: Path) -> None:
        """Guarda el PDF (carta). Requiere una QApplication."""
        from PyQt6.QtCore import QMarginsF
        from PyQt6.QtGui import QPageLayout, QPageSize, QPainter, QPdfWriter

        escritor = QPdfWriter(str(ruta))
        orientacion = (
            QPageLayout.Orientation.Landscape if self.horizontal
            else QPageLayout.Orientation.Portrait
        )  # fmt: skip
        escritor.setPageLayout(
            QPageLayout(QPageSize(QPageSize.PageSizeId.Letter), orientacion, QMarginsF(0, 0, 0, 0))
        )
        escritor.setTitle(self.titulo_pdf or self.titulo)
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

        escala = ancho_px / self.ancho
        imagen = QImage(ancho_px, round(self.alto * escala), QImage.Format.Format_RGB32)
        pintor = QPainter(imagen)
        try:
            pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
            pintor.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            pintor.scale(escala, escala)
            self.dibujar_pagina(pintor, pagina)
        finally:
            pintor.end()
        return imagen
