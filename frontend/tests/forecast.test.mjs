// Pruebas de la lógica de la previsión publicada (spec 010, plan §5).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";

import {
  FORECAST_STATE,
  generationLabel,
  snapshotVersionLabel,
  isReconstructed,
  reconstructedDates,
  snapshotStatus,
  staleMessage,
  todayInMadrid,
  tomorrowInMadrid,
  avisosBloqueantes,
  validateSnapshot,
} from "../src/utils/forecast.mjs";
import { cardView, toneClass } from "../src/utils/live-prediction.mjs";

const TODAY = "2026-11-16";
const TOMORROW = "2026-11-17";

function addDays(isoDate, days) {
  const [year, month, day] = isoDate.split("-").map(Number);
  return new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
}

const FEATURES = [
  "velmedia", "racha", "mes", "dia_semana", "dia_año",
  "eolica_lag1", "eolica_lag2", "eolica_lag3", "eolica_lag7",
  "vel_ma3", "vel_ma7", "vel_ma14",
  "racha_ma3", "racha_ma7", "racha_ma14",
  "eolica_ma7", "sol_lag1", "tmed_lag1", "eolica_prev",
];

/** Snapshot válido emitido el 16/11 para el 17/11, con datos de muestra. */
function buildSnapshot() {
  const historico = Array.from({ length: 45 }, (_, index) => ({
    fecha: addDays("2026-11-14", index - 44),
    eolica: 100000 + index * 1000,
  }));
  const serie = (value) => Array.from({ length: 30 }, () => value);
  const vector = Object.fromEntries(FEATURES.map((name, index) => [name, index + 1]));
  const origenes = Object.fromEntries(FEATURES.map((name) => [name, "observacion"]));
  return {
    schema_version: 1,
    version: "2026-11-16T050213Z",
    fecha_generacion: "2026-11-16T05:02:13+01:00",
    fecha_objetivo: TOMORROW,
    fecha_emision: TODAY,
    fecha_observacion: "2026-11-14",
    prediccion: {
      fecha: TOMORROW,
      prediccionMWh: 278461,
      modelo: "Linear Regression",
      features: { velmedia: 3.17, racha: 6.4 },
      n_variables: 19,
      vector_entrada: vector,
      origenes,
      fecha_emision: TODAY,
      emitida_en: "2026-11-16T05:01:44+01:00",
    },
    historico,
    grafico: {
      fechas_hist: serie("2026-10-16"),
      real_gwh: serie(1.23),
      pred_gwh: serie(1.24),
      vel_norm: serie(0.31),
      racha_norm: serie(-0.42),
      vel_ms: serie(3.1),
      racha_ms: serie(6.4),
      manana: { fecha: TOMORROW, pred_gwh: 278.46, prediccion_mwh: 278461.37 },
      predicciones_propias: [],
      avisos: [],
    },
    avisos: [],
  };
}

const clone = (value) => structuredClone(value);
const countProblems = (problems, prefix) => problems.filter((problem) => problem.startsWith(prefix)).length;

test("tomorrowInMadrid cruza mes, año y 29 de febrero", () => {
  assert.equal(tomorrowInMadrid("2026-11-30"), "2026-12-01");
  assert.equal(tomorrowInMadrid("2026-12-31"), "2027-01-01");
  assert.equal(tomorrowInMadrid("2028-02-28"), "2028-02-29");
  assert.equal(tomorrowInMadrid("2028-02-29"), "2028-03-01");
  assert.equal(tomorrowInMadrid("2027-02-28"), "2027-03-01");
});

test("un snapshot válido evaluado con su fecha no tiene problemas", () => {
  assert.deepEqual(validateSnapshot(buildSnapshot(), TODAY), []);
});

test("el último día puede no tener generación real y fecha_observacion lo salta", () => {
  const snapshot = buildSnapshot();
  snapshot.historico.push({ fecha: "2026-11-15", eolica: null });
  snapshot.fecha_observacion = "2026-11-14";
  assert.deepEqual(validateSnapshot(snapshot, TODAY), []);
});

