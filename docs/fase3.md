# Plan de la fase 3

Publicar notas a los estudiantes y guardar el Excel completo de un curso. Complementa a `docs/design.md`; donde difieran, manda este documento.

## Decisiones de la fase 3

- **No hay exportación a un sistema de la universidad.** Las notas se entregan como anuncio en el aula virtual (Chamilo), pegando una tabla HTML que el portal convierte en tabla. La fila «Exportar» del diseño se reemplaza por esta publicación.
- **Se publica lo que se elija, columna por columna.** En el árbol del esquema se marcan las columnas: cualquier nota (Solemne 1), cualquier resultado (Solemnes, Proyecto) y, fuera del árbol, NP, Eximido, Nota requerida y Nota final. Ejemplos: solo la Solemne 1; la Solemne 2 con el resultado de Solemnes; la NP con la nota requerida.
- **Anónimo y desordenado:** RUT completo (12.345.678-5) y las columnas elegidas, sin nombres ni correos, en un orden al azar con `random.SystemRandom`, distinto en cada publicación. Solo estudiantes activos.
- **Títulos:** los resultados se llaman «Nota final Solemne», «Nota final Laboratorio»…, para no confundirlos con sus notas (Solemne 1, Solemne 2).
- **Eximidos:** «Publicar a» permite elegir todos los estudiantes, todos menos los eximidos (por ejemplo, para la nota requerida en el examen) o solo los eximidos (el subtítulo dice «Estudiantes eximidos»). Solo se puede elegir si el curso tiene regla de eximición.
- **Valores:**
  - Por indicación de la universidad, con coma:
    - **Notas ingresadas con dos decimales**, tal como se ingresaron (5,56 → «5,56»; 6 → «6,00»).
    - **Promedios con un decimal:** Solemnes, Laboratorio, Proyecto, NP, nota final y nota requerida. El **examen** es una nota ingresada: va con dos decimales (4,98), aunque en la nota final cuente redondeado (5,0).
    - Un resultado que el esquema no redondea (Entregas 5,99) va con sus dos decimales, para no publicar un valor distinto del real.
    - El cálculo no cambia: sigue usando cada nota a 1 decimal.
  - Nota vacía: celda vacía.
  - Resultado calculado con notas faltantes (cuentan como 1,0): por defecto, celda vacía, para no publicar un valor provisorio; una casilla permite publicarlo igual. La vista previa marca esas celdas.
  - Requerida: la nota, «Imposible» o, para los eximidos, «Eximido».
  - Eximido: «Sí» o «No».
- **Chamilo:** «Copiar para Chamilo» deja la tabla en el portapapeles de dos formas: como tabla (para pegarla directo en el editor del anuncio) y como código HTML (para pegarla en el modo «Código fuente»). El HTML lleva los estilos en cada etiqueta (`style="…"`), porque el editor de Chamilo quita los bloques `<style>`. Incluye el título del curso, las evaluaciones y la fecha.
- **También se puede guardar** como HTML, PDF, Excel o CSV.
- **Registro:** cada publicación (copiar o guardar) queda en la tabla `publicacion` con fecha, columnas y formato. La pestaña muestra el historial, para saber qué notas ya se entregaron.
- **Excel del curso:** un Excel con todas las pestañas (Estudiantes, Grupos, Notas, Resumen), como la planilla actual, incluidos los retirados marcados como tales (es un respaldo para el profesor, no se publica). Se ofrece al eliminar un curso y desde el menú Curso.
- **Sin pandas:** el HTML, el Excel (openpyxl) y el CSV se generan directamente; el PDF, con el mismo dibujo que el listado de grupos. `pandas` sale de las dependencias si nada más la usa, para achicar el ejecutable.

## Pantalla Publicar

- A la izquierda, el árbol del esquema con casillas, y debajo NP, Eximido, Requerida y Nota final.
- A la derecha, la vista previa exacta de lo que verán los estudiantes, con «Desordenar de nuevo».
- Abajo: «Copiar para Chamilo», «Guardar…» (HTML, PDF, Excel o CSV) y el historial de publicaciones del curso.

## Módulos nuevos

```
src/pynotas/
  servicios/publicacion.py    # columnas elegibles, tabla anónima desordenada, registro
  exportacion/publicacion.py  # HTML para Chamilo, PDF, Excel y CSV
  exportacion/excel_curso.py  # Excel del curso con todas las pestañas
  ui/pestana_publicar.py
```

## Orden de implementación

| Paso | Qué | Pruebas |
| --- | --- | --- |
| 1 | Servicio de publicación: columnas elegibles, valores, desorden, solo activos | pytest |
| 2 | Salidas: HTML para Chamilo (estilos en línea), PDF, Excel y CSV | pytest |
| 3 | Pestaña Publicar: árbol con casillas, vista previa, copiar y guardar | pytest-qt |
| 4 | Registro e historial de publicaciones | pytest + pytest-qt |
| 5 | Excel del curso con todas las pestañas; ofrecerlo al eliminar el curso | pytest + pytest-qt |
| ✔ | Publicar una evaluación real en Chamilo y revisar cómo se ve (hecho: se ve bien) | a mano |
