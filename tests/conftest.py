"""Fixtures comunes.

Las pruebas solo usan datos ficticios: RUT inventados y sin nombres reales.
Los archivos de datos/ (listados y planillas reales) nunca se leen desde aquí.
"""

import os

# Las ventanas de las pruebas no se muestran en pantalla.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
