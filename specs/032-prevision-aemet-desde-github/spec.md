# Spec 032 — Previsión de AEMET descargada desde GitHub Actions

Estado: implementada (11/12/2026); pendiente del secreto `AEMET_API_KEY` en GitHub y de verificar en producción (T-32-7, T-32-8). El autor la pidió el 11/12: «Sí, prepárala».

## Contexto

Desde el 10/12 hacia las 10:28 UTC, CloudFront rechaza a Render el segundo paso de la previsión: la URL firmada `sh/predic/...` devuelve `403 AccessDenied` (spec 031, D-31-1). Lo demás funciona desde Render:

- el primer paso, con la clave, responde 200;
- las observaciones (`valores/climatologicos`) se descargan con normalidad.

A 11/12 el bloqueo dura más de 24 horas y no hay señales de que se levante.

**Efecto:**
- La predicción usa previsiones archivadas cada vez más antiguas. La del 12/12 usa elaboraciones del 07/12 al 09/12.
- En 4 de las 7 ubicaciones eólicas, la última elaboración disponible ya no trae racha, así que la media sale de 3.
- Cuando se agote el horizonte de 7 días, no habrá predicción.

**GitHub Actions no comparte la IP de Render:** cada ejecución usa una máquina nueva. El workflow `forecast-refresh.yml` ya corre 3 veces al día (cron-job.org a las 07:27 y 11:27, más el cron de GitHub de las 12:17) y ya envía un cuerpo JSON al backend (`POST /api/internal/forecast/refresh` con `snapshot_anterior`, protegido con `REFRESH_TOKEN`).

**La captura ya acepta otro descargador.** `aemet_forecast.capture_forecast(descargador=...)` recibe una función que, para cada ubicación, devuelve `{"diaria", "horaria", "errores"}`. Las pruebas lo usan desde la spec 003. Basta con que ese descargador devuelva partes traídos de fuera en lugar de pedirlos a la red.

## Decisiones

- **D-32-1 — El workflow descarga los partes de la previsión antes de pedir el snapshot.**
  - Un paso nuevo, «Descargar la previsión de AEMET», ejecuta `python -m app.tasks.aemet_partes` desde `backend/`, tras instalar solo `requests` y `numpy`. No hace falta el resto de `requirements.txt`.
  - El script reutiliza `aemet_forecast.descargar_partes` (dos pasos, ritmo de la spec 028, pausa de las specs 030 y 031). La lógica de AEMET no se duplica.
  - Escribe `/tmp/partes-aemet.json`: `{"descargado_en": ISO, "partes": {clave: {"diaria", "horaria", "errores"}}}`.
  - El paso usa `continue-on-error: true`. Si falla o no hay clave, el workflow sigue como hoy y el backend intenta su propia captura.
- **D-32-2 — El runner aplica la misma regla de 6 horas** (spec 031, D-31-2).
  - Lee el `archivo_previsiones.aemet` del snapshot publicado (`frontend/src/data/forecast-snapshot.json`): la última `capturado_en` de cada ubicación.
  - Con `locations_due` elige solo las que lleven 6 horas o más sin capturarse.
  - Si no toca ninguna, el archivo lleva `partes: {}` y no se pide nada a AEMET.
- **D-32-3 — El cuerpo del refresco admite `partes_aemet`.**
  - `RefreshRequest` pasa a ser `{snapshot_anterior?, partes_aemet?}`. El workflow los une con `jq` en el mismo cuerpo.
  - Es un cambio de contrato del endpoint interno. Es compatible hacia atrás: sin el campo, todo sigue igual.
  - Límite: si el cuerpo supera 5 MB, se rechaza con 413. Los 24 partes ocupan alrededor de 1 MB.
