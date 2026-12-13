"""Lectura del listado de estudiantes que exporta la plataforma de la universidad.

Formato real (``Lista-de-estudiantes.xlsx``): hoja «Worksheet», encabezados
en la fila 1 y columnas ``id``, ``Apellidos``, ``Nombres``, ``Nombre de
usuario``, ``Correo electrónico``, ``Teléfono``, ``Código oficial`` y
``activo``. El RUT viene en «Nombre de usuario», como número entero o como
texto si termina en K.

Solo se leen Apellidos, Nombres y el RUT; las demás columnas se ignoran. Los
encabezados se buscan por nombre (sin importar mayúsculas, tildes ni su
posición) en las primeras filas de cada hoja. Si hay una columna «RUT», se
prefiere a «Nombre de usuario».

Este módulo no toca la base: devuelve las filas válidas y las que tienen
error, para la vista previa del diálogo «Nuevo curso».
"""

import unicodedata
import zipfile
from dataclasses import dataclass
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from pynotas.dominio.rut import RutInvalido, formatear, normalizar

FILAS_A_REVISAR = 20
_COLUMNAS_RUT = ("rut", "nombre de usuario")  # en orden de preferencia


class ListadoInvalido(ValueError):
    """El archivo no se puede leer como listado de estudiantes."""


@dataclass(frozen=True)
class FilaListado:
    fila: int  # número de fila en Excel, para mostrarlo en la vista previa
    rut: str  # normalizado
    apellidos: str
    nombres: str


@dataclass(frozen=True)
class FilaConError:
    fila: int
    rut: str  # tal como venía en el archivo
    apellidos: str
    nombres: str
    motivo: str


@dataclass(frozen=True)
class Listado:
    archivo: str
    hoja: str
    validas: list[FilaListado]
    con_error: list[FilaConError]


def _normalizar_encabezado(valor: object) -> str:
    texto = unicodedata.normalize("NFD", str(valor or "")).casefold()
    texto = "".join(c for c in texto if unicodedata.category(c) != "Mn")
    return " ".join(texto.split())


def _texto(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return " ".join(str(valor).split())


def _buscar_columnas(filas: list[tuple]) -> tuple[int, dict[str, int]] | None:
    """Índice de la fila de encabezados y posición de cada columna, si están todas."""
    for i, fila in enumerate(filas[:FILAS_A_REVISAR]):
        posiciones: dict[str, int] = {}
        for j, celda in enumerate(fila):
            posiciones.setdefault(_normalizar_encabezado(celda), j)
        rut = next((posiciones[c] for c in _COLUMNAS_RUT if c in posiciones), None)
        if rut is not None and "apellidos" in posiciones and "nombres" in posiciones:
            return i, {
                "rut": rut,
                "apellidos": posiciones["apellidos"],
                "nombres": posiciones["nombres"],
            }
    return None


def leer_listado(ruta: str | Path) -> Listado:
    ruta = Path(ruta)
    if ruta.suffix.lower() == ".xls":
        raise ListadoInvalido(
            "El archivo está en el formato antiguo de Excel (.xls). Ábrelo en Excel y "
            "guárdalo como .xlsx."
        )
    try:
        libro = load_workbook(ruta, read_only=True, data_only=True)
    except FileNotFoundError as error:
        raise ListadoInvalido(f"No se encontró el archivo {ruta.name}") from error
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError) as error:
        raise ListadoInvalido(f"{ruta.name} no es un archivo de Excel (.xlsx) válido") from error

    try:
        for hoja in libro.worksheets:
            filas = list(hoja.iter_rows(values_only=True))
            encontrado = _buscar_columnas(filas)
            if encontrado is not None:
                fila_encabezado, columnas = encontrado
                return _leer_filas(ruta.name, hoja.title, filas, fila_encabezado, columnas)
    finally:
        libro.close()

    raise ListadoInvalido(
        f"No se encontraron las columnas Apellidos, Nombres y RUT (o «Nombre de usuario») "
        f"en {ruta.name}"
    )


def _leer_filas(
    archivo: str, hoja: str, filas: list[tuple], fila_encabezado: int, columnas: dict[str, int]
) -> Listado:
    def celda(fila: tuple, nombre: str) -> object:
        j = columnas[nombre]
        return fila[j] if j < len(fila) else None

    candidatas: list[tuple[int, object, str, str]] = []
    for i, fila in enumerate(filas[fila_encabezado + 1 :], start=fila_encabezado + 2):
        rut, apellidos, nombres = (
            celda(fila, "rut"),
            celda(fila, "apellidos"),
            celda(fila, "nombres"),
        )
        apellidos, nombres = _texto(apellidos), _texto(nombres)
        if not _texto(rut) and not apellidos and not nombres:
            continue  # fila vacía
        candidatas.append((i, rut, apellidos, nombres))

    validas: list[FilaListado] = []
    con_error: list[FilaConError] = []
    normalizados: dict[int, str] = {}
    for i, rut, apellidos, nombres in candidatas:
        motivo = None
        try:
            normalizados[i] = normalizar(rut)
        except (RutInvalido, TypeError) as error:
            motivo = str(error) if isinstance(error, RutInvalido) else "RUT ilegible"
        if motivo is None and not apellidos:
            motivo = "Faltan los apellidos"
        if motivo is None and not nombres:
            motivo = "Faltan los nombres"
        if motivo is not None:
            con_error.append(FilaConError(i, _texto(rut), apellidos, nombres, motivo))

    # Un RUT repetido no se importa en ninguna de sus filas: no se sabe cuál es la correcta.
    conteo: dict[str, list[int]] = {}
    for i, rut in normalizados.items():
        conteo.setdefault(rut, []).append(i)
    errores = {f.fila for f in con_error}
    for i, rut, apellidos, nombres in candidatas:
        if i in errores:
            continue
        rut_normalizado = normalizados[i]
        repetidas = conteo[rut_normalizado]
        if len(repetidas) > 1:
            otras = ", ".join(str(f) for f in repetidas if f != i)
            con_error.append(
                FilaConError(
                    i, _texto(rut), apellidos, nombres,
                    f"RUT {formatear(rut_normalizado)} repetido (también en la fila {otras})",
                )
            )  # fmt: skip
        else:
            validas.append(FilaListado(i, rut_normalizado, apellidos, nombres))

    con_error.sort(key=lambda f: f.fila)
    return Listado(archivo, hoja, validas, con_error)
