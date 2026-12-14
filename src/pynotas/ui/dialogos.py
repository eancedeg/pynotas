"""Preguntas y avisos al usuario.

La ventana y el arranque no llaman a QMessageBox directamente: piden todo a
un objeto ``Dialogos``. ``DialogosQt`` muestra los diálogos reales; las
pruebas usan uno falso con respuestas fijas.
"""

import sqlite3
from enum import Enum, auto
from pathlib import Path
from typing import Protocol

from PyQt6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QWidget,
)

from pynotas.db.repos.cursos import ResumenCurso
from pynotas.sesion import InfoBloqueo

Boton = QMessageBox.StandardButton
Rol = QMessageBox.ButtonRole


class Eleccion(Enum):
    CREAR = auto()
    BUSCAR = auto()
    SALIR = auto()
    SOLO_LECTURA = auto()
    TOMAR_CONTROL = auto()
    CANCELAR = auto()
    RECUPERAR = auto()
    DESCARTAR = auto()
    GUARDAR = auto()


class Dialogos(Protocol):
    def carpeta_ausente(self, carpeta: Path) -> Eleccion: ...  # BUSCAR o SALIR
    def sin_base(self, carpeta: Path) -> Eleccion: ...  # CREAR, BUSCAR o SALIR
    def elegir_carpeta(self, titulo: str, inicial: Path) -> Path | None: ...
    def usar_base_existente(self, carpeta: Path) -> bool: ...
    def bloqueada(
        self, bloqueo: InfoBloqueo
    ) -> Eleccion: ...  # SOLO_LECTURA, TOMAR_CONTROL, CANCELAR
    def recuperar_cambios(self) -> Eleccion: ...  # RECUPERAR, DESCARTAR o CANCELAR
    def guardar_antes(self, accion: str) -> Eleccion: ...  # GUARDAR, DESCARTAR o CANCELAR
    def confirmar_eliminar_curso(
        self, titulo: str, resumen: ResumenCurso
    ) -> str | None: ...  # «excel» (guardarlo antes), «eliminar» o None
    def nuevo_curso(self, con: sqlite3.Connection) -> int | None: ...  # id del curso creado
    def reemplazar_listado(self, con: sqlite3.Connection, curso_id: int) -> bool: ...
    def editar_curso(self, con: sqlite3.Connection, curso_id: int) -> bool: ...
    def elegir_archivo_guardar_como(self, inicial: Path) -> Path | None: ...
    def elegir_ruta_para_guardar(self, titulo: str, inicial: Path, filtro: str) -> Path | None: ...
    def confirmar(self, titulo: str, texto: str, boton: str) -> bool: ...
    def elegir_de_lista(self, titulo: str, etiqueta: str, opciones: list[str]) -> int | None: ...
    def pedir_texto(
        self, titulo: str, etiqueta: str, inicial: str = "", sugerencias: list[str] | None = None
    ) -> str | None: ...  # con sugerencias: lista desplegable en la que también se escribe
    def pedir_estudiante(
        self, titulo: str, rut: str | None, apellidos: str, nombres: str
    ) -> tuple[str, str, str] | None: ...  # rut=None: se pide el RUT; si no, se muestra fijo
    def pedir_numero(
        self, titulo: str, etiqueta: str, inicial: int, minimo: int, maximo: int
    ) -> int | None: ...
    def pedir_estructura_grupos(
        self, estudiantes: int, sugerir
    ) -> list[tuple[int, int]] | None: ...  # sugerir(mínimo, máximo) → bloques o None
    def ver_listado_grupos(self, listado, nombre_sugerido: str) -> None: ...
    def aviso(self, titulo: str, texto: str) -> None: ...
    def error(self, titulo: str, texto: str) -> None: ...


def _plural(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n == 1 else plural}"


