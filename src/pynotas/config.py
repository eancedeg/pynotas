"""Configuración local de cada equipo y carpeta de datos.

La configuración (carpeta de datos, último curso, tamaño de la ventana) se
guarda en un archivo .ini del equipo, nunca en la carpeta de datos, porque
esta suele estar en Dropbox y se comparte entre equipos:

- Linux: ``~/.config/pynotas/pynotas.ini``
- Windows: ``C:\\Users\\<usuario>\\AppData\\Local\\pynotas\\pynotas.ini``

La carpeta de datos por defecto es la de datos de la aplicación del sistema:

- Linux: ``~/.local/share/pynotas/``
- Windows: ``C:\\Users\\<usuario>\\AppData\\Roaming\\pynotas\\``
"""

import os
import shutil
import sqlite3
from enum import Enum, auto
from pathlib import Path

from PyQt6.QtCore import QByteArray, QCoreApplication, QSettings, QStandardPaths

from pynotas.db.conexion import VERSION_ESQUEMA

NOMBRE_INTERNO = "pynotas"
NOMBRE_BASE = "notas.db"

_CLAVE_CARPETA = "datos/carpeta"
_CLAVE_ULTIMO_CURSO = "ventana/ultimo_curso"
_CLAVE_GEOMETRIA = "ventana/geometria"
_CLAVE_RESPALDO = "respaldo/carpeta"


class EstadoCarpeta(Enum):
    LISTA = auto()  # la carpeta existe y tiene notas.db
    SIN_BASE = auto()  # la carpeta existe, pero no hay notas.db
    AUSENTE = auto()  # la carpeta no existe (Dropbox sin sincronizar, disco desconectado)


class ResultadoCambio(Enum):
    SIN_CAMBIOS = auto()  # se eligió la misma carpeta
    MOVIDA = auto()  # notas.db se movió a la carpeta nueva y se borró la original
    SOLO_CARPETA = auto()  # no había base que mover; solo cambió la carpeta
    USANDO_EXISTENTE = auto()  # se pasó a usar el notas.db que ya estaba en la carpeta nueva


class YaExisteBase(FileExistsError):
    """La carpeta nueva ya tiene un notas.db: hay que preguntar si usarlo."""


class ErrorAlMover(RuntimeError):
    """No se pudo mover la base; la configuración y los archivos quedan como estaban."""


def fijar_nombre_aplicacion() -> None:
    """Nombre que usa QStandardPaths para las carpetas del sistema."""
    QCoreApplication.setOrganizationName("")
    QCoreApplication.setApplicationName(NOMBRE_INTERNO)


def carpeta_datos_del_sistema() -> Path:
    fijar_nombre_aplicacion()
    ubicacion = QStandardPaths.StandardLocation.AppDataLocation
    return Path(QStandardPaths.writableLocation(ubicacion))


def archivo_configuracion_del_sistema() -> Path:
    fijar_nombre_aplicacion()
    ubicacion = QStandardPaths.StandardLocation.AppConfigLocation
    return Path(QStandardPaths.writableLocation(ubicacion)) / f"{NOMBRE_INTERNO}.ini"


def _verificar_base(ruta: Path) -> None:
    """Comprueba que la copia abre, está íntegra y es una base de PyNotas."""
    con = sqlite3.connect(ruta)
    try:
        integridad = con.execute("PRAGMA integrity_check").fetchone()[0]
        version = con.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.DatabaseError as error:
        raise ErrorAlMover(f"La copia en {ruta} no es una base válida") from error
    finally:
        con.close()
    if integridad != "ok" or not 1 <= version <= VERSION_ESQUEMA:
        raise ErrorAlMover(f"La copia en {ruta} no quedó íntegra")


