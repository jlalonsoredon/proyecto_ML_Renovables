"""Volcado SQL determinista de la BD (spec 024).

La BD vive en git como un archivo de texto por tabla: esquema y una línea
`INSERT` por fila, ordenada por la clave primaria. El mismo contenido produce
siempre los mismos bytes, así que un día nuevo solo añade o cambia unas pocas
líneas en el diff. La copia del backend (`backend/app/services/db_dump.py`)
debe ser idéntica (prueba de paridad).
"""

import math

TABLAS = ("generacion", "aemet_diario", "prediccion_diaria", "prediccion_propia")

# D-24-2: el parte en bruto (~11 KB por fila) solo sirve de auditoría.
COLUMNAS_OMITIDAS = {"prediccion_diaria": ("parte_json",)}


def _normalize(sql: str) -> str:
    return " ".join(sql.split())


def _if_not_exists(sql: str, prefijo: str) -> str:
    sql = _normalize(sql)
    if sql.upper().startswith(prefijo) and "IF NOT EXISTS" not in sql.upper()[: len(prefijo) + 15]:
        return f"{prefijo} IF NOT EXISTS{sql[len(prefijo):]}"
    return sql


def _literal(valor) -> str:
    """Literal SQL de un valor de SQLite, reproducible y en una sola línea."""
    if valor is None:
        return "NULL"
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float):
        if math.isinf(valor):
            return "9e999" if valor > 0 else "-9e999"
        return repr(valor)
    if isinstance(valor, bytes):
        return f"X'{valor.hex()}'"
    texto = "'" + str(valor).replace("'", "''") + "'"
    # Los saltos de línea se escriben como char(): una fila, una línea.
    return texto.replace("\r", "'||char(13)||'").replace("\n", "'||char(10)||'")


def dump_table(conn, tabla: str) -> str:
    """Texto del volcado de `tabla`: cabecera, esquema e INSERT ordenados por clave."""
    info = conn.execute(f'PRAGMA table_info("{tabla}")').fetchall()
    if not info:
        raise ValueError(f"La tabla {tabla} no existe")
    columnas = [fila[1] for fila in info]
    clave = [fila[1] for fila in sorted((f for f in info if f[5]), key=lambda f: f[5])] or columnas
    omitidas = COLUMNAS_OMITIDAS.get(tabla, ())

    sql_tabla = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (tabla,)
    ).fetchone()[0]
    indices = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ?"
        " AND sql IS NOT NULL ORDER BY name",
        (tabla,),
    ).fetchall()

    lineas = [
        f"-- Volcado de la tabla {tabla} (spec 024). Generado por db_dump.py: no editar a mano.",
        f"-- tabla: {tabla}",
        f"-- columnas: {', '.join(columnas)}",
        f"-- clave: {', '.join(clave)}",
        _if_not_exists(sql_tabla, "CREATE TABLE") + ";",
    ]
    for (sql_indice,) in indices:
        prefijo = "CREATE UNIQUE INDEX" if _normalize(sql_indice).upper().startswith("CREATE UNIQUE") else "CREATE INDEX"
        lineas.append(_if_not_exists(sql_indice, prefijo) + ";")

    seleccion = ", ".join("NULL" if c in omitidas else f'"{c}"' for c in columnas)
    orden = ", ".join(f'"{c}"' for c in clave)
    for fila in conn.execute(f'SELECT {seleccion} FROM "{tabla}" ORDER BY {orden}'):
        valores = ", ".join(_literal(valor) for valor in fila)
        lineas.append(f'INSERT OR REPLACE INTO "{tabla}" VALUES({valores});')
    return "\n".join(lineas) + "\n"


def load_dump(conn, textos) -> None:
    """Carga los volcados en una sola transacción: o entran todos o ninguno.

    Crea las tablas e índices que falten y añade o sustituye las filas por
    clave: el volcado manda sobre lo que ya hubiera en la BD.
    """
    script = "".join(textos)
    if conn.in_transaction:
        conn.commit()
    try:
        conn.executescript("BEGIN;\n" + script + "\nCOMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
