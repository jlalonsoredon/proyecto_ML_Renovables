// Iconos del diagrama de arquitectura de Proceso (spec 025, D-25-6).
import { test } from "node:test";
import assert from "node:assert/strict";
import { existsSync, readdirSync, readFileSync } from "node:fs";

const componente = new URL("../src/components/proceso/DiagramaArquitectura.astro", import.meta.url);
const carpeta = new URL("../public/arquitectura/", import.meta.url);

// Nombres de archivo de icono citados en el componente, p. ej. "fastapi.svg".
const iconosCitados = () => {
  const texto = readFileSync(componente, "utf8");
  return [...new Set([...texto.matchAll(/"([\w-]+\.(?:svg|png))"/g)].map((m) => m[1]))].sort();
};

test("el componente del diagrama existe y cita iconos", () => {
  assert.ok(existsSync(componente), "falta DiagramaArquitectura.astro");
  assert.ok(iconosCitados().length > 0, "el componente no cita ningún icono");
});

test("todo icono citado existe en public/arquitectura y no sobra ninguno", () => {
  assert.ok(existsSync(carpeta), "falta la carpeta public/arquitectura");
  const enCarpeta = readdirSync(carpeta).filter((f) => /\.(svg|png)$/.test(f)).sort();
  assert.deepEqual(enCarpeta, iconosCitados());
});
