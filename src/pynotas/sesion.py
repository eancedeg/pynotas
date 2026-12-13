"""Sesión de trabajo: copia local, Guardar, bloqueo entre equipos y recuperación.

Modelo:

- ``notas.db`` vive en la carpeta de datos (normalmente en Dropbox) y **solo
  cambia al Guardar**. La aplicación trabaja sobre una copia de trabajo en la
  carpeta local del equipo (``<carpeta local>/trabajo/``).
- Al abrir para editar se crea ``notas.db.lock`` junto a ``notas.db`` con el
  equipo, el usuario y la hora. Otro equipo que encuentre ese bloqueo solo puede
  abrir en modo solo lectura o tomar el control.
- Guardar escribe un temporal en la carpeta de datos y lo renombra sobre
  ``notas.db`` de una vez, así Dropbox nunca sube una base a medio escribir.
  Antes comprueba que el bloqueo siga siendo propio y que ``notas.db`` no haya
  cambiado desde que se abrió; si algo falla, no sobrescribe.
- Si la aplicación se cae, la copia de trabajo queda en el equipo y al abrir de
  nuevo se ofrece recuperarla.
- ``InstanciaUnica`` impide abrir PyNotas dos veces en el mismo equipo; por
  eso un bloqueo de este mismo equipo solo puede venir de una caída anterior.

Flujo de la interfaz: ``diagnosticar`` → preguntar al usuario → ``Sesion.abrir``.
"""

import contextlib
import getpass
import hashlib
import json
import os
import platform
import sqlite3
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QLockFile

from pynotas.db.conexion import abrir as abrir_conexion

SUFIJO_BLOQUEO = ".lock"
CARPETA_TRABAJO = "trabajo"
_COPIA = "notas.db"
_COPIA_SOLO_LECTURA = "solo-lectura.db"
_META = "sesion.json"
_EQUIPO_DESCONOCIDO = "equipo desconocido"


# --- errores -----------------------------------------------------------------


class ErrorDeSesion(RuntimeError):
    pass


class BloqueadaPorOtroEquipo(ErrorDeSesion):
    def __init__(self, bloqueo: "InfoBloqueo"):
        super().__init__(f"La base está abierta en {bloqueo.descripcion()}")
        self.bloqueo = bloqueo


class HayCambiosRecuperables(ErrorDeSesion):
    """Quedó una copia de trabajo con cambios sin guardar: hay que decidir."""


class BloqueoPerdido(ErrorDeSesion):
    """Otro equipo tomó el control de la base; no se puede guardar encima."""


class CambiadaExternamente(ErrorDeSesion):
    """notas.db cambió desde que se abrió (otro equipo guardó)."""


class CambiosSinGuardar(ErrorDeSesion):
    pass


class SoloLectura(ErrorDeSesion):
    pass


# --- utilidades --------------------------------------------------------------


def equipo_actual() -> str:
    return platform.node() or _EQUIPO_DESCONOCIDO


def usuario_actual() -> str:
    try:
        return getpass.getuser()
    except Exception:
        return "desconocido"


def firma(ruta: Path) -> str:
    """Huella del contenido del archivo (no de su fecha, que Dropbox puede cambiar)."""
    return hashlib.sha256(Path(ruta).read_bytes()).hexdigest()


def contador_de_cambios(ruta: Path) -> int:
    """Contador de cambios de SQLite (cabecera, bytes 24-27): sube con cada transacción confirmada.

    Una transacción deshecha no lo mueve, a diferencia de ``total_changes``.
    """
    with open(ruta, "rb") as archivo:
        archivo.seek(24)
        return int.from_bytes(archivo.read(4), "big")


def ruta_bloqueo(ruta_base: Path) -> Path:
    return Path(ruta_base).with_name(Path(ruta_base).name + SUFIJO_BLOQUEO)


def _reemplazar(origen: Path, destino: Path, intentos: int = 5) -> None:
    """os.replace con reintentos: en Windows Dropbox puede tener el archivo abierto un instante."""
    for intento in range(intentos):
        try:
            os.replace(origen, destino)
            return
        except PermissionError:
            if intento == intentos - 1:
                raise
            time.sleep(0.2)


