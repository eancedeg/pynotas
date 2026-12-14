"""Diálogos falsos para las pruebas de la interfaz."""

from pynotas.ui.dialogos import Eleccion


class DialogosFalsos:
    """Responde con lo que se le indique y anota cada pregunta."""

    def __init__(self, **respuestas):
        self.respuestas = respuestas
        self.llamadas: list[str] = []

    def _responder(self, nombre, por_defecto=None):
        self.llamadas.append(nombre)
        valor = self.respuestas.get(nombre, por_defecto)
        if isinstance(valor, list):  # varias respuestas seguidas
            return valor.pop(0)
        return valor

    def carpeta_ausente(self, carpeta):
        return self._responder("carpeta_ausente", Eleccion.SALIR)

    def sin_base(self, carpeta):
        return self._responder("sin_base", Eleccion.SALIR)

    def elegir_carpeta(self, titulo, inicial):
        return self._responder("elegir_carpeta")

    def usar_base_existente(self, carpeta):
        return self._responder("usar_base_existente", False)

    def bloqueada(self, bloqueo):
        self.bloqueo_visto = bloqueo
        return self._responder("bloqueada", Eleccion.CANCELAR)

    def recuperar_cambios(self):
        return self._responder("recuperar_cambios", Eleccion.CANCELAR)

    def guardar_antes(self, accion):
        return self._responder("guardar_antes", Eleccion.CANCELAR)

    def confirmar_eliminar_curso(self, titulo, resumen):
        self.resumen_visto = resumen
        return self._responder("confirmar_eliminar_curso", False)

    def nuevo_curso(self, con):
        crear = self._responder("nuevo_curso")
        return None if crear is None else crear(con)

    def elegir_ruta_para_guardar(self, titulo, inicial, filtro):
        self.ruta_inicial, self.filtro_visto = inicial, filtro
        return self._responder("elegir_ruta_para_guardar")

    def elegir_archivo_guardar_como(self, inicial):
        return self._responder("elegir_archivo_guardar_como")

    def confirmar(self, titulo, texto, boton):
        self.ultimo_texto = texto
        return self._responder("confirmar", True)

    def elegir_de_lista(self, titulo, etiqueta, opciones):
        self.opciones_vistas = opciones
        return self._responder("elegir_de_lista")

    def pedir_texto(self, titulo, etiqueta, inicial="", sugerencias=None):
        self.texto_inicial, self.sugerencias = inicial, sugerencias
        return self._responder("pedir_texto")

    def pedir_estudiante(self, titulo, rut, apellidos, nombres):
        self.estudiante_visto = (rut, apellidos, nombres)
        return self._responder("pedir_estudiante")

    def pedir_numero(self, titulo, etiqueta, inicial, minimo, maximo):
        self.numero_inicial = inicial
        return self._responder("pedir_numero")

    def pedir_estructura_grupos(self, estudiantes, sugerir):
        self.estudiantes_vistos = estudiantes
        self.sugerencia_vista = sugerir(4, 5)
        return self._responder("pedir_estructura_grupos")

    def ver_listado_grupos(self, listado, nombre_sugerido):
        self.listado_visto, self.nombre_listado = listado, nombre_sugerido
        self._responder("ver_listado_grupos")

    def editar_curso(self, con, curso_id):
        accion = self._responder("editar_curso")
        return bool(accion and accion(con, curso_id))

    def reemplazar_listado(self, con, curso_id):
        accion = self._responder("reemplazar_listado")
        return bool(accion and accion(con, curso_id))

    def aviso(self, titulo, texto):
        self.llamadas.append("aviso")
        self.ultimo_texto = texto

    def error(self, titulo, texto):
        self.llamadas.append("error")
        self.ultimo_texto = texto
