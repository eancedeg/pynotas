# Plan de la fase 2

Motor de cálculo, grupos, ingreso de notas, pestaña Resumen (NP, eximición, nota requerida y nota final) y respaldo automático. Complementa a `docs/design.md`; donde difieran, manda este documento.

## Decisiones de la fase 2

- **Nota faltante = 1,0.** Toda nota que no se ha ingresado se calcula como 1,0. La interfaz la muestra vacía y marca, en cada promedio y en el Resumen, qué notas faltan (por ejemplo «faltan: Solemne 2»), para distinguir un 1,0 puesto de uno supuesto.
- **Excepciones a esa regla:**
  - Una **recuperativa** vacía significa «no la rindió»: no reemplaza nada.
  - El **examen** de un estudiante eximido no se considera: su nota final es la NP.
- **Estudiante sin grupo** en una evaluación grupal: se calcula con 1,0 y se marca «sin grupo» hasta que tenga grupo o una nota individual (excepción).
- **Recuperativa:** siempre reemplaza a la nota más baja del nodo, aunque sea todavía más baja (en Solemnes y en el Laboratorio de Química).
- **Nota requerida en el examen:** la nota mínima, con 1 decimal, con la que la nota final redondeada llega a la nota de aprobación (4,0). Se calcula desde los pesos del árbol, no con una fórmula escrita para cada curso. Si supera 7,0 se muestra «Imposible»; si cualquier nota basta, se muestra 1,0. No se calcula a los eximidos. Corrige a la planilla, que muestra el valor exacto (3,71) aunque con 3,7 no se aprueba: hace falta 3,8.
- **Respaldo:** cada vez que se pulsa Guardar, se copia `notas.db` con fecha y hora a una carpeta de respaldo elegida en la configuración de este equipo; se conservan las 30 copias más recientes.
- **Base, versión 2:** se agrega el cupo de cada grupo (`grupo.capacidad`). Es la primera migración: una `notas.db` de la versión 1 se actualiza sola al abrirla, en una sola transacción. Una versión anterior de la aplicación ya no puede abrirla (avisa que hay que actualizarla).

## Lo que hace la planilla actual

Revisada la planilla del curso actual (34 estudiantes; solo estructura y fórmulas):

| Hoja | Cálculo |
| --- | --- |
| Solemnes | Con recuperativa: `ROUND(AVERAGE(MAX(ROUND(S1,1), ROUND(S2,1)), Recuperativa), 1)`; sin ella: `ROUND(AVERAGE(ROUND(S1,1), ROUND(S2,1)), 1)` |
| Laboratorio | `ROUND(AVERAGE(MC1, MC2), 1)` |
| Proyecto | `0,3 × (0,3 × E1 + 0,7 × E2) + 0,7 × Presentación`, redondeado en la hoja Notas. Los grupos se escriben como número en una columna. |
| Notas | NP = `ROUND((0,36 S + 0,14 L + 0,20 P) / 0,7, 1)`; eximido si NP ≥ 5 y S, L, P ≥ 4; nota requerida = `(3,95 − 0,36 S − 0,20 P − 0,14 L) / 0,3` o «Imposible»; final = NP si se exime, si no `ROUND(0,36 S + 0,20 P + 0,14 L + 0,30 × ROUND(Examen, 1), 1)` |

Diferencias que la aplicación corrige, ya decididas en el diseño: las notas ingresadas (minicontroles, recuperativa) se usan redondeadas a 1 decimal, y la nota requerida se redondea hacia arriba.

## Pruebas de regresión

Las notas de los 34 estudiantes se copian a `tests/regresion_planilla.py` como casos de prueba:

- **Sin identificar a nadie:** sin RUT ni nombres, solo «Caso 01», «Caso 02»…, en un orden al azar (no alfabético) para que el orden no delate a nadie.
- Cada caso trae sus notas ingresadas y lo que dio la planilla: Solemnes, Laboratorio, Proyecto, NP, eximición, nota requerida y nota final.
- La prueba exige que el motor dé lo mismo que la planilla, salvo en las diferencias decididas. Cada diferencia queda escrita junto al caso que la produce, con el valor de la planilla y el de la aplicación.
- Además, el caso del diseño: solemnes 4,3 y 5,6 dan 5,0.

La planilla no se carga en la aplicación y sigue fuera del repositorio (`datos/` está ignorado).

## Motor de cálculo

Python puro en `dominio/`, sin Qt ni SQLite.

