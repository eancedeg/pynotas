# Diseño: gestor de notas de cursos (Python + PyQt6)

Dec 13, 2026 · @Evys Ancede Gallardo

## Objetivo y alcance

Una aplicación de escritorio en Python + PyQt6 reemplaza la planilla de notas por curso: guarda todos los cursos y semestres en una base SQLite y calcula las notas con aritmética decimal exacta, sin errores de redondeo como el que le restó una décima a un estudiante con solemnes 4,3 y 5,6.

Problemas de la planilla actual que la aplicación resuelve:

- Las ponderaciones están escritas dentro de las fórmulas y cambian de curso en curso (la columna I de Proyecto ya tiene dos fórmulas distintas).
- Los nombres se copian entre pestañas por posición de fila: si se ordena o se inserta una fila en una pestaña, las notas quedan asignadas a otro estudiante.
- Las excepciones (una nota individual distinta a la del grupo) son celdas escritas a mano, imposibles de distinguir de las calculadas.
- Cada curso nuevo exige copiar el archivo y revisar las fórmulas a mano.

**Alcance de la v1:** crear cursos con el listado de estudiantes que entrega la UFT, definir su esquema de evaluación (con plantillas) y manejar la carpeta de datos, con Guardar explícito y bloqueo entre equipos. El plan detallado está en `docs/fase1.md`. El ingreso de notas, el cálculo, los grupos, la exportación y las estadísticas quedan para las fases siguientes, pero el modelo de datos los incluye desde el principio para no tener que migrar la base después.

## Reglas de cálculo actuales

La planilla actual aplica las reglas de esta tabla. Son el primer esquema que la aplicación debe reproducir exactamente, y sirven como caso de prueba: con las notas anonimizadas del curso, la aplicación tiene que dar las notas finales que corresponden según el reglamento.

| Componente | Cálculo en la planilla | Peso en nota final |
| --- | --- | --- |
| Solemnes | Promedio de Solemne 1 y 2, cada una redondeada a 1 decimal. Si hay recuperativa, reemplaza a la menor. Resultado a 1 decimal. | 36 % |
| Laboratorio | Promedio de Minicontrol 1 y 2, resultado a 1 decimal. | 14 % |
| Proyecto | 0,3 × (0,3 × Entrega 1 + 0,7 × Entrega 2) + 0,7 × Presentación. Entregas por grupo, presentación individual. Resultado a 1 decimal. | 20 % |
| Examen final | Nota a 1 decimal. | 30 % |

Reglas derivadas:

- **Nota de presentación (NP):** (0,36 × S + 0,14 × L + 0,20 × P) / 0,7, a 1 decimal.
- **Puntos extra (Química):** décimas por participación (0,0 a 0,8) que se suman al promedio de Solemnes o de Laboratorio antes de redondearlo, con tope 7,0. Ver `docs/fase4.md`.
- **Eximición:** NP ≥ 5,0 y Solemnes, Laboratorio y Proyecto ≥ 4,0 cada uno. El eximido tiene nota final = NP.
- **Nota requerida en el examen:** (3,95 − 0,36 × S − 0,20 × P − 0,14 × L) / 0,3. Si supera 7,0, se informa «Imposible».
- **Nota final sin eximición:** 0,36 × S + 0,20 × P + 0,14 × L + 0,30 × Examen, a 1 decimal.

Diferencias con la planilla que la aplicación corrige, porque se decidió que todo cálculo use las notas redondeadas a 1 decimal:

- Los minicontroles (por ejemplo 5,88) y la recuperativa (por ejemplo 4,12) entran hoy al promedio sin redondear; en la aplicación entran como 5,9 y 4,1.
- La nota del proyecto no se redondea en su pestaña; en la aplicación cada nodo redondea su resultado según su configuración.

## Arquitectura

La aplicación se divide en capas que solo se comunican hacia abajo: la interfaz llama a los servicios, y los servicios usan el motor de cálculo y los repositorios de la base.

&#91;embedded content: arquitectura · 4 capas + importación de Excel\]

El motor recibe notas y devuelve resultados sin tocar la base ni la interfaz; por eso se verifica con pytest contra las notas del curso actual antes de mostrar una sola ventana.

## Modelo de datos (SQLite)

