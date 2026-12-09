# Tareas — Spec 030

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-30-1 — Spec.** Diagnóstico de las #127 y #128 (09/12) con los registros de Render y medición del retraso de publicación de AEMET con el historial del volcado.
- [x] **T-30-2 — Aprobación del autor.** «Sí, impleméntala» (10/12).
- [x] **T-30-3 — Pruebas (rojo).** `backend/tests/aemet_corte.test.mjs` con acciones de `logic_probe.py`:
  - ventana del backfill y día de `download_aemet_data` (CA-1, CA-2);
  - corte por red y por 429, y vuelta a 0 del contador y fin de la pausa con un reloj falso (CA-3 a CA-5).
- [x] **T-30-4 — Código (verde).**
  - `RETRASO_PUBLICACION_DIAS` en `scheduler.py`, en el backfill y en `download_aemet_data`.
  - Corte (`FALLOS_PARA_CORTE`, `PAUSA_CORTE_MIN`) en `aemet_client.py`, usado por `download_aemet_diario` y `aemet_forecast._pedir_json`.
- [x] **T-30-5 — Verificación local** (CA-6).
  - Las cinco pruebas nuevas fallaron primero:
    - la ventana terminaba ayer;
    - la tarea diaria pedía ayer;
    - no existía `aemet_en_pausa`.
  - Backend 76/77: solo falla el hash del modelo, que ya fallaba antes. Frontend 77/77. `src/pipeline`: los mismos 14 errores que ya tenía `test_aemet_forecast`.
  - Pruebas antiguas ajustadas a la ventana nueva:
    - CA-1 de la spec 023 (`aemet_observaciones.test.mjs`): «hoy» se desplaza 2 días y conserva su intención;
    - CA-3 de la spec 026 (`aemet_backfill_reintentos.test.mjs`): ya no espera el 30/11 ni el 01/12.
- [ ] **T-30-6 — Producción** (CA-7).
  - #129 (09/12 23:42 UTC, manual con «force», tras desplegar `7c8fdb3`): **correcta en 28 s** y snapshot publicado para el 11/12 (114.163 MWh).
  - AEMET seguía sin ser accesible desde Render (`Network is unreachable`), mientras desde fuera respondía con normalidad:
    - 3 errores de red en 45 s y pausa a las 23:43:17;
    - el backfill, que empezó por el 07/12 (`hoy − 3`), y la captura se omitieron sin tocar la red.
  - Avisos de la #129:
    - `Paso capture_aemet_forecast: fallo`;
    - `Paso capture_ree_forecast: fallo` (REData también caído);
    - `Paso download_aemet_data: parcial`;
    - respaldo de tiempo real de REE durante 5 días.
    La predicción usa la última previsión archivada.
  - Pendiente: ver si el bloqueo de Render → AEMET persiste en la ejecución de las 07:27 del 10/12. Si persiste, el corte evita los 502, pero el modelo trabaja con previsiones cada vez más antiguas.
- [ ] **T-30-7 — Cierre.** `MEMORY.md`.