def _escribir_json_atomico(ruta: Path, datos: dict) -> None:
    temporal = ruta.with_name(f".{ruta.name}.{uuid.uuid4().hex}.tmp")
    temporal.write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    _reemplazar(temporal, ruta)


def _copiar_base(origen: sqlite3.Connection, destino: Path) -> None:
    """Copia consistente con la API de respaldo de SQLite."""
    copia = sqlite3.connect(destino)
    try:
        origen.backup(copia)
    finally:
        copia.close()


def crear_base_nueva(ruta_base: Path) -> None:
    """Crea un notas.db vacío con el esquema. Nunca pisa uno existente."""
    ruta_base = Path(ruta_base)
    if ruta_base.exists():
        raise FileExistsError(str(ruta_base))
    ruta_base.parent.mkdir(parents=True, exist_ok=True)
    abrir_conexion(ruta_base, crear=True).close()


# --- bloqueo -----------------------------------------------------------------


@dataclass(frozen=True)
class InfoBloqueo:
    equipo: str
    usuario: str
    desde: str
    sesion: str

    def descripcion(self) -> str:
        hora = self.desde
        with contextlib.suppress(ValueError):
            hora = datetime.fromisoformat(self.desde).strftime("%d-%m-%Y a las %H:%M")
        return f"{self.equipo} ({self.usuario}) desde el {hora}"


def leer_bloqueo(ruta_base: Path) -> InfoBloqueo | None:
    ruta = ruta_bloqueo(ruta_base)
    if not ruta.exists():
        return None
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        return InfoBloqueo(
            equipo=str(datos["equipo"]),
            usuario=str(datos["usuario"]),
            desde=str(datos["desde"]),
            sesion=str(datos["sesion"]),
        )
    except (OSError, ValueError, KeyError, TypeError):
        # Archivo vacío o a medio sincronizar: se trata como bloqueo ajeno.
        return InfoBloqueo(_EQUIPO_DESCONOCIDO, "desconocido", "", "")


# --- diagnóstico -------------------------------------------------------------


@dataclass(frozen=True)
class Diagnostico:
    bloqueo_ajeno: InfoBloqueo | None  # None si no hay bloqueo o es de este mismo equipo
    cambios_recuperables: bool


def _es_propio(bloqueo: InfoBloqueo, equipo: str, usuario: str) -> bool:
    return bloqueo.equipo == equipo and bloqueo.usuario == usuario


def _leer_meta(carpeta_local: Path) -> dict | None:
    ruta = Path(carpeta_local) / CARPETA_TRABAJO / _META
    try:
        return json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _hay_recuperables(ruta_base: Path, carpeta_local: Path) -> bool:
    meta = _leer_meta(carpeta_local)
    copia = Path(carpeta_local) / CARPETA_TRABAJO / _COPIA
    if meta is None or not copia.exists():
        return False
    if meta.get("origen") != str(Path(ruta_base).resolve()):
        return False
    return firma(copia) != meta.get("firma_trabajo")


def diagnosticar(
    ruta_base: Path,
    carpeta_local: Path,
    *,
    equipo: str | None = None,
    usuario: str | None = None,
) -> Diagnostico:
    equipo = equipo or equipo_actual()
    usuario = usuario or usuario_actual()
    bloqueo = leer_bloqueo(ruta_base)
    ajeno = bloqueo if bloqueo and not _es_propio(bloqueo, equipo, usuario) else None
    return Diagnostico(ajeno, _hay_recuperables(ruta_base, carpeta_local))


# --- sesión ------------------------------------------------------------------


