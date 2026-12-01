# Tareas — Spec 025

Pruebas primero (constitución, «Tests como puerta»).

## Fase 0 — Aprobación

- [x] **T-25-1 — Spec.** Contexto, decisiones y criterios.
- [x] **T-25-2 — Aprobación del autor.**

## Fase 1 — Prueba e iconos

- [x] **T-25-3 — Prueba (rojo).** `frontend/tests/arquitectura.test.mjs` (D-25-6).
- [x] **T-25-4 — Iconos.** Copiar los 28 iconos a `frontend/public/arquitectura/` (D-25-2).

## Fase 2 — Componente y página

- [x] **T-25-5 — Componente (verde).** `DiagramaArquitectura.astro` con los tokens de la web, el scroll horizontal y la nota para móvil (D-25-1, D-25-4).
- [x] **T-25-6 — Bloque en Proceso.** Bloque `arquitectura` y su entrada en el índice (D-25-3).

## Fase 3 — Verificación

- [x] **T-25-7 — Comprobación.** `node --test`, `npm run build`, y vista en escritorio y en móvil con los temas claro y oscuro (CA-1 a CA-5).
  - Hecho: `node --test` da 153/155. Las 2 nuevas pasan; los 2 fallos son previos y ajenos al frontend: el artefacto del backend frente a LR-19, y la suite de Python, que en Git Bash corre con el Python de Inkscape y falla con `zoneinfo`.
  - `npm run build` sin errores.
  - Comprobado en el navegador: a 1440 px se ve al 95 % sin scroll, con los temas claro y oscuro y los 34 iconos; a 375 px se ve al 75 %, con scroll horizontal y la nota visible, y la página no desborda; sin errores en consola.
- [x] **T-25-8 — MEMORY.md.**
