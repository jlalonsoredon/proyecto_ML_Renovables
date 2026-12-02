# Tareas — Spec 026

Pruebas primero (constitución, «Tests como puerta»): cada prueba falla por la razón esperada y después se escribe el código mínimo.

- [x] **T-26-1 — Spec.** Diagnóstico medido (456 s, 14 llamadas; la `8175` sin datos del 11 al 22/11) y decisiones.
- [ ] **T-26-2 — Aprobación del autor.**
- [ ] **T-26-3 — Pruebas (rojo).** En `backend/tests/` con acciones de `logic_probe.py`:
  - `pending_backfill_days`: días sin filas, incompletos recientes, incompletos antiguos y límite de 7 días (CA-1, CA-2);
  - el backfill pide solo las estaciones que faltan (CA-3);
  - `download_aemet_diario` con y sin `estaciones` y una sesión falsa (CA-4).
- [ ] **T-26-4 — Código (verde).** `pending_backfill_days` y `REINTENTO_DIAS` en `scheduler.py`, uso en `backfill_aemet_diario` y el parámetro `estaciones` en `aemet_client.download_aemet_diario`.
- [ ] **T-26-5 — Verificación local.**
  - `node --test` en backend y frontend y `npm run build` (CA-6).
  - Repetir la medición del backfill con la BD del volcado (CA-5).
- [ ] **T-26-6 — Producción.** Desplegar y revisar la duración de la primera ejecución programada tras un arranque en frío (CA-7).
- [ ] **T-26-7 — Cierre.** `MEMORY.md`.
