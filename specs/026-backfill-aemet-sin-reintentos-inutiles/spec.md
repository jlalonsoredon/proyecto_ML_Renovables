# Spec 026 — Backfill de AEMET sin reintentos inútiles

Estado: implementada y cerrada (05/12/2026). CA-7 cumplida en el backfill (4 días por arranque, ~105 s); dos de las tres ejecuciones de las 07:27 bajaron de 4 min (#89 194 s, #95 197 s) y la #100 tardó 343 s por el arranque en frío de Render (~70 s) y dos esperas por 429 de AEMET fuera del backfill.

## Contexto

La spec 024 hace que Render arranque con la BD del volcado, pero el refresco sigue tardando unos 10 minutos. Las cinco ejecuciones del 02/12 (#83-#87) tardaron 553-714 s en «Pedir el snapshot al backend».

Diagnóstico, medido en local el 02/12 con la BD cargada desde el volcado y la API real de AEMET: **456 s y 14 llamadas** a `download_aemet_diario`.

1. **Lo que se considera «pendiente».** `backfill_aemet_diario` (`backend/app/tasks/scheduler.py`) da por pendiente todo día de los últimos 35 al que le falte **una** de las 11 estaciones de `ESTACIONES_OBSERVACION`.
2. **Días que nunca se completan.** La estación `8175` no tiene datos del 11 al 22/11 (10 días). AEMET devuelve 10 estaciones esos días y seguirá haciéndolo, así que esos días se vuelven a pedir en **cada arranque en frío**.
3. **Cada día pendiente pide las 11 estaciones.** `download_aemet_diario(fecha)` hace dos peticiones por estación (meta-URL y datos) aunque solo falte una. Cada día cuesta unos 15 s, más 60 s de espera cada vez que AEMET responde 429; en la medición hubo cuatro esperas.
4. **El refresco espera al backfill** (`backfill_done.wait`, hasta 10 min) antes de predecir.

Sí es normal que se completen tarde:

- los días recientes, porque AEMET publica con 2-4 días de retraso;
- alguna estación suelta: la `4452` del 26/11 no estaba el 01/12 y apareció el 02/12, seis días después.

## Decisiones

- **D-26-1 — Los días incompletos se reintentan solo durante `REINTENTO_DIAS` = 7 días.**
  - Un día de la ventana es pendiente si cumple una de dos condiciones:
    - no tiene ninguna fila (nunca se descargó, o AEMET no había publicado nada);
    - le falta alguna estación y tiene como mucho `REINTENTO_DIAS` días de antigüedad respecto a hoy.
  - Pasado ese plazo, una estación que falta se da por definitivamente ausente.
  - Los días sin ninguna fila se siguen pidiendo en toda la ventana de 35 días, como ahora. Así no se pierde un día que nunca llegó a descargarse.
- **D-26-2 — Solo se piden las estaciones que faltan.**
  - `download_aemet_diario(fecha, estaciones=None)` acepta la lista de estaciones; sin ella, sigue pidiendo las 11, como ahora.
  - El backfill le pasa solo las que faltan ese día. Para el 26/11, por ejemplo, sería una estación (2 peticiones) en vez de 11 (22 peticiones).
- **D-26-3 — Regla en una función pura.** `pending_backfill_days(por_fecha, estaciones, inicio, fin, hoy, reintento_dias)`:
  - devuelve los días pendientes, del más reciente al más antiguo, con las estaciones que faltan en cada uno;
  - recibe «hoy» como parámetro (constitución, «Lógica separada de interfaz»);
  - `backfill_aemet_diario` la usa y conserva la comprobación por día de la spec 023 (D-23-1).
- **D-26-4 — Sin cambios en el modelo, el frontend, el snapshot ni el volcado.**
  - El refresco sigue esperando al backfill; con menos días que pedir, espera mucho menos.
  - No cambian la ventana de 35 días, `BACKFILL_TIMEOUT_S` ni el descargador diario de `run_daily_task` (`download_aemet_data`).
- **D-26-5 — Solo en el backend.** El backfill de observaciones solo existe en el backend. El notebook descarga AEMET por rangos y `src/pipeline/aemet_backfill.py` es el relleno histórico solar, sin esta regla. Se deja constancia de la excepción a la constitución («primero en `src`»), como en la spec 023.

## Efecto esperado

Con la BD del volcado del 02/12, la medición pasaría de 14 días y 154 peticiones a solo los días recientes sin publicar o incompletos de la última semana.
- Hoy eso son el 26/11 (solo la `4452`), el 29/11, el 30/11 y el 01/12: unas 34 peticiones, alrededor de un minuto y medio.
- Además, al pedir pocas estaciones seguidas, AEMET corta menos con el 429.

## Criterios de aceptación

- **CA-1** `pending_backfill_days` devuelve, del más reciente al más antiguo:
  - los días sin filas de toda la ventana;
  - los días incompletos de los últimos 7 días, con las estaciones que faltan.
  No devuelve días completos ni días incompletos de hace más de 7 días.
- **CA-2** El límite de 7 días es inclusivo: un día de hace exactamente 7 días se reintenta y uno de hace 8 no.
- **CA-3** `backfill_aemet_diario` pide a `download_aemet_diario` solo las estaciones que faltan y omite los días que se completan mientras se ejecuta (se mantiene CA-1 de la spec 023).
- **CA-4** `download_aemet_diario(fecha)` sin estaciones se comporta como hoy. Con `estaciones`, solo pide esas.
- **CA-5** Con la BD del volcado actual, el backfill en local hace como mucho 5 llamadas y tarda menos de 3 minutos (antes: 14 llamadas y 456 s).
- **CA-6** `node --test` (backend y frontend) y `npm run build` pasan.
- **CA-7** En producción, la primera ejecución programada tras un arranque en frío, como la de las 07:27 de cron-job.org, tarda menos de 4 minutos en «Pedir el snapshot al backend», sin aviso del backfill.