class DialogosQt:
    """Diálogos reales de Qt."""

    def __init__(self, padre: QWidget | None = None):
        self.padre = padre

    def _preguntar(self, titulo: str, texto: str, opciones: list[tuple[str, Eleccion, Rol]],
                   icono=QMessageBox.Icon.Question, informativo: str = "") -> Eleccion:  # fmt: skip
        caja = QMessageBox(icono, titulo, texto, parent=self.padre)
        if informativo:
            caja.setInformativeText(informativo)
        botones = {}
        for etiqueta, eleccion, rol in opciones:
            botones[caja.addButton(etiqueta, rol)] = eleccion
        caja.exec()
        return botones.get(caja.clickedButton(), opciones[-1][1])

    def carpeta_ausente(self, carpeta: Path) -> Eleccion:
        return self._preguntar(
            "No se encuentra la carpeta de datos",
            f"No se encuentra la carpeta de datos:\n{carpeta}",
            [
                ("Buscar carpeta…", Eleccion.BUSCAR, Rol.AcceptRole),
                ("Salir", Eleccion.SALIR, Rol.RejectRole),
            ],
            QMessageBox.Icon.Warning,
            "Si está en Dropbox, espera a que termine de sincronizar o revisa que "
            "el disco esté conectado. PyNotas no crea una base vacía sin preguntar.",
        )

    def sin_base(self, carpeta: Path) -> Eleccion:
        return self._preguntar(
            "No hay datos de PyNotas",
            f"La carpeta de datos no tiene un archivo notas.db:\n{carpeta}",
            [
                ("Crear una base nueva aquí", Eleccion.CREAR, Rol.AcceptRole),
                ("Buscar otra carpeta…", Eleccion.BUSCAR, Rol.ActionRole),
                ("Salir", Eleccion.SALIR, Rol.RejectRole),
            ],
            informativo="Si ya usas PyNotas en otro equipo, elige «Buscar otra carpeta…» "
            "y selecciona la carpeta de Dropbox donde está notas.db.",
        )

    def elegir_carpeta(self, titulo: str, inicial: Path) -> Path | None:
        ruta = QFileDialog.getExistingDirectory(self.padre, titulo, str(inicial))
        return Path(ruta) if ruta else None

    def usar_base_existente(self, carpeta: Path) -> bool:
        return (
            self._preguntar(
                "Ya hay datos en esa carpeta",
                f"La carpeta ya tiene un archivo notas.db:\n{carpeta}",
                [
                    ("Usar esos datos", Eleccion.CREAR, Rol.AcceptRole),
                    ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
                ],
                informativo="La base que usabas hasta ahora no se borra.",
            )
            is Eleccion.CREAR
        )

    def bloqueada(self, bloqueo: InfoBloqueo) -> Eleccion:
        eleccion = self._preguntar(
            "La base está en uso",
            f"La base está abierta en {bloqueo.descripcion()}.",
            [
                ("Abrir solo lectura", Eleccion.SOLO_LECTURA, Rol.AcceptRole),
                ("Tomar el control", Eleccion.TOMAR_CONTROL, Rol.DestructiveRole),
                ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
            ],
            QMessageBox.Icon.Warning,
            "Dos equipos no pueden editar la misma base. Toma el control solo si el "
            "otro equipo se cerró mal o ya no está usando PyNotas.",
        )
        if eleccion is Eleccion.TOMAR_CONTROL:
            confirmado = self._preguntar(
                "Tomar el control",
                f"Si {bloqueo.equipo} tiene cambios sin guardar, no podrá guardarlos encima.",
                [
                    ("Tomar el control", Eleccion.TOMAR_CONTROL, Rol.DestructiveRole),
                    ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
                ],
                QMessageBox.Icon.Warning,
            )
            return confirmado
        return eleccion

    def recuperar_cambios(self) -> Eleccion:
        return self._preguntar(
            "Cambios sin guardar",
            "PyNotas se cerró sin guardar la última vez y quedaron cambios pendientes.",
            [
                ("Recuperar los cambios", Eleccion.RECUPERAR, Rol.AcceptRole),
                ("Descartarlos", Eleccion.DESCARTAR, Rol.DestructiveRole),
                ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
            ],
        )

    def guardar_antes(self, accion: str) -> Eleccion:
        return self._preguntar(
            "Cambios sin guardar",
            f"Hay cambios sin guardar. ¿Guardarlos antes de {accion}?",
            [
                ("Guardar", Eleccion.GUARDAR, Rol.AcceptRole),
                ("No guardar", Eleccion.DESCARTAR, Rol.DestructiveRole),
                ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
            ],
        )

    def confirmar_eliminar_curso(self, titulo: str, resumen: ResumenCurso) -> str | None:
        eleccion = self._preguntar(
            "Eliminar curso",
            f"¿Eliminar el curso {titulo}?",
            [
                ("Guardar Excel y eliminar…", Eleccion.GUARDAR, Rol.AcceptRole),
                ("Eliminar sin Excel", Eleccion.DESCARTAR, Rol.DestructiveRole),
                ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
            ],
            QMessageBox.Icon.Warning,
            f"Se borrarán {_plural(resumen.estudiantes, 'estudiante', 'estudiantes')} y "
            f"{_plural(resumen.notas, 'nota', 'notas')}, con sus grupos y su esquema. "
            "Los demás cursos no se tocan.\n\n"
            "Antes puedes guardar un Excel con todas sus pestañas, como respaldo.",
        )
        return {Eleccion.GUARDAR: "excel", Eleccion.DESCARTAR: "eliminar"}.get(eleccion)

    def editar_curso(self, con: sqlite3.Connection, curso_id: int) -> bool:
        from pynotas.ui.dialogo_nuevo_curso import DialogoDatosCurso

        dialogo = DialogoDatosCurso(con, curso_id, self.padre)
        dialogo.exec()
        return dialogo.cambiado

    def reemplazar_listado(self, con: sqlite3.Connection, curso_id: int) -> bool:
        from pynotas.ui.dialogo_reemplazar_listado import DialogoReemplazarListado

        dialogo = DialogoReemplazarListado(con, curso_id, self.padre)
        dialogo.exec()
        return dialogo.reemplazados

    def nuevo_curso(self, con: sqlite3.Connection) -> int | None:
        from pynotas.ui.dialogo_nuevo_curso import DialogoNuevoCurso

        dialogo = DialogoNuevoCurso(con, self.padre)
        return dialogo.curso_id if dialogo.exec() == DialogoNuevoCurso.DialogCode.Accepted else None

    def elegir_ruta_para_guardar(self, titulo: str, inicial: Path, filtro: str) -> Path | None:
        ruta, _ = QFileDialog.getSaveFileName(self.padre, titulo, str(inicial), filtro)
        return Path(ruta) if ruta else None

    def elegir_archivo_guardar_como(self, inicial: Path) -> Path | None:
        ruta, _ = QFileDialog.getSaveFileName(
            self.padre, "Guardar una copia", str(inicial), "Base de PyNotas (*.db)"
        )
        return Path(ruta) if ruta else None

    def confirmar(self, titulo: str, texto: str, boton: str) -> bool:
        return (
            self._preguntar(
                titulo,
                texto,
                [
                    (boton, Eleccion.GUARDAR, Rol.DestructiveRole),
                    ("Cancelar", Eleccion.CANCELAR, Rol.RejectRole),
                ],
                QMessageBox.Icon.Warning,
            )
            is Eleccion.GUARDAR
        )

    def elegir_de_lista(self, titulo: str, etiqueta: str, opciones: list[str]) -> int | None:
        elegido, ok = QInputDialog.getItem(self.padre, titulo, etiqueta, opciones, 0, False)
        return opciones.index(elegido) if ok and elegido in opciones else None

    def pedir_texto(
        self, titulo: str, etiqueta: str, inicial: str = "", sugerencias: list[str] | None = None
    ) -> str | None:
        if sugerencias:
            opciones = list(sugerencias)
            if inicial and inicial not in opciones:
                opciones.insert(0, inicial)
            actual = opciones.index(inicial) if inicial in opciones else 0
            texto, ok = QInputDialog.getItem(self.padre, titulo, etiqueta, opciones, actual, True)
        else:
            texto, ok = QInputDialog.getText(
                self.padre, titulo, etiqueta, QLineEdit.EchoMode.Normal, inicial
            )
        return texto.strip() if ok and texto.strip() else None

    def pedir_estudiante(
        self, titulo: str, rut: str | None, apellidos: str, nombres: str
    ) -> tuple[str, str, str] | None:
        dialogo = QDialog(self.padre)
        dialogo.setWindowTitle(titulo)
        formulario = QFormLayout(dialogo)
        campo_rut = QLineEdit()
        campo_rut.setPlaceholderText("12.345.678-5")
        campo_apellidos = QLineEdit(apellidos)
        campo_nombres = QLineEdit(nombres)
        formulario.addRow("RUT:", campo_rut if rut is None else QLabel(rut))
        formulario.addRow("Apellidos:", campo_apellidos)
        formulario.addRow("Nombres:", campo_nombres)
        botones = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        botones.accepted.connect(dialogo.accept)
        botones.rejected.connect(dialogo.reject)
        formulario.addRow(botones)
        if dialogo.exec() != QDialog.DialogCode.Accepted:
            return None
        return (
            rut if rut is not None else campo_rut.text(),
            campo_apellidos.text(),
            campo_nombres.text(),
        )

    def pedir_numero(
        self, titulo: str, etiqueta: str, inicial: int, minimo: int, maximo: int
    ) -> int | None:
        valor, ok = QInputDialog.getInt(self.padre, titulo, etiqueta, inicial, minimo, maximo)
        return valor if ok else None

    def pedir_estructura_grupos(self, estudiantes: int, sugerir) -> list[tuple[int, int]] | None:
        from pynotas.ui.dialogos_grupos import DialogoCrearGrupos

        dialogo = DialogoCrearGrupos(estudiantes, sugerir, self.padre)
        return dialogo.bloques() if dialogo.exec() == QDialog.DialogCode.Accepted else None

    def ver_listado_grupos(self, listado, nombre_sugerido: str) -> None:
        from pynotas.ui.dialogos_grupos import DialogoListadoGrupos

        DialogoListadoGrupos(listado, nombre_sugerido, self.padre).exec()

    def aviso(self, titulo: str, texto: str) -> None:
        QMessageBox.information(self.padre, titulo, texto)

    def error(self, titulo: str, texto: str) -> None:
        QMessageBox.warning(self.padre, titulo, texto)