Un solo archivo `notas.db` guarda todos los cursos, y cada curso es autónomo: tiene sus propios estudiantes, así que un mismo RUT en Química y en Electricidad son dos registros independientes, sin verificaciones entre cursos. Cada nota apunta al estudiante y a la evaluación por identificador, nunca por posición de fila, así que ordenar o filtrar una vista no puede mover notas entre estudiantes.

| Tabla | Para qué | Campos principales |
| --- | --- | --- |
| `curso` | Un curso dictado en un semestre | id, asignatura, NRC, sección, semestre (ej. 2026-2), institución, nota mínima de aprobación, decimales |
| `estudiante` | Estudiante de un curso (cada curso tiene los suyos) | id, curso\_id, RUT (normalizado, único dentro del curso), apellidos, nombres, estado (activo / retirado), fecha de retiro. El correo no se guarda |
| `evaluacion` | Nodo del árbol de evaluación del curso | id, curso\_id, padre\_id, nombre, tipo (nota / promedio / ponderación), peso, orden, modo (individual / grupal), agrupacion\_id, regla de redondeo |
| `regla` | Reglas del curso fuera del árbol | id, curso\_id, evaluacion\_id, tipo (recuperativa / eximición / nota requerida), parámetros en JSON |
| `plantilla` | Esquema reutilizable por asignatura | id, nombre (ej. Química), árbol y reglas en JSON |
| `agrupacion` | Una forma de agrupar el curso | id, curso\_id, nombre (ej. Grupos de laboratorio, Grupos de proyecto) |
| `grupo` | Grupo dentro de una agrupación | id, agrupacion\_id, número, nombre, cupo (capacidad) |
| `grupo_miembro` | Quién está en qué grupo | grupo\_id, estudiante\_id (un estudiante, a lo más un grupo por agrupación) |
| `nota_grupo` | Nota de una evaluación grupal | grupo\_id, evaluacion\_id, valor |
| `nota` | Nota individual | estudiante\_id, evaluacion\_id, valor, origen (manual / excepción de grupo), fecha |
| `importacion` | Registro del listado importado al crear el curso (uno por curso) | id, curso\_id, archivo, fecha, filas importadas / omitidas |
| `publicacion` | Registro de cada entrega de notas a estudiantes | id, curso\_id, fecha, evaluaciones incluidas, formato |

Decisiones de diseño:

- **Las notas se guardan como texto decimal** ("4.3", "5.56") y se leen como `Decimal`, nunca como `float`. Así 4,3 + 5,6 da 9,9 exacto.
- **Solo se guardan las notas ingresadas.** Promedios, NP y nota final se calculan al vuelo y no se almacenan, para que nunca queden desactualizados.
- **Las excepciones de grupo son explícitas:** si existe una `nota` individual para una evaluación grupal, reemplaza a la `nota_grupo` y la interfaz la marca como excepción.
- **El RUT es la clave de cruce** con los listados de la universidad, con el dígito verificador validado y normalizado (sin puntos ni guión, K mayúscula).

## Motor de cálculo configurable

Cada curso define su evaluación como un árbol: las hojas son notas que se ingresan y cada nodo interno combina a sus hijos con un promedio simple o con pesos. El motor recorre el árbol desde las hojas hasta la raíz, en Python puro y sin depender de la interfaz, así que se puede probar por separado.

El esquema actual queda así:

- **Nota final** (ponderación)
  - Solemnes, 36 % (promedio; regla de recuperativa)
    - Solemne 1
    - Solemne 2
    - Recuperativa (reemplaza a la menor)
  - Laboratorio, 14 % (promedio)
    - Minicontrol 1
    - Minicontrol 2
  - Proyecto, 20 % (ponderación)
    - Entregas, 30 % (ponderación, grupal)
      - Entrega 1, 30 %
      - Entrega 2, 70 %
    - Presentación, 70 % (individual)
  - Examen final, 30 % (se omite si el estudiante se exime)

Reglas del motor:

