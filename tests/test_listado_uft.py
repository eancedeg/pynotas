"""Pruebas de la lectura del listado UFT con archivos inventados (RUT ficticios).

Los archivos imitan el formato real: hoja «Worksheet», encabezados en la fila 1,
RUT en «Nombre de usuario» como entero o como texto si termina en K.
"""

import pytest
from openpyxl import Workbook

from pynotas.importacion.listado_uft import ListadoInvalido, leer_listado

ENCABEZADOS_REALES = (
    "id",
    "Apellidos",
    "Nombres",
    "Nombre de usuario",
    "Correo electrónico",
    "Teléfono",
    "Código oficial",
    "activo",
)


def fila_real(rut, apellidos="Apellido Ficticio", nombres="Nombre Ficticio", id_=900001):
    return (id_, apellidos, nombres, rut, "ficticio@correo.invalid", None, None, 1)


def crear_listado(ruta, filas, encabezados=ENCABEZADOS_REALES, hoja="Worksheet", antes=()):
    libro = Workbook()
    hoja_activa = libro.active
    hoja_activa.title = hoja
    for fila in antes:
        hoja_activa.append(fila)
    hoja_activa.append(encabezados)
    for fila in filas:
        hoja_activa.append(fila)
    libro.save(ruta)
    return ruta


@pytest.fixture
def ruta(tmp_path):
    return tmp_path / "Lista-de-estudiantes.xlsx"


class TestFormatoReal:
    def test_lee_rut_entero_y_texto_con_k(self, ruta):
        crear_listado(
            ruta,
            [
                fila_real(123456785, "Soto Pérez", "Ana María"),
                fila_real("10000013K", "Muñoz Rojas", "Luis"),
                fila_real(111111111, "Ávila", "Camila"),
            ],
        )
        listado = leer_listado(ruta)
        assert listado.hoja == "Worksheet"
        assert listado.con_error == []
        assert [(f.fila, f.rut, f.apellidos, f.nombres) for f in listado.validas] == [
            (2, "123456785", "Soto Pérez", "Ana María"),
            (3, "10000013K", "Muñoz Rojas", "Luis"),
            (4, "111111111", "Ávila", "Camila"),
        ]

    def test_ignora_las_demas_columnas(self, ruta):
        crear_listado(ruta, [(1, "A", "B", 123456785, None, "no es teléfono", "x", 0)])
        listado = leer_listado(ruta)
        assert len(listado.validas) == 1  # «activo» = 0 no importa

    def test_rut_que_excel_guardo_como_decimal(self, ruta):
        crear_listado(ruta, [fila_real(123456785.0)])
        assert leer_listado(ruta).validas[0].rut == "123456785"

    def test_limpia_espacios(self, ruta):
        crear_listado(ruta, [fila_real(" 12.345.678-5 ", "  Soto   Pérez ", " Ana ")])
        fila = leer_listado(ruta).validas[0]
        assert (fila.rut, fila.apellidos, fila.nombres) == ("123456785", "Soto Pérez", "Ana")

    def test_salta_filas_vacias(self, ruta):
        crear_listado(ruta, [fila_real(123456785), (None,) * 8, fila_real(111111111)])
        listado = leer_listado(ruta)
        assert [f.fila for f in listado.validas] == [2, 4]
        assert listado.con_error == []