test("fecha_observacion debe ser el último día con generación real", () => {
  const snapshot = buildSnapshot();
  snapshot.fecha_observacion = snapshot.historico.at(-2).fecha;
  const problems = validateSnapshot(snapshot, TODAY);
  assert.equal(countProblems(problems, "V7: fecha_observacion no es la última fecha con generación real"), 1);
});

test("V12 cuenta solo los días con generación real", () => {
  const snapshot = buildSnapshot();
  for (const row of snapshot.historico.slice(-16)) row.eolica = null;
  const problems = validateSnapshot(snapshot, TODAY);
  assert.equal(countProblems(problems, "V12:"), 1);
});

test("falta prediccion o grafico: un problema por clave", () => {
  const sinPrediccion = buildSnapshot();
  delete sinPrediccion.prediccion;
  const problemasA = validateSnapshot(sinPrediccion, TODAY);
  assert.equal(countProblems(problemasA, "V1: falta prediccion"), 1);
  assert.equal(countProblems(problemasA, "V1: falta grafico"), 0);

  const sinGrafico = buildSnapshot();
  delete sinGrafico.grafico;
  const problemasB = validateSnapshot(sinGrafico, TODAY);
  assert.equal(countProblems(problemasB, "V1: falta grafico"), 1);
  assert.equal(countProblems(problemasB, "V1: falta prediccion"), 0);
  assert.equal(snapshotStatus(sinGrafico, TODAY).estado, FORECAST_STATE.UNAVAILABLE);
});

test("fecha_objetivo de ayer: caducado con el texto correcto", () => {
  const status = snapshotStatus(buildSnapshot(), "2026-11-18");
  assert.equal(status.estado, FORECAST_STATE.STALE);
  assert.equal(status.tono, "aviso");
  assert.equal(
    status.mensaje,
    "La previsión publicada es del 16/11 para el 17/11. No hay datos más recientes.",
  );
});

test("fecha_objetivo de hoy: pendiente con el texto informativo", () => {
  const status = snapshotStatus(buildSnapshot(), TOMORROW);
  assert.equal(status.estado, FORECAST_STATE.PENDING);
  assert.equal(status.tono, "info");
  assert.equal(
    status.mensaje,
    "La previsión de mañana todavía no se ha publicado. La última disponible es para hoy, 17/11.",
  );
});

test("n_variables 16 es no_disponible", () => {
  const snapshot = buildSnapshot();
  snapshot.prediccion.n_variables = 16;
  assert.equal(snapshotStatus(snapshot, TODAY).estado, FORECAST_STATE.UNAVAILABLE);
  assert.equal(countProblems(validateSnapshot(snapshot, TODAY), "V4"), 1);
});

test("NaN en prediccionMWh es no_disponible", () => {
  const snapshot = buildSnapshot();
  snapshot.prediccion.prediccionMWh = Number.NaN;
  assert.equal(snapshotStatus(snapshot, TODAY).estado, FORECAST_STATE.UNAVAILABLE);
  assert.equal(countProblems(validateSnapshot(snapshot, TODAY), "V5"), 1);
});

test("longitudes desalineadas en grafico se señalan; una lista que no es lista, también", () => {
  const desalineado = buildSnapshot();
  desalineado.grafico.vel_ms.pop();
  const problemasA = validateSnapshot(desalineado, TODAY);
  assert.equal(countProblems(problemasA, "V8"), 1);
  assert.equal(snapshotStatus(desalineado, TODAY).estado, FORECAST_STATE.UNAVAILABLE);

  const noLista = buildSnapshot();
  noLista.grafico.racha_norm = "no es una lista";
  assert.equal(countProblems(validateSnapshot(noLista, TODAY), "V8: grafico.racha_norm no es una lista"), 1);
});

test("el origen del viento es opcional, pero si está debe alinearse y declararse", () => {
  const sinOrigen = buildSnapshot();
  assert.equal(countProblems(validateSnapshot(sinOrigen, TODAY), "V8"), 0);

  const conOrigen = buildSnapshot();
  conOrigen.grafico.vel_origen = Array.from({ length: 30 }, () => "observacion");
  conOrigen.grafico.racha_origen = Array.from({ length: 30 }, () => "prevision");
  assert.equal(countProblems(validateSnapshot(conOrigen, TODAY), "V8"), 0);

  const corto = buildSnapshot();
  corto.grafico.vel_origen = ["observacion"];
  assert.equal(countProblems(validateSnapshot(corto, TODAY), "V8: grafico.vel_origen no está alineada con fechas_hist"), 1);

  const invalido = buildSnapshot();
  invalido.grafico.racha_origen = Array.from({ length: 30 }, () => "media");
  assert.equal(countProblems(validateSnapshot(invalido, TODAY), "V8: grafico.racha_origen tiene orígenes no válidos"), 1);
});