class Sesion:
    """Una base abierta. Usar ``Sesion.abrir``; cerrar siempre con ``cerrar``."""

    def __init__(self) -> None:
        raise TypeError("Use Sesion.abrir(...)")

    @classmethod
    def abrir(
        cls,
        ruta_base: Path,
        carpeta_local: Path,
        *,
        solo_lectura: bool = False,
        tomar_control: bool = False,
        recuperar: bool | None = None,
        equipo: str | None = None,
        usuario: str | None = None,
    ) -> "Sesion":
        """Abre ``ruta_base`` sobre una copia de trabajo.

        - Bloqueo de otro equipo: lanza ``BloqueadaPorOtroEquipo`` salvo
          ``solo_lectura=True`` o ``tomar_control=True``.
        - Copia de trabajo con cambios de una caída: lanza
          ``HayCambiosRecuperables`` salvo ``recuperar=True`` (se usan esos
          cambios) o ``recuperar=False`` (se descartan).
        """
        self = object.__new__(cls)
        self.ruta_base = Path(ruta_base).resolve()
        self.carpeta_trabajo = Path(carpeta_local) / CARPETA_TRABAJO
        self.equipo = equipo or equipo_actual()
        self.usuario = usuario or usuario_actual()
        self.solo_lectura = solo_lectura
        self.id_sesion = uuid.uuid4().hex
        self.con = None

        if not self.ruta_base.is_file():
            raise FileNotFoundError(f"No existe la base {self.ruta_base}")
        self.carpeta_trabajo.mkdir(parents=True, exist_ok=True)

        if solo_lectura:
            self._abrir_solo_lectura()
        else:
            self._abrir_para_editar(tomar_control, recuperar)
        return self

    # --- apertura ---

    def _abrir_solo_lectura(self) -> None:
        self.ruta_copia = self.carpeta_trabajo / _COPIA_SOLO_LECTURA
        self.ruta_copia.unlink(missing_ok=True)
        self._copiar_desde_base()
        self.con = abrir_conexion(self.ruta_copia)
        self.con.execute("PRAGMA query_only = ON")
        self._pendientes_iniciales = False
        self._cambios_guardados = contador_de_cambios(self.ruta_copia)

    def _abrir_para_editar(self, tomar_control: bool, recuperar: bool | None) -> None:
        bloqueo = leer_bloqueo(self.ruta_base)
        if bloqueo and not _es_propio(bloqueo, self.equipo, self.usuario) and not tomar_control:
            raise BloqueadaPorOtroEquipo(bloqueo)

        self.ruta_copia = self.carpeta_trabajo / _COPIA
        recuperables = _hay_recuperables(self.ruta_base, self.carpeta_trabajo.parent)
        if recuperables and recuperar is None:
            raise HayCambiosRecuperables("Hay cambios sin guardar de una sesión anterior")

        self._escribir_bloqueo()
        try:
            if recuperables and recuperar:
                meta = _leer_meta(self.carpeta_trabajo.parent)
                self.firma_origen = meta["firma_origen"]
                self._pendientes_iniciales = True
            else:
                self.ruta_copia.unlink(missing_ok=True)
                self._copiar_desde_base()
                self._pendientes_iniciales = False
            self.con = abrir_conexion(self.ruta_copia)
            self._cambios_guardados = contador_de_cambios(self.ruta_copia)
            self._escribir_meta(firma_trabajo=self._firma_trabajo_inicial())
        except BaseException:
            if self.con is not None:
                self.con.close()
            self._liberar_bloqueo()
            raise

    def _firma_trabajo_inicial(self) -> str:
        # Tras una recuperación se conserva la firma anterior, para que si la
        # aplicación vuelve a caerse antes de guardar, los cambios sigan siendo recuperables.
        if self._pendientes_iniciales:
            return _leer_meta(self.carpeta_trabajo.parent)["firma_trabajo"]
        return firma(self.ruta_copia)

    def _copiar_desde_base(self) -> None:
        origen = abrir_conexion(self.ruta_base)
        try:
            self.firma_origen = firma(self.ruta_base)
            _copiar_base(origen, self.ruta_copia)
        finally:
            origen.close()
        if firma(self.ruta_base) != self.firma_origen:
            raise CambiadaExternamente("notas.db cambió mientras se copiaba; vuelve a abrir")

    def _escribir_bloqueo(self) -> None:
        _escribir_json_atomico(
            ruta_bloqueo(self.ruta_base),
            {
                "equipo": self.equipo,
                "usuario": self.usuario,
                "desde": datetime.now().isoformat(timespec="seconds"),
                "sesion": self.id_sesion,
            },
        )

    def _bloqueo_es_mio(self) -> bool:
        bloqueo = leer_bloqueo(self.ruta_base)
        return bloqueo is not None and bloqueo.sesion == self.id_sesion

    def _liberar_bloqueo(self) -> None:
        if self._bloqueo_es_mio():
            ruta_bloqueo(self.ruta_base).unlink(missing_ok=True)

    def _escribir_meta(self, *, firma_trabajo: str) -> None:
        _escribir_json_atomico(
            self.carpeta_trabajo / _META,
            {
                "origen": str(self.ruta_base),
                "firma_origen": self.firma_origen,
                "firma_trabajo": firma_trabajo,
                "sesion": self.id_sesion,
            },
        )

    # --- estado ---

    @property
    def hay_cambios(self) -> bool:
        if self.solo_lectura:
            return False
        return (
            self._pendientes_iniciales
            or contador_de_cambios(self.ruta_copia) != self._cambios_guardados
        )

    # --- guardar ---

    def guardar(self) -> None:
        """Escribe la copia de trabajo en notas.db, de forma atómica."""
        if self.solo_lectura:
            raise SoloLectura("La base está abierta en modo solo lectura")
        if self.con.in_transaction:
            raise ErrorDeSesion("Hay una transacción sin confirmar")
        if not self._bloqueo_es_mio():
            raise BloqueoPerdido("Otro equipo tomó el control de la base")
        if firma(self.ruta_base) != self.firma_origen:
            raise CambiadaExternamente("notas.db cambió desde que se abrió")

        temporal = self.ruta_base.with_name(f".{self.ruta_base.name}.guardando")
        try:
            temporal.unlink(missing_ok=True)
            _copiar_base(self.con, temporal)
            _reemplazar(temporal, self.ruta_base)
        finally:
            temporal.unlink(missing_ok=True)

        self.firma_origen = firma(self.ruta_base)
        self._cambios_guardados = contador_de_cambios(self.ruta_copia)
        self._pendientes_iniciales = False
        self._escribir_meta(firma_trabajo=firma(self.ruta_copia))

    def guardar_como(self, destino: Path) -> None:
        """Copia el estado actual a otro archivo, sin tocar notas.db ni el bloqueo."""
        if self.con.in_transaction:
            raise ErrorDeSesion("Hay una transacción sin confirmar")
        destino = Path(destino)
        temporal = destino.with_name(f".{destino.name}.guardando")
        try:
            temporal.unlink(missing_ok=True)
            _copiar_base(self.con, temporal)
            _reemplazar(temporal, destino)
        finally:
            temporal.unlink(missing_ok=True)

    # --- cerrar ---

    def cerrar(self, *, descartar: bool = False) -> None:
        """Cierra la sesión. Con cambios pendientes exige ``descartar=True``."""
        if self.con is None:
            return
        if self.hay_cambios and not descartar:
            raise CambiosSinGuardar("Hay cambios sin guardar")
        self.con.close()
        self.con = None
        if not self.solo_lectura:
            self._liberar_bloqueo()
            (self.carpeta_trabajo / _META).unlink(missing_ok=True)
        self.ruta_copia.unlink(missing_ok=True)


# --- una sola instancia por equipo --------------------------------------------


class InstanciaUnica:
    """Impide abrir PyNotas dos veces en el mismo equipo (bloqueo local, no en Dropbox)."""

    def __init__(self, carpeta_local: Path):
        Path(carpeta_local).mkdir(parents=True, exist_ok=True)
        self._bloqueo = QLockFile(str(Path(carpeta_local) / "instancia.lock"))
        self._bloqueo.setStaleLockTime(0)  # solo es obsoleto si el proceso ya no existe

    def adquirir(self) -> bool:
        return self._bloqueo.tryLock(0)

    def liberar(self) -> None:
        self._bloqueo.unlock()
