"""Pruebas del esquema SQLite y de la conexión. Datos ficticios."""

import sqlite3

import pytest

from pynotas.db.conexion import (
    EN_MEMORIA,
    VERSION_ESQUEMA,
    BaseIncompatible,
    BaseNoEncontrada,
    abrir,
)

TABLAS = {
    "curso",
    "estudiante",
    "agrupacion",
    "evaluacion",
    "regla",
    "plantilla",
    "grupo",
    "grupo_miembro",
    "nota_grupo",
    "nota",
    "importacion",
    "publicacion",
}


@pytest.fixture
def con():
    conexion = abrir(EN_MEMORIA)
    yield conexion
    conexion.close()


def insertar(con, tabla, **campos):
    columnas = ", ".join(campos)
    marcas = ", ".join("?" for _ in campos)
    cursor = con.execute(
        f"INSERT INTO {tabla} ({columnas}) VALUES ({marcas})", tuple(campos.values())
    )
    return cursor.lastrowid


@pytest.fixture
def curso(con):
    return insertar(con, "curso", asignatura="Electricidad", nrc="1001", semestre="2026-2")


def nuevo_estudiante(con, curso, rut="123456785", **campos):
    return insertar(
        con, "estudiante", curso_id=curso, rut=rut, apellidos="Apellido Ficticio",
        nombres="Nombre", **campos,
    )  # fmt: skip


class TestApertura:
    def test_crea_las_12_tablas(self, con):
        nombres = {
            f["name"] for f in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert nombres == TABLAS

    def test_version_y_claves_foraneas(self, con):
        assert con.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
        assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1

    def test_archivo_usa_diario_clasico(self, tmp_path):
        con = abrir(tmp_path / "notas.db", crear=True)
        assert con.execute("PRAGMA journal_mode").fetchone()[0] == "delete"
        con.close()

    def test_reabrir_conserva_los_datos(self, tmp_path):
        ruta = tmp_path / "notas.db"
        con = abrir(ruta, crear=True)
        with con:
            insertar(con, "curso", asignatura="Química", nrc="2002", semestre="2026-2")
        con.close()

        con = abrir(ruta)
        assert con.execute("SELECT asignatura FROM curso").fetchone()["asignatura"] == "Química"
        con.close()

    def test_no_crea_la_base_sin_permiso(self, tmp_path):
        ruta = tmp_path / "notas.db"
        with pytest.raises(BaseNoEncontrada):
            abrir(ruta)
        assert not ruta.exists()

    def test_archivo_que_no_es_sqlite(self, tmp_path):
        ruta = tmp_path / "notas.db"
        ruta.write_text("esto no es una base")
        with pytest.raises(BaseIncompatible):
            abrir(ruta)

    def test_sqlite_ajena(self, tmp_path):
        ruta = tmp_path / "otra.db"
        ajena = sqlite3.connect(ruta)
        ajena.execute("CREATE TABLE cosa (x)")
        ajena.close()
        with pytest.raises(BaseIncompatible, match="no de PyNotas"):
            abrir(ruta)

    def test_version_mas_nueva(self, tmp_path):
        ruta = tmp_path / "notas.db"
        abrir(ruta, crear=True).close()
        futura = sqlite3.connect(ruta)
        futura.execute(f"PRAGMA user_version = {VERSION_ESQUEMA + 1}")
        futura.close()
        with pytest.raises(BaseIncompatible, match="más nueva"):
            abrir(ruta)


class TestCurso:
    def test_semestre_con_formato(self, con):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "curso", asignatura="X", nrc="1", semestre="2026-3")

    def test_nrc_unico_por_semestre(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "curso", asignatura="Otra", nrc="1001", semestre="2026-2")
        insertar(con, "curso", asignatura="Otra", nrc="1001", semestre="2027-1")

    def test_tablas_estrictas(self, con):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "curso", asignatura="X", nrc="1", semestre="2026-1", decimales="uno")

    def test_eliminar_curso_borra_todo_lo_suyo(self, con, curso):
        otro = insertar(con, "curso", asignatura="Química", nrc="2002", semestre="2026-2")
        est = nuevo_estudiante(con, curso)
        nuevo_estudiante(con, otro)  # el mismo RUT en otro curso
        raiz = insertar(
            con, "evaluacion", curso_id=curso, nombre="Nota final", tipo="ponderacion", orden=0
        )
        hoja = insertar(
            con, "evaluacion", curso_id=curso, padre_id=raiz, nombre="Examen", tipo="nota", orden=0
        )
        insertar(con, "nota", estudiante_id=est, evaluacion_id=hoja, valor="5.6")

        con.execute("DELETE FROM curso WHERE id = ?", (curso,))

        for tabla in ("evaluacion", "nota"):
            assert con.execute(f"SELECT count(*) FROM {tabla}").fetchone()[0] == 0
        restantes = con.execute("SELECT curso_id FROM estudiante").fetchall()
        assert [f["curso_id"] for f in restantes] == [otro]


