# Tareas — Spec 028

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-28-1 — Spec.** Diagnóstico con los registros de Render del 05/12.
- [x] **T-28-2 — Aprobación del autor.** «Realiza el resto de tareas» (05/12).
- [x] **T-28-3 — Pruebas (rojo).** `backend/tests/aemet_ritmo.test.mjs` con `logic_probe.py`: ritmo con un reloj falso (CA-1) y espera antes de cada petición de los dos clientes (CA-2).
- [x] **T-28-4 — Código (verde).** `INTERVALO_AEMET` y `esperar_turno` en `aemet_client.py`; uso en `download_aemet_diario` y en `aemet_forecast._pedir_json`.
- [x] **T-28-5 — Verificación local** (CA-3).
  - Backend 71/72: solo falla el hash del modelo, que ya fallaba antes.
  - `src/pipeline`: los 14 errores de `test_aemet_forecast` (`TestCaptura`) ya estaban antes del cambio; el resto, en verde.
  - Las pruebas fallaron primero con huecos de 0,55 s y 0,65 s entre peticiones.
- [ ] **T-28-6 — Producción** (CA-4).
- [ ] **T-28-7 — Cierre.** `MEMORY.md`.
