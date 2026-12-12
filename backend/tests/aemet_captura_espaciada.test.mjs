// Pruebas de la spec 031: captura de la previsión espaciada y diagnóstico del 403.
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
  const dir = mkdtempSync(resolve(tmpdir(), "aero-captura-031-"));
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  return dir;
}

test("CA-1: locations_due pide las ubicaciones sin captura o con la última hace 6 h o más", () => {
  const due = probe({
    action: "locations_due",
    ahora: "2026-12-11T12:00:00+00:00",
    intervalo_h: 6,
    ultimas: {
      A: null,                               // sin captura: se pide
      B: "2026-12-11T08:00:00+00:00",        // hace 4 h: se omite
      C: "2026-12-11T06:00:00+00:00",        // hace 6 h exactas: se pide
      D: "2026-12-11T05:59:00+00:00",        // hace más de 6 h: se pide
      E: "2026-12-11T09:00:00+01:00",        // 08:00 UTC, otro desfase: se omite
    },
  });
  assert.deepEqual(due, ["A", "C", "D"]);
});

test("CA-2: con el archivo reciente no se pide nada y no es un fallo; con 2 antiguas, solo esas 2", (t) => {
  const r = probe({ action: "captura_espaciada", db_path: resolve(carpeta(t), "c.db") });
  assert.equal(r.primera.pedidas, 12);
  assert.equal(r.reciente.pedidas, 0);
  assert.equal(r.reciente.estado, "ok");
  assert.equal(r.reciente.fallo, false);
  assert.match(r.reciente.detalle, /0 pedidas/);
  assert.deepEqual(r.antiguas.pedidas_claves, r.antiguas.esperadas);
  assert.equal(r.antiguas.pedidas, 2);
  assert.equal(r.antiguas.estado, "ok");
});

test("CA-3: un 403 deja en el registro servidor, caché y cuerpo, sin la clave", () => {
  const r = probe({ action: "aemet_respuesta_no_200" });
  assert.equal(r.error, "HTTP 403");
  for (const lineas of [r.lineas_prevision, r.lineas_observacion]) {
    const linea = lineas.find((l) => l.includes("HTTP 403"));
    assert.ok(linea, JSON.stringify(lineas));
    assert.match(linea, /server=CloudFront/);
    assert.match(linea, /x-cache=Error from cloudfront/);
    assert.match(linea, /403 ERROR/);
    assert.ok(!linea.includes("\n"), "una sola línea");
    assert.ok(!linea.includes("clave-secreta"), "sin la clave");
  }
});

test("CA-4: tres 403 seguidos abren la pausa; un 404 no", () => {
  const con403 = probe({
    action: "aemet_corte", respuestas: [403],
    pasos: [{ op: "prevision", ubicaciones: 2 }],
  });
  assert.equal(con403[0].peticiones, 3);
  assert.equal(con403[0].en_pausa, true);

  const con404 = probe({
    action: "aemet_corte", respuestas: [404],
    pasos: [{ op: "prevision", ubicaciones: 2 }],
  });
  assert.equal(con404[0].peticiones, 4);
  assert.equal(con404[0].en_pausa, false);
});

test("CA-4: el 403 del segundo paso también abre la pausa, aunque el primero responda 200", () => {
  const pasos = probe({
    action: "aemet_corte", respuestas: [200], datos_status: 403,
    pasos: [{ op: "prevision", ubicaciones: 2 }],
  });
  // 3 partes con la meta-URL en 200 y los datos en 403; el cuarto ya no se pide.
  assert.equal(pasos[0].peticiones, 3);
  assert.equal(pasos[0].en_pausa, true);
});

test("CA-7: la pausa por 403 de la previsión no corta las observaciones", () => {
  const [prevision, diario] = probe({
    action: "aemet_corte", respuestas: [200], datos_status: 403,
    pasos: [{ op: "prevision", ubicaciones: 2 }, { op: "diario", estaciones: ["4452", "7228"] }],
  });
  assert.equal(prevision.pausa_prevision, true);
  assert.equal(prevision.pausa_observaciones, false);
  assert.equal(diario.peticiones, 2);
  assert.equal(diario.pausa_prevision, true);
});

test("CA-8: al abrirse la pausa, la captura deja de recorrer ubicaciones y lo resume", (t) => {
  const r = probe({ action: "captura_con_pausa", db_path: resolve(carpeta(t), "p.db") });
  // Gecama: diaria y horaria con 403; Maranchón diaria: tercer 403 y pausa.
  assert.equal(r.llamadas.length, 2);
  assert.equal(r.peticiones_red, 6);
  // Spec 033: cada parte fallido prueba el XML; con tres fallos se pausa también.
  assert.equal(r.peticiones_xml, 3);
  assert.equal(r.sin_pedir, 10);
  assert.equal(r.estado, "fallo");
  assert.ok(r.detalle.startsWith(`pausa tras ${r.segunda}: 10 ubicaciones sin pedir`), r.detalle);
});
