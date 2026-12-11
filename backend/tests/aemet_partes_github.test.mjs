// Pruebas de la spec 032: previsión de AEMET descargada desde GitHub Actions.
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

function carpeta(t) {
  const dir = mkdtempSync(resolve(tmpdir(), "aero-partes-032-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test("CA-1: el runner no pide nada con capturas recientes; con 2 antiguas, solo esas 2", () => {
  const reciente = probe({
    action: "aemet_partes_runner",
    ahora: "2026-12-11T12:00:00+00:00", capturado_en: "2026-12-11T08:00:00+00:00",
  });
  assert.equal(reciente.peticiones, 0);
  assert.deepEqual(reciente.claves, []);

  const antiguas = probe({
    action: "aemet_partes_runner", antiguas: 2,
    ahora: "2026-12-11T12:00:00+00:00", capturado_en: "2026-12-11T08:00:00+00:00",
  });
  assert.deepEqual(antiguas.claves, antiguas.esperadas);
  assert.equal(antiguas.peticiones, 8); // 2 ubicaciones × 2 partes × 2 pasos
  assert.equal(antiguas.con_clave, false);
  assert.equal(antiguas.con_firma, false);
});

test("CA-2 y CA-3: la captura usa los partes de GitHub y solo pide a la red lo que falta", (t) => {
  const r = probe({ action: "captura_partes_externos", db_dir: carpeta(t) });
  assert.deepEqual(r.todas.red, []);
  assert.equal(r.todas.filas, r.solo_red.filas);
  assert.ok(r.todas.filas > 0);
  assert.match(r.todas.detalle, /12 desde GitHub, 0 desde Render/);

  assert.deepEqual(r.incompletos.red, r.faltan);
  assert.match(r.incompletos.detalle, /10 desde GitHub, 2 desde Render/);
  assert.ok(r.incompletos.errores.some((e) => e.startsWith(r.malformada) && /GitHub no válido/.test(e)));
  assert.equal(r.incompletos.estado, "ok");
});

test("CA-4: el endpoint acepta partes_aemet, sigue aceptando lo de antes y limita el tamaño", () => {
  const r = probe({
    action: "refresh_con_partes",
    casos: [
      [{ snapshot_anterior: { a: 1 }, partes_aemet: { X: { diaria: {} } } }, 1000],
      [{ snapshot_anterior: { a: 1 } }, 500],
      [null, 0],
      [{ snapshot_anterior: { a: 1 } }, 6 * 1024 * 1024],
    ],
  });
  assert.deepEqual(r.codigos, [200, 200, 200, 413]);
  assert.deepEqual(r.partes, [{ X: { diaria: {} } }, null, null]);
  assert.deepEqual(r.anteriores, [{ a: 1 }, { a: 1 }, null]);
});
