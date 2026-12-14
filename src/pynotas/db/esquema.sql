-- Esquema de la base de PyNotas. Debe coincidir con docs/fase1.md.
-- Las notas, pesos y nota de aprobación se guardan como texto decimal con punto.

PRAGMA user_version = 4;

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

-- Cada curso tiene sus propios estudiantes: un mismo RUT en dos cursos son
-- dos registros independientes.
CREATE TABLE estudiante (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  rut TEXT NOT NULL,                 -- normalizado: '12345678K'
  apellidos TEXT NOT NULL,
  nombres TEXT NOT NULL,
  estado TEXT NOT NULL DEFAULT 'activo' CHECK (estado IN ('activo','retirado')),
  fecha_retiro TEXT,
  CHECK ((estado = 'retirado') = (fecha_retiro IS NOT NULL)),
  UNIQUE (curso_id, rut)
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
  tipo TEXT NOT NULL
    CHECK (tipo IN ('recuperativa','eximicion','nota_requerida','puntos_extra')),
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
  capacidad INTEGER CHECK (capacidad IS NULL OR capacidad >= 1),  -- cupo, para rellenar al azar
  UNIQUE (agrupacion_id, numero),
  UNIQUE (id, agrupacion_id)
) STRICT;

CREATE TABLE grupo_miembro (
  grupo_id INTEGER NOT NULL,
  agrupacion_id INTEGER NOT NULL,
  estudiante_id INTEGER NOT NULL REFERENCES estudiante(id) ON DELETE CASCADE,
  FOREIGN KEY (grupo_id, agrupacion_id) REFERENCES grupo(id, agrupacion_id) ON DELETE CASCADE,
  PRIMARY KEY (grupo_id, estudiante_id),
  UNIQUE (agrupacion_id, estudiante_id)   -- a lo más un grupo por agrupación
) STRICT;

CREATE TABLE nota_grupo (
  grupo_id INTEGER NOT NULL REFERENCES grupo(id) ON DELETE CASCADE,
  evaluacion_id INTEGER NOT NULL REFERENCES evaluacion(id) ON DELETE CASCADE,
  valor TEXT NOT NULL,
  PRIMARY KEY (grupo_id, evaluacion_id)
) STRICT;

CREATE TABLE nota (
  estudiante_id INTEGER NOT NULL REFERENCES estudiante(id) ON DELETE CASCADE,
  evaluacion_id INTEGER NOT NULL REFERENCES evaluacion(id) ON DELETE CASCADE,
  valor TEXT NOT NULL,
  origen TEXT NOT NULL DEFAULT 'manual' CHECK (origen IN ('manual','excepcion_grupo')),
  fecha TEXT NOT NULL DEFAULT (datetime('now')),
  PRIMARY KEY (estudiante_id, evaluacion_id)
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
  fecha TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),  -- hora local
  -- [{"clave": "e12", "titulo": "Solemne 1"}, ...]: el título por si el nodo cambia
  evaluaciones TEXT NOT NULL CHECK (json_valid(evaluaciones)),
  formato TEXT NOT NULL CHECK (formato IN ('chamilo','html','xlsx','pdf','csv')),
  estudiantes INTEGER NOT NULL DEFAULT 0,
  provisorios INTEGER NOT NULL DEFAULT 0 CHECK (provisorios IN (0, 1))
) STRICT;
