# Tareas — Spec 026

Pruebas primero (constitución, «Tests como puerta»): cada prueba falla por la razón esperada y después se escribe el código mínimo.

- [x] **T-26-1 — Spec.** Diagnóstico medido (456 s, 14 llamadas; la `8175` sin datos del 11 al 22/11) y decisiones.
- [x] **T-26-2 — Aprobación del autor.**
- [x] **T-26-3 — Pruebas (rojo).** En `backend/tests/` con acciones de `logic_probe.py`:
  - `pending_backfill_days`: días sin filas, incompletos recientes, incompletos antiguos y límite de 7 días (CA-1, CA-2);
  - el backfill pide solo las estaciones que faltan (CA-3);
  - `download_aemet_diario` con y sin `estaciones` y una sesión falsa (CA-4).
- [x] **T-26-4 — Código (verde).** `pending_backfill_days` y `REINTENTO_DIAS` en `scheduler.py`, uso en `backfill_aemet_diario` y el parámetro `estaciones` en `aemet_client.download_aemet_diario`.
- [x] **T-26-5 — Verificación local.**
  - `node --test` en backend y frontend y `npm run build` (CA-6).
  - Repetir la medición del backfill con la BD del volcado (CA-5).
  - Hecho: backend 64/65 (solo falla el hash del modelo, preexistente), frontend 77/77, build sin errores. Medición real: **4 días, 4 llamadas, 158 s** (antes 14 llamadas y 456 s); el 26/11 pidió solo la `4452` (1,5 s). Casi todo el tiempo son dos esperas de 60 s por el 429.
- [ ] **T-26-6 — Producción.** Desplegar y revisar la duración de la primera ejecución programada tras un arranque en frío (CA-7).
  - 05/12: sin fallos de la #83 a la #100. «Pedir el snapshot» bajó de 553-714 s (02/12) a 194-283 s desde el 03/12. Ejecuciones de las 07:27 (tras la noche sin tráfico): #89 194 s y #95 197 s cumplen; **#100 (05/12) 343 s no cumple** (causa sin confirmar: sin acceso a los registros de Render).
- [ ] **T-26-7 — Cierre.** `MEMORY.md`.