1. **Aritmética decimal.** Todo se calcula con `decimal.Decimal` y redondeo `ROUND_HALF_UP` (4,95 → 5,0). Nunca se usa `float` ni `round()` de Python, que redondea al par y arrastra errores binarios.
2. **Redondeo por nodo.** Cada nodo declara cuándo redondea: al ingresar la nota (como exige el sistema de la universidad), al entregar su resultado, o nunca. Así se reproduce exactamente cualquier convención, incluida la que hoy aplica la planilla.
3. **Reglas como complementos.** Recuperativa, eximición y nota requerida son tipos de regla con parámetros (umbral de NP, mínimo por componente, nota de aprobación). Un curso nuevo combina las que necesita sin tocar el código.
4. **Nota requerida general.** Se despeja la nota del examen que lleva la nota final a la nota mínima de aprobación, a partir de los pesos del árbol, en lugar de una fórmula escrita a mano para cada curso.
5. **Pruebas de regresión.** Las notas de este curso, con sus notas finales según el reglamento (incluido el caso de solemnes 4,3 y 5,6, que debe dar 5,0), quedan como casos de prueba automáticos.

**Mismo componente, distinta estructura por asignatura.** El laboratorio muestra por qué el árbol tiene que ser configurable en cada nivel y no solo en los pesos principales:

| Laboratorio | Electricidad | Química |
| --- | --- | --- |
| Sub-evaluaciones | Minicontrol 1, Minicontrol 2 | Laboratorio 1 (control de entrada + informe), Laboratorio 2 (control de entrada + informe) |
| Niveles del árbol | 1 | 2 |
| Pesos internos | Promedio simple | Cada laboratorio: 50 % control de entrada, 50 % informe |
| Tipo de nota | Individual | Control de entrada individual; informe grupal |
| Recuperativa | No | Sí: reemplaza al laboratorio completo con nota más baja |

Cada nodo tiene su propio peso y su propio tipo (individual o grupal), así que en un mismo laboratorio de Química el control de entrada se ingresa por estudiante y el informe una vez por grupo. Si un estudiante no trabajó en el informe, se le pone una nota manual distinta a la de su grupo: queda como excepción individual, marcada en la pantalla de notas, y se puede devolver a la nota del grupo con un clic. La recuperativa es una regla que se activa en cualquier nodo (Solemnes, Laboratorio) y se configura indicando qué reemplaza.

**Agrupaciones compartidas o separadas.** Por defecto, cada curso tiene una sola agrupación, «Grupos», que usan todas sus evaluaciones grupales: los grupos de laboratorio y de proyecto son los mismos y se forman una sola vez. Si en algún curso hacen falta grupos distintos, se crea una segunda agrupación (vacía o copiada de la primera para ajustarla) y se indica en el esquema qué evaluaciones la usan. Por eso la tabla `grupo` pertenece a una `agrupacion` (id, curso\_id, nombre) y no directamente al curso. La pantalla de grupos muestra un selector de agrupación solo cuando el curso tiene más de una.

**Plantillas por asignatura.** El esquema de un curso se guarda como plantilla («Electricidad», «Química») y se aplica al curso del semestre siguiente, en su pestaña de esquema, con sus pesos y reglas ya puestos. También se puede copiar el esquema de otro curso. Si se modifica el esquema de un curso, la plantilla no cambia, salvo que se guarde de nuevo. La aplicación trae incluidas las plantillas «Introducción a la Electricidad» y «Química», con las reglas de cálculo actuales (`dominio/plantillas_incluidas.py`); una plantilla propia con el mismo nombre la reemplaza en la lista.

## Importación del listado UFT

El listado se importa **una sola vez, al crear el curso**: el diálogo «Nuevo curso» pide NRC, nombre y el Excel del listado.

Formato real del Excel que exporta la plataforma de la universidad: archivo `Lista-de-estudiantes.xlsx`, hoja «Worksheet», encabezados en la fila 1 y columnas `id`, `Apellidos`, `Nombres`, `Nombre de usuario`, `Correo electrónico`, `Teléfono`, `Código oficial` y `activo`. El RUT viene en **«Nombre de usuario»**, sin puntos ni guión y con el dígito verificador pegado; Excel lo guarda como número entero, salvo cuando termina en K. El listado no trae NRC.

Pasos:

1. **Lectura** con `openpyxl`: busca la fila de encabezados por nombre de columna, no por posición. Solo lee Apellidos, Nombres y el RUT («Nombre de usuario» o «RUT»); ignora todas las demás columnas.
2. **Validación:** normaliza el RUT y revisa su dígito verificador; las filas con RUT inválido, vacío o repetido se muestran aparte y no se importan.
3. **Vista previa** antes de crear el curso, con las filas válidas y las que tienen error.
4. **Confirmación:** el curso y sus estudiantes se crean en una sola transacción y quedan anotados en la tabla `importacion`.

