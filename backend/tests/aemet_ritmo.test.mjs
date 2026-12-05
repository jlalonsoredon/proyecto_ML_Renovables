// Pruebas de la spec 028: ritmo mínimo entre peticiones a AEMET.
import test from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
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


test("CA-1: la primera petición no espera; las siguientes completan 1,5 s desde la anterior", () => {
  // Huecos entre llamadas: 0 (primera), 0,2 s, 3 s y 1 s.
  const esperas = probe({ action: "aemet_ritmo", huecos: [0, 0.2, 3.0, 1.0] });
  assert.deepEqual(esperas, [1.3, 0.5]);
});

for (const cliente of ["diario", "prevision"]) {
  test(`CA-2: ${cliente}: nunca dos peticiones a AEMET con menos de 1,5 s`, () => {
    const r = probe({ action: "aemet_ritmo_clientes", cliente });
    assert.ok(r.peticiones >= 6, `pocas peticiones: ${r.peticiones}`);
    assert.ok(r.hueco_minimo >= 1.5 - 1e-6, `hueco mínimo ${r.hueco_minimo}`);
  });
}
