# Tareas — Spec 020

Cada parte empieza por sus pruebas (constitución, «Tests como puerta»): se escriben primero, se ejecutan y deben **fallar** (rojo) por la razón esperada; después se escribe el código mínimo para ponerlas en verde. Con pruebas en rojo no se pasa a la tarea siguiente.

Las pruebas del backend siguen el patrón existente: `backend/tests/*.test.mjs` con `node --test`, que llama a la lógica Python real a través de `backend/tests/logic_probe.py`. Las del frontend van en `frontend/tests/`.

- [x] **T-20-1 — Spec.** `spec.md` con el diagnóstico (REData parada desde el 26/11, bloqueo de IP descartado), las decisiones, los criterios y los riesgos.

- [x] **T-20-2 — Pruebas del parser (rojo).** Fixture con la respuesta real de `demanda.ree.es` del 26/11 en `backend/tests/fixtures/`. Pruebas:
  - la energía eólica del 26/11 es 253.286 MWh ± 50 (253,3 GWh, igual que REData) (CA-1);
  - un día con menos registros de los esperados devuelve `None` (CA-2);
  - los días del cambio de hora esperan 276 y 300 registros (CA-2);
  - una respuesta vacía, no JSON o sin `valoresHorariosGeneracion` devuelve `None` sin excepción (D-20-9).
  - Hecho cuando: las pruebas existen y fallan porque el parser aún no existe.
- [x] **T-20-3 — Parser (verde).** Función pura en `ree_client.py` que recibe la respuesta JSONP y una fecha y devuelve los MWh eólicos del día o `None`.
  - Hecho cuando: las pruebas de T-20-2 en verde.

- [x] **T-20-4 — Pruebas de la integración (rojo).** Con una sesión HTTP simulada (como las pruebas actuales de `ensure_recent_data`) y una BD temporal:
  - REData sin un día y tiempo real con él: se guarda con `tecnologia = "Eólica"` y `tipo = "Tiempo real REE"` (CA-3);
  - en la ejecución siguiente, REData ya con el día: se pide de nuevo y sustituye al del respaldo (CA-3);
  - fallan las dos fuentes: el día queda ausente y no se inventa ningún valor (CA-5);
  - el respaldo no se usa para hoy ni para días que REData sí devolvió (D-20-3).
  - Hecho cuando: las pruebas fallan por la razón esperada.
- [x] **T-20-5 — Descarga e integración (verde).** `fetch_wind_realtime(fecha)` con el mismo tiempo de espera y gestión de errores que `fetch_generation`; integración en `ensure_recent_data` y `missing_generation_dates`. Revisar antes que nada más depende de `tipo = "Renovable"` para la eólica.
  - Hecho cuando: las pruebas de T-20-4 en verde y el resto del backend igual que antes.

- [x] **T-20-6 — Pruebas del aviso (rojo).** Backend: el snapshot lleva el aviso de D-20-6 solo si usa días del respaldo, y ese aviso no impide la caché. Frontend: `avisosBloqueantes` no cuenta ese aviso y `shouldSkipRefresh` no lo trata como bloqueante (CA-4).
  - Hecho cuando: las pruebas fallan por la razón esperada.
- [x] **T-20-7 — Aviso (verde).** Aviso en el snapshot y en `AVISOS_ESPERADOS` del backend y del frontend.
  - Hecho cuando: las pruebas de T-20-6 en verde.

- [ ] **T-20-8 — Verificación.** `node --test` en frontend y backend, y `npm run build`; tras desplegar, lanzar el workflow y comprobar CA-7.
- [ ] **T-20-9 — Cierre.** `MEMORY.md`.
