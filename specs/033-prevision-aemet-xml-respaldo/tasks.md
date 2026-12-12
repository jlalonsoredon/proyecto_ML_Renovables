# Tareas — Spec 033

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-33-1 — Spec.** Comprobado el 12/12 que las 24 URL del XML responden con la elaboración del día y que sus campos cubren todo lo que usa la captura.
- [ ] **T-33-2 — Aprobación del autor.** Incluye el archivo nuevo `backend/app/services/aemet_xml.py` y los XML de prueba en `backend/tests/fixtures/aemet_xml/` (D-33-7).
- [ ] **T-33-3 — Fixtures.** Guardar los XML reales del 12/12 de Gecama (diaria y horaria) y uno malformado.
- [ ] **T-33-4 — Pruebas (rojo).** `backend/tests/aemet_xml_respaldo.test.mjs` con acciones de `logic_probe.py` para CA-1 a CA-5.
- [ ] **T-33-5 — Código (verde).**
  - `aemet_xml.py`: `xml_a_parte_diario`, `xml_a_parte_horario` y `descargar_parte_xml`.
  - Respaldo por parte en `aemet_forecast.descargar_partes`.
  - Canal de pausa `xml` en `aemet_client`.
  - «N de la API, M del XML» en el resumen de la captura.
- [ ] **T-33-6 — Verificación local** (CA-6): backend, frontend y `src/pipeline` contra la línea base.
- [ ] **T-33-7 — Producción** (CA-7): lanzar el workflow y revisar el paso de GitHub, los registros de Render y la predicción publicada.
- [ ] **T-33-8 — Comparación** cuando la API vuelva: la misma elaboración en JSON y en XML debe dar las mismas filas.
- [ ] **T-33-9 — Cierre.** `MEMORY.md`.
