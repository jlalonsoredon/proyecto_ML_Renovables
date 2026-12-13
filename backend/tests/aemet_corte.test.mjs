// Pruebas de la spec 030: AEMET sin días sin publicar y con corte tras fallos seguidos.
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
  const dir = mkdtempSync(resolve(tmpdir(), "aero-backfill-026-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

const TODAS = ["4589X", "8175", "3013", "6001", "9299X", "9031C", "3469A", "4452", "7228", "5783", "9434"];
const sin = (...quitar) => TODAS.filter((e) => !quitar.includes(e));

test("CA-1: el backfill no pide días posteriores a hoy − 3", (t) => {
  const llamadas = probe({
    action: "aemet_backfill_estaciones",
    db_path: resolve(carpeta(t), "b.db"),
    hoy: "2026-12-09", dias: 10, filas: {},
  });
  // Spec 034: una petición de rango por estación, de hoy − 10 a hoy − 3.
  assert.equal(llamadas.length, 11);
  assert.ok(llamadas.every(([, desde, hasta]) => desde === "2026-11-29" && hasta === "2026-12-06"));
});

test("CA-2: la tarea diaria pide hoy − 3 y solo las estaciones que faltan", (t) => {
  const pedir = (filas) => probe({
    action: "download_aemet_data_dia", db_path: resolve(carpeta(t), "d.db"), hoy: "2026-12-09", filas,
  });
  const vacio = pedir({});
  assert.equal(vacio.fecha, "2026-12-06");
  assert.deepEqual(vacio.llamadas, [["2026-12-06", TODAS]]);
  assert.deepEqual(pedir({ "2026-12-06": sin("8175") }).llamadas, [["2026-12-06", ["8175"]]]);
  const completo = pedir({ "2026-12-06": TODAS });
  assert.deepEqual(completo.llamadas, []);
  assert.equal(completo.estado, "ok");
});

test("CA-3: sin red, 3 peticiones y pausa; la previsión no pide nada durante la pausa", () => {
  const [diario, prevision] = probe({
    action: "aemet_corte", respuestas: ["red"],
    pasos: [{ op: "diario", estaciones: TODAS }, { op: "prevision", ubicaciones: 3 }],
  });
  assert.equal(diario.peticiones, 3);
  assert.equal(diario.en_pausa, true);
  assert.equal(prevision.peticiones, 0);
});

test("CA-4: con 429 continuos, como mucho una espera de 60 s antes del corte", () => {
  const [diario, prevision] = probe({
    action: "aemet_corte", respuestas: [429],
    pasos: [{ op: "diario", estaciones: TODAS }, { op: "prevision", ubicaciones: 3 }],
  });
  assert.equal(diario.esperas_60, 1);
  assert.equal(diario.peticiones, 3);
  assert.equal(diario.en_pausa, true);
  assert.deepEqual([prevision.peticiones, prevision.esperas_60], [0, 0]);
});

test("CA-5: una respuesta normal reinicia el contador y la pausa termina a los 30 minutos", () => {
  const [primero, pausa, minuto29, enPausa, minuto31, otraVez] = probe({
    action: "aemet_corte",
    // red, red, ok, red, red: no corta; el tercer fallo seguido sí. Después, ok.
    respuestas: ["red", "red", 200, "red", "red", "red", 200],
    pasos: [
      { op: "diario", estaciones: ["4589X", "8175", "3013", "6001", "9299X"] },
      { op: "diario", estaciones: ["4452"] },
      { op: "avanzar", min: 29 },
      { op: "diario", estaciones: ["7228"] },
      { op: "avanzar", min: 2 },
      { op: "diario", estaciones: ["5783"] },
    ],
  });
  assert.deepEqual([primero.peticiones, primero.en_pausa], [5, false]);
  assert.deepEqual([pausa.peticiones, pausa.en_pausa], [1, true]);
  assert.equal(minuto29.en_pausa, true);
  assert.equal(enPausa.peticiones, 0);
  assert.equal(minuto31.en_pausa, false);
  assert.deepEqual([otraVez.peticiones, otraVez.en_pausa], [1, false]);
});