- **Entrada:** el esquema, las reglas y, por estudiante, sus notas efectivas por hoja (ya resueltas: nota individual, excepción o nota de su grupo).
- **Salida, por estudiante y por nodo:** el valor calculado (`Decimal`) y la lista de notas que faltan o se supusieron (vacías, sin grupo), para mostrarlas.
- **Recorrido:** de las hojas a la raíz. Cada hoja se redondea a 1 decimal al ingresar; cada nodo combina a sus hijos (promedio simple o ponderación) y redondea su resultado según su configuración.
- **Reglas:** la recuperativa actúa al combinar su nodo. La eximición y la nota requerida se calculan sobre la nota final: la NP es la nota final sin el examen, reponderada por los pesos restantes ((0,36 S + 0,14 L + 0,20 P) / 0,70).

## Grupos

- Cada curso parte con la agrupación «Grupos», que usan todas sus evaluaciones grupales. Si el esquema usa otra agrupación, aparece un selector arriba de la pantalla.
- A la izquierda, «Sin grupo»; a la derecha, un recuadro por grupo. Se arrastran estudiantes o se usa «Mover a grupo…» con varios seleccionados.
- Crear, renombrar y eliminar grupos; al eliminar uno, sus integrantes vuelven a «Sin grupo».
- **Estructura de una vez:** «Crear grupos…» recibe bloques como «5 grupos de 5 + 4 grupos de 4» y crea los 9 grupos, cada uno con su cupo. Se pueden agregar más bloques después; el cupo de un grupo se puede cambiar.
- **Sugerir la estructura:** con el mínimo y el máximo de integrantes (por ejemplo 4 y 5), la aplicación sugiere cuántos grupos de cada tamaño formar para los estudiantes activos: la menor cantidad de grupos con todos llenos y, entre esas, la más pareja (36 en grupos de 4 y 5 → 4 grupos de 5 y 4 grupos de 4). Es un problema de optimización entera que se resuelve exacto con programación dinámica, sin librerías adicionales. Si no hay forma exacta, lo dice. La sugerencia llena las filas de «Crear grupos…» y se puede corregir.
- **Rellenar al azar:** los estudiantes arman sus grupos y se ponen a mano; luego «Rellenar al azar» reparte a los activos sin grupo en los cupos libres, siempre en el grupo con más cupos libres (empate al azar), para que queden parejos. Es una propuesta que se revisa antes de confirmar; si faltan cupos, dice cuántos quedaron fuera. Los retirados no ocupan cupo; los grupos sin cupo definido no se rellenan.
- **Cambio de grupo con notas puestas:** antes de mover a un estudiante, sus notas grupales ya calificadas se copian como excepciones individuales (origen `excepcion_grupo`), para que el cambio no altere notas ya puestas. La aplicación avisa cuántas notas conserva.
- Los retirados no aparecen para formar grupos, pero conservan el suyo.
- **Listado para publicar:** «Ver listado…» muestra a los estudiantes activos ordenados por grupo, con Apellidos, Nombres, RUT y Grupo, cada grupo de un color y la tabla con borde negro; los sin grupo van al final. Se guarda como PDF (carta, en una hoja hasta unos 42 estudiantes) o HTML con CSS. Nunca incluye retirados ni correos.

## Pantalla Notas

- A la izquierda, el árbol del esquema; se elige una rama (Solemnes, Laboratorio, Proyecto…).
- A la derecha, una tabla con una fila por estudiante y una columna por cada nota de la rama, más el resultado de la rama calculado al vuelo (solo lectura).
- Se escribe con coma o punto; se rechazan valores fuera de 1,0–7,0. La nota se muestra tal como se ingresó (5,56) y se calcula redondeada (5,6). Borrar la celda deja la nota vacía.
- **Evaluaciones grupales:** si la rama tiene evaluaciones grupales, aparece al lado la tabla «Notas por grupo» (una fila por grupo con sus integrantes activos, una columna por evaluación grupal de la agrupación), donde se escribe o se pega la nota del grupo, en el orden de los grupos; en la fila de cada integrante se ve esa nota. Escribirla en la fila de un estudiante crea una excepción, marcada con ✎ (y fondo naranjo si no se colorea por aprobación); «Volver a la nota del grupo» (clic derecho) o Supr la quita. En la tabla de estudiantes no se pegan notas grupales, para no crear excepciones en bloque.
- Navegación con teclado como en la planilla: Enter baja a la fila siguiente; pegar un bloque copiado desde Excel llena varias celdas.
- Las columnas siguen el árbol en postorden: cada resultado intermedio va después de sus notas (Entrega 1, Entrega 2, Entregas, Presentación, Proyecto). Los resultados son de solo lectura, con fondo gris; en ámbar si se calcularon con notas faltantes (1,0), con el detalle en el texto de ayuda. La nota que reemplazó la recuperativa se ve tachada.
- Pegar es todo o nada: si una celda del bloque no es una nota válida, no se guarda ninguna y se dice cuál falló. Las celdas que caen en resultados o notas grupales se omiten. Un solo valor pegado sobre varias celdas se repite en todas. Supr borra las seleccionadas; Ctrl+C copia.
- **Pegar por RUT:** si la primera columna del bloque son RUT (desde la columna RUT de la planilla hasta las notas), cada fila va al estudiante con ese RUT, en cualquier orden; los RUT que no están en el curso se omiten y se informan. Evita que las filas ocultas de la planilla, que también se copian, corran las notas. Pegar por posición rechaza un bloque con más filas que estudiantes.
- Los retirados se ven en gris, con la opción de ocultarlos.

