# Spec 023 — Observaciones de AEMET durables en el snapshot

Estado: implementada y verificada (01/12/2026). Aprobada por el autor: «realiza la opción B».

## Contexto

En la gráfica, las barras de viento con borde y sin relleno indican que ese día se usa la **previsión** de AEMET porque aún no hay observación. Los snapshots del 30/11 (17:18 y 21:18) y del 01/12 (11:28) tenían el viento observado solo hasta el 22-23/11 y rellenaban 7 días, aunque AEMET ya había publicado las observaciones hasta el 28/11. El snapshot de las 17:10 del 01/12 sí llegaba al 28/11.

Causa:

1. **La BD de Render es efímera.** Cada despliegue o arranque en frío empieza sin `aemet_diario`. `render.yaml` declara un disco, pero el servicio real no lo usa.
2. **El backfill tarda más de lo que espera el refresco.** Descarga 35 días × 11 estaciones con la API de dos pasos de AEMET, pausas y esperas de 60 s ante un 429. `refresh` espera como mucho `BACKFILL_TIMEOUT_S` (10 min) y sigue: «El backfill de AEMET no terminó en 10 minutos; se continúa sin esperar más».
3. **El backfill va del día más antiguo al más reciente.** Al cortarse tiene los días viejos y le faltan los recientes, que son los de la gráfica y los de `vel_ma3/7/14` y `racha_ma3/7/14`. El modelo los calcula entonces con la previsión.

Además, `charts.build_historico` lee las observaciones solares (`get_solar_for_dates`) pero no las usa: `_aemet_history_day` recibe solo el viento. Por eso `historico[].aemet.sol` y `.tmed` salen siempre vacíos.

## Decisiones

- **D-23-1 — Backfill del más reciente al más antiguo.** `backfill_aemet_diario` recorre los días pendientes en orden descendente. Antes de descargar cada día comprueba de nuevo si ya está completo (todas las estaciones de `ESTACIONES_OBSERVACION`), porque la restauración (D-23-3) puede haberlo repuesto mientras tanto.
- **D-23-2 — Archivo de observaciones en el snapshot.** Nuevo bloque `archivo_observaciones` con `{"aemet": [...]}`: las filas de `aemet_diario` de los últimos `OBSERVACIONES_DIAS` = 35 días (la ventana del backfill) que terminan ayer, ordenadas por fecha e indicativo. Cada fila lleva `fecha`, `indicativo`, `velmedia`, `racha`, `sol`, `tmed`: lo que usan el modelo y la gráfica. Tamaño: unas 385 filas. Es un campo nuevo y opcional del snapshot; no cambia los existentes.
- **D-23-3 — Restauración al refrescar.** `refresh` restaura el archivo de observaciones del snapshot anterior junto a las predicciones y las previsiones, antes del atajo de caché. Usa `save_aemet_diario`, que no pisa filas existentes. Solo acepta filas de la ventana, de estaciones conocidas y con valores finitos o nulos. Si restaura alguna fila, se recalcula igual que con las predicciones.
- **D-23-4 — Validación V14.** Si el snapshot trae `archivo_observaciones`, debe ser un objeto con una lista `aemet` de como mucho `OBSERVACIONES_MAX` = 600 filas, cada una con fecha dentro de la ventana, indicativo y valores finitos o nulos. Igual que V13, es opcional para aceptar los snapshots anteriores.
- **D-23-5 — Sol y temperatura en el histórico.** `build_historico` combina en `_aemet_history_day` la observación de viento y la solar del día.
- **D-23-6 — Sin cambios en el modelo, el notebook ni el frontend.** No cambian `FEATURE_COLS`, el `.joblib` ni `src/`. El frontend no lee el bloque nuevo; las barras se corrigen solas al llegar las observaciones.

## Criterios de aceptación

- **CA-1** El backfill descarga los días pendientes del más reciente al más antiguo y omite los que se completan mientras se ejecuta.
- **CA-2** `_observation_archive_rows` devuelve las filas de la ventana con los seis campos. Restaurarlas en una BD vacía reproduce las mismas observaciones diarias (`get_wind_observations`, `get_solar_observations`).
- **CA-3** La restauración ignora filas fuera de la ventana, de estaciones desconocidas o con valores no finitos, y es idempotente (la segunda vez repone 0 filas).
- **CA-4** V14 acepta un archivo correcto y rechaza uno mal formado; un snapshot sin el bloque sigue siendo válido.
- **CA-5** `historico[].aemet.sol` y `.tmed` salen con su observación y origen «observacion» cuando hay datos solares.
- **CA-6** `node --test` (backend y frontend) y `npm run build` pasan.
- **CA-7** Tras desplegar, el segundo refresco (el primero ya publica el bloque) tiene el viento observado hasta el último día publicado por AEMET aunque Render se haya reiniciado.
