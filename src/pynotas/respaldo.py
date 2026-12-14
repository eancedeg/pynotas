"""Respaldo automático: al Guardar, una copia de notas.db con fecha y hora.

En la carpeta de respaldo (una por equipo) quedan las últimas ``CONSERVAR``
copias, con nombre ``notas-AAAA-MM-DD-HHMMSS.db``; las más antiguas se borran.
Solo se tocan los archivos con ese nombre exacto, nunca otros de la carpeta.
"""

import contextlib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

CONSERVAR = 30
_PATRON = re.compile(r"notas-(\d{4}-\d{2}-\d{2}-\d{6})(?:-(\d+))?\.db")


class RespaldoFallido(OSError):
    pass


def respaldos(carpeta: Path) -> list[Path]:
    """Las copias de la carpeta, de la más antigua a la más reciente."""
    carpeta = Path(carpeta)
    if not carpeta.is_dir():
        return []
    copias = []
    for p in carpeta.iterdir():
        if p.is_file() and (m := _PATRON.fullmatch(p.name)):
            copias.append(((m.group(1), int(m.group(2) or 1)), p))
    return [p for _, p in sorted(copias)]


def _nombre_libre(carpeta: Path, ahora: datetime) -> Path:
    base = f"notas-{ahora:%Y-%m-%d-%H%M%S}"
    destino = carpeta / f"{base}.db"
    n = 2
    while destino.exists():  # dos Guardar en el mismo segundo
        destino = carpeta / f"{base}-{n}.db"
        n += 1
    return destino


def respaldar(
    base: Path, carpeta: Path, *, ahora: datetime | None = None, conservar: int = CONSERVAR
) -> Path:
    """Copia ``base`` a la carpeta de respaldo y deja solo las ``conservar`` más recientes.

    Lanza RespaldoFallido si la carpeta no existe o no se puede escribir.
    """
    base, carpeta = Path(base), Path(carpeta)
    if not carpeta.is_dir():
        raise RespaldoFallido(f"La carpeta de respaldo no existe: {carpeta}")
    destino = _nombre_libre(carpeta, ahora or datetime.now())
    temporal = destino.with_name(f".{destino.name}.copiando")
    try:
        shutil.copyfile(base, temporal)
        os.replace(temporal, destino)
    except OSError as error:
        temporal.unlink(missing_ok=True)
        raise RespaldoFallido(f"No se pudo copiar el respaldo: {error}") from error
    for viejo in respaldos(carpeta)[:-conservar]:
        with contextlib.suppress(OSError):  # se intentará de nuevo en el próximo Guardar
            viejo.unlink()
    return destino
