# Spec 020 — Respaldo de la generación eólica con el servicio de tiempo real de REE

Estado: implementada (30/11/2026).

## Contexto

Desde el 29/11/2026 no se publica ninguna predicción nueva (corregido el 01/12: antes decía «desde el 27/11»; el 27 y el 28/11 sí se publicó, con la generación real atrasada al 26/11, dentro de la tolerancia de 2 días de V7). Las ejecuciones del workflow terminan con HTTP 502 y `snapshot_invalido`: «V7: fecha_observacion tiene más de 2 días de antigüedad». El backend rechaza su propio snapshot porque el último día con generación real es el 26/11.

La causa es externa. La API pública de datos de REE (**REData**, `apidatos.ree.es`, la que usa `backend/app/services/ree_client.py`) dejó de actualizarse: su propia respuesta indica como última actualización el **26/11/2026 a las 08:26**. Generación, demanda y balance se detienen en el 26/11, y los precios responden «Los datos solicitados no están disponibles en este momento».

Se descartó un bloqueo de IP: la respuesta es idéntica (HTTP 200, datos hasta el 26/11) desde el backend en Render, desde el equipo del autor y desde un servidor externo sin relación con ninguno de los dos. Un bloqueo del cortafuegos de REE (Imperva) daría 403, 429 o una página de bloqueo.

REE sí tiene los datos en otro servicio público: el de **demanda en tiempo real** (`demanda.ree.es`, el que usa la web «Demanda Eléctrica»), con la generación peninsular por tecnología cada 5 minutos. Comparación del 26/11, único día común:

| Tecnología | REData (oficial) | Tiempo real (suma de 5 min) |
|---|---|---|
| Eólica | 253,3 GWh | **253,3 GWh** |
| Hidráulica | 112,0 GWh | 109,0 GWh |
| Solar fotovoltaica | 129,1 GWh | 151,3 GWh |
| Solar térmica | 3,5 GWh | 2,4 GWh |

Solo la eólica coincide. Con ella se reconstruyen los días sin datos oficiales: 27/11 149,3 GWh, 28/11 83,5 GWh, 29/11 71,5 GWh.

## Decisiones

- **D-20-1 — Fuente de respaldo.** `GET https://demanda.ree.es/WSvisionaMovilesPeninsulaRest/resources/demandaGeneracionPeninsula?callback=&curva=DEMANDAAU&fecha=YYYY-MM-DD`. Devuelve JSONP con `valoresHorariosGeneracion` (campo `ts`, hora de Madrid, y `eol` en MW cada 5 minutos, de 21:00 del día anterior a 03:00 del siguiente).
- **D-20-2 — Solo eólica.** El respaldo aporta únicamente la tecnología «Eólica», la que usan el modelo (target y retardos) y el snapshot. Las demás tecnologías no se rellenan, porque no coinciden con REData.
- **D-20-3 — Cuándo se usa.** Solo para los días de la ventana reciente que REData no devuelve tras intentarlo. REData sigue siendo la fuente principal.
- **D-20-4 — Día completo.** Un día cuenta solo si tiene todos los registros de 5 minutos de sus 24 horas locales: 288, o 276 y 300 en los días del cambio de hora, calculados con Europe/Madrid. Energía diaria en MWh = suma de `eol` (MW) × 5 / 60. Hoy, aún incompleto, nunca se usa.
- **D-20-5 — Origen marcado y sustituible.** Las filas del respaldo se guardan en la tabla `generacion` con el mismo formato que REData (`datetime` ISO, `tecnologia = "Eólica"`) y el origen en la columna existente `tipo`: `"Tiempo real REE"`, en lugar de `"Renovable"`. No cambia el esquema; se comprueba que ningún otro código depende de `tipo = "Renovable"` para la eólica. `missing_generation_dates` trata esos días como pendientes de REData: en cada ejecución se vuelve a pedir el dato oficial y, cuando llega, sustituye al del respaldo.
- **D-20-6 — Aviso informativo.** Si el snapshot usa algún día del respaldo, `avisos` incluye «Generación eólica de N día(s) tomada del servicio de tiempo real de REE (REData sin datos)». Se añade a `AVISOS_ESPERADOS` (backend y frontend), porque no debe bloquear la caché ni la guarda.
- **D-20-7 — V7 se mantiene.** No se relaja la regla de antigüedad. Con el respaldo, `fecha_observacion` vuelve a ser ayer y la regla se cumple con datos reales. Si fallan las dos fuentes, se sigue sin publicar.
- **D-20-8 — Sin cambios en el modelo ni en el notebook.** Es la operación diaria del backend. No se toca `FEATURE_COLS`, el `.joblib`, `main.ipynb` ni el contrato del snapshot (el aviso usa el campo `avisos`, que ya existe).
- **D-20-9 — Red y fallos.** El respaldo usa el mismo tiempo de espera y la misma gestión de errores que REData: un fallo de red o un JSON inesperado deja el día como ausente, sin inventar ningún valor.

## Criterios de aceptación

- **CA-1** El parser reproduce los 253,3 GWh del 26/11 a partir de una respuesta real guardada como fixture.
- **CA-2** Un día incompleto (menos registros de los esperados) no se usa; los días de cambio de hora usan 276 o 300 registros.
- **CA-3** Si REData no devuelve un día, se guarda el del respaldo con `tipo = "Tiempo real REE"`; si REData lo devuelve más tarde, lo sustituye.
- **CA-4** El snapshot lleva el aviso de D-20-6 solo cuando usa días del respaldo, y ese aviso no bloquea la caché ni la guarda.
- **CA-5** Si fallan las dos fuentes, el comportamiento es el actual: V7 impide publicar.
- **CA-6** `node --test` (frontend y backend) y `npm run build` pasan.
- **CA-7** Tras desplegar, mientras REData siga parada, una ejecución del workflow publica la previsión del día siguiente con `fecha_observacion` = ayer.

## Riesgos

- `demanda.ree.es` no es una API documentada para terceros: es la que usa la propia web de REE y podría cambiar sin aviso. Si cambia, el respaldo falla de forma segura (CA-5).
- La cifra de tiempo real podría diferir ligeramente de la consolidada en otros días; el 26/11 coincide al decimal. Al volver REData, el dato oficial sustituye al del respaldo (D-20-5).
- Si REData vuelve con días ya pasados, los retardos del modelo cambian a los valores oficiales en la siguiente ejecución; las predicciones ya publicadas no se reescriben.
- **Hallazgo al implementar (fuera del alcance).** La regla de días anómalos de la spec 003 (CA-12.2: el último día por debajo del 60 % de la mediana de sus 7 anteriores se descarta como incompleto) confunde una calma real con un día incompleto. Con los días reconstruidos, 27/11 (59 %), 28/11 y 29/11 (28 %) se descartan y los retardos se anclan en el 26/11. El snapshot se publica (V7 usa la serie sin filtrar), pero `eolica_lag1` toma 253 GWh en lugar de 71 GWh. Pasaría igual con los datos oficiales de REData. Cambiar la regla afecta a las variables del modelo y al notebook: queda para la spec 021.
