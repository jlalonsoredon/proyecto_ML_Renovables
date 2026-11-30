// Pruebas de la spec 020: el aviso del respaldo de tiempo real de REE no bloquea la guarda.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { avisosBloqueantes, shouldSkipRefresh } from "../src/utils/forecast.mjs";

const real = JSON.parse(readFileSync(new URL("../src/data/forecast-snapshot.json", import.meta.url), "utf8"));
const AVISO = "Generación eólica de 3 días tomada del servicio de tiempo real de REE (REData sin datos)";

const conAvisos = (avisos) => ({
  ...structuredClone(real),
  avisos,
  prediccion: { ...structuredClone(real.prediccion), origenes: { ...real.prediccion.origenes, eolica_prev: "prevision" } },
});

test("CA-4: avisosBloqueantes no cuenta el aviso del respaldo, con 1 día o con varios", () => {
  const unDia = "Generación eólica de 1 día tomada del servicio de tiempo real de REE (REData sin datos)";
  assert.deepEqual(avisosBloqueantes(conAvisos([AVISO, unDia])), []);
  assert.deepEqual(avisosBloqueantes(conAvisos([AVISO, "otro aviso"])), ["otro aviso"]);
});

test("CA-4: shouldSkipRefresh no trata el aviso del respaldo como bloqueante", () => {
  const hoy = real.fecha_emision;
  assert.equal(shouldSkipRefresh(conAvisos([AVISO]), hoy).omitir, true);
});
