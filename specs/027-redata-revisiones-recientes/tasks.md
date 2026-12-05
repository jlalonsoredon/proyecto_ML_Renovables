# Tareas — Spec 027

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-27-1 — Spec.** Diagnóstico (03/12: 42.720 guardado frente a 43.797 en REData) y decisiones.
- [x] **T-27-2 — Aprobación del autor.** «Realiza el resto de tareas» (05/12).
- [x] **T-27-3 — Pruebas (rojo).** En `backend/tests/ree_revision.test.mjs` con `logic_probe.py`:
  - revisión de los últimos días (CA-1);
  - sin revisión por defecto (CA-2);
  - un día de la revisión sin dato en REData (CA-3);
  - reconciliación del real (CA-4).
- [x] **T-27-4 — Código (verde).**
  - `REVISION_DIAS` y `revisar_dias` en `ree_client.ensure_recent_data`.
  - `revisar_dias` en `PredictionService.reconcile_reals`, y en `update_own_prediction_real` contar solo las filas que cambian.
  - El scheduler pasa `REVISION_DIAS`.
- [x] **T-27-5 — Verificación local** (CA-5). Backend 68/69 (solo falla el hash del modelo, preexistente), frontend 77/77. Sin cambios en el frontend, así que no hace falta el build. Las pruebas fallaron primero por `revisar_dias` desconocido.
- [x] **T-27-6 — Producción** (CA-6).
  - #101 (05/12, reejecutada): el volcado trae el 03/12 con **43.797 MWh** (antes 42.720), el valor de REData.
  - La primera tentativa de la #101 dio HTTP 502 porque coincidió con el cambio de instancia de un despliegue de Render; no es un fallo del código.
- [x] **T-27-7 — Cierre.** `MEMORY.md`.
