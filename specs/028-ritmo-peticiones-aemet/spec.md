# Spec 028 — Ritmo de peticiones a AEMET sin esperas por 429

Estado: en curso (05/12/2026). Pedida por el autor («realiza el resto de tareas»). Es la causa que quedó abierta en la spec 026 (#100: 343 s).

## Contexto

Los registros de Render del 05/12 (hora UTC) muestran cuatro esperas de 60 s por 429:

| Hora | Mensaje | Origen |
|---|---|---|
| 06:28:58 | `AEMET rate limit (429)` | backfill (`aemet_client.download_aemet_diario`) |
| 06:30:36 | `AEMET límite de peticiones (429)` | captura de la previsión (`aemet_forecast._pedir_json`) |
| 06:31:37 | `AEMET límite de peticiones (429)` | la misma petición, reintentada tras 60 s |
| 10:29:26 | `AEMET límite de peticiones (429)` | captura de la ejecución de las 11:27, con la instancia caliente y sin backfill |

La captura de la previsión hace **48 peticiones**: 12 ubicaciones × 2 partes (diaria y horaria) × 2 pasos (meta-URL y datos). Solo espera 0,6 s entre una y otra, así que va a unas 60-70 peticiones por minuto, y AEMET corta con 429. Ocurre también sin backfill (10:29), así que es el ritmo propio de la captura.

Cada 429 cuesta 60 s. Si el reintento vuelve a dar 429, cuesta otros 60 s y la ubicación se pierde con «límite de peticiones persistente».

No se pudo medir el límite exacto en local: la clave del `.env` local responde 401.

## Decisiones

- **D-28-1 — Un ritmo mínimo común para todas las peticiones a AEMET.**
  - `aemet_client.esperar_turno()` garantiza al menos `INTERVALO_AEMET` = 1,5 s entre el inicio de dos peticiones a AEMET, es decir, como mucho 40 por minuto.
  - Lo usan la captura de la previsión (`_pedir_json`), las observaciones diarias y el backfill (`download_aemet_diario`, los dos pasos).
  - El estado es del proceso y está protegido con un cerrojo, porque el backfill va en otro hilo.
- **D-28-2 — Se conserva la red de seguridad.** Un 429 sigue esperando 60 s y reintentando. Con el ritmo nuevo debería ser excepcional.
- **D-28-3 — Coste previsto.**
  - La captura pasa de unos 45 s sin 429 (y 105-165 s con ellos) a unos 75 s fijos.
  - El backfill de 4 días con 22 peticiones apenas cambia.
- **D-28-4 — Lógica pura y comprobable.** `esperar_turno(reloj, dormir)` recibe el reloj y la función de espera, y las pruebas los sustituyen. Por defecto usa `time.monotonic` y `time.sleep`, buscado en cada llamada. Así se mantienen las pruebas de `src/pipeline/tests/test_aemet_forecast.py`, que anulan `time.sleep`.
- **D-28-5 — Solo en el backend.** El notebook no usa estos clientes. Queda como excepción a «primero en `src`», igual que en las specs 023, 026 y 027.

## Criterios de aceptación

- **CA-1** `esperar_turno` no espera en la primera petición. Espera lo que falte hasta 1,5 s si la anterior fue hace menos, y no espera si ya pasó más tiempo.
- **CA-2** `download_aemet_diario` y `descargar_parte` llaman a `esperar_turno` antes de cada petición a AEMET (meta-URL y datos).
- **CA-3** `node --test` (backend y frontend) y las pruebas de `src/pipeline` pasan.
- **CA-4** En producción, las ejecuciones de las 07:27 y las 11:27 del día siguiente al despliegue no registran `AEMET límite de peticiones (429)`. «Pedir el snapshot» de la de las 07:27 tarda menos de 4 minutos, que es CA-7 de la spec 026.
