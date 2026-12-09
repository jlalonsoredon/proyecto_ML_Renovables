// Pruebas de la spec 026: backfill de AEMET sin reintentos inútiles.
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

test("CA-1 y CA-2: pendientes = días sin filas + incompletos de los últimos 7 días", () => {
  const r = probe({
    action: "pending_backfill_days",
    hoy: "2026-12-02", inicio: "2026-11-10", fin: "2026-12-01", reintento_dias: 7,
    por_fecha: {
      "2026-11-11": sin("8175"),   // incompleto antiguo: definitivo
      "2026-11-24": sin("8175"),   // hace 8 días: definitivo
      "2026-11-25": sin("4452"),   // hace exactamente 7 días: se reintenta
      "2026-11-26": sin("4452"),   // hace 6 días: se reintenta
      "2026-11-27": TODAS,         // completo
      "2026-11-28": TODAS,
      // 10/11 y 12-23/11 sin filas (salvo 11/11); 29/11-01/12 sin filas
      ...Object.fromEntries(Array.from({ length: 11 }, (_, i) => [`2026-11-${String(12 + i).padStart(2, "0")}`, TODAS])),
    },
  });
  assert.deepEqual(r, [
    ["2026-12-01", TODAS],
    ["2026-11-30", TODAS],
    ["2026-11-29", TODAS],
    ["2026-11-26", ["4452"]],
    ["2026-11-25", ["4452"]],
    ["2026-11-23", TODAS],
    ["2026-11-10", TODAS],
  ]);
});

test("CA-3: el backfill solo pide las estaciones que faltan y no repite los incompletos antiguos", (t) => {
  const dir = carpeta(t);
  const llamadas = probe({
    action: "aemet_backfill_estaciones",
    db_path: resolve(dir, "b.db"),
    hoy: "2026-12-02", dias: 10,
    filas: {
      "2026-11-22": TODAS,
      "2026-11-23": sin("8175"),
      "2026-11-24": sin("8175"),
      "2026-11-25": TODAS, "2026-11-26": sin("4452"), "2026-11-27": TODAS, "2026-11-28": TODAS,
    },
  });
  // Spec 030: la ventana termina en hoy − 3, así que ya no se piden el 30/11 ni el 01/12.
  assert.deepEqual(llamadas, [
    ["2026-11-29", TODAS],
    ["2026-11-26", ["4452"]],
  ]);
});

test("CA-4: download_aemet_diario pide todas las estaciones o solo las indicadas", () => {
  const todas = probe({ action: "aemet_download_estaciones", fecha: "2026-11-26" });
  assert.deepEqual(todas.pedidas, TODAS);
  assert.equal(todas.filas, 11);
  const una = probe({ action: "aemet_download_estaciones", fecha: "2026-11-26", estaciones: ["4452"] });
  assert.deepEqual(una.pedidas, ["4452"]);
  assert.equal(una.filas, 1);
});
