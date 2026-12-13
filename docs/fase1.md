# Plan de la fase 1

Cursos, esquema de evaluación configurable como árbol, plantillas, importación del listado UFT, base SQLite y manejo de la carpeta de datos. Complementa a `docs/design.md`; donde difieran, manda este documento.

## Decisiones de la fase 1

- **Tablas:** se crean las 13 tablas del modelo desde el inicio, con `PRAGMA user_version = 1` para migraciones futuras.
- **Plantillas:** entran en la fase 1 (guardar el esquema de un curso como plantilla y aplicarla a otro curso).
- **Reglas:** el editor de esquema configura y guarda las reglas (recuperativa, eximición, nota requerida) con sus parámetros; el motor las aplica en la fase 2.
- **Listado:** se importa una sola vez, al crear el curso. Solo se leen apellidos, nombres y RUT; el resto de las columnas se ignora. No se guarda el correo.
- **Retirados:** un estudiante que desaparece del listado de la universidad se marca a mano como retirado. No se borra: se ve en gris y nunca aparece al entregar notas.
- **Eliminar cursos:** reemplaza a «archivar». Pide confirmación y borra también a los estudiantes que no queden en ningún otro curso.
- **Carpeta de datos y Guardar:** se trabaja sobre una copia de trabajo local; `notas.db` solo se escribe al guardar. Un archivo `notas.db.lock` impide que dos equipos editen la misma base.
- **Pruebas de la interfaz:** con pytest-qt.

## Formato real del listado UFT

Comprobado con un listado exportado de la plataforma de la universidad:

- Archivo `Lista-de-estudiantes.xlsx`, una hoja llamada «Worksheet», encabezados en la fila 1.
- Columnas: `id`, `Apellidos`, `Nombres`, `Nombre de usuario`, `Correo electrónico`, `Teléfono`, `Código oficial`, `activo`.
- El RUT está en **«Nombre de usuario»**: sin puntos ni guión y con el dígito verificador pegado. Excel lo guarda como número entero, salvo cuando termina en K, que viene como texto.
- No trae NRC: el curso se indica en el diálogo de creación.

El importador busca los encabezados por nombre (acepta «Nombre de usuario» o «RUT» para el RUT) y no depende de su posición ni de la fila en que estén.

## Estructura de módulos

```
src/pynotas/
  __init__.py, __main__.py   # main() → app.main()
  app.py                     # QApplication y arranque
  config.py                  # carpeta de datos, QSettings
  sesion.py                  # copia de trabajo, Guardar, bloqueo, recuperación
  dominio/                   # Python puro: sin Qt ni SQLite
    decimales.py             # "5,56"/"5.56" → Decimal, ROUND_HALF_UP, mostrar con coma
    rut.py                   # normalizar, validar DV, formatear
    esquema.py               # árbol de evaluación, validaciones, JSON
    reglas.py                # tipos de regla y sus parámetros
  db/
    esquema.sql              # las 13 tablas
    conexion.py              # abrir, PRAGMA foreign_keys, user_version, journal_mode=DELETE
    repos/                   # cursos, estudiantes, evaluaciones, reglas, plantillas, importaciones
  importacion/
    listado_uft.py           # xlsx → filas válidas + filas con error (sin tocar la base)
  servicios/                 # cursos, esquema, plantillas (transacciones)
  ui/
    ventana_principal.py, barra_cursos.py, dialogo_nuevo_curso.py
    pestana_esquema.py, pestana_estudiantes.py
    modelos/                 # QAbstractTableModel / QAbstractItemModel
tests/
  conftest.py                # base en memoria, listados sintéticos con RUT ficticios
```

El motor de cálculo de la fase 2 irá en `dominio/motor.py`.

## Esquema SQL (versión 1)

