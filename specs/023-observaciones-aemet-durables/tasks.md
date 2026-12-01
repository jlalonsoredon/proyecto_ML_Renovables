# Tareas — Spec 023

Pruebas primero (constitución, «Tests como puerta»): fallan por la razón esperada y después se escribe el código mínimo.

- [x] **T-23-1 — Spec.** Diagnóstico (BD efímera, backfill cortado a los 10 min y en orden ascendente, sol/tmed perdidos en el histórico) y decisiones.
- [x] **T-23-2 — Pruebas (rojo).** Orden y salto del backfill (CA-1), archivo y restauración (CA-2, CA-3), V14 (CA-4) y sol/tmed en el histórico (CA-5).
- [x] **T-23-3 — Código (verde).** `backfill_aemet_diario`, `_observation_archive_rows`, `restore_observation_archive`, V14, `build_snapshot`, `refresh` y `build_historico`.
- [x] **T-23-4 — Verificación.** `node --test` en backend y frontend y `npm run build`. Desplegar, lanzar el workflow dos veces y comprobar CA-7.
  - #78 (17:44, tras el reinicio del despliegue): el backfill se volvió a cortar a los 10 min, pero al ir del más reciente al más antiguo el viento observado llegó al 28/11 (último publicado por AEMET); primer snapshot con `archivo_observaciones` (350 filas); `sol`/`tmed` ya salen en el histórico.
  - #79 (18:31, Render en frío tras más de 30 min sin tráfico, unos 45 s más de arranque que la #77): sin el aviso del backfill, viento observado hasta el 28/11 y 2 días rellenos. La restauración repuso las observaciones antes de que el backfill las descargara.
- [x] **T-23-5 — Cierre.** `MEMORY.md`.