class TestEncabezados:
    def test_columnas_en_otro_orden(self, ruta):
        crear_listado(
            ruta,
            [(123456785, "Ana", "Soto")],
            encabezados=("Nombre de usuario", "Nombres", "Apellidos"),
        )
        fila = leer_listado(ruta).validas[0]
        assert (fila.apellidos, fila.nombres) == ("Soto", "Ana")

    def test_sin_importar_mayusculas_ni_tildes(self, ruta):
        crear_listado(
            ruta,
            [("Soto", "Ana", 123456785)],
            encabezados=(" APELLIDOS", "nombres ", "Nombre  de Usuario"),
        )
        assert len(leer_listado(ruta).validas) == 1

    def test_columna_rut_tiene_preferencia(self, ruta):
        crear_listado(
            ruta,
            [("Soto", "Ana", "ana.soto", "12.345.678-5")],
            encabezados=("Apellidos", "Nombres", "Nombre de usuario", "RUT"),
        )
        assert leer_listado(ruta).validas[0].rut == "123456785"

    def test_encabezados_mas_abajo(self, ruta):
        crear_listado(
            ruta,
            [fila_real(123456785)],
            antes=[("Listado de estudiantes",), ("NRC 1001",), ()],
        )
        listado = leer_listado(ruta)
        assert [f.fila for f in listado.validas] == [5]

    def test_en_otra_hoja(self, tmp_path):
        ruta = tmp_path / "listado.xlsx"
        libro = Workbook()
        libro.active.title = "Portada"
        libro.active.append(("Universidad",))
        hoja = libro.create_sheet("Listado")
        hoja.append(ENCABEZADOS_REALES)
        hoja.append(fila_real(123456785))
        libro.save(ruta)
        listado = leer_listado(ruta)
        assert (listado.hoja, len(listado.validas)) == ("Listado", 1)

    def test_faltan_columnas(self, ruta):
        crear_listado(ruta, [("Soto", 123456785)], encabezados=("Apellidos", "Nombre de usuario"))
        with pytest.raises(ListadoInvalido, match="Apellidos, Nombres y RUT"):
            leer_listado(ruta)


class TestFilasConError:
    def test_rut_invalido(self, ruta):
        crear_listado(ruta, [fila_real(123456784, "Soto"), fila_real(111111111)])
        listado = leer_listado(ruta)
        assert [f.rut for f in listado.validas] == ["111111111"]
        (error,) = listado.con_error
        assert (error.fila, error.rut, error.apellidos) == (2, "123456784", "Soto")
        assert "dígito verificador" in error.motivo

    def test_rut_vacio(self, ruta):
        crear_listado(ruta, [fila_real(None, "Soto", "Ana")])
        assert "vacío" in leer_listado(ruta).con_error[0].motivo

    def test_faltan_apellidos_o_nombres(self, ruta):
        crear_listado(
            ruta, [fila_real(123456785, apellidos=None), fila_real(111111111, nombres="  ")]
        )
        motivos = [f.motivo for f in leer_listado(ruta).con_error]
        assert motivos == ["Faltan los apellidos", "Faltan los nombres"]

    def test_rut_repetido_no_se_importa_en_ninguna_fila(self, ruta):
        crear_listado(
            ruta,
            [
                fila_real(123456785, "Soto"),
                fila_real(111111111, "Araya"),
                fila_real("12.345.678-5", "Soto Bis"),
            ],
        )
        listado = leer_listado(ruta)
        assert [f.apellidos for f in listado.validas] == ["Araya"]
        assert [(f.fila, f.motivo) for f in listado.con_error] == [
            (2, "RUT 12.345.678-5 repetido (también en la fila 4)"),
            (4, "RUT 12.345.678-5 repetido (también en la fila 2)"),
        ]

    def test_errores_ordenados_por_fila(self, ruta):
        crear_listado(
            ruta,
            [fila_real(123456785), fila_real("abc"), fila_real(123456785), fila_real(None, "X")],
        )
        assert [f.fila for f in leer_listado(ruta).con_error] == [2, 3, 4, 5]


class TestArchivos:
    def test_no_existe(self, tmp_path):
        with pytest.raises(ListadoInvalido, match="No se encontró"):
            leer_listado(tmp_path / "no-existe.xlsx")

    def test_no_es_excel(self, tmp_path):
        ruta = tmp_path / "listado.xlsx"
        ruta.write_text("esto no es un Excel")
        with pytest.raises(ListadoInvalido, match="no es un archivo de Excel"):
            leer_listado(ruta)

    def test_formato_antiguo(self, tmp_path):
        ruta = tmp_path / "listado.xls"
        ruta.write_bytes(b"\xd0\xcf\x11\xe0")
        with pytest.raises(ListadoInvalido, match=r"\.xls"):
            leer_listado(ruta)

    def test_listado_sin_estudiantes(self, ruta):
        crear_listado(ruta, [])
        listado = leer_listado(ruta)
        assert (listado.validas, listado.con_error) == ([], [])
        assert listado.archivo == "Lista-de-estudiantes.xlsx"
