// Spec 024, V15: comprueba que el volcado de la BD que devuelve el backend
// no pierde nada del que está versionado antes de que el workflow lo escriba.
// Funciones puras: reciben los textos y devuelven la lista de problemas.

export const DUMP_TABLES = ["generacion", "aemet_diario", "prediccion_diaria", "prediccion_propia"];

const INSERT = /^INSERT OR REPLACE INTO "[^"]+" VALUES\((.*)\);$/;

/** Separa los valores de un VALUES(...) respetando comillas y paréntesis. */
function splitValues(texto) {
  const valores = [];
  let actual = "";
  let enComillas = false;
  let profundidad = 0;
  for (let i = 0; i < texto.length; i += 1) {
    const c = texto[i];
    if (enComillas) {
      actual += c;
      if (c === "'") {
        if (texto[i + 1] === "'") {
          actual += "'";
          i += 1;
        } else {
          enComillas = false;
        }
      }
    } else if (c === "'") {
      enComillas = true;
      actual += c;
    } else if (c === "(") {
      profundidad += 1;
      actual += c;
    } else if (c === ")") {
      profundidad -= 1;
      actual += c;
    } else if (c === "," && profundidad === 0) {
      valores.push(actual.trim());
      actual = "";
    } else {
      actual += c;
    }
  }
  valores.push(actual.trim());
  return valores;
}

/**
 * Lee un volcado de `db_dump.py`.
 * @param {string} texto
 * @returns {{tabla: string|null, columnas: string[], clave: string[], filas: number, claves: Set<string>}}
 */
export function parseDump(texto) {
  const lineas = String(texto ?? "").split(/\r?\n/);
  const cabecera = (nombre) => {
    const linea = lineas.find((l) => l.startsWith(`-- ${nombre}: `));
    return linea ? linea.slice(nombre.length + 4).trim() : null;
  };
  const lista = (valor) => (valor ? valor.split(",").map((s) => s.trim()) : []);
  const columnas = lista(cabecera("columnas"));
  const clave = lista(cabecera("clave"));
  const posiciones = clave.map((c) => columnas.indexOf(c));
  const claves = new Set();
  let filas = 0;
  for (const linea of lineas) {
    const encontrado = INSERT.exec(linea);
    if (!encontrado) continue;
    filas += 1;
    const valores = splitValues(encontrado[1]);
    claves.add(JSON.stringify(posiciones.map((p) => valores[p])));
  }
  return { tabla: cabecera("tabla"), columnas, clave, filas, claves };
}

/**
 * V15: problemas del volcado nuevo frente al versionado.
 * @param {Record<string, string|null|undefined>} anteriores texto versionado por tabla (null si no hay)
 * @param {Record<string, string|null|undefined>} nuevos texto devuelto por el backend por tabla
 * @returns {string[]}
 */
export function checkDumpUpdate(anteriores, nuevos) {
  const problemas = [];
  for (const tabla of DUMP_TABLES) {
    const texto = nuevos?.[tabla];
    if (typeof texto !== "string" || !texto) {
      problemas.push(`V15: falta la tabla ${tabla}`);
      continue;
    }
    const nuevo = parseDump(texto);
    if (nuevo.tabla !== tabla || !nuevo.columnas.length || !nuevo.clave.length) {
      problemas.push(`V15: ${tabla} no es un volcado de db_dump.py`);
      continue;
    }
    const previo = anteriores?.[tabla];
    if (typeof previo !== "string" || !previo) continue;
    const anterior = parseDump(previo);
    if (anterior.columnas.join(",") !== nuevo.columnas.join(",") || anterior.clave.join(",") !== nuevo.clave.join(",")) {
      problemas.push(`V15: ${tabla} cambia de columnas o de clave`);
      continue;
    }
    if (nuevo.filas < anterior.filas) {
      problemas.push(`V15: ${tabla} tiene ${nuevo.filas} filas, menos que las ${anterior.filas} versionadas`);
    }
    let perdidas = 0;
    for (const clave of anterior.claves) if (!nuevo.claves.has(clave)) perdidas += 1;
    if (perdidas) problemas.push(`V15: ${tabla} pierde ${perdidas} clave(s) del volcado versionado`);
  }
  return problemas;
}
