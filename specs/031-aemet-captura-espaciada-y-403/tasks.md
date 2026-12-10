# Tareas — Spec 031

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-31-1 — Spec.** Diagnóstico del 403 (#133, #134), volumen de peticiones y horas de elaboración medidas en el archivo.
- [ ] **T-31-2 — Aprobación del autor**, incluida la decisión sobre D-31-4 (el 403 abre la pausa).
- [ ] **T-31-3 — Pruebas (rojo).** `backend/tests/aemet_captura_espaciada.test.mjs` con acciones de `logic_probe.py`:
  - `locations_due` (CA-1);
  - captura con el archivo reciente y parcial (CA-2);
  - registro del 403 (CA-3);
  - 403 y 404 en la pausa (CA-4).
- [ ] **T-31-4 — Código (verde).**
  - `INTERVALO_CAPTURA_H` y `locations_due`, y su uso en `aemet_forecast.capture_forecast`, con la consulta de la última captura por ubicación en `forecast_db`.
  - `capture_failed` para las capturas sin nada que pedir.
  - Aviso con cabeceras y cuerpo en los dos clientes; el 403 en `registrar_fallo_aemet`.
- [ ] **T-31-5 — Verificación local** (CA-5).
- [ ] **T-31-6 — Producción** (CA-6).
- [ ] **T-31-7 — Cierre.** `MEMORY.md`.