```sql
PRAGMA user_version = 1;

CREATE TABLE curso (
  id INTEGER PRIMARY KEY,
  asignatura TEXT NOT NULL,
  nrc TEXT NOT NULL,
  seccion TEXT,
  semestre TEXT NOT NULL CHECK (semestre GLOB '[0-9][0-9][0-9][0-9]-[12]'),
  institucion TEXT NOT NULL DEFAULT 'UFT',
  nota_aprobacion TEXT NOT NULL DEFAULT '4.0',   -- decimal como texto
  decimales INTEGER NOT NULL DEFAULT 1,
  creado_en TEXT NOT NULL DEFAULT (datetime('now')),
  UNIQUE (semestre, nrc)
) STRICT;

CREATE TABLE estudiante (
  id INTEGER PRIMARY KEY,
  rut TEXT NOT NULL UNIQUE,          -- normalizado: '12345678K'
  apellidos TEXT NOT NULL,
  nombres TEXT NOT NULL
) STRICT;

CREATE TABLE inscripcion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  estudiante_id INTEGER NOT NULL REFERENCES estudiante(id),
  estado TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo','retirado')),
  fecha_retiro TEXT,
  CHECK ((estado = 'retirado') = (fecha_retiro IS NOT NULL)),
  UNIQUE (curso_id, estudiante_id)
) STRICT;

CREATE TABLE agrupacion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  nombre TEXT NOT NULL,
  UNIQUE (curso_id, nombre)
) STRICT;

CREATE TABLE evaluacion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  padre_id INTEGER REFERENCES evaluacion(id) ON DELETE CASCADE,
  nombre TEXT NOT NULL,
  tipo TEXT NOT NULL CHECK (tipo IN ('nota','promedio','ponderacion')),
  peso TEXT,                           -- % dentro del padre si es ponderación; NULL si no
  orden INTEGER NOT NULL,
  modo TEXT NOT NULL DEFAULT 'individual' CHECK (modo IN ('individual','grupal')),
  agrupacion_id INTEGER REFERENCES agrupacion(id),
  redondeo TEXT NOT NULL DEFAULT 'al_resultado'
    CHECK (redondeo IN ('al_ingresar','al_resultado','nunca')),
  redondeo_decimales INTEGER NOT NULL DEFAULT 1,
  CHECK ((modo = 'grupal') = (agrupacion_id IS NOT NULL)),
  UNIQUE (padre_id, orden)
) STRICT;
CREATE UNIQUE INDEX una_raiz_por_curso ON evaluacion(curso_id) WHERE padre_id IS NULL;

CREATE TABLE regla (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  evaluacion_id INTEGER REFERENCES evaluacion(id) ON DELETE CASCADE,
  tipo TEXT NOT NULL CHECK (tipo IN ('recuperativa','eximicion','nota_requerida')),
  parametros TEXT NOT NULL CHECK (json_valid(parametros)),
  activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0,1))
) STRICT;

CREATE TABLE plantilla (
  id INTEGER PRIMARY KEY,
  nombre TEXT NOT NULL UNIQUE,
  contenido TEXT NOT NULL CHECK (json_valid(contenido)),   -- árbol + reglas, con claves locales
  actualizado_en TEXT NOT NULL DEFAULT (datetime('now'))
) STRICT;

CREATE TABLE grupo (
  id INTEGER PRIMARY KEY,
  agrupacion_id INTEGER NOT NULL REFERENCES agrupacion(id) ON DELETE CASCADE,
  numero INTEGER NOT NULL,
  nombre TEXT,
  UNIQUE (agrupacion_id, numero),
  UNIQUE (id, agrupacion_id)
) STRICT;

CREATE TABLE grupo_miembro (
  grupo_id INTEGER NOT NULL,
  agrupacion_id INTEGER NOT NULL,
  inscripcion_id INTEGER NOT NULL REFERENCES inscripcion(id) ON DELETE CASCADE,
  FOREIGN KEY (grupo_id, agrupacion_id) REFERENCES grupo(id, agrupacion_id) ON DELETE CASCADE,
  PRIMARY KEY (grupo_id, inscripcion_id),
  UNIQUE (agrupacion_id, inscripcion_id)   -- a lo más un grupo por agrupación
) STRICT;

CREATE TABLE nota_grupo (
  grupo_id INTEGER NOT NULL REFERENCES grupo(id) ON DELETE CASCADE,
  evaluacion_id INTEGER NOT NULL REFERENCES evaluacion(id) ON DELETE CASCADE,
  valor TEXT NOT NULL,
  PRIMARY KEY (grupo_id, evaluacion_id)
) STRICT;

CREATE TABLE nota (
  inscripcion_id INTEGER NOT NULL REFERENCES inscripcion(id) ON DELETE CASCADE,
  evaluacion_id INTEGER NOT NULL REFERENCES evaluacion(id) ON DELETE CASCADE,
  valor TEXT NOT NULL,
  origen TEXT NOT NULL DEFAULT 'manual' CHECK (origen IN ('manual','excepcion_grupo')),
  fecha TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (inscripcion_id, evaluacion_id)
) STRICT;

CREATE TABLE importacion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL UNIQUE REFERENCES curso(id) ON DELETE CASCADE,  -- una por curso
  archivo TEXT NOT NULL,
  fecha TEXT NOT NULL DEFAULT (datetime('now')),
  importadas INTEGER NOT NULL,
  omitidas INTEGER NOT NULL
) STRICT;

CREATE TABLE publicacion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  fecha TEXT NOT NULL DEFAULT (datetime('now')),
  evaluaciones TEXT NOT NULL CHECK (json_valid(evaluaciones)),
  formato TEXT NOT NULL CHECK (formato IN ('html','xlsx','pdf','csv'))
) STRICT;
```