class TestEstudiante:
    def test_rut_unico_dentro_del_curso(self, con, curso):
        nuevo_estudiante(con, curso)
        with pytest.raises(sqlite3.IntegrityError):
            nuevo_estudiante(con, curso)

    def test_mismo_rut_en_cursos_distintos(self, con, curso):
        otro = insertar(con, "curso", asignatura="Química", nrc="2002", semestre="2026-2")
        nuevo_estudiante(con, curso)
        nuevo_estudiante(con, otro)

    def test_requiere_curso_existente(self, con):
        with pytest.raises(sqlite3.IntegrityError):
            nuevo_estudiante(con, 999)

    def test_retirado_requiere_fecha(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            nuevo_estudiante(con, curso, estado="retirado")

    def test_activo_no_tiene_fecha_de_retiro(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            nuevo_estudiante(con, curso, fecha_retiro="2026-10-01")

    def test_retiro_y_vuelta_a_activo(self, con, curso):
        est = nuevo_estudiante(con, curso)
        con.execute(
            "UPDATE estudiante SET estado = 'retirado', fecha_retiro = '2026-10-01' WHERE id = ?",
            (est,),
        )
        con.execute(
            "UPDATE estudiante SET estado = 'activo', fecha_retiro = NULL WHERE id = ?", (est,)
        )

    def test_estado_desconocido(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            nuevo_estudiante(con, curso, estado="congelado")


class TestEvaluacion:
    def test_una_raiz_por_curso(self, con, curso):
        insertar(
            con, "evaluacion", curso_id=curso, nombre="Nota final", tipo="ponderacion", orden=0
        )
        with pytest.raises(sqlite3.IntegrityError):
            insertar(
                con, "evaluacion", curso_id=curso, nombre="Otra raíz", tipo="promedio", orden=1
            )

    def test_grupal_requiere_agrupacion(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(
                con,
                "evaluacion",
                curso_id=curso,
                nombre="Informe",
                tipo="nota",
                orden=0,
                modo="grupal",
            )

    def test_individual_no_lleva_agrupacion(self, con, curso):
        agr = insertar(con, "agrupacion", curso_id=curso, nombre="Grupos")
        with pytest.raises(sqlite3.IntegrityError):
            insertar(
                con, "evaluacion", curso_id=curso, nombre="Control", tipo="nota", orden=0,
                agrupacion_id=agr,
            )  # fmt: skip

    def test_grupal_con_agrupacion(self, con, curso):
        agr = insertar(con, "agrupacion", curso_id=curso, nombre="Grupos")
        insertar(
            con, "evaluacion", curso_id=curso, nombre="Informe", tipo="nota", orden=0,
            modo="grupal", agrupacion_id=agr,
        )  # fmt: skip

    def test_orden_unico_entre_hermanos(self, con, curso):
        raiz = insertar(
            con, "evaluacion", curso_id=curso, nombre="Nota final", tipo="ponderacion", orden=0
        )
        insertar(con, "evaluacion", curso_id=curso, padre_id=raiz, nombre="A", tipo="nota", orden=0)
        with pytest.raises(sqlite3.IntegrityError):
            insertar(
                con, "evaluacion", curso_id=curso, padre_id=raiz, nombre="B", tipo="nota", orden=0
            )

    def test_borrar_nodo_borra_su_rama(self, con, curso):
        raiz = insertar(
            con, "evaluacion", curso_id=curso, nombre="Nota final", tipo="ponderacion", orden=0
        )
        rama = insertar(
            con,
            "evaluacion",
            curso_id=curso,
            padre_id=raiz,
            nombre="Solemnes",
            tipo="promedio",
            orden=0,
        )
        insertar(
            con,
            "evaluacion",
            curso_id=curso,
            padre_id=rama,
            nombre="Solemne 1",
            tipo="nota",
            orden=0,
        )
        con.execute("DELETE FROM evaluacion WHERE id = ?", (rama,))
        assert con.execute("SELECT count(*) FROM evaluacion").fetchone()[0] == 1

    def test_tipo_y_redondeo_validos(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "evaluacion", curso_id=curso, nombre="X", tipo="suma", orden=0)
        with pytest.raises(sqlite3.IntegrityError):
            insertar(
                con,
                "evaluacion",
                curso_id=curso,
                nombre="X",
                tipo="nota",
                orden=0,
                redondeo="siempre",
            )


class TestJSON:
    def test_regla_con_json_invalido(self, con, curso):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "regla", curso_id=curso, tipo="eximicion", parametros="{no es json")

    def test_regla_con_json_valido(self, con, curso):
        insertar(con, "regla", curso_id=curso, tipo="eximicion", parametros='{"np_minima": "5.0"}')

    def test_plantilla_con_json_invalido(self, con):
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "plantilla", nombre="Química", contenido="[")


class TestGrupos:
    @pytest.fixture
    def dos_agrupaciones(self, con, curso):
        a = insertar(con, "agrupacion", curso_id=curso, nombre="Grupos")
        b = insertar(con, "agrupacion", curso_id=curso, nombre="Grupos de proyecto")
        return a, b

    def test_un_grupo_por_agrupacion(self, con, curso, dos_agrupaciones):
        a, _ = dos_agrupaciones
        g1 = insertar(con, "grupo", agrupacion_id=a, numero=1)
        g2 = insertar(con, "grupo", agrupacion_id=a, numero=2)
        est = nuevo_estudiante(con, curso)
        insertar(con, "grupo_miembro", grupo_id=g1, agrupacion_id=a, estudiante_id=est)
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "grupo_miembro", grupo_id=g2, agrupacion_id=a, estudiante_id=est)

    def test_grupos_en_agrupaciones_distintas(self, con, curso, dos_agrupaciones):
        a, b = dos_agrupaciones
        ga = insertar(con, "grupo", agrupacion_id=a, numero=1)
        gb = insertar(con, "grupo", agrupacion_id=b, numero=1)
        est = nuevo_estudiante(con, curso)
        insertar(con, "grupo_miembro", grupo_id=ga, agrupacion_id=a, estudiante_id=est)
        insertar(con, "grupo_miembro", grupo_id=gb, agrupacion_id=b, estudiante_id=est)

    def test_agrupacion_debe_ser_la_del_grupo(self, con, curso, dos_agrupaciones):
        a, b = dos_agrupaciones
        ga = insertar(con, "grupo", agrupacion_id=a, numero=1)
        est = nuevo_estudiante(con, curso)
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "grupo_miembro", grupo_id=ga, agrupacion_id=b, estudiante_id=est)

    def test_numero_de_grupo_unico(self, con, dos_agrupaciones):
        a, _ = dos_agrupaciones
        insertar(con, "grupo", agrupacion_id=a, numero=1)
        with pytest.raises(sqlite3.IntegrityError):
            insertar(con, "grupo", agrupacion_id=a, numero=1)