- **D-32-4 — El backend usa los partes recibidos y solo pide a AEMET lo que falte.**
  - `forecast_cache.refresh(..., partes_aemet)` lo pasa a `run_daily_task` y de ahí a `capture_aemet_forecast`.
  - `capture_forecast` recibe un descargador que, para cada ubicación pendiente:
    - devuelve los partes recibidos si traen un `diaria` válido (un dict con `prediccion`);
    - si no, descarga como hoy desde Render, sujeto a la pausa.
  - El resumen de la captura dice de dónde salió cada ubicación: «N desde GitHub, M desde Render».
  - `capturado_en` es la hora del backend, igual que hoy.
  - Una ubicación que el runner trajo y que el backend da por capturada hace menos de 6 h se guarda igual: la elaboración nueva no se pierde.
- **D-32-5 — La clave de AEMET va como secreto de GitHub, `AEMET_API_KEY`.**
  - La configura el autor en *Settings → Secrets and variables → Actions*. Yo no puedo introducir claves.
  - Los registros del runner se redactan con `redact_secrets`, como los del backend. El archivo de partes no contiene la clave: las URL firmadas no se guardan.
- **D-32-6 — Validación de lo recibido.**
  - Cada parte pasa por `parse_daily_parte` / `parse_hourly_parte`, igual que lo descargado en Render.
  - Un parte malformado se trata como un error de esa ubicación, no tumba la captura.
  - Solo se aceptan claves de `UBICACIONES`; las demás se ignoran con un aviso.
- **D-32-7 — Sin cambios** en:
  - el modelo, las features, el esquema de la BD y el volcado;
  - el snapshot publicado y el frontend;
  - las observaciones, que siguen descargándose desde Render.
- **D-32-8 — Solo backend y workflow**, como las specs 026 a 031: el notebook no captura la previsión.

## Efecto esperado

| | Hoy (403 en Render) | Con la spec |
|---|---|---|
| Previsión nueva | ninguna desde el 09/12 | 2-3 capturas al día desde GitHub |
| Peticiones de previsión desde Render | 6 por ejecución, todas rechazadas | 0 cuando GitHub trae los partes |
| Si GitHub también recibe 403 o falla | — | el backend intenta como hoy; se ve en el resumen |

## Riesgos

- **CloudFront podría bloquear también las IP de GitHub.** El volumen sería bajo: como mucho 48 peticiones por ejecución y una ejecución cada pocas horas. Si pasara, el resumen lo mostraría y quedaría escribir a AEMET.
- **Las condiciones de uso de AEMET OpenData** no limitan desde dónde se usa la clave. Seguimos siendo un solo usuario con una clave y un volumen menor que antes de la spec 031.
- **Más superficie en el endpoint interno:** acepta datos que acaban en la BD. Mitigación: token, límite de tamaño y la misma validación que lo descargado (D-32-6).

## Criterios de aceptación

- **CA-1** `aemet_partes`, con una sesión falsa:
  - con un snapshot reciente (capturas de hace 4 h) no hace ninguna petición y escribe `partes: {}`;
  - con 2 ubicaciones antiguas, descarga solo esas 2;
  - el archivo no contiene la clave ni URL firmadas.
- **CA-2** `capture_forecast` con `partes_aemet` de las 12 ubicaciones:
  - no hace ninguna petición de red;
  - guarda las mismas filas que si las hubiera descargado;
  - el resumen dice «12 desde GitHub».
- **CA-3** Con `partes_aemet` incompletos (10 válidos, 1 malformado, 1 ausente), solo se piden a la red las 2 que faltan, y el malformado queda como error de su ubicación.
- **CA-4** El endpoint acepta `{snapshot_anterior, partes_aemet}` y sigue aceptando solo `{snapshot_anterior}` y el cuerpo vacío. Un cuerpo de más de 5 MB devuelve 413.
- **CA-5** `node --test` pasa en backend y frontend, y `src/pipeline` queda igual que antes.
- **CA-6** En producción, tras configurar el secreto:
  - la primera ejecución registra «12 desde GitHub» (o las que toquen) y guarda filas nuevas en el archivo;
  - la predicción usa una elaboración del mismo día.
