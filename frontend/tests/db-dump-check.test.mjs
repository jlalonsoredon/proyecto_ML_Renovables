// Spec 024, V15: el volcado nuevo de la BD nunca puede perder datos del versionado.
import test from "node:test";
import assert from "node:assert/strict";
import { DUMP_TABLES, checkDumpUpdate, parseDump } from "../src/utils/db-dump-check.mjs";

function volcado(tabla, filas, columnas = "datetime, tecnologia, tipo, valor_MWh, porcentaje", clave = "datetime, tecnologia") {
  return [
    `-- Volcado de la tabla ${tabla} (spec 024). Generado por db_dump.py: no editar a mano.`,
    `-- tabla: ${tabla}`,
    `-- columnas: ${columnas}`,
    `-- clave: ${clave}`,
    `CREATE TABLE IF NOT EXISTS ${tabla} ( datetime TEXT NOT NULL );`,
    ...filas.map((f) => `INSERT OR REPLACE INTO "${tabla}" VALUES(${f});`),
    "",
  ].join("\n");
}

const F1 = "'2026-11-01T23:00:00Z', 'Eólica', 'Renovable', 50875.0, 0.3";
const F2 = "'2026-11-02T23:00:00Z', 'Eólica', 'Renovable', 61234.5, 0.4";
const F2_RT = "'2026-11-02T23:00:00Z', 'Eólica', 'Tiempo real REE', 60000.0, NULL";
const F3 = "'2026-11-03T23:00:00Z', 'Eólica', 'L''Alt'||char(10)||'b, c', 1.0, NULL";

function juego(filas) {
  return Object.fromEntries(DUMP_TABLES.map((t) => [t, volcado(t, t === "generacion" ? filas : [])]));
}

test("parseDump lee cabecera, filas y claves (comillas, comas y char())", () => {
  const r = parseDump(volcado("generacion", [F1, F3]).replace(/\n/g, "\r\n"));
  assert.equal(r.tabla, "generacion");
  assert.deepEqual(r.columnas, ["datetime", "tecnologia", "tipo", "valor_MWh", "porcentaje"]);
  assert.deepEqual(r.clave, ["datetime", "tecnologia"]);
  assert.equal(r.filas, 2);
  assert.ok(r.claves.has(JSON.stringify(["'2026-11-03T23:00:00Z'", "'Eólica'"])));
});

test("V15 acepta un volcado que añade y actualiza filas", () => {
  assert.deepEqual(checkDumpUpdate(juego([F1, F2_RT]), juego([F1, F2, F3])), []);
});

test("V15 acepta el primer volcado (sin versión anterior)", () => {
  const anterior = Object.fromEntries(DUMP_TABLES.map((t) => [t, null]));
  assert.deepEqual(checkDumpUpdate(anterior, juego([F1])), []);
});

test("V15 rechaza si falta una tabla", () => {
  const nuevo = juego([F1, F2]);
  delete nuevo.aemet_diario;
  assert.match(checkDumpUpdate(juego([F1]), nuevo).join("\n"), /V15: falta la tabla aemet_diario/);
});

test("V15 rechaza menos filas o una clave desaparecida", () => {
  assert.match(checkDumpUpdate(juego([F1, F2]), juego([F1])).join("\n"), /V15: generacion tiene 1 filas, menos que las 2/);
  assert.match(checkDumpUpdate(juego([F1, F2]), juego([F1, F3])).join("\n"), /V15: generacion pierde 1 clave/);
});

test("V15 rechaza otro esquema o un texto que no es un volcado", () => {
  const otro = juego([F1, F2]);
  otro.generacion = volcado("generacion", [F1, F2], "datetime, tecnologia, valor_MWh");
  assert.match(checkDumpUpdate(juego([F1]), otro).join("\n"), /V15: generacion cambia de columnas/);
  const roto = juego([F1]);
  roto.generacion = "<html>error</html>";
  assert.match(checkDumpUpdate(juego([F1]), roto).join("\n"), /V15: generacion no es un volcado/);
});