def test_una_importacion_por_curso(con, curso):
    insertar(con, "importacion", curso_id=curso, archivo="lista.xlsx", importadas=30, omitidas=0)
    with pytest.raises(sqlite3.IntegrityError):
        insertar(
            con, "importacion", curso_id=curso, archivo="lista.xlsx", importadas=30, omitidas=0
        )


def test_formato_de_publicacion(con, curso):
    with pytest.raises(sqlite3.IntegrityError):
        insertar(con, "publicacion", curso_id=curso, evaluaciones="[1]", formato="docx")


def test_migra_una_base_de_la_version_1(tmp_path):
    """Una notas.db de la fase 1 se actualiza sola al abrirla, sin perder datos."""
    import re
    import sqlite3

    from pynotas.db.conexion import _script_esquema

    script_v1 = re.sub(r"\n\s*capacidad INTEGER[^\n]*", "", _script_esquema())
    script_v1 = script_v1.replace(
        f"PRAGMA user_version = {VERSION_ESQUEMA};", "PRAGMA user_version = 1;"
    )
    ruta = tmp_path / "notas.db"
    vieja = sqlite3.connect(ruta)
    vieja.executescript(script_v1)
    vieja.execute("PRAGMA foreign_keys = ON")
    vieja.execute("INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '1', '2026-2')")
    vieja.execute("INSERT INTO agrupacion (curso_id, nombre) VALUES (1, 'Grupos')")
    vieja.execute("INSERT INTO grupo (agrupacion_id, numero) VALUES (1, 1)")
    vieja.commit()
    assert "capacidad" not in [c[1] for c in vieja.execute("PRAGMA table_info(grupo)")]
    vieja.close()

    con = abrir(ruta)
    assert con.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    assert dict(con.execute("SELECT numero, capacidad FROM grupo").fetchone()) == {
        "numero": 1, "capacidad": None,
    }  # fmt: skip
    with pytest.raises(sqlite3.IntegrityError):
        con.execute("UPDATE grupo SET capacidad = 0")
    con.close()


