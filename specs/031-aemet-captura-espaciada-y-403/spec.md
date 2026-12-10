# Spec 031 — Captura de la previsión espaciada y diagnóstico del 403 de AEMET

Estado: implementada (10/12/2026), con D-31-4; pendiente de verificar en producción (T-31-6). El autor pidió el registro del 403 y el punto 1 del análisis: «Sí, prepara la spec con el 403 y el punto 1».

## Contexto

Desde las 10:28 UTC del 10/12, Render recibe **HTTP 403 en las 24 peticiones de la previsión** (`prediccion/especifica/municipio/{diaria,horaria}`) en cada ejecución (#133 y #134).

- Las observaciones (`valores/climatologicos`) funcionan con la misma clave: la #134 descargó 10 registros del 07/12.
- Desde fuera, las mismas rutas responden con normalidad (401 con clave falsa).
- Antes hubo 14 avisos de 429 el 09/12 (10 seguidos a las 10:29 UTC) y un corte de red de unas 12 horas.

Todo apunta a un bloqueo por exceso de peticiones de la IP de Render, solo en la ruta de la previsión. Pero el registro solo guarda «HTTP 403», sin el cuerpo de la respuesta ni sus cabeceras, así que no se puede confirmar.

**Volumen actual.** La captura de la previsión pide siempre las 12 ubicaciones (48 peticiones), en cada ejecución que llega al backend:

- 5 ejecuciones el 09/12 y 7 el 08/12, entre los disparos de cron-job.org y los programados de GitHub;
- eso son 240-336 peticiones de previsión al día;
- la previsión de un municipio no cambia tanto: en el archivo hay entre 1 y 3 elaboraciones distintas al día por ubicación.

**AEMET no elabora a horas fijas.** Las elaboraciones archivadas del 05/12 al 09/12 fueron a las 04:59, 05:19, 07:53, 07:59, 08:59, 12:59, 13:23, 19:53, 19:57, 20:57 y 21:03 UTC. No se puede saber de antemano cuándo hay una nueva.

**El archivo sabe cuándo se capturó cada ubicación.**
- Cada fila de `prediccion_diaria` lleva `capturado_en`, y una recaptura de la misma elaboración lo actualiza (`ON CONFLICT … DO UPDATE`).
- El archivo viaja en el volcado y en el snapshot, así que sobrevive a los arranques en frío de Render.
- La tabla de estado de capturas (`captura_estado`), en cambio, no está en el volcado: tras un arranque en frío está vacía.

## Decisiones

- **D-31-1 — El 403 y cualquier respuesta no 200 se registran con su causa.**
  - En `aemet_forecast._pedir_json` y en los dos pasos de `aemet_client.download_aemet_diario`, el aviso de una respuesta distinta de 200 añade:
    - las cabeceras `Server` y `X-Cache`, que dicen si responde CloudFront o la aplicación de AEMET;
    - los primeros 200 caracteres del cuerpo, en una sola línea y con la clave redactada (`redact_secrets`).
  - Ejemplo: `HTTP 403 (server=CloudFront, x-cache=Error from cloudfront): <cuerpo>`.
  - Va solo al registro. El texto de error que acaba en el resumen de la captura sigue siendo `HTTP 403`, para no cambiar los avisos del snapshot.
- **D-31-2 — Cada ubicación se recaptura como mucho cada `INTERVALO_CAPTURA_H` = 6 horas.**
  - Antes de pedir una ubicación, `capture_forecast` mira la última vez que se capturó con éxito: el `capturado_en` más reciente de sus filas `aemet` en el archivo.
  - Si fue hace menos de 6 horas, la ubicación se omite sin ninguna petición.
  - Las ubicaciones que fallaron, o que no tienen filas, se piden siempre.
  - La regla está en una función pura, `locations_due(ultimas_capturas, ubicaciones, ahora, intervalo_h)`, que recibe «ahora» (constitución, «Lógica separada de interfaz»).
  - **Efecto:** la ejecución de las 11:27 (4 h después de la de las 07:27) ya no pide nada, y es la que el 09/12 encadenó 10 esperas por 429. Las de la tarde y la noche recapturan. Quedan unas 2-3 capturas completas al día (96-144 peticiones) en vez de 5-7 (240-336).
  - **Coste:** la predicción de las 11:27 usa la previsión de las 07:27. Si AEMET la reelabora entre medias, se recoge en la ejecución siguiente.
- **D-31-3 — Una captura en la que todas las ubicaciones se omiten no es un fallo.**
  - El resumen lo dice: estado `ok`, «12 ubicaciones al día, 0 pedidas».
  - `capture_failed` no lo trata como «captura sin ninguna ubicación», así que no hay aviso «Paso capture_aemet_forecast: fallo» y el snapshot se cachea.
- **D-31-4 — El 403 cuenta como fallo para la pausa de la spec 030.**
  - Mientras dure el bloqueo, 3 respuestas 403 seguidas abren la pausa de 30 minutos, igual que la red y el 429.
  - Así no se siguen haciendo 24 peticiones rechazadas por ejecución, que además pueden alargar el bloqueo.
  - Es una ampliación de la spec 030, no del punto 1. Se incluye porque reduce peticiones mientras el bloqueo dure; si el autor prefiere no incluirla, se quita sin afectar al resto.
- **D-31-7 — La pausa por 403 es de su canal** (añadida el 10/12 a petición del autor: «Sí, sepárala»).
  - En producción el 403 solo afecta a la previsión, pero la pausa común de D-31-4 cortaba también las observaciones, que funcionan.
  - El 403 cuenta en un contador por canal (`prevision`, `observaciones`) y abre una pausa de 30 min solo en ese canal.
  - La red y el 429 siguen abriendo la pausa común de la spec 030: si falla la conexión, falla para todo AEMET.
  - **CA-7:** tras 3 respuestas 403 de la previsión, la descarga de observaciones sigue pidiendo y su canal no queda en pausa.
- **D-31-8 — Al abrirse la pausa, la captura deja de recorrer ubicaciones** (añadida el 10/12 a petición del autor: «Sí, córtalo»).
  - Antes, tras la pausa, las ubicaciones restantes no tocaban la red pero sumaban errores: el resumen decía «24 errores» y parecía que se habían pedido las 12.
  - Ahora el bucle se corta y el resumen empieza con «pausa tras X: N ubicaciones sin pedir». Siguen contando como no capturadas para el estado.
  - **CA-8:** con la meta-URL en 200 y los datos en 403, solo se recorren 2 ubicaciones (6 peticiones de red) y el resumen declara 10 sin pedir.
- **D-31-5 — Sin cambios** en los disparos del workflow, el modelo, el esquema, el contrato de la API, el volcado ni el frontend.
  - Los disparos programados de GitHub se quedan: son la red de seguridad si cron-job.org falla y, con D-31-2, apenas piden nada a AEMET.
- **D-31-6 — Solo en el backend**, como las specs 026 a 030: el notebook no captura la previsión.

## Efecto esperado

| | Hoy | Con la spec |
|---|---|---|
| Peticiones de previsión al día | 240-336 | ~96-144 |
| Ejecución de las 11:27 | 48 peticiones (y los 429 del 09/12) | 0 peticiones |
| Con el bloqueo 403 activo | 24 peticiones rechazadas por ejecución | 3 y pausa |
| Diagnóstico de un 403 | «HTTP 403» | servidor, caché y cuerpo de la respuesta |

## Criterios de aceptación

- **CA-1** `locations_due`:
  - devuelve las ubicaciones sin captura o con la última hace 6 horas o más;
  - omite las capturadas hace menos de 6 horas;
  - el límite es inclusivo: hace exactamente 6 h se pide.
- **CA-2** `capture_forecast`:
  - con el archivo recién capturado (hace 4 h) no llama al descargador para ninguna ubicación;
  - su resumen no cuenta como fallo (`capture_failed` es falso);
  - con 2 ubicaciones antiguas, solo pide esas 2.
- **CA-3** Una respuesta 403 de prueba con `Server: CloudFront`, `X-Cache: Error from cloudfront` y un cuerpo HTML:
  - deja en el registro una línea con las dos cabeceras y el inicio del cuerpo en una sola línea, sin la clave;
  - el error devuelto sigue siendo `HTTP 403`.
- **CA-4** Tres 403 seguidos abren la pausa de la spec 030; un 404 no.
- **CA-5** `node --test` en backend y frontend pasan, y las pruebas de `src/pipeline` siguen igual que antes.
- **CA-6** En producción:
  - la ejecución de las 11:27 del día siguiente al despliegue registra «0 pedidas» en la captura;
  - si el 403 sigue, el registro muestra su causa (CloudFront o AEMET) y la pausa se abre tras 3 respuestas.