Al crear un curso se crean también su agrupación «Grupos» y la raíz del árbol, «Nota final». Los rangos de notas (1,0 a 7,0) se validan en `dominio/`, no con `CHECK`.

## Nuevo curso

Un diálogo pide **NRC**, **nombre** y **el Excel del listado**. El semestre se calcula a partir de la fecha (enero a julio → 1, agosto a diciembre → 2) y se muestra ya escrito para corregirlo. Antes de crear el curso, una vista previa separa las filas válidas de las que tienen error (RUT inválido, vacío o repetido), que no se importan. El curso y sus inscripciones se crean en una sola transacción. Si el RUT ya existe en otro curso, se reutiliza ese estudiante.

El esquema se define después, en su pestaña: aplicando una plantilla, copiando el esquema de otro curso o armándolo a mano.

Los estudiantes que llegan tarde se agregan a mano (RUT, apellidos, nombres) en la pestaña Estudiantes y entran sin grupo.

## Estudiantes retirados

- La inscripción pasa a `retirado` con su `fecha_retiro`. Conserva notas, grupo e historial. Se puede volver a activo.
- **Estudiantes:** fila en gris con la etiqueta «Retirado» y una casilla «Mostrar retirados» (marcada por defecto).
- **Grupos:** en gris dentro de su grupo, sin contar para el tamaño del grupo (fase 2).
- **Notas y Resumen:** ocultos por defecto; con la casilla se ven en gris y solo lectura (fase 2).
- **Publicar, Exportar, Estadísticas:** no aparecen nunca (fases 3 y 4). Toda consulta que entregue notas lee a los estudiantes con `inscripciones_activas(curso_id)`.

## Eliminar cursos

Pide confirmación mostrando el nombre del curso y cuántos estudiantes y notas tiene. Borra inscripciones, notas, grupos y esquema, y también a los estudiantes que no queden en ningún otro curso. Desde la fase 3, el diálogo ofrece «Guardar Excel antes de eliminar», con todas las pestañas como la planilla actual.

## Carpeta de datos, Guardar y bloqueo