Como los grupos de proyecto se forman después de comenzado el curso, el listado no trae grupo: todos los estudiantes entran sin grupo y se agrupan luego en la aplicación. Un estudiante que se agrega más tarde se ingresa a mano (RUT, apellidos, nombres) en la pestaña Estudiantes y también entra sin grupo.

**Estudiantes retirados.** Si un estudiante desaparece del listado de la universidad, se marca a mano como retirado. No se borra: conserva sus notas y su grupo, se muestra en gris (con la opción de ocultarlo) y **nunca aparece al entregar notas**: publicar, exportar y estadísticas solo consideran a los estudiantes activos. Se puede volver a activo.

## Pantallas

La ventana principal tiene una barra lateral con los cursos agrupados por semestre y, a la derecha, las pestañas del curso seleccionado. Las pestañas se organizan por tarea (estudiantes, grupos, notas, publicar) y no por tipo de evaluación como en el Excel: Solemnes, Laboratorio y Proyecto son ramas del mismo árbol y se eligen dentro de la pestaña Notas. Así, un curso con otro esquema no necesita pestañas nuevas. Todas las tablas usan el patrón modelo-vista de Qt (`QAbstractTableModel` + `QTableView`), que lee directamente de la base.

| Pantalla | Qué se hace ahí | Fase |
| --- | --- | --- |
| Cursos | Crear un curso con NRC, nombre y el Excel del listado; eliminarlo al final del semestre, con confirmación | 1 |
| Esquema de evaluación | Editar el árbol en un `QTreeView`: agregar evaluaciones, pesos, redondeo, marcar grupales, activar reglas. Avisa si los pesos de un nivel no suman 100 % | 1 |
| Estudiantes | Ver el listado, agregar estudiantes que llegan tarde, marcar retirados (en gris, con opción de ocultarlos) | 1 |
| Grupos | Formar los grupos en cualquier momento del semestre | 2 |
| Notas | Elegir una rama del árbol a la izquierda (Solemnes, Laboratorio, Proyecto…) e ingresar sus notas a la derecha; las grupales, una vez por grupo | 2 |
| Resumen | NP, eximición, nota requerida y nota final por estudiante, con el detalle del cálculo | 2 |
| Publicar notas | Listado anónimo por RUT, desordenado, con las evaluaciones elegidas | 3 |
| Excel del curso | Excel con todas las pestañas, como respaldo antes de eliminar el curso (no hay exportación a un sistema de la universidad) | 3 |
| Estadísticas | Promedios, distribución y aprobación por evaluación | 4 |

**Pantalla de grupos.** Los grupos se forman cuando el curso ya empezó, así que esta pantalla trabaja sobre estudiantes ya inscritos:

- A la izquierda, la lista «Sin grupo»; a la derecha, un recuadro por grupo con sus integrantes.
- Se arrastran estudiantes entre recuadros, o se seleccionan varios y se usa «Mover a grupo…».
- Se crean, renombran y eliminan grupos; al eliminar uno, sus integrantes vuelven a «Sin grupo».
- Los grupos se crean de una vez con su cupo (por ejemplo, 5 grupos de 5 y 4 grupos de 4). Los estudiantes arman sus grupos y, al final, «Rellenar al azar» completa los cupos libres con los que quedaron sin grupo, dejando los grupos parejos; la propuesta se revisa antes de confirmar.
- Un estudiante que se cambia de grupo después de calificada una entrega conserva su nota de esa entrega como excepción individual, para que el cambio no altere notas ya puestas.

**Pantalla de notas.** Cada evaluación grupal se califica en una tabla de grupos, y la nota se muestra en la fila de cada integrante. Una nota escrita directamente en la fila de un estudiante queda como excepción, con otro color y un ícono, y se puede devolver a la nota del grupo con un clic.

**Publicar notas.** Reemplaza la hoja «Notas random» y el `sample` de pandas:

