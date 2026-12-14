# Plan de la fase 4

Estadísticas del curso: aprobación, distribución y comparación de evaluaciones. Complementa a `docs/design.md`; donde difieran, manda este documento.

## Decisiones de la fase 4

- **Pestaña Estadísticas**, después de Publicar. Es solo de lectura: no escribe en la base.
- **Solo estudiantes activos**, como todo lo que se entrega (`estudiantes_activos`). Los retirados no cuentan.
- **Se elige qué mirar en un árbol**, igual que en Publicar: cualquier nota (Solemne 1), cualquier resultado (Nota final Solemne) y, fuera del árbol, NP y Nota final. Se elige una a la vez; los títulos son los mismos que en Publicar.
- **Qué se cuenta:**
  - Cada nota, redondeada a 1 decimal, como se usa en el cálculo; se compara con la nota de aprobación del curso.
  - Una nota vacía **no es un reprobado**: va aparte, como «Sin nota», y no entra en los porcentajes ni en el promedio. Los porcentajes de aprobados y reprobados son sobre los que tienen nota; la cantidad sin nota se muestra al lado.
  - Un resultado con notas faltantes (que hoy cuentan como 1,0) se cuenta aparte, como «Incompleto», por la misma razón. Una casilla permite contarlo igual, con su valor provisorio, como en Publicar.
  - En una evaluación grupal se cuenta a cada estudiante (con la nota de su grupo o su excepción); «sin grupo» cuenta como sin nota.
  - El examen de un eximido no se considera.
- **Aritmética exacta:** promedio, mediana y desviación estándar se calculan con `Decimal` y se muestran con coma; nunca `float`, ni en los gráficos (QtCharts recibe los valores ya calculados).
- **Gráficos con QtCharts** (paquete `PyQt6-Charts`, de la misma versión que PyQt6): se integran en la interfaz y no agregan matplotlib, que engordaría el ejecutable. Si `PyQt6-Charts` diera problemas con PyInstaller, el plan B es dibujar los mismos gráficos con QPainter, como el PDF.
- **Colores:** los mismos de la aplicación: aprobado verde `#a8dcb0`, reprobado rojo `#f4a6a6`, incompleto ámbar `#ffe69c`, sin nota gris.

## Puntos extra (antes del paso 2)

En Química, las décimas que los estudiantes acumulan por participar (0,0 a 0,8) se suman a la nota final de Solemnes (profesor) o de Laboratorio (ayudante). Se resuelven en el esquema, con una regla como la recuperativa:

- Se agrega una nota a la rama (por ejemplo, «Puntos extra» dentro de Solemnes) y en la pestaña Esquema se marca «Son puntos extra», con su máximo (0,8 por defecto).
- No se promedia: se suma al resultado de la rama **antes de redondearlo**, con **tope 7,0**, como la planilla: REDONDEAR(PROMEDIO(…) + puntos; 1). Con recuperativa, la suma va después del reemplazo.
- Vacía vale 0 y no es una nota faltante. Se ingresa de 0,0 al máximo (también al pegar).
- Solo dentro de un promedio simple; una nota no puede ser recuperativa y puntos extra a la vez.
- Se ve y se publica con un decimal y sin colores de aprobación; las estadísticas no la cuentan como nota.
- Esquema de la base 4: la tabla `regla` acepta el tipo `puntos_extra`.

## Pantalla Estadísticas

- A la izquierda, el árbol con las evaluaciones (como en Publicar, sin casillas: se selecciona una).
- A la derecha, para la evaluación elegida:
  - **Aprobación:** aprobados y reprobados, con cantidad y porcentaje, en un gráfico de torta; al lado, cuántos están sin nota o incompletos.
  - **Indicadores:** promedio, mediana, nota mínima y máxima, desviación estándar y cantidad de notas.
  - **Distribución:** histograma por tramos 1,0–1,9 · 2,0–2,9 · 3,0–3,9 · 4,0–4,9 · 5,0–5,9 · 6,0–7,0, con las barras bajo la nota de aprobación en rojo y el resto en verde.
- Debajo, en pestañas o secciones:
  - **Comparación:** una tabla con una fila por evaluación y resultado (Solemne 1, Solemne 2, Nota final Solemne…): cantidad de notas, promedio, % de aprobación, mínima y máxima. Sirve para ver, por ejemplo, si la Solemne 2 fue más difícil que la 1.
  - **Examen:** cuántos se eximen, cuántos rinden examen, cuántos aprueban sin examen y cuántos necesitan una nota «Imposible» (si el curso tiene reglas de examen).
  - **Por grupo:** promedio de cada grupo en las evaluaciones grupales (proyecto).
- «Copiar tabla» copia la comparación para pegarla en una planilla o un informe.

## Módulos nuevos

```
src/pynotas/
  dominio/estadisticas.py     # promedio, mediana, desviación, tramos: Decimal puro, sin base ni Qt
  servicios/estadisticas.py   # valores por columna (solo activos), comparación, examen, grupos
  ui/pestana_estadisticas.py  # árbol, indicadores y gráficos (QtCharts)
```

## Orden de implementación

| Paso | Qué | Pruebas |
| --- | --- | --- |
| 1 | Cálculos en `Decimal`: promedio, mediana, desviación, tramos, aprobación | pytest |
| 2 | Servicio: valores por columna (sin nota, incompletos, eximidos), comparación, examen y grupos | pytest |
| 3 | Agregar `PyQt6-Charts` y comprobar que entra al ejecutable de PyInstaller (hecho en Linux: PyInstaller lo incluye solo, sin bibliotecas faltantes; agrega unos 3,4 MB; Windows queda por probar con el instalador) | a mano |
| 4 | Pestaña Estadísticas: árbol, indicadores, torta e histograma (barras apiladas: verde aprueba, rojo reprueba dentro de cada tramo; la columna elegida se recuerda por curso) | pytest-qt ✔ |
| 5 | Comparación de evaluaciones, examen y grupos; «Copiar tabla» (copia la tabla visible, con tabuladores y en HTML; un clic en la comparación elige esa evaluación) | pytest-qt ✔ |
| ✔ | Revisar las estadísticas de un curso real contra la planilla | a mano |