test("generationLabel en dos husos distintos da el mismo texto", () => {
  const conOffset = buildSnapshot();
  conOffset.fecha_generacion = "2026-11-16T03:12:44+01:00";
  const enUtc = buildSnapshot();
  enUtc.fecha_generacion = "2026-11-16T02:12:44Z";
  assert.equal(generationLabel(conOffset), "Datos del 16/11/2026 a las 03:12");
  assert.equal(generationLabel(enUtc), generationLabel(conOffset));
});

test("snapshotVersionLabel pasa la versión UTC a hora peninsular legible", () => {
  // Invierno (UTC+1) y verano (UTC+2).
  assert.equal(snapshotVersionLabel("2026-11-30T161854Z"), "30 de noviembre de 2026, 17:18 (hora peninsular)");
  assert.equal(snapshotVersionLabel("2026-07-05T050203Z"), "5 de julio de 2026, 07:02 (hora peninsular)");
  // Cruce de medianoche: las 23:30 UTC ya son el día siguiente en Madrid.
  assert.equal(snapshotVersionLabel("2026-12-31T233000Z"), "1 de enero de 2027, 00:30 (hora peninsular)");
  assert.equal(snapshotVersionLabel(undefined), "no disponible");
  assert.equal(snapshotVersionLabel("versión rara"), "no disponible");
});

test("el snapshot real del repositorio pasa validateSnapshot y snapshotStatus", (t) => {
  const ruta = new URL("../src/data/forecast-snapshot.json", import.meta.url);
  if (!existsSync(ruta)) {
    t.skip("forecast-snapshot.json aún no existe: se siembra en T-10-09");
    return;
  }
  const snapshot = JSON.parse(readFileSync(ruta, "utf8"));
  const emitido = snapshot.fecha_emision;
  assert.deepEqual(validateSnapshot(snapshot, emitido), []);
  assert.equal(snapshotStatus(snapshot, emitido).estado, FORECAST_STATE.OK);
});

test("un build de hace dos días, evaluado con la fecha de hoy, da caducado", () => {
  const status = snapshotStatus(buildSnapshot(), "2026-11-19");
  assert.equal(status.estado, FORECAST_STATE.STALE);
  assert.match(staleMessage(buildSnapshot(), "2026-11-19"), /La previsión publicada es del 16\/11/);
});

test("el estado no depende de nada más que de su entrada", () => {
  const snapshot = buildSnapshot();
  const primera = snapshotStatus(snapshot, TOMORROW);
  const segunda = snapshotStatus(clone(snapshot), TOMORROW);
  assert.deepEqual(primera, segunda);
  assert.deepEqual(validateSnapshot(snapshot, TODAY), validateSnapshot(clone(snapshot), TODAY));
});

test("validateSnapshot rechaza avisos con marcas de datos simulados", () => {
  const simulado = buildSnapshot();
  simulado.grafico.avisos = ["Datos simulados de demostración"];
  assert.equal(countProblems(validateSnapshot(simulado, TODAY), "V10"), 1);

  const sinLeer = buildSnapshot();
  sinLeer.grafico.avisos = ["No se pudieron leer datos de viento históricos"];
  assert.equal(countProblems(validateSnapshot(sinLeer, TODAY), "V10"), 1);

  assert.equal(countProblems(validateSnapshot(buildSnapshot(), TODAY), "V10"), 0);
});

test("generationLabel usa fecha_generacion: un snapshot de las 03:12 no muestra las 05:00", () => {
  const snapshot = buildSnapshot();
  snapshot.fecha_generacion = "2026-11-16T03:12:44+01:00";
  assert.equal(generationLabel(snapshot), "Datos del 16/11/2026 a las 03:12");
  assert.ok(!snapshotStatus(snapshot, TODAY).mensaje.includes("05:00"));
});

