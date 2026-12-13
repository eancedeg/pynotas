"""Abrir la base al iniciar (o tras cambiar de carpeta), preguntando lo necesario.

Casos: carpeta ausente, carpeta sin base, copias en conflicto de Dropbox,
bloqueo de otro equipo y cambios recuperables de una caída.
"""

from pathlib import Path

from pynotas.config import NOMBRE_BASE, Configuracion, ErrorAlMover, EstadoCarpeta
from pynotas.sesion import (
    BloqueadaPorOtroEquipo,
    CambiadaExternamente,
    Sesion,
    crear_base_nueva,
    diagnosticar,
)
from pynotas.ui.dialogos import Dialogos, Eleccion

_MAX_INTENTOS = 20


def _ir_a_carpeta(config: Configuracion, carpeta: Path, dialogos: Dialogos) -> None:
    try:
        config.cambiar_carpeta(carpeta, usar_existente=(carpeta / NOMBRE_BASE).exists())
    except ErrorAlMover as error:
        dialogos.error("No se pudo usar la carpeta", str(error))


def iniciar(
    config: Configuracion,
    carpeta_local: Path,
    dialogos: Dialogos,
    *,
    equipo: str | None = None,
    usuario: str | None = None,
) -> Sesion | None:
    """Devuelve la sesión abierta, o None si el usuario decide salir."""
    identidad = {"equipo": equipo, "usuario": usuario}
    for _ in range(_MAX_INTENTOS):
        estado = config.estado_carpeta()

        if estado is EstadoCarpeta.AUSENTE or estado is EstadoCarpeta.SIN_BASE:
            if estado is EstadoCarpeta.AUSENTE:
                eleccion = dialogos.carpeta_ausente(config.carpeta_datos)
            else:
                eleccion = dialogos.sin_base(config.carpeta_datos)
            if eleccion is Eleccion.CREAR and estado is EstadoCarpeta.SIN_BASE:
                crear_base_nueva(config.ruta_base)
            elif eleccion is Eleccion.BUSCAR:
                carpeta = dialogos.elegir_carpeta(
                    "Carpeta de datos de PyNotas", config.carpeta_datos
                )
                if carpeta is not None:
                    _ir_a_carpeta(config, carpeta, dialogos)
            else:
                return None
            continue

        copias = config.copias_en_conflicto()
        if copias:
            nombres = "\n".join(p.name for p in copias)
            dialogos.aviso(
                "Copias en conflicto de Dropbox",
                "Dropbox dejó copias en conflicto de la base en la carpeta de datos:\n"
                f"{nombres}\n\nSe usa notas.db. Revisa esas copias y bórralas cuando ya no "
                "las necesites.",
            )

        diagnostico = diagnosticar(config.ruta_base, carpeta_local, **identidad)
        opciones: dict = {}
        if diagnostico.bloqueo_ajeno is not None:
            eleccion = dialogos.bloqueada(diagnostico.bloqueo_ajeno)
            if eleccion is Eleccion.CANCELAR:
                return None
            opciones["solo_lectura"] = eleccion is Eleccion.SOLO_LECTURA
            opciones["tomar_control"] = eleccion is Eleccion.TOMAR_CONTROL
        if diagnostico.cambios_recuperables and not opciones.get("solo_lectura"):
            eleccion = dialogos.recuperar_cambios()
            if eleccion is Eleccion.CANCELAR:
                return None
            opciones["recuperar"] = eleccion is Eleccion.RECUPERAR

        try:
            return Sesion.abrir(config.ruta_base, carpeta_local, **opciones, **identidad)
        except (BloqueadaPorOtroEquipo, CambiadaExternamente):
            continue  # otro equipo abrió o guardó justo ahora: volver a revisar
        except FileNotFoundError:
            continue  # la base desapareció entre la revisión y la apertura
    dialogos.error("No se pudo abrir la base", "Se intentó varias veces sin éxito.")
    return None
