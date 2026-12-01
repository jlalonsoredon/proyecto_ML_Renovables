// Pruebas de la spec 024: la BD versionada como volcado SQL.
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const testDir = dirname(fileURLToPath(import.meta.url));
const backendDir = resolve(testDir, "..");
const rootDir = resolve(backendDir, "..");
const probeScript = resolve(testDir, "logic_probe.py");
const windowsPython = resolve(rootDir, ".venv/Scripts/python.exe");
const unixPython = resolve(rootDir, ".venv/bin/python");
const python = process.env.PYTHON
  || (existsSync(windowsPython) ? windowsPython : null)
  || (existsSync(unixPython) ? unixPython : "python");

function probe(request) {
  const env = { ...process.env, PYTHONDONTWRITEBYTECODE: "1", PYTHONIOENCODING: "utf-8" };
  for (const key of ["AEMET_API_KEY", "REE_API_KEY", "ESIOS_TOKEN", "RENDER_API_KEY", "REFRESH_TOKEN"]) delete env[key];
  const result = spawnSync(python, [probeScript], {
    cwd: backendDir, env, input: JSON.stringify(request), encoding: "utf8", maxBuffer: 32 * 1024 * 1024,
  });
  assert.equal(result.error, undefined, `No se pudo ejecutar el adaptador Python: ${result.error?.message}`);
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

function carpeta(t) {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-volcado-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

const GENERACION = [
  ["2026-11-01T23:00:00Z", "Eólica", "Renovable", 50875.0, 0.3],
  ["2026-11-02T23:00:00Z", "Eólica", "Renovable", 61234.5, 0.4],
];

test("CA-4: sin BD, el arranque la crea desde el volcado", (t) => {
  const dir = carpeta(t);
  const r = probe({
    action: "dump_seed", db_path: resolve(dir, "nueva.db"), dump_dir: resolve(dir, "volcado"),
    volcado: GENERACION,
  });
  assert.equal(r.cargado, true);
  assert.equal(r.conteos.generacion, 2);
  assert.deepEqual(r.generacion.map((f) => f[3]), [50875.0, 61234.5]);
  // El esquema que deja el arranque vuelve a dar las mismas cabeceras del volcado.
  assert.equal(r.cabeceras_estables, true);
});

test("CA-4: con BD, el volcado completa las filas y manda en las que coinciden", (t) => {
  const dir = carpeta(t);
  const r = probe({
    action: "dump_seed", db_path: resolve(dir, "existente.db"), dump_dir: resolve(dir, "volcado"),
    volcado: GENERACION,
    existente: [
      ["2026-10-31T23:00:00Z", "Eólica", "Renovable", 40000.0, 0.2],
      ["2026-11-02T23:00:00Z", "Eólica", "Tiempo real REE", 1.0, null],
    ],
  });
  assert.equal(r.cargado, true);
  assert.equal(r.conteos.generacion, 3);
  assert.deepEqual(r.generacion.map((f) => [f[0].slice(0, 10), f[2], f[3]]), [
    ["2026-10-31", "Renovable", 40000.0],
    ["2026-11-01", "Renovable", 50875.0],
    ["2026-11-02", "Renovable", 61234.5],
  ]);
});

test("CA-4: sin volcado, el esquema queda vacío y se avisa", (t) => {
  const dir = carpeta(t);
  const r = probe({ action: "dump_seed", db_path: resolve(dir, "vacia.db"), dump_dir: resolve(dir, "no-existe") });
  assert.equal(r.cargado, false);
  assert.equal(r.conteos.generacion, 0);
  assert.match(r.avisos.join("\n"), /volcado/i);
});

test("CA-4: el volcado versionado se carga entero", (t) => {
  const dir = carpeta(t);
  const r = probe({ action: "dump_seed", db_path: resolve(dir, "real.db"), dump_dir: resolve(backendDir, "data/volcado") });
  assert.equal(r.cargado, true);
  for (const tabla of ["generacion", "aemet_diario", "prediccion_diaria", "prediccion_propia"]) {
    const texto = readFileSync(resolve(backendDir, `data/volcado/${tabla}.sql`), "utf8");
    const filas = texto.split(/\r?\n/).filter((l) => l.startsWith("INSERT")).length;
    assert.equal(r.conteos[tabla], filas, tabla);
  }
});

test("CA-5: GET /api/internal/dump exige el token", (t) => {
  const dir = carpeta(t);
  const base = { action: "internal_dump", db_path: resolve(dir, "d.db"), token: "secreto", filas: GENERACION };
  assert.equal(probe({ ...base, authorization: null }).status, 401);
  assert.equal(probe({ ...base, authorization: "Bearer otro" }).status, 401);
  assert.equal(probe({ ...base, token: "", authorization: "Bearer secreto" }).status, 503);
  const ok = probe({ ...base, authorization: "Bearer secreto" });
  assert.equal(ok.status, 200);
  assert.deepEqual(Object.keys(ok.body.tablas).sort(), ["aemet_diario", "generacion", "prediccion_diaria", "prediccion_propia"]);
  assert.equal(ok.body.filas.generacion, 2);
  assert.match(ok.body.tablas.generacion, /^-- Volcado de la tabla generacion/);
  assert.equal(ok.body.tablas.generacion.split("\n").filter((l) => l.startsWith("INSERT")).length, 2);
});