test("todayInMadrid con un instante UTC fijo devuelve la fecha de Madrid en verano e invierno", () => {
  assert.equal(todayInMadrid(new Date("2026-07-15T22:30:00Z")), "2026-07-16");
  assert.equal(todayInMadrid(new Date("2026-07-15T21:59:00Z")), "2026-07-15");
  assert.equal(todayInMadrid(new Date("2026-12-15T22:30:00Z")), "2026-12-15");
  assert.equal(todayInMadrid(new Date("2026-12-15T23:00:00Z")), "2026-12-16");
});

test("cardView con un snapshot válido muestra sus valores y el estado ok", () => {
  const view = cardView(buildSnapshot(), TODAY);
  assert.equal(view.estado, FORECAST_STATE.OK);
  assert.equal(view.campos.valor, "278.461");
  assert.equal(view.campos.fecha, "17 de noviembre de 2026");
  assert.equal(view.campos.familia, "Linear Regression");
  assert.equal(view.campos.variables, "19");
  assert.equal(view.mensaje, "Previsión para el 17/11/2026. Datos del 16/11/2026 a las 05:02.");
});

test("cardView con el mismo snapshot cambia de estado solo con la fecha", () => {
  const snapshot = buildSnapshot();
  assert.equal(cardView(snapshot, TODAY).estado, FORECAST_STATE.OK);
  assert.equal(cardView(snapshot, TOMORROW).estado, FORECAST_STATE.PENDING);
  assert.equal(cardView(snapshot, "2026-11-19").estado, FORECAST_STATE.STALE);
});

test("cardView con un snapshot inválido no rellena ningún campo", () => {
  const snapshot = buildSnapshot();
  snapshot.prediccion.n_variables = 16;
  const view = cardView(snapshot, TODAY);
  assert.equal(view.estado, FORECAST_STATE.UNAVAILABLE);
  assert.ok(Object.values(view.campos).every((text) => text === "no disponible"));
  assert.equal(cardView(null, TODAY).estado, FORECAST_STATE.UNAVAILABLE);
});

test("toneClass devuelve vacío para un tono desconocido", () => {
  assert.equal(toneClass("inventado"), "");
  assert.notEqual(toneClass("aviso"), "");
});

test("avisosBloqueantes ignora los avisos esperables de REE y del diario de AEMET", () => {
  const snapshot = buildSnapshot();
  snapshot.avisos = ["Paso capture_ree_forecast: fallo", "Paso download_aemet_data: parcial"];
  assert.deepEqual(avisosBloqueantes(snapshot), []);

  snapshot.avisos.push("Paso capture_aemet_forecast: parcial");
  assert.deepEqual(avisosBloqueantes(snapshot), ["Paso capture_aemet_forecast: parcial"]);
  assert.deepEqual(avisosBloqueantes({}), []);
});

test("spec 022: una predicción emitida el mismo día o después de su objetivo es reconstruida", () => {
  assert.equal(isReconstructed({ emitida_en: "2026-11-29T12:11:43+01:00" }, "2026-11-30"), false);
  assert.equal(isReconstructed({ emitida_en: "2026-12-01T18:05:00+01:00" }, "2026-11-30"), true);
  // 23:30 UTC del 29/11 ya es el 30/11 en Madrid: emitida el mismo día objetivo.
  assert.equal(isReconstructed({ emitida_en: "2026-11-29T23:30:00Z" }, "2026-11-30"), true);
  assert.equal(isReconstructed({}, "2026-11-30"), false);
  assert.equal(isReconstructed(null, "2026-11-30"), false);
});

test("spec 022: reconstructedDates lista los días del histórico con predicción reconstruida", () => {
  const historico = [
    { fecha: "2026-11-29", prediccion: { mwh: 99924, emitida_en: "2026-11-28T12:11:43+01:00" } },
    { fecha: "2026-11-30", prediccion: { mwh: 55000, emitida_en: "2026-12-01T18:05:00+01:00" } },
    { fecha: "2026-12-01", prediccion: { mwh: null, emitida_en: null } },
  ];
  assert.deepEqual([...reconstructedDates(historico)], ["2026-11-30"]);
  assert.deepEqual([...reconstructedDates(undefined)], []);
});
