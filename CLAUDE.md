# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Instrucciones

- Antes de implementar algo nuevo, consulta `docs/design.md` y el plan de la fase en curso (`docs/fase4.md`).
- Usa `uv run` para ejecutar y `uv run pytest` para las pruebas.
- Nunca uses `float` para notas: siempre `decimal.Decimal` con `ROUND_HALF_UP`.
- Las pruebas usan datos anonimizados (RUT ficticios, sin nombres).
- Interfaz y mensajes en español; decimales con coma.

## Estado del proyecto

PyNotas es una aplicación de escritorio en PyQt6 que reemplaza la planilla de notas por curso: todos los cursos y semestres viven en un solo archivo SQLite (`notas.db`) y las notas se calculan con aritmética decimal exacta. **`docs/design.md` es la fuente de verdad** para el modelo de datos, las reglas de cálculo, las pantallas y las fases; `docs/fase1.md` detalla la fase 1 (esquema SQL, módulos y orden de implementación paso a paso) y manda donde difiera. El vocabulario del dominio (tablas, etiquetas de la interfaz) está en español; mantén esa convención.

## Comandos

Proyecto gestionado con `uv` (Python 3.12, backend `uv_build`, estructura `src/`).

```bash
uv sync                          # instala dependencias + grupo dev
uv run pynotas                   # ejecuta la aplicación (entrada pynotas:main)
uv run pytest                    # todas las pruebas (pytest-qt, Qt en modo offscreen)
uv run pytest tests/test_x.py::test_nombre   # una sola prueba
uv run ruff check .              # lint
uv run ruff format .             # formato
```

Los releases se generan con PyInstaller (dependencia de desarrollo): binario para Linux e instalador para Windows.

**Instalador de Windows:** `.github/workflows/instalador-windows.yml` corre las pruebas en Windows, arma el ejecutable con PyInstaller (`packaging/entrada.py`, `--collect-data pynotas` para incluir `esquema.sql`) y el instalador con Inno Setup (`packaging/pynotas.iss`; su `AppId` no debe cambiar nunca). Para publicar una versión: subir `version` en `pyproject.toml`, commit, y luego `git tag vX.Y.Z && git push origin vX.Y.Z`; el tag debe coincidir con `pyproject.toml` o el flujo falla. El instalador queda en el release de GitHub.

## Arquitectura (planificada, según docs/design.md)

Las capas solo llaman hacia abajo: **interfaz (PyQt6) → servicios → motor de cálculo + repositorios SQLite**. `config.py` (carpeta de datos, `QSettings`) y `sesion.py` (copia de trabajo, Guardar, bloqueo) quedan fuera de las capas, en el arranque.

- **Motor de cálculo:** Python puro, sin depender de la base ni de Qt, para probarlo con pytest antes de que exista la interfaz. Cada curso define su evaluación como un árbol (tabla `evaluacion`, `padre_id`): las hojas son notas ingresadas y los nodos internos combinan a sus hijos con promedio simple o ponderación. Cada nodo tiene su peso, su regla de redondeo (al ingresar / al entregar el resultado / nunca) y su modo (individual / grupal). Las reglas fuera del árbol (recuperativa, eximición, nota requerida) son tipos de regla con parámetros JSON en la tabla `regla`: un curso nuevo las combina sin tocar el código.
- **Persistencia:** SQLite. Las notas se referencian siempre por `estudiante_id`/`evaluacion_id`, nunca por posición de fila. Solo se guardan las notas ingresadas; promedios, NP y nota final se calculan al vuelo. Una fila en `nota` para una evaluación grupal es una excepción explícita que reemplaza a `nota_grupo`. Los grupos pertenecen a una `agrupacion`, no directamente al curso.
- **Interfaz:** patrón modelo-vista de Qt (`QAbstractTableModel` + `QTableView`, `QTreeView` para el esquema de evaluación) leyendo desde la base. Las pestañas del curso se organizan por tarea (estudiantes, grupos, notas, publicar), no por tipo de evaluación.

## Invariantes

- **Notas:** se guardan como texto decimal (`"4.3"`) y se leen como `Decimal`; nunca `round()` de Python. Los cálculos usan cada nota redondeada a 1 decimal, aunque la interfaz la muestre tal como se ingresó (se ve 5,56, se calcula con 5,6). En la interfaz y en las exportaciones para personas, el separador decimal es la coma.
- **El RUT es la clave de cruce** con los listados de la universidad: valida el dígito verificador y normaliza (sin puntos ni guión, K mayúscula).
- **Listado UFT:** se importa una sola vez, al crear el curso. Busca los encabezados por nombre, no por posición, y solo lee Apellidos, Nombres y el RUT, que viene en «Nombre de usuario» (como entero, o texto si termina en K). No se guarda el correo.
- **Retirados:** nunca se borran; se ven en gris y **nunca aparecen al entregar notas**. Publicar, exportar y estadísticas leen a los estudiantes solo con `estudiantes_activos(curso_id)`.
- **Cursos autónomos:** cada curso tiene sus propios estudiantes (`estudiante.curso_id`); un mismo RUT en dos cursos son registros independientes. No agregar lógica que cruce estudiantes entre cursos.
- **Guardar y bloqueo:** se trabaja sobre una copia local; `notas.db` (normalmente en Dropbox) solo se escribe al Guardar, de forma atómica (temporal + reemplazo). `notas.db.lock` impide que dos equipos editen la misma base. Nunca crear una base vacía sin preguntar si falta la carpeta de datos.
- **Publicar notas:** desordena con `random.SystemRandom` y entrega solo RUT completo + columnas elegidas (sin nombres ni correos).
- **Pruebas de regresión:** las notas anonimizadas del curso actual son casos de prueba del motor (por ejemplo, solemnes 4,3 y 5,6 deben dar 5,0). No se cargan en la aplicación. `*.db`, `*.xlsx`, `*.csv`, `datos/` y `publicaciones/` están en `.gitignore`: nunca subas datos reales de estudiantes.

Las fórmulas exactas del esquema actual (pesos 36/14/20/30, NP, umbrales de eximición, nota requerida en el examen) están en la sección «Reglas de cálculo actuales» de `docs/design.md`.
