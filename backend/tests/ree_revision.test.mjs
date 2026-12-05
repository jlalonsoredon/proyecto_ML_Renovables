// Pruebas de la spec 027: revisiones de REData en los últimos días.
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, rmSync } from "node:fs";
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
  for (const key of ["AEMET_API_KEY", "REE_API_KEY", "ESIOS_TOKEN", "RENDER_API_KEY"]) delete env[key];
  const result = spawnSync(python, [probeScript], {
    cwd: backendDir, env, input: JSON.stringify(request), encoding: "utf8", maxBuffer: 8 * 1024 * 1024,
  });
  assert.equal(result.error, undefined, `No se pudo ejecutar el adaptador Python: ${result.error?.message}`);
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

function carpeta(t) {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-revision-027-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

const PUBLICADO = {
  "2026-11-24": 100000, "2026-11-25": 110000, "2026-11-26": 120000, "2026-11-27": 130000,
  "2026-11-28": 140000, "2026-11-29": 150000,
};
const REVISADO = {
  "2026-11-24": 101000, "2026-11-25": 111000, "2026-11-26": 121000, "2026-11-27": 131000,
  "2026-11-28": 141000, "2026-11-29": 151000,
};

function dosEjecuciones(t, revisarDias, revision = REVISADO) {
  return probe({
    action: "ree_realtime_integration",
    db_path: resolve(carpeta(t), "ree.db"),
    hoy: "2026-11-30",
    dias: 6,
    revisar_dias: revisarDias,
    ejecuciones: [{ redata: PUBLICADO, tiempo_real: {} }, { redata: revision, tiempo_real: {} }],
  });
}

const valores = (ejecucion) => Object.fromEntries(ejecucion.filas.map((f) => [f.fecha, f.valor]));

test("CA-1: con revisar_dias=4 se sustituyen los 4 últimos días y no los anteriores", (t) => {
  const [, segunda] = dosEjecuciones(t, 4);
  assert.deepEqual(valores(segunda), {
    "2026-11-24": 100000, "2026-11-25": 110000,
    "2026-11-26": 121000, "2026-11-27": 131000, "2026-11-28": 141000, "2026-11-29": 151000,
  });
  assert.deepEqual(segunda.redata_pedidos, [["2026-11-26", "2026-11-29"]]);
  assert.deepEqual(segunda.tiempo_real_pedidos, []);
});

test("CA-2: por defecto no se vuelve a pedir una ventana completa", (t) => {
  const [, segunda] = dosEjecuciones(t, 0);
  assert.deepEqual(valores(segunda), PUBLICADO);
  assert.deepEqual(segunda.redata_pedidos, []);
});

test("CA-3: un día de la revisión sin dato en REData conserva su valor y no usa el tiempo real", (t) => {
  const { "2026-11-29": _omitido, ...sinUltimo } = REVISADO;
  const [, segunda] = dosEjecuciones(t, 4, sinUltimo);
  assert.equal(valores(segunda)["2026-11-29"], 150000);
  assert.equal(valores(segunda)["2026-11-28"], 141000);
  assert.ok(segunda.filas.every((f) => f.tipo === "Renovable"));
  assert.deepEqual(segunda.tiempo_real_pedidos, []);
});

test("CA-4: la reconciliación actualiza el real revisado de los últimos días", (t) => {
  const r = probe({
    action: "reconcile_revision",
    db_path: resolve(carpeta(t), "r.db"),
    hoy: "2026-11-30",
    revisar_dias: 4,
    generacion: { "2026-11-20": 90000, "2026-11-27": 131000, "2026-11-28": 140000, "2026-11-29": 151000 },
    predicciones: [
      // [fecha_objetivo, prediccion_mwh, real_mwh guardado]
      ["2026-11-20", 80000, 85000],   // antigua: no se toca aunque difiera
      ["2026-11-27", 120000, 130000], // revisada: 131000
      ["2026-11-28", 150000, 140000], // sin cambio: no cuenta
      ["2026-11-29", 160000, null],   // sin real: se rellena como siempre
    ],
  });
  assert.equal(r.actualizadas, 2);
  assert.deepEqual(r.reales, {
    "2026-11-20": [85000, 5000],
    "2026-11-27": [131000, 11000],
    "2026-11-28": [140000, -10000],
    "2026-11-29": [151000, -9000],
  });
});
