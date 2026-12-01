"""Pruebas del volcado SQL de la BD (spec 024, CA-1 y CA-2)."""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import db_dump  # noqa: E402

ESQUEMA = """
CREATE TABLE generacion (
    datetime    TEXT NOT NULL,
    tecnologia  TEXT NOT NULL,
    tipo        TEXT,
    valor_MWh   REAL,
    porcentaje  REAL,
    PRIMARY KEY (datetime, tecnologia)
);
CREATE INDEX idx_datetime ON generacion (datetime);
CREATE TABLE aemet_diario (
    fecha TEXT NOT NULL, indicativo TEXT NOT NULL, nombre TEXT, provincia TEXT,
    tmed REAL, tmin REAL, tmax REAL, velmedia REAL, racha REAL, prec REAL, sol REAL,
    PRIMARY KEY (fecha, indicativo)
);
CREATE TABLE prediccion_diaria (
    fuente TEXT NOT NULL, elaborado TEXT NOT NULL, objetivo TEXT NOT NULL,
    ubicacion TEXT NOT NULL, uso TEXT, viento_ms REAL, racha_ms REAL, tmax REAL,
    tmin REAL, tmed REAL, sol REAL, tramos_cielo TEXT, orto REAL, ocaso REAL,
    uv_max REAL, eolica_mwh REAL, parte_json TEXT, capturado_en TEXT NOT NULL,
    PRIMARY KEY (fuente, elaborado, objetivo, ubicacion)
);
CREATE TABLE prediccion_propia (
    fecha_objetivo TEXT NOT NULL, fecha_emision TEXT NOT NULL, emitida_en TEXT NOT NULL,
    prediccion_mwh REAL NOT NULL, modelo TEXT NOT NULL, n_variables INTEGER NOT NULL,
    vector_entrada TEXT, origenes TEXT, real_mwh REAL, error_mwh REAL,
    PRIMARY KEY (fecha_objetivo, fecha_emision)
);
"""

GENERACION = [
    ("2026-11-02T23:00:00Z", "Eólica", "Peninsular", 61234.5, 0.41),
    ("2026-11-01T23:00:00Z", "Eólica", "Peninsular", 50875.0, 0.3333333333333333),
    ("2026-11-01T23:00:00Z", "Solar fotovoltaica", None, 12000.0, None),
]


def bd(filas=GENERACION):
    conn = sqlite3.connect(":memory:")
    conn.executescript(ESQUEMA)
    conn.executemany("INSERT INTO generacion VALUES (?, ?, ?, ?, ?)", filas)
    conn.execute(
        "INSERT INTO aemet_diario VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        ("2026-11-01", "9299X", "TARAZONA", "ZARAGOZA", 9.5, 4.0, 15.0, 4.2, 12.8, 0.0, None),
    )
    conn.execute(
        "INSERT INTO prediccion_diaria (fuente, elaborado, objetivo, ubicacion, uso, viento_ms,"
        " tramos_cielo, parte_json, capturado_en) VALUES (?,?,?,?,?,?,?,?,?)",
        ("aemet", "2026-11-01T10:00:00", "2026-11-02", "nacional", "eolica", 5.25,
         '["11", "12n"]', '{"parte": "con comillas \'simples\'"}', "2026-11-01T10:05:00"),
    )
    conn.execute(
        "INSERT INTO prediccion_propia VALUES (?,?,?,?,?,?,?,?,?,?)",
        ("2026-11-02", "2026-11-01", "2026-11-01T11:27:00+01:00", 60000.0,
         "Linear Regression", 19, '{"velmedia": 4.2}', None, 61234.5, 1234.5),
    )
    return conn


def volcado(conn):
    return {tabla: db_dump.dump_table(conn, tabla) for tabla in db_dump.TABLAS}


class TestDeterminismo(unittest.TestCase):
    """CA-1: el mismo contenido da los mismos bytes; una fila nueva, una línea."""

    def test_el_orden_de_insercion_no_cambia_el_volcado(self):
        self.assertEqual(
            db_dump.dump_table(bd(GENERACION), "generacion"),
            db_dump.dump_table(bd(list(reversed(GENERACION))), "generacion"),
        )

    def test_las_filas_salen_ordenadas_por_clave(self):
        lineas = [
            linea for linea in db_dump.dump_table(bd(), "generacion").splitlines()
            if linea.startswith("INSERT")
        ]
        self.assertEqual(len(lineas), 3)
        self.assertIn("2026-11-01T23:00:00Z', 'Eólica'", lineas[0])
        self.assertIn("'Solar fotovoltaica'", lineas[1])
        self.assertIn("2026-11-02T23:00:00Z", lineas[2])

    def test_una_fila_nueva_solo_anade_su_linea(self):
        antes = db_dump.dump_table(bd(), "generacion").splitlines()
        conn = bd()
        conn.execute(
            "INSERT INTO generacion VALUES ('2026-11-03T23:00:00Z', 'Eólica', 'Peninsular', 70000.0, 0.5)"
        )
        despues = db_dump.dump_table(conn, "generacion").splitlines()
        self.assertEqual(len(despues), len(antes) + 1)
        self.assertEqual([linea for linea in despues if linea not in antes], [despues[-1]])

    def test_actualizar_una_fila_cambia_solo_su_linea(self):
        antes = db_dump.dump_table(bd(), "generacion").splitlines()
        conn = bd()
        conn.execute(
            "UPDATE generacion SET tipo = 'Tiempo real REE' WHERE datetime LIKE '2026-11-02%'"
        )
        despues = db_dump.dump_table(conn, "generacion").splitlines()
        self.assertEqual(len(despues), len(antes))
        self.assertEqual(sum(a != d for a, d in zip(antes, despues)), 1)

    def test_cabecera_con_tabla_columnas_y_clave(self):
        texto = db_dump.dump_table(bd(), "generacion")
        self.assertIn("-- tabla: generacion\n", texto)
        self.assertIn("-- columnas: datetime, tecnologia, tipo, valor_MWh, porcentaje\n", texto)
        self.assertIn("-- clave: datetime, tecnologia\n", texto)
        self.assertTrue(texto.endswith("\n"))
        self.assertNotIn("\r", texto)


