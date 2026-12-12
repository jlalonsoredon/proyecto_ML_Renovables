# Tareas — Spec 033

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-33-1 — Spec.** Comprobado el 12/12 que las 24 URL del XML responden con la elaboración del día y que sus campos cubren todo lo que usa la captura.
- [x] **T-33-2 — Aprobación del autor** (12/12: «Sí, impleméntala»). Incluye el archivo nuevo `backend/app/services/aemet_xml.py` y los XML de prueba en `backend/tests/fixtures/aemet_xml/` (D-33-7).
- [x] **T-33-3 — Fixtures.** Guardar los XML reales del 12/12 de Gecama (diaria y horaria) y uno malformado.
- [x] **T-33-4 — Pruebas (rojo).** `backend/tests/aemet_xml_respaldo.test.mjs` con acciones de `logic_probe.py` para CA-1 a CA-5.
- [x] **T-33-5 — Código (verde).**
  - `aemet_xml.py`: `xml_a_parte_diario`, `xml_a_parte_horario` y `descargar_parte_xml`.
  - Respaldo por parte en `aemet_forecast.descargar_partes`.
  - Canal de pausa `xml` en `aemet_client`.
  - «N de la API, M del XML» en el resumen de la captura.
- [x] **T-33-6 — Verificación local** (CA-6), 12/12:
  - backend 91/92 (solo el hash del modelo, previo), frontend 77/77, `src/pipeline` igual que antes;
  - la prueba CA-8 de la spec 031 cuenta ahora aparte las peticiones al XML (3, con las que se pausa también);
  - con el XML real de hoy, Gecama, Maranchón y Borja dan 7 filas cada una, con viento y racha para el 13/12.
- [x] **T-33-6b — Causa probable del 403** (12/12, a raíz de que el autor vio responder la API desde el cliente Scalar):
  - `_pedir_json` añadía `?api_key=` también a la URL de datos. Las observaciones nunca lo hicieron, y funcionan.
  - Si AEMET firma esas URL con CloudFront desde el 10/12, el parámetro de más invalida la firma: `403 AccessDenied` con cualquier clave e IP. Encaja con todo lo observado.
  - Arreglo: el segundo paso va sin clave (`con_clave=False`), con una prueba que lo fija. No se pudo probar en local (no hay clave válida); lo dirá la primera ejecución.
  - Si se confirma, la API vuelve a ser la fuente y el XML queda solo como respaldo.
- [ ] **T-33-7 — Producción** (CA-7): lanzar el workflow y revisar el paso de GitHub, los registros de Render y la predicción publicada.
- [ ] **T-33-8 — Comparación** cuando la API vuelva: la misma elaboración en JSON y en XML debe dar las mismas filas.
- [ ] **T-33-9 — Cierre.** `MEMORY.md`.
