# Spec 027 — Revisiones de REData en los últimos días

Estado: implementada y verificada en producción (05/12/2026). Pedida por el autor («realiza el resto de tareas»), a partir del análisis del 05/12.

## Contexto

REE revisa la generación de los días recientes después de publicarla. La eólica del 03/12 que guardamos el 04/12 es de 42.720 MWh; REData da hoy 43.797 MWh (+2,5 %).

`ensure_recent_data` (`backend/app/services/ree_client.py`) solo pide a REData:

- los días que faltan;
- los días tomados del respaldo de tiempo real (spec 020);
- el último día si está incompleto.

Un día oficial que ya está en la BD no se vuelve a pedir. Por eso la revisión no llega nunca, y el valor viejo se queda:

- en los retardos del modelo (`eolica_lag1/2/3/7` y `eolica_ma7`);
- en la gráfica, el volcado y el snapshot;
- en el `real_mwh` y el `error_mwh` de `prediccion_propia`. `reconcile_reals` solo rellena las predicciones sin real.

## Decisiones

- **D-27-1 — La tarea diaria vuelve a pedir los últimos `REVISION_DIAS` = 4 días** (de ayer hacia atrás), aunque ya estén en la BD.
  - Lo hace con una sola petición por rango, junto a los días que falten, y sustituye los valores guardados (`replace_existing_dates`).
  - Si REData no devuelve un día de la revisión, se queda el valor guardado. El respaldo de tiempo real solo se usa para días sin dato oficial, como ahora.
- **D-27-2 — Solo en la tarea diaria.** `ensure_recent_data(..., revisar_dias=0)` conserva el comportamiento actual por defecto. Solo `download_ree_data` del scheduler pasa `REVISION_DIAS`. `GET /api/historical`, que también la llama, no hace una petición más a REE en cada visita.
- **D-27-3 — El real de las predicciones propias sigue la revisión.**
  - `reconcile_reals(hoy, revisar_dias=0)` también actualiza las predicciones de los últimos `revisar_dias` días cuyo real guardado no coincida con la generación actual.
  - `update_own_prediction_real` solo cuenta las filas que cambian.
  - El scheduler pasa `REVISION_DIAS`.
- **D-27-4 — Solo en el backend.** El notebook descarga REE por rangos completos y no tiene esta tarea incremental. Queda como excepción a «primero en `src`», igual que en las specs 023 y 026.
- **D-27-5 — Sin cambios** en el esquema, el contrato de la API, el modelo, el volcado ni V15. Los valores revisados aparecen en el diff diario del volcado como líneas cambiadas, nunca como filas perdidas.

## Criterios de aceptación

- **CA-1** Con `revisar_dias=4`, si la BD tiene los últimos días oficiales y REData devuelve valores nuevos, la BD guarda los valores nuevos de esos 4 días y no toca los anteriores.
- **CA-2** Con `revisar_dias=0` (por defecto) no hay petición a REData si la ventana está completa, igual que hoy.
- **CA-3** Si REData no devuelve un día de la revisión, se conserva el valor oficial guardado y no se pide al servicio de tiempo real.
- **CA-4** `reconcile_reals(hoy, revisar_dias=4)` actualiza el `real_mwh` y el `error_mwh` de una predicción de los últimos 4 días cuyo real cambió. No toca las más antiguas y no cuenta las que no cambian.
- **CA-5** `node --test` (backend y frontend) y `npm run build` pasan.
- **CA-6** En producción, el volcado del día siguiente al despliegue trae para el 03/12 el valor de REData (no 42.720 MWh). Los registros de Render muestran una sola petición a REData por ejecución.