- **Carpeta por defecto:** `QStandardPaths.AppDataLocation` (Linux `~/.local/share/pynotas/`, Windows `C:\Users\<usuario>\AppData\Roaming\pynotas\`).
- **Cambiar carpeta de datos…:** mueve `notas.db` a la carpeta elegida (por ejemplo en Dropbox), comprueba que abre y borra la original. Si la carpeta ya tiene un `notas.db`, pregunta si usarlo.
- **Memoria local** (`QSettings`, por equipo, no en Dropbox): carpeta de datos, último curso abierto y tamaño de la ventana. Al abrir, vuelve a esa carpeta con todos los cursos.
- **Carpeta ausente:** avisa y permite buscarla. Nunca crea una base vacía sin preguntar.
- **Copia de trabajo:** la aplicación trabaja sobre una copia local en la carpeta por defecto. `notas.db` solo cambia al **Guardar** (botón, `Ctrl+S` o menú): se escribe un archivo temporal en la misma carpeta y luego se reemplaza el original de una vez.
- **Cambios sin guardar:** `*` en el título; al cerrar se pregunta «Guardar / Descartar / Cancelar».
- **Recuperación:** si la aplicación se cae, la copia de trabajo queda en el equipo y al abrir se ofrece recuperar los cambios.
- **Bloqueo:** al abrir se crea `notas.db.lock` (equipo, usuario, hora) junto a `notas.db`, y se borra al cerrar. Si el bloqueo es de otro equipo: «Abrir solo lectura», «Tomar el control» (con confirmación) o «Cancelar».
- **Antes de cada Guardar** se comprueba que el bloqueo siga siendo propio y que `notas.db` no haya cambiado desde que se abrió. Si algo falla, no se sobrescribe y se ofrece «Guardar como…».
- **Dropbox:** `journal_mode=DELETE`; aviso si en la carpeta aparece una «copia en conflicto» de `notas.db`.

## Orden de implementación

Cada paso termina con sus pruebas pasando (`uv run pytest`) y un commit.

| # | Paso | Pruebas principales |
| --- | --- | --- |
| 0 | Estructura de paquetes, ruff, pytest y pytest-qt; actualizar `docs/design.md`, `CLAUDE.md` y este plan | Prueba de humo |
| 1 | `dominio/decimales.py` | 4,95 → 5,0; 4,3 + 5,6 = 9,9; `float` rechazado; se muestra con coma |
| 2 | `dominio/rut.py` | Entero, texto con K, con puntos y guión, `123456789.0`; DV inválido |
| 3 | `db/`: las 13 tablas y la conexión | Restricciones: una raíz, un grupo por agrupación, retiro con fecha |
| 4a | `config.py`: carpeta por defecto, cambiar carpeta (mover y borrar la original), carpeta ausente | `tmp_path` y `QSettings` temporal |
| 4b | `sesion.py`: copia de trabajo, Guardar atómico, bloqueo, solo lectura, tomar el control, recuperación, cambios externos | Dos equipos simulados con nombres distintos |
| 5 | Repos de curso, estudiante e inscripción: retirar y reactivar, `inscripciones_activas`, eliminar curso con estudiantes huérfanos | Retirar no borra notas; eliminar no toca otros cursos |
| 6 | `dominio/esquema.py` | Esquemas de Electricidad y Química; aviso de pesos; JSON de ida y vuelta |
| 7 | `dominio/reglas.py` | Parámetros válidos e inválidos |
| 8 | Repos de evaluación y regla | Árbol de Química de ida y vuelta |
| 9 | `importacion/listado_uft.py`: lectura y vista previa | Listados sintéticos con el formato real |
| 10 | Servicio de cursos: crear con listado, eliminar, aplicar plantilla, copiar esquema, guardar plantilla, agregar estudiante tardío | Creación atómica; semestre calculado; NRC repetido en el semestre |
| 11 | Ventana principal: barra de cursos por semestre, Guardar, `*`, pregunta al cerrar, aviso de solo lectura, menú de carpeta, eliminar curso | pytest-qt |
| 12 | Diálogo «Nuevo curso» con vista previa | pytest-qt |
| 13 | Pestaña Esquema (árbol, pesos, reglas, aplicar plantilla o copiar de otro curso) | pytest-qt |
| 14 | Pestaña Estudiantes (retirados en gris, «Mostrar retirados», agregar, retirar) | pytest-qt |
| ✔ | **Punto de control:** crear un curso con el listado real, mover la carpeta a Dropbox, abrirla en el otro equipo y comprobar que el segundo queda en solo lectura | Manual |
