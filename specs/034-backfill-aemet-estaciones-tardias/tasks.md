# Tareas — Spec 034

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-34-1 — Spec.** Huecos medidos en la BD (solo la `8175`, 13 días), AEMET ya publica los del 11 al 22/11, y una petición de rango de 33 días funciona.
- [x] **T-34-2 — Aprobación del autor** (13/12: «Sí, impleméntala»).
- [x] **T-34-3 — Pruebas (rojo).** Ampliar `backend/tests/aemet_backfill_reintentos.test.mjs` con CA-1 a CA-5, con acciones de `logic_probe.py`. La prueba antigua del plazo de 7 días (CA-1 y CA-2 de la spec 026) se actualiza al nuevo plazo.
- [x] **T-34-4 — Código (verde).**
  - `REINTENTO_DIAS = 35` en `scheduler.py`.
  - `download_aemet_rango` en `aemet_client.py`, con tramos de 31 días como mucho.
  - Agrupación por estación en `backfill_aemet_diario` y registro por estación.
- [x] **T-34-5 — Verificación local** (CA-6), 13/12:
  - backend 96/97 (solo el hash del modelo, previo), frontend 77/77, `src/pipeline` igual que antes;
  - pruebas antiguas adaptadas a las peticiones por rango: spec 026 (CA-3), spec 030 (CA-1) y spec 023 (CA-1). La de la spec 023 ya no comprueba el orden por día, solo que se saltan los días repuestos entretanto;
  - petición real con la clave local: el rango 08/11→10/12 de la `8175` devuelve 29 días, incluidos los del 11 al 22/11.
- [x] **T-34-6 — Producción** (CA-7), 13/12:
  - Despliegue 6978175 a las 14:06. El backfill del arranque registró «Backfill AEMET 8175 2026-11-11→2026-12-10: 10 de 14 días recuperados». Los 4 que faltan (07-10/12) aún no están publicados.
  - Las demás estaciones solo pidieron el 10/12, todavía sin publicar («sin URL de datos»).
  - Ejecución #152: el volcado `aemet_diario.sql` (daef043) ya tiene los 12 días del 11 al 22/11 de la `8175`.
- [x] **T-34-7 — Cierre.** `MEMORY.md` (13/12).