## Pantalla Resumen

- Una fila por estudiante activo: cada componente de la nota final (Solemnes, Laboratorio, Proyecto), NP, eximición (Sí/No), examen, nota requerida y nota final.
- Las celdas con notas supuestas (vacías o sin grupo) se marcan, con el detalle en el texto de ayuda.
- Al seleccionar un estudiante, abajo se ve el detalle del cálculo: el árbol con el valor de cada nodo, qué nota reemplazó la recuperativa y por qué se exime o no.
- Contadores arriba: eximidos, deben rendir examen, «Imposible».
- La nota requerida muestra el valor exacto en el texto de ayuda; «Imposible» en rojo; «—» a los eximidos. Si falta el examen de quien debe rendirlo, la nota final se marca como provisoria (cuenta como 1,0). Sin reglas de examen no hay NP, eximición ni requerida, y se avisa. Solo aparecen los estudiantes activos.

## Respaldo automático

- En el menú, «Carpeta de respaldo…» elige la carpeta (por equipo, en `QSettings`). Mientras no se elija, no se respalda y el menú lo recuerda.
- Al Guardar, después de escribir `notas.db`, se copia a `notas-AAAA-MM-DD-HHMMSS.db` en esa carpeta y se borran las más antiguas, dejando 30.
- Si el respaldo falla (carpeta ausente, sin espacio), el Guardar igual cuenta como hecho y se avisa.

## Módulos nuevos

```
src/pynotas/
  dominio/
    motor.py          # cálculo del árbol, recuperativa, faltantes
    resultado.py      # NP, eximición, nota requerida, nota final
  db/repos/
    grupos.py         # agrupaciones, grupos, miembros
    notas.py          # notas individuales, de grupo, excepciones
  servicios/
    grupos.py         # formar grupos, azar, cambio de grupo con excepciones
    notas.py          # ingresar notas, notas efectivas, calcular el curso
  respaldo.py         # copias al Guardar, rotación
  ui/
    pestana_grupos.py
    pestana_notas.py
    pestana_resumen.py
    modelos/notas.py, modelos/resumen.py
```

## Orden de implementación

Cada paso termina con sus pruebas pasando (`uv run pytest`) y un commit.

| # | Paso | Pruebas principales |
| --- | --- | --- |
| 1 | `dominio/motor.py`: promedio, ponderación, redondeo por nodo, faltantes como 1,0 | 4,3 y 5,6 → 5,0; 5,56 se calcula como 5,6; faltante marcado |
| 2 | Recuperativa en el motor | Reemplaza a la más baja aunque sea menor; vacía no reemplaza; laboratorio completo de Química |
| 3 | `dominio/resultado.py`: NP, eximición, nota requerida, nota final | Umbrales justos (NP 4,95 → 5,0); «Imposible»; requerida hacia arriba (3,71 → 3,8) |
| 4 | Regresión con los 34 casos anonimizados de la planilla | Igual a la planilla salvo las diferencias decididas |
| 5 | Repos de grupos y notas | Un grupo por agrupación; excepción reemplaza a la nota del grupo |
| 6 | Servicio de notas: ingresar, borrar, notas efectivas, calcular el curso | Retirados fuera; sin grupo marcado |
| 7 | Servicio de grupos: crear, mover, azar, cambio con excepciones | Cambiar de grupo no altera notas puestas |
| 8 | Pestaña Grupos | pytest-qt |
| 9 | Pestaña Notas: notas individuales, teclado, pegar desde Excel | pytest-qt |
| 10 | Pestaña Notas: grupales y excepciones | pytest-qt |
| 11 | Pestaña Resumen con el detalle del cálculo | pytest-qt |
| 12 | Respaldo al Guardar | Rotación a 30; falla del respaldo no impide guardar |
| ✔ | **Punto de control:** ingresar en la aplicación las notas de un curso real y comparar el Resumen con la planilla | Manual |