class TestIdaYVuelta(unittest.TestCase):
    """CA-2: cargar el volcado reproduce la BD, salvo `parte_json`."""

    def test_reconstruye_las_cuatro_tablas(self):
        origen = bd()
        textos = volcado(origen)
        destino = sqlite3.connect(":memory:")
        db_dump.load_dump(destino, textos.values())
        for tabla in db_dump.TABLAS:
            consulta = f"SELECT * FROM {tabla} ORDER BY 1, 2"
            filas_origen = origen.execute(consulta).fetchall()
            filas_destino = destino.execute(consulta).fetchall()
            if tabla == "prediccion_diaria":
                columna = [d[1] for d in origen.execute("PRAGMA table_info(prediccion_diaria)")].index("parte_json")
                filas_origen = [fila[:columna] + (None,) + fila[columna + 1:] for fila in filas_origen]
            self.assertEqual(filas_origen, filas_destino, tabla)
        # Volcar de nuevo da el mismo texto.
        self.assertEqual(volcado(destino), textos)

    def test_conserva_indices_y_tipos(self):
        destino = sqlite3.connect(":memory:")
        db_dump.load_dump(destino, volcado(bd()).values())
        indices = {fila[0] for fila in destino.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")}
        self.assertIn("idx_datetime", indices)
        self.assertEqual(
            destino.execute("SELECT typeof(n_variables), typeof(prediccion_mwh) FROM prediccion_propia").fetchone(),
            ("integer", "real"),
        )

    def test_parte_json_no_pasa_al_volcado(self):
        self.assertNotIn("con comillas", db_dump.dump_table(bd(), "prediccion_diaria"))

    def test_textos_con_comillas_y_saltos_de_linea(self):
        conn = bd()
        conn.execute("UPDATE aemet_diario SET nombre = ?", ("L'ALT\nSEGUNDA",))
        texto = db_dump.dump_table(conn, "aemet_diario")
        self.assertEqual(sum(linea.startswith("INSERT") for linea in texto.splitlines()), 1)
        destino = sqlite3.connect(":memory:")
        db_dump.load_dump(destino, [texto])
        self.assertEqual(destino.execute("SELECT nombre FROM aemet_diario").fetchone()[0], "L'ALT\nSEGUNDA")

    def test_cargar_sobre_una_bd_con_datos_completa_y_sustituye(self):
        destino = bd([GENERACION[0]])
        destino.execute("UPDATE generacion SET valor_MWh = 1.0")
        db_dump.load_dump(destino, [db_dump.dump_table(bd(), "generacion")])
        filas = destino.execute("SELECT datetime, tecnologia, valor_MWh FROM generacion ORDER BY 1, 2").fetchall()
        self.assertEqual(len(filas), 3)
        self.assertEqual(filas[-1][2], 61234.5)

    def test_la_carga_es_atomica(self):
        destino = sqlite3.connect(":memory:")
        roto = db_dump.dump_table(bd(), "generacion") + "INSERT OR REPLACE INTO generacion VALUES(1);\n"
        with self.assertRaises(sqlite3.Error):
            db_dump.load_dump(destino, [roto])
        self.assertEqual(
            destino.execute("SELECT count(*) FROM sqlite_master WHERE name = 'generacion'").fetchone()[0], 0
        )


class TestParidad(unittest.TestCase):
    """CA-3: la copia del backend es idéntica al módulo de `src` salvo el docstring."""

    def test_la_copia_del_backend_es_identica(self):
        import ast

        def sin_docstring(ruta):
            arbol = ast.parse(ruta.read_text(encoding="utf-8"))
            if arbol.body and isinstance(arbol.body[0], ast.Expr) and isinstance(arbol.body[0].value, ast.Constant):
                arbol.body = arbol.body[1:]
            return ast.dump(arbol)

        raiz = Path(__file__).resolve().parents[3]
        copia = raiz / "backend" / "app" / "services" / "db_dump.py"
        self.assertTrue(copia.exists(), copia)
        self.assertEqual(sin_docstring(raiz / "src" / "pipeline" / "db_dump.py"), sin_docstring(copia))


if __name__ == "__main__":
    unittest.main()
