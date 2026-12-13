# Spec 034 — Backfill de AEMET para estaciones que publican tarde

Estado: en producción (13/12/2026). Recuperados los 10 días de noviembre de la `8175`; ya están en el volcado. El autor la pidió el 13/12: «Sí, prepáralo», tras revisar la estación `8175`.

## Contexto

La estación `8175` (ALBACETE BASE AÉREA) es la de referencia del parque **Gecama (Cuenca)**, una de las seis eólicas de la media de viento.

**Lo medido el 13/12:**
- **La estación funciona.** La observación horaria de AEMET (`observacion/convencional`) trae datos de hoy.
- **Sus valores diarios se publican con mucho más retraso que los del resto.**
  - Las otras 10 estaciones ya tienen hasta el 09/12; la `8175` se queda en el 06/12.
  - La estación de Albacete ciudad (`8178D`), muy cerca, sí tiene del 07 al 09/12.
- **Los días del 11 al 22/11 de la `8175` ya están publicados.** El 01/12 seguían sin estar (spec 026), así que llegaron con más de 10 días de retraso.
- **En la BD faltan 13 días de la `8175`:** del 11 al 18/11, el 21 y 22/11, y del 07 al 09/12. Es la única estación con huecos en la ventana de 35 días. De 2023 a 2025 está completa.

**Por qué no se recuperan.** El backfill (spec 026, `pending_backfill_days`) solo reintenta un día incompleto durante `REINTENTO_DIAS = 7`. Pasado ese plazo da la ausencia por definitiva. La `8175` publica más tarde, así que sus días se pierden aunque AEMET los acabe publicando.

**Cómo se pide hoy.** Una petición por día y estación que falte. Para la `8175`, recuperar 13 días costaría 13 peticiones (26 llamadas HTTP con los dos pasos de AEMET).

**AEMET admite rangos.** `valores/climatologicos/diarios/datos/fechaini/{ini}/fechafin/{fin}/estacion/{id}` devuelve todos los días del rango en una sola petición. Probado el 13/12 con 33 días para la `8175` (devuelve 29: hasta el 06/12, con los del 11 al 22/11) y para la `6001` (32).

**Impacto en la predicción.** Pequeño. La spec 029 midió unos 300 MWh de sesgo por día sin la `8175`, frente a un RMSE de 59.151 MWh. Aun así, son datos reales disponibles que entran también en las medias móviles (`vel_ma3/7/14`, `racha_ma3/7/14`).

## Decisiones

- **D-34-1 — Un día incompleto se reintenta durante toda la ventana del backfill.**
  - `REINTENTO_DIAS` pasa de 7 a 35, lo mismo que la ventana (`backfill_aemet_diario(days=35)`).
  - Pasado ese plazo, la ausencia sigue siendo definitiva, como en la spec 026.
- **D-34-2 — Las estaciones que faltan se piden por rango, no día a día.**
  - Para cada estación con días pendientes, una sola petición desde su primer día pendiente hasta el último.
  - De lo que devuelva AEMET se guardan solo los días que faltaban.
  - Así, una estación con huecos cuesta 1 petición por arranque, no una por día.
  - El orden sigue siendo del día más reciente al más antiguo dentro de cada estación (spec 023); entre estaciones, primero las eólicas.
- **D-34-3 — Nueva función en `aemet_client`:** `download_aemet_rango(estacion, desde, hasta)`.
  - Mismos dos pasos, ritmo (spec 028), pausa por canal `observaciones` (specs 030 y 031) y parseo que `download_aemet_diario`.
  - Si el rango supera 31 días, se parte en tramos de 31 días como mucho. La ventana actual (33 días) da 2 tramos.
  - Va en el archivo existente: **no hay archivos nuevos de código ni dependencias**.
- **D-34-4 — Recuperación de noviembre sin pasos manuales.**
  - Con el plazo de 35 días, el primer arranque tras desplegar pide los días que faltan de la `8175`, también los de noviembre.
  - **Ventana de oportunidad:** el 11/11 sale de la ventana el 17/12 (hoy − 35). Hay que desplegar antes; si no, ese día se pierde salvo que se pida a mano.
  - Los días recuperados llegan al volcado SQL en la siguiente ejecución del workflow (paso «Actualizar el volcado de la BD», spec 024). No se edita el volcado a mano.
- **D-34-5 — Trazabilidad.** El registro del backfill dice, por estación, qué rango pidió y cuántos días recuperó. Por ejemplo: «Backfill AEMET 8175 2026-11-11→2026-12-08: 10 días recuperados».
- **D-34-6 — Sin cambios** en:
  - el esquema de la BD y el formato del volcado;
  - el modelo, las features y el contrato de la API;
  - la descarga diaria de `download_aemet_data` (día hoy − 3), que sigue igual.
- **D-34-7 — Notebook.** No cambia. Reconstruye `src/data/ree_generacion.db` desde el volcado, así que recibirá los días recuperados.

## Efecto esperado

| | Hoy | Con la spec |
|---|---|---|
| Días de la `8175` recuperables (11-22/11) | perdidos | se guardan en el primer arranque |
| Días incompletos de 8 a 35 días | no se piden | se piden |
| Peticiones para 13 días de una estación | 13 (si estuvieran en plazo) | 1 (o 2 tramos) |
| Estaciones completas | 0 peticiones | 0 peticiones |

## Riesgos

- **Estaciones que nunca publican ciertos días.** Se pedirían en cada arranque durante 35 días. Con rangos es 1 petición por estación afectada y arranque, como mucho 11 si faltaran todas.
- **Concurrencia con el refresco.** El backfill corre en un hilo al arrancar y comparte el ritmo de AEMET con la captura. Con rangos hace menos peticiones que hoy, así que retrasa menos el refresco.
- **Límite de rango de AEMET.** No está documentado con claridad. Los tramos de 31 días como mucho están por debajo de lo probado (33 días).

## Criterios de aceptación

- **CA-1** `pending_backfill_days` con `reintento_dias = 35` incluye un día incompleto de hace 32 días y excluye uno de hace 36.
- **CA-2** Con huecos de la `8175` en 13 días repartidos entre noviembre y diciembre, y las demás estaciones completas, el backfill hace **una sola petición** de rango para la `8175` y ninguna para las demás.
- **CA-3** De la respuesta del rango solo se guardan los días que faltaban. Un día ya presente no se sobrescribe.
- **CA-4** Un rango de 33 días se parte en dos tramos de 31 días como mucho.
- **CA-5** Con el canal `observaciones` en pausa, el backfill no pide nada más (como en la spec 030).
- **CA-6** `node --test` pasa en backend y frontend, y `src/pipeline` queda igual que antes.
- **CA-7** En producción, tras desplegar:
  - el registro muestra el rango pedido para la `8175` y los días recuperados;
  - el volcado `aemet_diario.sql` tiene los días del 11 al 22/11 de la `8175`.
