# Spec 021 — Los días de calma no son días incompletos

Estado: implementada (30/11/2026).

## Contexto

La spec 003 (RF-12, **CA-12.2**) añadió una regla a `generation_lags`: si el último día con generación eólica está por debajo del **60 % de la mediana de sus 7 días anteriores**, se considera «incompleto», se descarta y los retardos (`eolica_lag1/2/3/7`, `eolica_ma7`) se anclan en el día anterior. La regla se repite en cascada. Nació de un caso concreto: el 29/10 y el 30/10/2026 quedaron al 34 % y al 39 % de su mediana y se tomaron por publicaciones parciales de REE.

Al implementar la spec 020 apareció el problema. Los días 27, 28 y 29/11 son una calma real (149, 84 y 71 GWh, con los 288 registros de 5 minutos completos), pero la regla los descartó. La predicción del 01/12 se calculó con `eolica_lag1` = 253 GWh (26/11) en lugar de 71 GWh.

### Evidencia

- **La regla se dispara con días reales.** En la serie consolidada (1.789 días, 2022-01-01 → 2026-11-24), **340 días (19 %)** están por debajo del 60 % de la mediana de sus 7 anteriores. Las calmas forman parte del régimen eólico normal.
- **El caso de origen no era un día incompleto.** Los valores oficiales consolidados de REData (consultados el 30/11) son 29/10 = 39.951 MWh y 30/10 = 34.263 MWh. Coinciden con lo que se tomó por «incompleto». El servicio de tiempo real da cifras aún menores (37.603 y 31.148). Eran días de calma.
- **Empeora los retardos.** Se tomó como predictor la persistencia (mañana ≈ `eolica_lag1`) sobre 1.759 objetivos. La regla afecta al **19 %** de ellos (1,7 días descartados de media; hasta 7). En esos días el error medio pasa de **45.988 a 73.349 MWh** (+60 %). En el total, de 50.654 a 55.865 MWh.
- **Desajuste entre entrenamiento y producción.** El modelo se entrenó con los retardos reales de cada fila (la regla nunca tocó el entrenamiento, ver spec 003 T-15). En producción recibe un retardo de otro día justo cuando el viento cambia de régimen.

## Decisiones

- **D-21-1 — Sin descarte por anomalía.** `generation_lags` ancla los retardos en el último día publicado (sin pasar de `objetivo - 1`), sea cual sea su valor respecto a su entorno. Un día ausente sigue dejando su variable en `None`, sin rellenar (CA-9.4 de la spec 003, sin cambios).
- **D-21-2 — La completitud la garantiza la fuente, no la cifra.** REData publica días completos: no hay ningún caso documentado de día parcial. El respaldo de tiempo real exige todos los registros de 5 minutos (spec 020, D-20-4). No se añade otra comprobación.
- **D-21-3 — El diagnóstico queda como información.** `generation_freshness` conserva `ultimo`, `valor`, `retraso_dias`, `mediana_entorno`, `ratio` y `anomalo` (mismo contrato). `anomalo` solo sirve para que `ensure_recent_data` vuelva a pedir el último día a REData (captura revisiones; no cambia). Se elimina el aviso «parece incompleta», y `descartados` queda siempre como lista vacía para no romper el contrato.
- **D-21-4 — Los reales se asignan siempre.** `reales_pendientes` (`src/pipeline/prevision.py`) y `reconcile_reals` (`backend/app/services/prediction_service.py`) dejan de excluir el último día por bajo: un real publicado es el real.
- **D-21-5 — Orden de la constitución.** Primero `src/` (`src/pipeline/forecast.py`, `prevision.py`, sus pruebas y las dos celdas de `main.ipynb` que usan `generation_lags`), después el backend (`forecast_logic.py`, copia de `forecast.py`, y `prediction_service.py`).
- **D-21-6 — Sin reentrenar.** El entrenamiento nunca aplicó la regla: no cambian `FEATURE_COLS`, el `.joblib` ni las métricas de referencia (CA-12.4 de la spec 003). Cambian solo los retardos del vector de la predicción diaria.
- **D-21-7 — Fuera del alcance.** `latest_complete_generation` (`backend/app/services/prediction_features.py`) repite la regla, pero ningún código de la aplicación la usa (solo una acción de prueba): no se toca. Tampoco se tratan las revisiones posteriores de REData. Por ejemplo, la BD de `src` conserva 125.540 MWh para el 28/10 y el valor consolidado es 108.213.

- **D-21-8 — También en la gráfica (añadida al implementar).** El frontend tenía su propia copia de la regla (`isCompleteDay` y `selectCompleteWindow` en `frontend/src/utils/evolution.mjs`, D-9-13 de la spec 009). Recortaba los días bajos del final de la serie: la gráfica de predicción saltaba del 26/11 a mañana aunque el snapshot traía los reales y las predicciones del 27, 28 y 29/11. Ahora solo se omite un día sin dato o a cero (hoy, mientras REE no lo publica). La nota de la gráfica y los textos de Inicio, Resultados y Proceso dicen «días que REE aún no ha publicado» en lugar de «incompletos».

### Alternativa descartada

Confirmar cada día «anómalo» contra el servicio de tiempo real y descartarlo solo si REData queda claramente por debajo. Se descarta porque ambas fuentes difieren entre un 2 % y un 9 % en días normales (hasta un 5 % en los cambios de hora). El umbral sería arbitrario, y no hay ningún día parcial real que justifique la complejidad.

## Criterios de aceptación

- **CA-1** Con la serie real del 20/11 al 29/11 y objetivo 01/12, el ancla es el 29/11 y `eolica_lag1` = 71.474 MWh. No se descarta ningún día.
- **CA-2** Un día muy por debajo de su entorno se usa como ancla: la prueba `test_dia_muy_por_debajo_de_su_entorno_se_senala` pasa a comprobar que el ancla es ese día, que `descartados` está vacío y que el aviso es `None`.
- **CA-3** Las pruebas de huecos (día ausente → retardo `None`, sin ceros) siguen igual.
- **CA-4** `reales_pendientes` y `reconcile_reals` asignan el real de un último día bajo.
- **CA-5** `src/pipeline/forecast.py` y `backend/app/services/forecast_logic.py` mantienen la misma lógica (copia sin divergencias en las funciones tocadas). Pasan las pruebas de `src` y `node --test` del backend y del frontend, y `npm run build`.
- **CA-6** Las celdas de `main.ipynb` que usan `generation_lags` se ejecutan y muestran el ancla en el último día publicado, sin el aviso de día incompleto.
- **CA-8** La gráfica de predicción muestra los días de calma con su real y su predicción; solo omite los días sin dato (D-21-8).
- **CA-7** Tras desplegar, el siguiente snapshot publicado usa como `eolica_lag1` el último día con generación (ayer, o el último disponible).

## Riesgos

- Si REData llegara a publicar un día parcial, ese día entraría como retardo. Hoy no hay evidencia de que ocurra. La nueva descarga del último día en cada ejecución (D-21-3) lo corregiría al llegar el dato completo.
- Las predicciones ya publicadas no se recalculan: la del 01/12 se emitió con el retardo del 26/11.
