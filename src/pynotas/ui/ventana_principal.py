"""Ventana principal: barra de cursos, pestañas del curso, Guardar y carpeta de datos."""

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QAction, QCloseEvent, QKeySequence
from PyQt6.QtWidgets import (
    QLabel,
    QMainWindow,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from pynotas.config import Configuracion, ErrorAlMover, YaExisteBase
from pynotas.db.repos import cursos
from pynotas.exportacion import excel_curso
from pynotas.respaldo import CONSERVAR, RespaldoFallido, respaldar
from pynotas.servicios import cursos as servicio
from pynotas.sesion import BloqueoPerdido, CambiadaExternamente, Sesion, leer_bloqueo
from pynotas.ui import arranque
from pynotas.ui.barra_cursos import BarraCursos
from pynotas.ui.dialogos import Dialogos, Eleccion
from pynotas.ui.pestana_esquema import PestanaEsquema
from pynotas.ui.pestana_estadisticas import PestanaEstadisticas
from pynotas.ui.pestana_estudiantes import PestanaEstudiantes
from pynotas.ui.pestana_grupos import PestanaGrupos
from pynotas.ui.pestana_notas import PestanaNotas
from pynotas.ui.pestana_publicar import PestanaPublicar
from pynotas.ui.pestana_resumen import PestanaResumen


class VentanaPrincipal(QMainWindow):
    def __init__(
        self,
        config: Configuracion,
        sesion: Sesion,
        dialogos: Dialogos,
        carpeta_local: Path,
        *,
        identidad: dict | None = None,
    ):
        super().__init__()
        self.config = config
        self.sesion = sesion
        self.dialogos = dialogos
        self.carpeta_local = Path(carpeta_local)
        self._identidad = identidad or {}  # equipo/usuario: solo lo usan las pruebas

        self._crear_widgets()
        self._crear_acciones()
        self.resize(1100, 700)
        if (geometria := config.geometria) is not None:
            self.restoreGeometry(geometria)
        self.refrescar(seleccionar=config.ultimo_curso)

    # --- construcción ---

    def _crear_widgets(self) -> None:
        self.aviso_solo_lectura = QLabel()
        self.aviso_solo_lectura.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self.aviso_solo_lectura.setStyleSheet(
            "background: #fff3cd; color: #664d03; padding: 6px; border-bottom: 1px solid #ffe69c;"
        )
        self.aviso_solo_lectura.setWordWrap(True)

        self.barra = BarraCursos()
        self.barra.curso_elegido.connect(self._mostrar_curso)

        self.titulo_curso = QLabel()
        self.titulo_curso.setStyleSheet("font-size: 16px; font-weight: 600; padding: 4px 0;")
        self.pestanas = QTabWidget()
        self.pestana_esquema = PestanaEsquema(self.dialogos)
        self.pestana_esquema.modificado.connect(self.actualizar_estado)
        self.pestanas.addTab(self.pestana_esquema, "Esquema")
        self.pestana_estudiantes = PestanaEstudiantes(self.dialogos)
        self.pestana_estudiantes.modificado.connect(self.actualizar_estado)
        self.pestanas.addTab(self.pestana_estudiantes, "Estudiantes")
        self.pestana_grupos = PestanaGrupos(self.dialogos)
        self.pestana_grupos.modificado.connect(self.actualizar_estado)
        self.pestanas.addTab(self.pestana_grupos, "Grupos")
        self.pestana_notas = PestanaNotas()
        self.pestana_notas.modificado.connect(self.actualizar_estado)
        self.pestanas.addTab(self.pestana_notas, "Notas")
        self.pestana_resumen = PestanaResumen()
        self.pestanas.addTab(self.pestana_resumen, "Resumen")
        self.pestana_publicar = PestanaPublicar(self.dialogos)
        self.pestanas.addTab(self.pestana_publicar, "Publicar")
        self.pestana_publicar.modificado.connect(self.actualizar_estado)
        self.pestana_estadisticas = PestanaEstadisticas()
        self.pestanas.addTab(self.pestana_estadisticas, "Estadísticas")
        # Lo que cambia en una pestaña (retiros, agrupaciones del esquema) se ve en las otras.
        self.pestanas.currentChanged.connect(self._al_cambiar_pestana)
        panel_curso = QWidget()
        capa = QVBoxLayout(panel_curso)
        capa.addWidget(self.titulo_curso)
        capa.addWidget(self.pestanas)

        self.sin_cursos = QLabel("Todavía no hay cursos.\nCrea uno con Archivo → Nuevo curso…")
        self.sin_cursos.setStyleSheet("color: palette(mid); font-size: 14px;")
        self.sin_cursos.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.derecha = QStackedWidget()
        self.derecha.addWidget(self.sin_cursos)
        self.derecha.addWidget(panel_curso)

        divisor = QSplitter()
        divisor.addWidget(self.barra)
        divisor.addWidget(self.derecha)
        divisor.setStretchFactor(1, 1)

        central = QWidget()
        capa = QVBoxLayout(central)
        capa.setContentsMargins(0, 0, 0, 0)
        capa.addWidget(self.aviso_solo_lectura)
        capa.addWidget(divisor)
        self.setCentralWidget(central)

    def _crear_acciones(self) -> None:
        archivo = self.menuBar().addMenu("&Archivo")
        self.accion_nuevo = QAction("&Nuevo curso…", self)
        self.accion_nuevo.setShortcut(QKeySequence.StandardKey.New)
        self.accion_nuevo.triggered.connect(self.nuevo_curso)
        self.accion_guardar = QAction("&Guardar", self)
        self.accion_guardar.setShortcut(QKeySequence.StandardKey.Save)
        self.accion_guardar.triggered.connect(self.guardar)
        self.accion_guardar_como = QAction("Guardar una &copia…", self)
        self.accion_guardar_como.triggered.connect(self.guardar_como)
        self.accion_carpeta = QAction("Cambiar &carpeta de datos…", self)
        self.accion_carpeta.triggered.connect(self.cambiar_carpeta)
        self.accion_respaldo = QAction(self)
        self.accion_respaldo.triggered.connect(self.elegir_carpeta_respaldo)
        self._texto_respaldo()
        accion_salir = QAction("&Salir", self)
        accion_salir.setShortcut(QKeySequence.StandardKey.Quit)
        accion_salir.triggered.connect(self.close)
        for accion in (self.accion_nuevo, None, self.accion_guardar, self.accion_guardar_como,
                       None, self.accion_carpeta, self.accion_respaldo, None,
                       accion_salir):  # fmt: skip
            archivo.addSeparator() if accion is None else archivo.addAction(accion)

        menu_curso = self.menuBar().addMenu("&Curso")
        self.accion_editar = QAction("Editar &datos del curso…", self)
        self.accion_editar.setToolTip("Corregir NRC, nombre o semestre")
        self.accion_editar.triggered.connect(self.editar_curso)
        self.accion_eliminar = QAction("&Eliminar curso…", self)
        self.accion_eliminar.triggered.connect(self.eliminar_curso)
        self.accion_excel = QAction("Guardar &Excel del curso…", self)
        self.accion_excel.setToolTip("Todas las pestañas del curso en un Excel, como respaldo")
        self.accion_excel.triggered.connect(lambda: self.guardar_excel_curso())
        menu_curso.addAction(self.accion_editar)
        menu_curso.addAction(self.accion_excel)
        menu_curso.addSeparator()
        menu_curso.addAction(self.accion_eliminar)

        barra = self.addToolBar("Principal")
        barra.setObjectName("barra_principal")
        barra.setMovable(False)
        barra.addAction(self.accion_nuevo)
        barra.addAction(self.accion_guardar)

    # --- estado ---

    @property
    def con(self):
        return self.sesion.con

    def refrescar(self, seleccionar: int | None = None) -> None:
        """Vuelve a leer los cursos y actualiza título, acciones y avisos."""
        if seleccionar is None:
            seleccionar = self.barra.curso_actual()
        self.barra.cargar(cursos.listar_cursos(self.con), seleccionar)
        self.actualizar_estado()

    def actualizar_estado(self) -> None:
        """Título con *, acciones activas y aviso de solo lectura. Llamar tras cada cambio."""
        solo_lectura = self.sesion.solo_lectura
        sufijo = " (solo lectura)" if solo_lectura else ""
        self.setWindowTitle(f"{self.config.carpeta_datos}[*]{sufijo}")
        self.setWindowModified(self.sesion.hay_cambios)
        self.aviso_solo_lectura.setVisible(solo_lectura)
        if solo_lectura:
            bloqueo = leer_bloqueo(self.sesion.ruta_base)
            donde = f"en {bloqueo.descripcion()}" if bloqueo else "en otro equipo"
            self.aviso_solo_lectura.setText(
                f"Solo lectura: la base está abierta {donde}. Puedes mirar, pero no editar "
                "ni guardar."
            )
        self.accion_guardar.setEnabled(not solo_lectura)
        self.accion_nuevo.setEnabled(not solo_lectura)
        hay_curso = self.barra.curso_actual() is not None
        self.accion_eliminar.setEnabled(not solo_lectura and hay_curso)
        self.accion_editar.setEnabled(not solo_lectura and hay_curso)
        self.accion_excel.setEnabled(hay_curso)

    def _al_cambiar_pestana(self, _indice: int) -> None:
        curso_id = self.barra.curso_actual()
        if curso_id is None:
            return
        pestana = self.pestanas.currentWidget()
        if pestana is self.pestana_grupos:
            self.pestana_grupos.cargar(self.con, curso_id, self.sesion.solo_lectura)
        elif pestana is self.pestana_estadisticas:
            self.pestana_estadisticas.cargar(self.con, curso_id, self.sesion.solo_lectura)
        elif pestana is self.pestana_publicar:
            self.pestana_publicar.cargar(self.con, curso_id, self.sesion.solo_lectura)
        elif pestana is self.pestana_resumen:
            self.pestana_resumen.cargar(self.con, curso_id, self.sesion.solo_lectura)
        elif pestana is self.pestana_notas:
            self.pestana_notas.cargar(self.con, curso_id, self.sesion.solo_lectura)
        elif pestana is self.pestana_estudiantes:
            self.pestana_estudiantes.cargar(self.con, curso_id, self.sesion.solo_lectura)

    def _mostrar_curso(self, curso_id: int | None) -> None:
        if curso_id is None:
            self.pestana_esquema.limpiar()
            self.pestana_estudiantes.limpiar()
            self.pestana_grupos.limpiar()
            self.pestana_notas.limpiar()
            self.pestana_resumen.limpiar()
            self.pestana_publicar.limpiar()
            self.pestana_estadisticas.limpiar()
            self.derecha.setCurrentWidget(self.sin_cursos)
        else:
            curso = cursos.obtener_curso(self.con, curso_id)
            self.titulo_curso.setText(f"{curso.titulo} · Semestre {curso.semestre}")
            self.pestana_esquema.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_estudiantes.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_grupos.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_notas.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_resumen.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_publicar.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.pestana_estadisticas.cargar(self.con, curso_id, self.sesion.solo_lectura)
            self.derecha.setCurrentIndex(1)
        self.config.ultimo_curso = curso_id
        self.accion_eliminar.setEnabled(not self.sesion.solo_lectura and curso_id is not None)
        self.accion_editar.setEnabled(not self.sesion.solo_lectura and curso_id is not None)
        self.accion_excel.setEnabled(curso_id is not None)

    # --- guardar ---

    def guardar(self) -> bool:
        """Escribe los cambios en notas.db. Devuelve True si quedó guardado."""
        if self.sesion.solo_lectura:
            return False
        try:
            self.sesion.guardar()
        except (BloqueoPerdido, CambiadaExternamente) as error:
            motivo = (
                "Otro equipo tomó el control de la base."
                if isinstance(error, BloqueoPerdido)
                else "Otro equipo guardó cambios en la base después de que la abriste."
            )
            self.dialogos.error(
                "No se guardó",
                f"{motivo} Para no borrar sus cambios, PyNotas no escribe encima.\n\n"
                "Puedes guardar una copia de tus cambios en otro archivo.",
            )
            self.guardar_como()
            return False
        except OSError as error:
            self.dialogos.error("No se guardó", f"No se pudo escribir la base: {error}")
            return False
        finally:
            self.actualizar_estado()
        self._respaldar()
        return True

    # --- respaldo ---

    def _texto_respaldo(self) -> None:
        carpeta = self.config.carpeta_respaldo
        if carpeta is None:
            self.accion_respaldo.setText("Carpeta de &respaldo… (sin elegir: no se respalda)")
        else:
            self.accion_respaldo.setText("Carpeta de &respaldo…")
        self.accion_respaldo.setToolTip(
            f"Al Guardar se copia notas.db aquí y se conservan las últimas {CONSERVAR}"
            + (f": {carpeta}" if carpeta else "")
        )

    def elegir_carpeta_respaldo(self) -> None:
        actual = self.config.carpeta_respaldo or Path.home()
        nueva = self.dialogos.elegir_carpeta("Carpeta de respaldo", actual)
        if nueva is None:
            return
        self.config.carpeta_respaldo = Path(nueva)
        self._texto_respaldo()
        self.statusBar().showMessage(
            f"Respaldo en {nueva}: se hará cada vez que guardes (últimas {CONSERVAR} copias).",
            10000,
        )

    def _respaldar(self) -> None:
        """Después de un Guardar exitoso. Si falla, el Guardar igual cuenta: solo se avisa."""
        carpeta = self.config.carpeta_respaldo
        if carpeta is None:
            self.statusBar().showMessage(
                "Guardado. Sin respaldo: elige una carpeta en Archivo → Carpeta de respaldo…",
                10000,
            )
            return
        try:
            copia = respaldar(self.sesion.ruta_base, carpeta)
        except RespaldoFallido as error:
            self.dialogos.aviso(
                "Guardado, pero sin respaldo",
                f"Los cambios quedaron guardados en notas.db, pero no se hizo el respaldo.\n\n"
                f"{error}\n\nRevisa la carpeta en Archivo → Carpeta de respaldo…",
            )
            return
        self.statusBar().showMessage(f"Guardado · respaldo {copia.name}", 10000)

    def guardar_como(self) -> None:
        inicial = Path.home() / "notas-copia.db"
        ruta = self.dialogos.elegir_archivo_guardar_como(inicial)
        if ruta is None:
            return
        try:
            self.sesion.guardar_como(ruta)
        except OSError as error:
            self.dialogos.error("No se guardó la copia", str(error))

    def _decidir_cambios_pendientes(self, accion: str) -> bool:
        """Pregunta si guardar. Devuelve False si el usuario cancela o no se pudo guardar."""
        if not self.sesion.hay_cambios:
            return True
        eleccion = self.dialogos.guardar_antes(accion)
        if eleccion is Eleccion.GUARDAR:
            return self.guardar()
        return eleccion is Eleccion.DESCARTAR

    # --- cursos ---

    def nuevo_curso(self) -> None:
        if self.sesion.solo_lectura:
            return
        curso_id = self.dialogos.nuevo_curso(self.con)
        if curso_id is not None:
            self.refrescar(seleccionar=curso_id)

    def editar_curso(self) -> None:
        curso_id = self.barra.curso_actual()
        if curso_id is None or self.sesion.solo_lectura:
            return
        if self.dialogos.editar_curso(self.con, curso_id):
            self.refrescar(seleccionar=curso_id)

    def eliminar_curso(self) -> None:
        curso_id = self.barra.curso_actual()
        if curso_id is None or self.sesion.solo_lectura:
            return
        curso = cursos.obtener_curso(self.con, curso_id)
        resumen = cursos.resumen_para_eliminar(self.con, curso_id)
        respuesta = self.dialogos.confirmar_eliminar_curso(curso.titulo, resumen)
        if not respuesta:
            return
        if respuesta == "excel" and self.guardar_excel_curso(curso_id) is None:
            return  # sin el Excel, no se elimina
        servicio.eliminar_curso(self.con, curso_id)
        self.refrescar(seleccionar=-1)

    def guardar_excel_curso(self, curso_id: int | None = None) -> Path | None:
        """Pide dónde guardar el Excel del curso y lo escribe. Devuelve la ruta o None."""
        curso_id = curso_id if curso_id is not None else self.barra.curso_actual()
        if curso_id is None:
            return None
        inicial = Path.home() / excel_curso.nombre_sugerido(self.con, curso_id)
        ruta = self.dialogos.elegir_ruta_para_guardar(
            "Guardar Excel del curso", inicial, "Excel (*.xlsx)"
        )
        if ruta is None:
            return None
        try:
            destino = excel_curso.guardar_excel_curso(self.con, curso_id, ruta)
        except OSError as error:
            self.dialogos.error("No se guardó el Excel", str(error))
            return None
        self.statusBar().showMessage(f"Excel del curso guardado en {destino}", 10000)
        return destino

    # --- carpeta de datos ---

    def cambiar_carpeta(self) -> None:
        if not self._decidir_cambios_pendientes("cambiar de carpeta"):
            return
        nueva = self.dialogos.elegir_carpeta("Nueva carpeta de datos", self.config.carpeta_datos)
        if nueva is None:
            return

        self.sesion.cerrar(descartar=True)
        try:
            self.config.cambiar_carpeta(nueva)
        except YaExisteBase:
            if self.dialogos.usar_base_existente(nueva):
                self.config.cambiar_carpeta(nueva, usar_existente=True)
        except ErrorAlMover as error:
            self.dialogos.error("No se cambió la carpeta", str(error))

        sesion = arranque.iniciar(self.config, self.carpeta_local, self.dialogos, **self._identidad)
        if sesion is None:
            self.sesion = None
            self.close()
            return
        self.sesion = sesion
        self.refrescar(seleccionar=self.config.ultimo_curso)

    # --- cerrar ---

    def closeEvent(self, evento: QCloseEvent) -> None:
        if self.sesion is None:
            evento.accept()
            return
        if not self._decidir_cambios_pendientes("salir"):
            evento.ignore()
            return
        self.config.geometria = self.saveGeometry()
        self.config.ultimo_curso = self.barra.curso_actual()
        self.sesion.cerrar(descartar=True)
        self.sesion = None
        evento.accept()
