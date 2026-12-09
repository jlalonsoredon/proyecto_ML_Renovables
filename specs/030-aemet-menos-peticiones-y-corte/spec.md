# Spec 030 — AEMET: no pedir días sin publicar y cortar cuando no responde

Estado: implementada (10/12/2026), pendiente de verificar en producción. Aprobada por el autor («Sí, impleméntala»). El autor pidió los puntos 1 y 2 del análisis del 09/12: «Sí, prepara la spec con los puntos 1 y 2».

## Contexto

Las ejecuciones #127 (09/12 18:59) y #128 (09/12 23:30) fallaron con HTTP 502 tras unos 16 minutos. Registros de Render, en UTC:

- **Arranque en frío.** El backfill empieza con «5 días pendientes».
- **Ninguna petición a AEMET conecta** (`NewConnectionError … [Errno 101] Network is unreachable`). Cada una tarda unos 15 s en fallar: 55 peticiones del backfill, las 11 del día anterior y las de la captura de la previsión.
- **El refresco espera al backfill.** La tarea diaria no empieza hasta las 18:09:36 y las 22:40:57.
- **Render apaga la instancia** a los 15 minutos de arrancar (`Shutting down`, 18:15:30 y 22:46:53) con la petición a medias, y el workflow recibe 502.

Ese mismo día AEMET ya estaba cortando:

| Ejecución (hora UTC) | Esperas por 429 |
|---|---|
| 00:51 | 1 |
| 06:29-06:31 | 3 |
| 10:29-10:39 | 10 seguidas, una por minuto |

Que AEMET haya acabado bloqueando la IP de salida de Render, compartida en el plan gratuito, es plausible pero no está demostrado. En cualquier caso, pedimos más de lo necesario y seguimos pidiendo cuando AEMET no responde.

**Las observaciones del día D no aparecen antes de D+3.** Medido con el historial del volcado:

- del 27/11 al 05/12, cada día apareció a los 3 o 4 días;
- el 09/12, el backfill pidió el 06, 07 y 08/12 y AEMET respondió «sin URL de datos» para todos.

Aun así, en cada arranque el backfill pide:

- ayer y anteayer: 22 peticiones que nunca devuelven datos;
- además, `download_aemet_data` pide las 11 estaciones de ayer, que tampoco existen. Por eso existe el aviso esperado «Paso download_aemet_data: parcial».

## Decisiones

- **D-30-1 — No se piden observaciones de días que AEMET aún no publica.**
  - `RETRASO_PUBLICACION_DIAS` = 3.
  - La ventana del backfill termina en `hoy − 3` en lugar de ayer.
  - `download_aemet_data` aplica la misma regla:
    - pide el día `hoy − 3` en lugar de ayer;
    - solo pide las estaciones que falten; si ese día ya está completo, no hace ninguna petición.
  - Un día publicado a los 3 días se recoge igual. Uno publicado a los 4 lo recoge la ejecución siguiente, gracias a la regla de reintento de la spec 026.
  - El modelo no pierde nada: las observaciones de ayer y anteayer no existen en AEMET y hoy ya se completan con previsión.
- **D-30-2 — Corte de AEMET tras fallos seguidos.** Estado del proceso en `aemet_client`, con cerrojo como `esperar_turno` (spec 028):
  - **Fallo:** un error de red (conexión, DNS o tiempo agotado) o un 429. Cualquier otra respuesta HTTP, incluida «sin URL de datos», devuelve el contador a 0.
  - **Umbral:** con `FALLOS_PARA_CORTE` = 3 fallos seguidos, AEMET queda en pausa durante `PAUSA_CORTE_MIN` = 30 minutos.
  - **Durante la pausa:** cada petición devuelve fallo al instante, sin tocar la red. Se registra una línea `AEMET en pausa tras N fallos seguidos` al cortar, no en cada petición.
  - **429:** el primero sigue esperando 60 s y reintentando (spec 028). El que alcanza el umbral corta sin esperar.
  - **Alcance:** `download_aemet_diario` (backfill y tarea diaria) y `aemet_forecast._pedir_json` (captura de la previsión), las dos que usan `esperar_turno`.
- **D-30-3 — El refresco termina y publica con aviso.**
  - Si el corte salta, el backfill termina enseguida y el refresco no espera los 10 minutos.
  - La captura falla con su aviso actual («Paso capture_aemet_forecast: …»), que sigue bloqueando la caché del backend, como hoy.
  - La predicción se calcula con el archivo de previsiones y las observaciones que ya hay.
  - No se añade ningún aviso esperado nuevo.
- **D-30-4 — Sin cambios** en el modelo, el esquema, el contrato de la API, el volcado ni el frontend.
- **D-30-5 — Solo en el backend.** El notebook no usa estos clientes. Queda como excepción a «primero en `src`», como en las specs 026 a 028.

## Fuera de alcance

- Que `download_aemet_data` no repita estaciones que el backfill acaba de pedir (punto 3 del análisis). Con D-30-1 casi no ocurre: solo pide las que falten de `hoy − 3`.
- Los otros clientes de AEMET de `aemet_client` (`get_daily_forecast`, `get_aggregated_forecast`), que no están en el camino del refresco diario.
- Cambiar de proveedor o de IP de salida.

## Efecto esperado

| Escenario | Hoy | Con la spec |
|---|---|---|
| AEMET normal, arranque en frío | ~55 peticiones de backfill + 11 de `download_aemet_data` + 48 de previsión | ~33 + ≤11 + 48: unas 25-30 peticiones menos por ejecución |
| AEMET inaccesible | > 15 min, 502, sin snapshot | ~45 s (3 fallos de ~15 s) y snapshot publicado con aviso, en menos de 5 minutos |
| 429 sostenidos (como el 09/12 a las 11:27) | 10 esperas de 60 s | 3 fallos y pausa: ~2 minutos en lugar de ~10 |

## Criterios de aceptación

- **CA-1** `pending_backfill_days` (o el backfill) no devuelve días posteriores a `hoy − 3`. Con hoy = 09/12, el día más reciente que se pide es el 06/12.
- **CA-2** `download_aemet_data`:
  - con hoy = 09/12 pide el 06/12, solo las estaciones que falten;
  - si el 06/12 está completo, no hace ninguna petición.
- **CA-3** Con una sesión que falla siempre por red, `download_aemet_diario` sobre 11 estaciones hace 3 peticiones y no más. Después, la captura de la previsión no hace ninguna petición mientras dure la pausa.
- **CA-4** Con una sesión que responde 429 siempre, hay como mucho una espera de 60 s antes de cortar y no hay ninguna petición más durante la pausa.
- **CA-5** Una respuesta normal entre fallos devuelve el contador a 0 (fallo, fallo, 200, fallo, fallo no corta). Pasada la pausa, se vuelve a pedir.
- **CA-6** `node --test` en backend y frontend pasan, y las pruebas de `src/pipeline` siguen igual que antes (los 14 errores de `test_aemet_forecast` ya existían).
- **CA-7** En producción, la siguiente ejecución tras el despliegue publica snapshot y los registros muestran un backfill sin días posteriores a `hoy − 3`. Si vuelve a haber un corte de red, el refresco termina en menos de 5 minutos con aviso en lugar de 502.
