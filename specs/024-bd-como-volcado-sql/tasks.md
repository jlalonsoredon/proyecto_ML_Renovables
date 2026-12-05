# Tareas — Spec 024

Pruebas primero (constitución, «Tests como puerta»): cada prueba falla por la razón esperada y después se escribe el código mínimo. Los cambios se hacen primero en `src/` y luego en el backend (constitución, orden del procedimiento).

## Fase 0 — Aprobación

- [x] **T-24-1 — Spec.** Contexto, tamaños medidos, decisiones y criterios.
- [x] **T-24-2 — Respuestas del autor.** P-1 (`parte_json`), P-2 (cambios locales de la `.db` de `src`) y comprobación de P-3 en Render.

## Fase 1 — Volcado y carga (`src/`)

- [x] **T-24-3 — Pruebas (rojo).** `src/pipeline/tests/test_db_dump.py`:
  - determinismo con otro orden de inserción y diff de una sola línea (CA-1);
  - ida y vuelta sobre una BD vacía (CA-2).
- [x] **T-24-4 — Código (verde).** `src/pipeline/db_dump.py` con `dump_table` y `load_dump`.
- [x] **T-24-5 — Volcado inicial.**
  - Copia de las dos `.db`.
  - Volcado desde `src` más las filas que falten de `backend` (D-24-4), escrito en `backend/data/volcado/`.
  - Comprobación de recuentos frente a las dos BD.
  - Hecho: la de `backend` no aportó filas (es un subconjunto de la de `src`). Volcado de 6,4 MB (generación 10.735, AEMET 30.564, previsiones 3.226, predicciones 10). Ida y vuelta idéntica. Copias en el scratchpad de la sesión (`respaldo-024`).

## Fase 2 — Backend y workflow

- [x] **T-24-6 — Pruebas (rojo).**
  - Paridad de `db_dump` (CA-3).
  - `init_db` desde el volcado (CA-4).
  - `GET /api/internal/dump` con y sin token (CA-5), en `backend/tests/` con acciones de `logic_probe.py`.
  - V15 en `frontend/tests/db-dump-check.test.mjs` (CA-6).
- [x] **T-24-7 — Código (verde).**
  - `backend/app/services/db_dump.py`, `init_db`, el endpoint de `internal.py`, `frontend/src/utils/db-dump-check.mjs`.
  - Pasos de `forecast-refresh.yml`: pedir, validar, escribir y añadir al commit; aviso en el resumen si V15 falla (CA-9).
- [x] **T-24-8 — Verificación local.**
  - `node --test` en backend y frontend, pruebas de `src/pipeline` y `npm run build` (CA-7).
  - Arranque del backend sin `.db` y comprobación de que la crea desde el volcado.
  - Hecho: backend 61/62 (solo falla el hash del modelo, preexistente), frontend 75/75, `src` OK y build sin errores. uvicorn sin BD la carga desde el volcado (0,5 s); `/api/internal/dump` da 401 sin token y las cuatro tablas con él. Simulación de Render (semilla binaria vieja + volcado + `init_db`): el volcado resultante es **idéntico byte a byte** al versionado y V15 no da problemas.

## Fase 3 — Producción y notebook

- [x] **T-24-9 — Despliegue y CA-8.**
  - Lanzar el workflow y comprobar el commit conjunto con el diff mínimo del volcado.
  - Forzar o esperar un arranque en frío, lanzar de nuevo y revisar en los registros que solo descarga los días nuevos.
  - #80 (21:51, tras el despliegue): el commit `e44dc65` lleva snapshot y volcado juntos; el diff del volcado son solo filas nuevas (generación 25-30/11, 175 observaciones AEMET hasta el 28/11, 448 previsiones) y ninguna borrada. Refresco de 654 s, como la #79: el volcado inicial solo tenía AEMET hasta el 11/11 y el backfill bajó casi 35 días. Una línea antigua de `generacion` cambió en el último dígito del decimal (redondeo distinto del SQLite de Render al leer el literal, 1 ULP): ruido, no pérdida.
  - #81 (22:15, tras el redespliegue con el volcado de la #80): **refresco de 121 s** (frente a 654 s y 624 s), sin aviso de backfill. El volcado solo cambió en `prediccion_diaria` (201 filas nuevas y 71 actualizadas, ninguna clave perdida) y una fila de `prediccion_propia`; generación y AEMET idénticas (la línea del decimal ya no cambia: se estabiliza tras una vuelta). No se revisaron los registros de Render (sesión del panel caducada): la prueba es la duración.
  - **Corrección (02/12):** los 121 s de la #81 no eran un arranque en frío: Render no se había reiniciado y el backfill de AEMET ya había terminado en ese proceso. Las cinco ejecuciones del 02/12 (#83-#87) volvieron a tardar 553-714 s. Causa, medida en local con la BD del volcado (456 s, 14 llamadas): `backfill_aemet_diario` trata como pendiente todo día al que le falte una estación, y la `8175` no tiene datos del 11 al 22/11 (10 días). Esos días se vuelven a pedir en cada arranque, con esperas de 60 s por el 429, y `refresh` espera al backfill. El volcado sí cumple su parte (generación y AEMET al arrancar, diff mínimo); falta que el backfill no repita días que no van a completarse.
- [x] **T-24-10 — Notebook.** Celda inicial de `main.ipynb` que reconstruye la `.db` local desde el volcado (D-24-7). Se ejecuta solo esa celda: no reentrenar.
  - Hecho: celda 3 (tras la configuración de `DB_PATH`). Probada por separado: sin BD la reconstruye con los recuentos del volcado; con BD no la toca. `test_integridad_notebook` en verde. El resto del notebook no se ha ejecutado.
- [x] **T-24-11 — Retirada de las `.db` binarias.** Con aprobación expresa (D-24-8): copia, `git rm --cached`, `.gitignore`.
  - 05/12, aprobada por el autor («quiero quitar las bbdd de git»). Copias de las dos `.db` y de la de `src` en HEAD en el scratchpad de la sesión (`respaldo-t2411`). Los archivos siguen en disco; `.gitignore` excluye `*.db`, `*.db-wal` y `*.db-shm`. En Render el backend crea la BD vacía (`_get_conn` crea la carpeta) y la llena con `load_seed_dump`.
  - Las pruebas `persistence_api` y `prediction_contract` leen `src/data/ree_generacion.db`: en un clon nuevo hay que reconstruirla antes con la celda 3 del notebook.
- [x] **T-24-12 — Cierre.** `MEMORY.md` y `AGENTS.md`: la nota «BD no sincronizadas» y la ruta de la BD.
