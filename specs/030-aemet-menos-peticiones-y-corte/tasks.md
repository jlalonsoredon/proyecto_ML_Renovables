# Tareas — Spec 030

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-30-1 — Spec.** Diagnóstico de las #127 y #128 (09/12) con los registros de Render y medición del retraso de publicación de AEMET con el historial del volcado.
- [ ] **T-30-2 — Aprobación del autor.**
- [ ] **T-30-3 — Pruebas (rojo).** `backend/tests/aemet_corte.test.mjs` con acciones de `logic_probe.py`:
  - ventana del backfill y día de `download_aemet_data` (CA-1, CA-2);
  - corte por red y por 429, y vuelta a 0 del contador y fin de la pausa con un reloj falso (CA-3 a CA-5).
- [ ] **T-30-4 — Código (verde).**
  - `RETRASO_PUBLICACION_DIAS` en `scheduler.py`, en el backfill y en `download_aemet_data`.
  - Corte (`FALLOS_PARA_CORTE`, `PAUSA_CORTE_MIN`) en `aemet_client.py`, usado por `download_aemet_diario` y `aemet_forecast._pedir_json`.
- [ ] **T-30-5 — Verificación local** (CA-6).
- [ ] **T-30-6 — Producción** (CA-7).
- [ ] **T-30-7 — Cierre.** `MEMORY.md`.
