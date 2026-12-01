# Tareas — Spec 024

Pruebas primero (constitución, «Tests como puerta»): cada prueba falla por la razón esperada y después se escribe el código mínimo. Los cambios se hacen primero en `src/` y luego en el backend (constitución, orden del procedimiento).

## Fase 0 — Aprobación

- [x] **T-24-1 — Spec.** Contexto, tamaños medidos, decisiones y criterios.
- [ ] **T-24-2 — Respuestas del autor.** P-1 (`parte_json`), P-2 (cambios locales de la `.db` de `src`) y comprobación de P-3 en Render.

## Fase 1 — Volcado y carga (`src/`)

- [ ] **T-24-3 — Pruebas (rojo).** `src/pipeline/tests/test_db_dump.py`:
  - determinismo con otro orden de inserción y diff de una sola línea (CA-1);
  - ida y vuelta sobre una BD vacía (CA-2).
- [ ] **T-24-4 — Código (verde).** `src/pipeline/db_dump.py` con `dump_table` y `load_dump`.
- [ ] **T-24-5 — Volcado inicial.**
  - Copia de las dos `.db`.
  - Volcado desde `src` más las filas que falten de `backend` (D-24-4), escrito en `backend/data/volcado/`.
  - Comprobación de recuentos frente a las dos BD.

## Fase 2 — Backend y workflow

- [ ] **T-24-6 — Pruebas (rojo).**
  - Paridad de `db_dump` (CA-3).
  - `init_db` desde el volcado (CA-4).
  - `GET /api/internal/dump` con y sin token (CA-5), en `backend/tests/` con acciones de `logic_probe.py`.
  - V15 en `frontend/tests/db-dump-check.test.mjs` (CA-6).
- [ ] **T-24-7 — Código (verde).**
  - `backend/app/services/db_dump.py`, `init_db`, el endpoint de `internal.py`, `frontend/src/utils/db-dump-check.mjs`.
  - Pasos de `forecast-refresh.yml`: pedir, validar, escribir y añadir al commit; aviso en el resumen si V15 falla (CA-9).
- [ ] **T-24-8 — Verificación local.**
  - `node --test` en backend y frontend, pruebas de `src/pipeline` y `npm run build` (CA-7).
  - Arranque del backend sin `.db` y comprobación de que la crea desde el volcado.

## Fase 3 — Producción y notebook

- [ ] **T-24-9 — Despliegue y CA-8.**
  - Lanzar el workflow y comprobar el commit conjunto con el diff mínimo del volcado.
  - Forzar o esperar un arranque en frío, lanzar de nuevo y revisar en los registros que solo descarga los días nuevos.
- [ ] **T-24-10 — Notebook.** Celda inicial de `main.ipynb` que reconstruye la `.db` local desde el volcado (D-24-7). Se ejecuta solo esa celda: no reentrenar.
- [ ] **T-24-11 — Retirada de las `.db` binarias.** Con aprobación expresa (D-24-8): copia, `git rm --cached`, `.gitignore`.
- [ ] **T-24-12 — Cierre.** `MEMORY.md` y `AGENTS.md`: la nota «BD no sincronizadas» y la ruta de la BD.
