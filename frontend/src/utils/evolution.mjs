// Lógica pura de la spec 009: sin DOM, sin red y sin reloj.
// Las decisiones sobre fechas reciben "today" (YYYY-MM-DD, hora peninsular).

/** Vocabulario de estados visible en la interfaz (D-9-15). */
export const STATUS = Object.freeze({
  CURRENT: "vigente",
  HISTORICAL: "histórico",
  UNAVAILABLE: "no disponible",
  STALE: "caducado",
});


const ISO_DATE = /^(\d{4})-(\d{2})-(\d{2})$/;

const MONTHS = [
  "enero", "febrero", "marzo", "abril", "mayo", "junio",
  "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
];

/** Configuración de formato por métrica: decimales máximos y unidad. */
const METRIC_FORMAT = {
  rmse: { digits: 1, unit: " MWh" },
  mae: { digits: 1, unit: " MWh" },
  r2: { digits: 4, unit: "" },
  mape: { digits: 2, unit: " %" },
  mwh: { digits: 0, unit: " MWh" },
};

const isFiniteNumber = (value) => typeof value === "number" && Number.isFinite(value);

/**
 * Indica si el día en la posición "index" tiene generación publicada. Un día de
 * calma, aunque quede muy por debajo de su entorno, es un día completo
 * (spec 021): solo se descarta un día sin dato o a cero.
 * @param {(number|null)[]} values Generación eólica diaria, en orden.
 * @param {number} index
 */
export function isCompleteDay(values, index) {
  const value = values[index];
  return isFiniteNumber(value) && value > 0;
}

/**
 * Descarta los días finales incompletos y devuelve los "size" últimos (D-9-14).
 * @param {{fecha: string, eolica: number|null}[]} series Ordenada por fecha.
 * @param {number} size
 */
export function selectCompleteWindow(series, size) {
  const values = series.map((day) => day.eolica);
  let end = series.length;
  while (end > 0 && !isCompleteDay(values, end - 1)) end -= 1;
  return {
    days: series.slice(Math.max(0, end - size), end),
    discarded: series.length - end,
  };
}

/**
 * Spec 022 (D-22-9): días posteriores al último real y anteriores a "before" (el objetivo
 * de mañana) que ya tienen predicción pero aún no real, como hoy.
 * @param {{fecha: string, eolica: number|null, prediccion?: {mwh?: number|null}|null}[] | undefined} historico
 * @param {string} lastComplete Último día con real dibujado (YYYY-MM-DD).
 * @param {string} before Primer día que no se añade (YYYY-MM-DD).
 * @returns {{fecha: string, mwh: number}[]}
 */
export function pendingPredictionDays(historico, lastComplete, before) {
  return (Array.isArray(historico) ? historico : [])
    .filter((day) => day.fecha > lastComplete && day.fecha < before
      && !isFiniteNumber(day.eolica) && isFiniteNumber(day.prediccion?.mwh))
    .map((day) => ({ fecha: day.fecha, mwh: /** @type {number} */ (day.prediccion?.mwh) }));
}

/**
 * Dos filas son comparables si comparten variables, ventana y días, y la
 * ventana es conocida (D-9-8).
 */
export function areComparable(rowA, rowB) {
  const a = rowA?.protocolo;
  const b = rowB?.protocolo;
  if (!a || !b) return false;
  if (!a.desde || !a.hasta || !a.dias) return false;
  return (
    a.variables === b.variables &&
    a.desde === b.desde &&
    a.hasta === b.hasta &&
    a.dias === b.dias
  );
}

/** Rechaza valores no finitos, errores negativos y R² mayor que 1 (CE-12). */
export function isPlausibleMetric(value, metric) {
  if (!isFiniteNumber(value)) return false;
  if (metric === "r2") return value <= 1;
  return value >= 0;
}

/** Diferencia B − A solo entre filas comparables con valores plausibles. */
export function metricDelta(rowA, rowB, metric) {
  if (!areComparable(rowA, rowB)) return null;
  const a = rowA[metric];
  const b = rowB[metric];
  if (!isPlausibleMetric(a, metric) || !isPlausibleMetric(b, metric)) return null;
  return b - a;
}

/** Número en formato español con separador de miles siempre. */
export function formatNumber(value, maxDigits) {
  return new Intl.NumberFormat("es-ES", {
    maximumFractionDigits: maxDigits,
    useGrouping: "always",
  }).format(value);
}

/** Métrica formateada con su unidad, o «no disponible». */
export function formatMetric(value, metric) {
  const config = METRIC_FORMAT[metric];
  if (!config) return STATUS.UNAVAILABLE;
  const plausible = metric === "mwh" ? isFiniteNumber(value) && value >= 0 : isPlausibleMetric(value, metric);
  if (!plausible) return STATUS.UNAVAILABLE;
  return formatNumber(value, config.digits) + config.unit;
}

/** Fecha larga en español, sin conversión de zona horaria. */
export function formatDateEs(isoDate) {
  const match = typeof isoDate === "string" ? ISO_DATE.exec(isoDate) : null;
  if (!match) return STATUS.UNAVAILABLE;
  const [, year, month, day] = match;
  const monthName = MONTHS[Number(month) - 1];
  if (!monthName || Number(day) < 1 || Number(day) > 31) return STATUS.UNAVAILABLE;
  return `${Number(day)} de ${monthName} de ${year}`;
}

/** Estado declarado por una fila de métricas. */
export function rowStatus(row) {
  const declared = row?.estado;
  return Object.values(STATUS).includes(declared) ? declared : STATUS.UNAVAILABLE;
}
