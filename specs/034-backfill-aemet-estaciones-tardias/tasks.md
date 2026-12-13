# Tareas — Spec 034

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-34-1 — Spec.** Huecos medidos en la BD (solo la `8175`, 13 días), AEMET ya publica los del 11 al 22/11, y una petición de rango de 33 días funciona.
- [ ] **T-34-2 — Aprobación del autor.**
- [ ] **T-34-3 — Pruebas (rojo).** Ampliar `backend/tests/aemet_backfill_reintentos.test.mjs` con CA-1 a CA-5, con acciones de `logic_probe.py`. La prueba antigua del plazo de 7 días (CA-1 y CA-2 de la spec 026) se actualiza al nuevo plazo.
- [ ] **T-34-4 — Código (verde).**
  - `REINTENTO_DIAS = 35` en `scheduler.py`.
  - `download_aemet_rango` en `aemet_client.py`, con tramos de 31 días como mucho.
  - Agrupación por estación en `backfill_aemet_diario` y registro por estación.
- [ ] **T-34-5 — Verificación local** (CA-6): backend, frontend y `src/pipeline` contra la línea base.
- [ ] **T-34-6 — Producción** (CA-7), **antes del 17/12**: desplegar, lanzar el workflow y comprobar el registro del backfill y el volcado.
- [ ] **T-34-7 — Cierre.** `MEMORY.md`.
