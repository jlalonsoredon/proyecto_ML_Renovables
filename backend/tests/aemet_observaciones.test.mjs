// Pruebas de la spec 023: observaciones de AEMET durables en el snapshot.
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
  const dir = mkdtempSync(resolve(tmpdir(), "aero-obs-aemet-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

const EOLICAS = ["4589X", "8175", "3013", "6001", "9299X", "9031C"];
const SOLARES = ["3469A", "4452", "7228", "5783", "9434"];

function filasDia(fecha, i = 0) {
  return [
    ...EOLICAS.map((indicativo, k) => ({ fecha, indicativo, velmedia: 2 + k + i / 10, racha: 8 + k, tmed: 10, sol: null })),
    ...SOLARES.map((indicativo, k) => ({ fecha, indicativo, velmedia: null, racha: null, tmed: 12 + k, sol: 5 + k + i / 10 })),
  ];
}

test("CA-1: el backfill salta los días que la restauración repone mientras descarga", (t) => {
  const dir = carpeta(t);
  const llamadas = probe({
    action: "aemet_backfill_order",
    db_path: resolve(dir, "b.db"),
    // Spec 030: la ventana termina en hoy − 3 (aquí 26-30/11).
    hoy: "2026-12-03",
    dias: 7,
    completos: ["2026-11-28"],
    repuestos_durante: ["2026-11-26", "2026-11-27", "2026-11-29", "2026-11-30"],
  });
  // Spec 034: una petición de rango por estación. La primera estación pide el
  // rango; la restauración repone el resto de días y las demás ya no piden nada.
  assert.deepEqual(llamadas, [["4589X", "2026-11-26", "2026-11-30"]]);
});

test("CA-2 y CA-3: el archivo de observaciones se restaura igual, filtrado e idempotente", (t) => {
  const dir = carpeta(t);
  const filas = [];
  for (let d = 20; d <= 30; d += 1) filas.push(...filasDia(`2026-11-${d}`, d));
  filas.push(...filasDia("2026-10-01")); // fuera de la ventana de 35 días
  const result = probe({
    action: "observation_archive",
    db_origen: resolve(dir, "origen.db"),
    db_destino: resolve(dir, "destino.db"),
    hoy: "2026-12-01",
    filas,
    filas_malas: [
      { fecha: "2026-11-25", indicativo: "XXXX", velmedia: 3, racha: 8, sol: null, tmed: null },
      { fecha: "2026-12-05", indicativo: "6001", velmedia: 3, racha: 8, sol: null, tmed: null },
      { fecha: "2026-11-25", indicativo: "8175", velmedia: "abc", racha: 8, sol: null, tmed: null },
      { fecha: "2026-11-19", indicativo: "8175", velmedia: 3, racha: 8, sol: null, tmed: null, extra: 1, nombre: "x" },
    ],
  });
  assert.equal(result.archivo.aemet.length, 11 * 11);
  assert.deepEqual(Object.keys(result.archivo.aemet[0]).sort(), ["fecha", "indicativo", "racha", "sol", "tmed", "velmedia"]);
  assert.ok(result.archivo.aemet.every((f) => f.fecha >= "2026-10-27" && f.fecha <= "2026-11-30"));
  // Solo la última fila mala es válida (día de la ventana sin datos en origen).
  assert.equal(result.primera, 11 * 11 + 1);
  assert.equal(result.segunda, 0);
  assert.equal(result.solar_igual, true);
  assert.equal(result.sin_snapshot, 0);
});

test("CA-2: restaurar sin filas extra reproduce exactamente las observaciones diarias", (t) => {
  const dir = carpeta(t);
  const filas = [];
  for (let d = 24; d <= 30; d += 1) filas.push(...filasDia(`2026-11-${d}`, d));
  const result = probe({
    action: "observation_archive",
    db_origen: resolve(dir, "origen.db"),
    db_destino: resolve(dir, "destino.db"),
    hoy: "2026-12-01",
    filas,
  });
  assert.equal(result.viento_igual, true);
  assert.equal(result.solar_igual, true);
});

test("CA-4: V14 acepta un archivo correcto, rechaza uno mal formado y no exige el bloque", () => {
  const fila = { fecha: "2026-11-30", indicativo: "6001", velmedia: 3, racha: 8, sol: null, tmed: 10 };
  const result = probe({
    action: "validate_observation_archive",
    hoy: "2026-12-01",
    snapshot_path: resolve(backendDir, "..", "frontend", "src", "data", "forecast-snapshot.json"),
    bloques: [
      { aemet: [fila] },
      "no es un objeto",
      { aemet: "no es una lista" },
      { aemet: [{ ...fila, fecha: "2026-09-01" }] },
      { aemet: [{ ...fila, indicativo: "" }] },
      { aemet: [{ ...fila, velmedia: "abc" }] },
      { aemet: Array.from({ length: 601 }, () => fila) },
    ],
  });
  const [bueno, ...malos] = result.problemas;
  assert.deepEqual(bueno, []);
  for (const problemas of malos) {
    assert.ok(problemas.length > 0 && problemas.every((p) => p.startsWith("V14")), JSON.stringify(problemas));
  }
  assert.ok(!result.sin_bloque.some((p) => p.startsWith("V14")));
  assert.ok(result.bloque_malo.some((p) => p.startsWith("V14")));
});

test("CA-5: el histórico lleva sol y tmed observados", (t) => {
  const dir = carpeta(t);
  const result = probe({
    action: "historico_solar",
    db_path: resolve(dir, "h.db"),
    hoy: "2026-11-30",
    dias: 3,
    filas: filasDia("2026-11-29"),
  });
  const dia = result["2026-11-29"];
  assert.equal(dia.sol, 7);
  assert.equal(dia.tmed, 14);
  assert.equal(dia.origen.sol, "observacion");
  assert.equal(dia.origen.tmed, "observacion");
  assert.equal(dia.origen.velmedia, "observacion");
});