class Configuracion:
    """Lee y escribe la configuración local del equipo."""

    def __init__(self, archivo_ini: Path, carpeta_por_defecto: Path):
        self._settings = QSettings(str(archivo_ini), QSettings.Format.IniFormat)
        self.carpeta_por_defecto = Path(carpeta_por_defecto)

    @classmethod
    def del_sistema(cls) -> "Configuracion":
        return cls(archivo_configuracion_del_sistema(), carpeta_datos_del_sistema())

    # --- carpeta de datos -------------------------------------------------

    @property
    def carpeta_datos(self) -> Path:
        guardada = self._settings.value(_CLAVE_CARPETA)
        return Path(guardada) if guardada else self.carpeta_por_defecto

    @property
    def ruta_base(self) -> Path:
        return self.carpeta_datos / NOMBRE_BASE

    def estado_carpeta(self) -> EstadoCarpeta:
        if not self.carpeta_datos.is_dir():
            return EstadoCarpeta.AUSENTE
        if not self.ruta_base.is_file():
            return EstadoCarpeta.SIN_BASE
        return EstadoCarpeta.LISTA

    def _fijar_carpeta(self, carpeta: Path) -> None:
        self._settings.setValue(_CLAVE_CARPETA, str(carpeta))
        self._settings.sync()

    def cambiar_carpeta(self, nueva: Path, *, usar_existente: bool = False) -> ResultadoCambio:
        """Cambia la carpeta de datos.

        - Si la carpeta nueva ya tiene un ``notas.db``, lanza ``YaExisteBase``
          salvo que se pase ``usar_existente=True``; en ese caso se usa esa base
          y la anterior no se toca (la interfaz pregunta qué hacer con ella).
        - Si no, mueve ``notas.db`` a la carpeta nueva: copia a un temporal,
          comprueba que la copia está íntegra, la renombra y recién entonces
          borra la original. Si algo falla, no cambia nada.
        """
        nueva = Path(nueva).resolve()
        actual = self.carpeta_datos.resolve()
        if nueva == actual:
            return ResultadoCambio.SIN_CAMBIOS
        if not nueva.is_dir():
            raise ErrorAlMover(f"La carpeta {nueva} no existe")

        destino = nueva / NOMBRE_BASE
        if destino.exists():
            if not usar_existente:
                raise YaExisteBase(str(destino))
            self._fijar_carpeta(nueva)
            return ResultadoCambio.USANDO_EXISTENTE

        origen = actual / NOMBRE_BASE
        if not origen.is_file():
            self._fijar_carpeta(nueva)
            return ResultadoCambio.SOLO_CARPETA

        temporal = nueva / f".{NOMBRE_BASE}.moviendo"
        try:
            shutil.copy2(origen, temporal)
            _verificar_base(temporal)
            os.replace(temporal, destino)
        except (OSError, ErrorAlMover) as error:
            temporal.unlink(missing_ok=True)
            if isinstance(error, ErrorAlMover):
                raise
            raise ErrorAlMover(f"No se pudo copiar la base a {nueva}: {error}") from error

        self._fijar_carpeta(nueva)
        origen.unlink()
        return ResultadoCambio.MOVIDA

    def copias_en_conflicto(self) -> list[Path]:
        """Copias en conflicto de notas.db que Dropbox dejó en la carpeta de datos."""
        carpeta = self.carpeta_datos
        if not carpeta.is_dir():
            return []
        raiz = Path(NOMBRE_BASE).stem
        return sorted(
            p
            for p in carpeta.glob(f"{raiz}*.db")
            if p.name != NOMBRE_BASE and "conflict" in p.name.lower()
        )

    # --- estado de la ventana ---------------------------------------------

    @property
    def ultimo_curso(self) -> int | None:
        valor = self._settings.value(_CLAVE_ULTIMO_CURSO)
        try:
            return int(valor) if valor not in (None, "") else None
        except (TypeError, ValueError):
            return None

    @ultimo_curso.setter
    def ultimo_curso(self, curso_id: int | None) -> None:
        if curso_id is None:
            self._settings.remove(_CLAVE_ULTIMO_CURSO)
        else:
            self._settings.setValue(_CLAVE_ULTIMO_CURSO, int(curso_id))
        self._settings.sync()

    @property
    def carpeta_respaldo(self) -> Path | None:
        """Carpeta de respaldo de este equipo; None si todavía no se eligió."""
        valor = self._settings.value(_CLAVE_RESPALDO)
        return Path(valor) if valor else None

    @carpeta_respaldo.setter
    def carpeta_respaldo(self, carpeta: Path | None) -> None:
        if carpeta is None:
            self._settings.remove(_CLAVE_RESPALDO)
        else:
            self._settings.setValue(_CLAVE_RESPALDO, str(carpeta))
        self._settings.sync()

    @property
    def geometria(self) -> QByteArray | None:
        valor = self._settings.value(_CLAVE_GEOMETRIA)
        return valor if isinstance(valor, QByteArray) and not valor.isEmpty() else None

    @geometria.setter
    def geometria(self, valor: QByteArray) -> None:
        self._settings.setValue(_CLAVE_GEOMETRIA, valor)
        self._settings.sync()