1. Se marcan en el árbol las evaluaciones a publicar (por ejemplo, solo Solemne 2 y Recuperativa, o la NP con la nota requerida).
2. La aplicación arma una tabla con el RUT completo y esas columnas, sin nombres ni correos, y la desordena con `random.SystemRandom`. Cada publicación sale en un orden distinto, así que nadie puede deducir identidades comparando dos listados.
3. Una vista previa muestra exactamente lo que verán los estudiantes. «Copiar para Chamilo» deja la tabla en el portapapeles para pegarla en un anuncio del aula virtual (Chamilo), con los estilos en cada etiqueta, el título del curso, las evaluaciones publicadas y la fecha. También se puede guardar como HTML, Excel, PDF o CSV. Detalle en `docs/fase3.md`.
4. Cada publicación queda registrada (fecha y evaluaciones incluidas), para saber qué notas ya se entregaron.

## Fases de desarrollo

El desarrollo avanza en cuatro fases, y cada una termina con una prueba sobre datos reales de tus cursos antes de pasar a la siguiente.

&#91;embedded content: fases · 4 etapas, 3 puntos de control\]

La prueba más exigente es la de la fase 2: con las notas anonimizadas del curso actual como datos de prueba, el motor tiene que dar las notas finales que corresponden según el reglamento, incluido el caso de solemnes 4,3 y 5,6, que debe dar 5,0. Esas notas no se cargan en la aplicación; solo alimentan las pruebas automáticas.

## Decisiones tomadas

| Tema | Decisión |
| --- | --- |
| Redondeo de notas ingresadas | La aplicación muestra cada nota con los decimales con que se ingresó (por ejemplo 5,56), pero todos los cálculos usan esa nota redondeada a 1 decimal (5,6). |
| Sistema de la universidad | La aplicación calcula la nota según el reglamento y no registra ni compara la nota del sistema. |
| Recuperativa de laboratorio (Química) | Reemplaza al laboratorio completo (control de entrada + informe) con la nota más baja. El laboratorio recuperativo es una sola nota individual. |
| Recuperativa más baja | Toda recuperativa (de solemnes, en ambos cursos, y de laboratorio en Química) **siempre** reemplaza a la nota más baja, aunque la recuperativa sea todavía más baja. |
| Cambio de grupo con notas puestas | El estudiante conserva como excepción las notas grupales ya calificadas; las siguientes vienen de su nuevo grupo. |
| Estudiantes sin grupo | En una evaluación grupal quedan como pendientes hasta que se les ponga una nota individual. |
| RUT al publicar notas | Se publica el RUT completo. |
| Nota requerida en el examen | Se muestra por estudiante en Resumen (fase 2) y se puede publicar (fase 3). A los eximidos no se les calcula; si a un estudiante le falta alguna nota distinta del examen, se indica qué falta en lugar de calcularla. Si supera 7,0 se muestra «Imposible». |
| Distribución | Releases con PyInstaller para Linux e instalador para Windows, como los otros programas del repositorio en GitHub. |
| Carpeta de datos | `notas.db` vive en una carpeta elegible (normalmente en Dropbox); por defecto, la carpeta de datos del sistema (Linux `~/.local/share/pynotas/`, Windows `AppData\Roaming\pynotas\`). Al cambiarla, la base se mueve y se borra la original. Cada equipo recuerda su carpeta y la aplicación abre con los cursos que tenía. |
| Guardar | La aplicación trabaja sobre una copia local y `notas.db` solo se escribe al pulsar Guardar (`Ctrl+S`), de forma atómica. Al cerrar con cambios pendientes, pregunta. |
| Bloqueo entre equipos | Un archivo `notas.db.lock` impide que dos equipos editen la misma base: el segundo abre en solo lectura o toma el control con confirmación. |
| Eliminar cursos | Al final del semestre se eliminan los cursos, con confirmación, con todo lo suyo (estudiantes, notas, grupos y esquema). Desde la fase 3 se ofrece guardar antes un Excel con todas las pestañas, como la planilla actual. |
| Listado de estudiantes | Se importa una sola vez, al crear el curso; solo se leen apellidos, nombres y RUT. |
| Respaldo | Copia automática de `notas.db` en una carpeta que se elige en la configuración (fase 2). |
| Migración de la planilla | No se importan las notas del curso actual: la aplicación parte con los listados de los cursos nuevos. Las notas del curso actual, anonimizadas, se usan solo como datos de prueba del motor. |
