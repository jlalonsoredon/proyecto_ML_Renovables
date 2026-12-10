# Tareas — Spec 031

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-31-1 — Spec.** Diagnóstico del 403 (#133, #134), volumen de peticiones y horas de elaboración medidas en el archivo.
- [x] **T-31-2 — Aprobación del autor**, con D-31-4 (10/12: «Sí, con D-31-4»).
- [x] **T-31-3 — Pruebas (rojo).** `backend/tests/aemet_captura_espaciada.test.mjs` con acciones de `logic_probe.py`:
  - `locations_due` (CA-1);
  - captura con el archivo reciente y parcial (CA-2);
  - registro del 403 (CA-3);
  - 403 y 404 en la pausa (CA-4).
- [x] **T-31-4 — Código (verde).**
  - `INTERVALO_CAPTURA_H` y `locations_due`, y su uso en `aemet_forecast.capture_forecast`, con la consulta de la última captura por ubicación en `forecast_db`.
  - `capture_failed` para las capturas sin nada que pedir.
  - Aviso con cabeceras y cuerpo en los dos clientes; el 403 en `registrar_fallo_aemet`.
- [x] **T-31-5 — Verificación local** (CA-5), el 10/12: backend 80/81 (solo el hash del modelo, previo), frontend 77/77, `src/pipeline` con los mismos 24 fallos previos. Las pruebas antiguas de captura recapturan a propósito y pasan `intervalo_h=0`.
- [ ] **T-31-6 — Producción** (CA-6).
- [ ] **T-31-7 — Cierre.** `MEMORY.md`.
