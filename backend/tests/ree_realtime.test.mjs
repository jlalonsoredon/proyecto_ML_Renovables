// Pruebas de la spec 020: respaldo de la generación eólica con el servicio de tiempo real de REE.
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
  for (const key of ["AEMET_API_KEY", "REE_API_KEY", "ESIOS_TOKEN", "RENDER_API_KEY"]) {
    delete env[key];
  }
  const result = spawnSync(python, [probeScript], {
    cwd: backendDir,
    env,
    input: JSON.stringify(request),
    encoding: "utf8",
    maxBuffer: 4 * 1024 * 1024,
  });
  assert.equal(result.error, undefined, `No se pudo ejecutar el adaptador Python: ${result.error?.message}`);
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

/** Respuesta JSONP sintética con `n` registros de 5 minutos del día `fecha` a `eol` MW. */
function jsonp(fecha, n, eol = 1000) {
  const registros = Array.from({ length: n }, (_, i) => {
    const minutos = i * 5;
    const hh = String(Math.floor(minutos / 60) % 24).padStart(2, "0");
    const mm = String(minutos % 60).padStart(2, "0");
    return { ts: `${fecha} ${hh}:${mm}`, eol, hid: 500 };
  });
  return `(${JSON.stringify({ valoresHorariosGeneracion: registros })});`;
}

const parse = (casos) => probe({ action: "ree_realtime_parse", casos });

test("CA-1: el parser reproduce la eólica real del 26/11 (253,3 GWh, como REData)", () => {
  const [valor] = parse([{ fixture: "ree_tiempo_real_2026-11-26.json", fecha: "2026-11-26" }]);
  assert.ok(Math.abs(valor - 253286) <= 50, `valor ${valor}`);
});

test("CA-2: un día con menos registros de los esperados no se usa", () => {
  const [completo, incompleto, vacio] = parse([
    { texto: jsonp("2026-11-20", 288), fecha: "2026-11-20" },
    { texto: jsonp("2026-11-20", 287), fecha: "2026-11-20" },
    { texto: jsonp("2026-11-20", 288), fecha: "2026-11-21" },
  ]);
  assert.equal(completo, 24000);
  assert.equal(incompleto, null);
  assert.equal(vacio, null);
});

test("CA-2: los días del cambio de hora esperan 276 y 300 registros", () => {
  const resultados = parse([
    { texto: jsonp("2026-03-29", 276), fecha: "2026-03-29" },
    { texto: jsonp("2026-03-29", 288), fecha: "2026-03-29" },
    { texto: jsonp("2026-10-25", 300), fecha: "2026-10-25" },
    { texto: jsonp("2026-10-25", 288), fecha: "2026-10-25" },
  ]);
  assert.deepEqual(resultados, [23000, null, 25000, null]);
});

test("D-20-9: una respuesta vacía, no JSON o sin la clave esperada devuelve None", () => {
  const resultados = parse([
    { texto: "", fecha: "2026-11-20" },
    { texto: "<html>error</html>", fecha: "2026-11-20" },
    { texto: '({"otraClave": []});', fecha: "2026-11-20" },
    { texto: '({"valoresHorariosGeneracion": [{"ts": "2026-11-20 00:00", "eol": null}]});', fecha: "2026-11-20" },
  ]);
  assert.deepEqual(resultados, [null, null, null, null]);
});

function integracion(t, ejecuciones) {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-respaldo-ree-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return probe({
    action: "ree_realtime_integration",
    db_path: resolve(dir, "ree.db"),
    hoy: "2026-11-30",
    dias: 5,
    ejecuciones,
  });
}

const TR = "Tiempo real REE";

test("CA-3 y D-20-3: el respaldo cubre solo los días que REData no devuelve y REData lo sustituye después", (t) => {
  const [primera, segunda] = integracion(t, [
    {
      redata: { "2026-11-25": 200000, "2026-11-26": 210000 },
      tiempo_real: { "2026-11-27": 8000, "2026-11-28": 8100, "2026-11-30": 8000 },
    },
    {
      redata: { "2026-11-25": 200000, "2026-11-26": 210000, "2026-11-27": 150000, "2026-11-28": 160000 },
      tiempo_real: { "2026-11-29": 8200 },
    },
  ]);

  assert.deepEqual(primera.filas, [
    { fecha: "2026-11-25", tipo: "Renovable", valor: 200000 },
    { fecha: "2026-11-26", tipo: "Renovable", valor: 210000 },
    { fecha: "2026-11-27", tipo: TR, valor: 192000 },
    { fecha: "2026-11-28", tipo: TR, valor: 194400 },
  ]);
  // Ni los días que REData devolvió ni hoy se piden al servicio de tiempo real.
  assert.deepEqual(primera.tiempo_real_pedidos, ["2026-11-27", "2026-11-28", "2026-11-29"]);
  assert.deepEqual(primera.respaldo, ["2026-11-27", "2026-11-28"]);

  // Los días del respaldo siguen pendientes de REData y el dato oficial los sustituye.
  assert.ok(segunda.redata_pedidos.some(([ini, fin]) => ini <= "2026-11-27" && fin >= "2026-11-29"));
  assert.deepEqual(segunda.filas, [
    { fecha: "2026-11-25", tipo: "Renovable", valor: 200000 },
    { fecha: "2026-11-26", tipo: "Renovable", valor: 210000 },
    { fecha: "2026-11-27", tipo: "Renovable", valor: 150000 },
    { fecha: "2026-11-28", tipo: "Renovable", valor: 160000 },
    { fecha: "2026-11-29", tipo: TR, valor: 196800 },
  ]);
  assert.deepEqual(segunda.tiempo_real_pedidos, ["2026-11-29"]);
  assert.deepEqual(segunda.respaldo, ["2026-11-29"]);
});

test("CA-5: si fallan las dos fuentes no se inventa ningún valor", (t) => {
  const [unica] = integracion(t, [{ redata: {}, tiempo_real: {} }]);
  assert.deepEqual(unica.filas, []);
  assert.deepEqual(unica.respaldo, []);
  assert.equal(unica.tiempo_real_pedidos.length, 5);
});

test("CA-4: el snapshot lleva el aviso solo si usa días del respaldo y el aviso no bloquea la caché", (t) => {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-aviso-ree-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const resultado = probe({
    action: "ree_realtime_notice",
    db_path: resolve(dir, "ree.db"),
    hoy: "2026-11-30",
    oficiales: ["2026-11-25", "2026-11-26"],
    respaldo: ["2026-11-27", "2026-11-28", "2026-11-29"],
    avisos: ["Paso capture_ree_forecast: fallo", "otro aviso"],
  });
  assert.equal(resultado.antes, null);
  assert.equal(
    resultado.despues,
    "Generación eólica de 3 días tomada del servicio de tiempo real de REE (REData sin datos)",
  );
  // Solo cuenta el aviso no esperado; ni el de REE de madrugada ni el del respaldo.
  assert.deepEqual(resultado.bloqueantes, ["otro aviso"]);
});
