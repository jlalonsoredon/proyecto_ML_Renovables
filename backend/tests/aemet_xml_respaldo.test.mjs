// Pruebas de la spec 033: previsión de AEMET en XML como respaldo de la API.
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
  for (const key of ["AEMET_API_KEY", "REE_API_KEY", "ESIOS_TOKEN", "RENDER_API_KEY", "REFRESH_TOKEN"]) delete env[key];
  const result = spawnSync(python, [probeScript], {
    cwd: backendDir, env, input: JSON.stringify(request), encoding: "utf8", maxBuffer: 16 * 1024 * 1024,
  });
  assert.equal(result.error, undefined, `No se pudo ejecutar el adaptador Python: ${result.error?.message}`);
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

test("CA-1: el adaptador convierte los XML reales de Gecama del 12/12", () => {
  const r = probe({ action: "aemet_xml_convertir" });
  assert.equal(r.origen, "xml");
  assert.equal(r.origen_horario, "xml");
  assert.equal(r.dias, 7);
  assert.equal(r.elaborado, "2026-12-12T09:03:07");
  assert.equal(r.viento_13, 10); // media de los tramos de 6 h: 10, 5, 10, 15
  assert.equal(r.vientos_12, 16);
  assert.equal(r.rachas_12, 16);
  assert.ok(Math.abs(r.orto_12 - (8 + 20 / 60)) < 1e-9, String(r.orto_12));
});

test("CA-2: un XML malformado o sin previsión es un error del parte, no una excepción", () => {
  const r = probe({ action: "aemet_xml_convertir" });
  for (const nombre of ["malformado.xml", "sin_prediccion.xml"]) {
    assert.equal(r.errores[nombre].parte, null, nombre);
    assert.ok(r.errores[nombre].error, nombre);
  }
});

test("CA-3: el XML solo se pide cuando la API no trae el parte", () => {
  const ok = probe({ action: "aemet_xml_respaldo", modo: "api_ok" });
  assert.equal(ok.peticiones.xml, 0);
  assert.equal(ok.origen_diaria, "api");
  assert.equal(ok.origen_horaria, "api");

  const diaria = probe({ action: "aemet_xml_respaldo", modo: "diaria_403" });
  assert.equal(diaria.peticiones.xml, 1);
  assert.equal(diaria.origen_diaria, "xml");
  assert.equal(diaria.origen_horaria, "api");
  assert.deepEqual(diaria.errores, []);

  const pausa = probe({ action: "aemet_xml_respaldo", modo: "pausa" });
  assert.equal(pausa.peticiones.api, 0);
  assert.equal(pausa.peticiones.xml, 2);
  assert.equal(pausa.origen_diaria, "xml");
  assert.equal(pausa.origen_horaria, "xml");
});

test("CA-4: la captura guarda los partes del XML como fuente aemet y lo resume", (t) => {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-xml-033-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const r = probe({ action: "aemet_xml_captura", db_path: resolve(dir, "x.db") });
  assert.equal(r.estado, "ok");
  assert.equal(r.desde_xml, 12);
  assert.equal(r.desde_api, 0);
  assert.deepEqual(r.filas.map((f) => f[0]), ["aemet"]);
  assert.ok(String(r.filas[0][1]).startsWith("2026-12-12T09:03:07"), String(r.filas[0][1]));
  assert.ok(r.detalle.includes("0 de la API, 12 del XML"), r.detalle);
});

test("CA-5: tres fallos seguidos del XML pausan solo el canal xml", () => {
  const r = probe({ action: "aemet_xml_pausa" });
  assert.equal(r.pausa_xml, true);
  assert.equal(r.pausa_prevision, false);
  assert.equal(r.pausa_observaciones, false);
  assert.equal(r.pausa_comun, false);
  assert.ok(r.error_en_pausa.includes("pausa"), r.error_en_pausa);
});

test("La URL firmada de datos se pide sin api_key (la firma de CloudFront no admite parámetros extra)", () => {
  const r = probe({ action: "aemet_xml_respaldo", modo: "api_ok" });
  assert.equal(r.params_datos.length, 2);
  for (const params of r.params_datos) assert.ok(!params || !("api_key" in params), JSON.stringify(params));
});
