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

test("CA-3: el backfill solo pide las estaciones que faltan, por rango (spec 034)", (t) => {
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
  // Spec 034: una petición de rango por estación; con el plazo de 35 días, el 23 y
  // el 24/11 de la 8175 vuelven a pedirse.
  const otras = TODAS.filter((e) => !["8175", "4452"].includes(e));
  const esperado = TODAS.map((e) =>
    e === "8175" ? [e, "2026-11-23", "2026-11-29"]
      : e === "4452" ? [e, "2026-11-26", "2026-11-29"]
        : [e, "2026-11-29", "2026-11-29"]);
  assert.equal(otras.length, 9);
  assert.deepEqual(llamadas, esperado);
});

test("CA-4: download_aemet_diario pide todas las estaciones o solo las indicadas", () => {
  const todas = probe({ action: "aemet_download_estaciones", fecha: "2026-11-26" });
  assert.deepEqual(todas.pedidas, TODAS);
  assert.equal(todas.filas, 11);
  const una = probe({ action: "aemet_download_estaciones", fecha: "2026-11-26", estaciones: ["4452"] });
  assert.deepEqual(una.pedidas, ["4452"]);
  assert.equal(una.filas, 1);
});

// ── Spec 034: estaciones que publican tarde ─────────────────────────────

test("034 CA-1: con el plazo de 35 días, un incompleto de hace 32 días se pide y uno de hace 36 no", () => {
  const r = probe({
    action: "pending_backfill_days",
    hoy: "2026-12-13", inicio: "2026-11-01", fin: "2026-12-10", reintento_dias: 35,
    por_fecha: Object.fromEntries(
      Array.from({ length: 40 }, (_, i) => {
        const d = new Date(Date.UTC(2026, 10, 1 + i)).toISOString().slice(0, 10);
        return [d, d === "2026-11-11" || d === "2026-11-07" ? sin("8175") : TODAS];
      }),
    ),
  });
  assert.deepEqual(r, [["2026-11-11", ["8175"]]]);
});

const huecos8175 = () => {
  const filas = {};
  for (let i = 0; i < 33; i++) {
    const d = new Date(Date.UTC(2026, 10, 8 + i)).toISOString().slice(0, 10);
    const falta = ["2026-11-11", "2026-11-12", "2026-11-13", "2026-11-14", "2026-11-15", "2026-11-16",
      "2026-11-17", "2026-11-18", "2026-11-21", "2026-11-22", "2026-12-07", "2026-12-08", "2026-12-09",
      "2026-12-10"].includes(d);
    filas[d] = falta ? sin("8175") : TODAS;
  }
  return filas;
};

test("034 CA-2 y CA-3: una sola petición de rango para la 8175; los días presentes no se tocan", (t) => {
  const r = probe({
    action: "backfill_rango", db_path: resolve(carpeta(t), "r.db"),
    hoy: "2026-12-13", dias: 35, filas: huecos8175(),
  });
  assert.equal(r.reintento_dias, 35);
  assert.deepEqual(r.rangos, [["8175", "2026-11-11", "2026-12-10"]]);
  assert.deepEqual(r.diarios, []);
  const valores = Object.fromEntries(r.filas_8175);
  assert.equal(valores["2026-11-11"], 9.9);   // recuperado
  assert.equal(valores["2026-12-07"], 9.9);   // recuperado
  assert.equal(valores["2026-11-19"], 3.0);   // ya estaba: no se sobrescribe
});

test("034 CA-4: un rango de 33 días se parte en tramos de 31 días como mucho", () => {
  const r = probe({ action: "aemet_rango_tramos", estacion: "8175", desde: "2026-11-08", hasta: "2026-12-10" });
  assert.deepEqual(r.tramos, [["2026-11-08", "2026-12-08"], ["2026-12-09", "2026-12-10"]]);
  assert.equal(r.dias.length, 33);
});

test("034 CA-5: con las observaciones en pausa, el backfill no pide nada", (t) => {
  const r = probe({
    action: "backfill_rango", db_path: resolve(carpeta(t), "p.db"),
    hoy: "2026-12-13", dias: 35, filas: huecos8175(), pausa: true,
  });
  assert.deepEqual(r.rangos, []);
  assert.deepEqual(r.diarios, []);
});