def test_migra_el_historial_de_publicaciones_de_la_version_2(tmp_path):
    """La tabla publicacion de la versión 2 se rehace con los formatos nuevos, sin perder filas."""
    import sqlite3

    from pynotas.db.conexion import _script_esquema

    viejo = """CREATE TABLE publicacion (
  id INTEGER PRIMARY KEY,
  curso_id INTEGER NOT NULL REFERENCES curso(id) ON DELETE CASCADE,
  fecha TEXT NOT NULL DEFAULT (datetime('now')),
  evaluaciones TEXT NOT NULL CHECK (json_valid(evaluaciones)),
  formato TEXT NOT NULL CHECK (formato IN ('html','xlsx','pdf','csv'))
) STRICT;"""
    script = _script_esquema()
    inicio = script.index("CREATE TABLE publicacion (")
    fin = script.index(") STRICT;", inicio) + len(") STRICT;")
    script_v2 = script[:inicio] + viejo + script[fin:]
    script_v2 = script_v2.replace(
        f"PRAGMA user_version = {VERSION_ESQUEMA};", "PRAGMA user_version = 2;"
    )
    ruta = tmp_path / "notas.db"
    vieja = sqlite3.connect(ruta)
    vieja.executescript(script_v2)
    vieja.execute("INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '1', '2026-2')")
    vieja.execute(
        "INSERT INTO publicacion (curso_id, fecha, evaluaciones, formato) "
        "VALUES (1, '2026-10-01 10:00:00', '[\"e1\"]', 'pdf')"
    )
    vieja.commit()
    vieja.close()

    con = abrir(ruta)
    assert con.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    fila = dict(con.execute("SELECT * FROM publicacion").fetchone())
    assert fila["formato"] == "pdf" and fila["estudiantes"] == 0 and fila["provisorios"] == 0
    con.execute(
        "INSERT INTO publicacion (curso_id, evaluaciones, formato) VALUES (1, '[]', 'chamilo')"
    )
    con.execute("DELETE FROM curso")  # sigue borrándose con el curso
    assert con.execute("SELECT count(*) FROM publicacion").fetchone()[0] == 0


def test_migra_las_reglas_de_la_version_3(tmp_path):
    """La tabla regla se rehace para aceptar puntos extra, sin perder reglas."""
    import sqlite3

    from pynotas.db.conexion import _script_esquema

    script = (
        _script_esquema()
        .replace(
            "CHECK (tipo IN ('recuperativa','eximicion','nota_requerida','puntos_extra'))",
            "CHECK (tipo IN ('recuperativa','eximicion','nota_requerida'))",
        )
        .replace(f"PRAGMA user_version = {VERSION_ESQUEMA};", "PRAGMA user_version = 3;")
    )
    ruta = tmp_path / "notas.db"
    vieja = sqlite3.connect(ruta)
    vieja.executescript(script)
    vieja.execute("INSERT INTO curso (asignatura, nrc, semestre) VALUES ('X', '1', '2026-2')")
    vieja.execute(
        "INSERT INTO regla (curso_id, tipo, parametros) VALUES (1, 'nota_requerida', '{}')"
    )
    vieja.commit()
    with pytest.raises(sqlite3.IntegrityError):
        vieja.execute(
            "INSERT INTO regla (curso_id, tipo, parametros) VALUES (1, 'puntos_extra', '{}')"
        )
    vieja.close()

    con = abrir(ruta)
    assert con.execute("PRAGMA user_version").fetchone()[0] == VERSION_ESQUEMA
    assert con.execute("SELECT tipo FROM regla").fetchone()[0] == "nota_requerida"
    con.execute("INSERT INTO regla (curso_id, tipo, parametros) VALUES (1, 'puntos_extra', '{}')")
