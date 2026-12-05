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
  - Primera observación, 05/12, #101 reejecutada, con la instancia recién desplegada:
    - «Pedir el snapshot» tardó 169 s, frente a los 194-343 s de las ejecuciones de las 07:27.
    - Los registros confirman el ritmo: una petición cada 1,5 s.
    - Hubo **un** 429 en la captura (10:23:45), justo después de un HTTP 500 de AEMET (Mula), frente a 2-3 antes.
    - Los dos 429 de las 10:20:57 y 10:21:00 coinciden con el solape de dos instancias durante el despliegue, que comparten clave.
  - Pendiente: revisar las ejecuciones de las 07:27 y las 11:27 del 06/12.
  - Si siguen apareciendo 429, siguientes pasos posibles:
    - subir `INTERVALO_AEMET` a 2 s;
    - evitar que `download_aemet_data(ayer)` vuelva a pedir las 11 estaciones que el backfill acaba de pedir (en la #101 fueron 11 peticiones redundantes).
- [ ] **T-28-7 — Cierre.** `MEMORY.md`.
