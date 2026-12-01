# Tareas — Spec 023

Pruebas primero (constitución, «Tests como puerta»): fallan por la razón esperada y después se escribe el código mínimo.

- [x] **T-23-1 — Spec.** Diagnóstico (BD efímera, backfill cortado a los 10 min y en orden ascendente, sol/tmed perdidos en el histórico) y decisiones.
- [x] **T-23-2 — Pruebas (rojo).** Orden y salto del backfill (CA-1), archivo y restauración (CA-2, CA-3), V14 (CA-4) y sol/tmed en el histórico (CA-5).
- [x] **T-23-3 — Código (verde).** `backfill_aemet_diario`, `_observation_archive_rows`, `restore_observation_archive`, V14, `build_snapshot`, `refresh` y `build_historico`.
- [ ] **T-23-4 — Verificación.** `node --test` en backend y frontend y `npm run build`. Desplegar, lanzar el workflow dos veces y comprobar CA-7.
- [ ] **T-23-5 — Cierre.** `MEMORY.md`.
