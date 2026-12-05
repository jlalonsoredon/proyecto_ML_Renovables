# Spec 029 — Sesgo de la media de viento por estaciones ausentes (medición)

Estado: medida (05/12/2026); pendiente de la decisión del autor. No se ha tocado el modelo ni el código.

## Pregunta

Cuando falta una estación eólica en `aemet_diario` (nulos), la media nacional de `velmedia` y `racha` del backend promedia solo las presentes. ¿Cuánto sesga eso la predicción? ¿Compensa la opción B, la media de anomalías por estación?

## Método

Datos: `aemet_diario` de la BD de análisis (1.777 días, 6 estaciones eólicas). Script en el scratchpad de la sesión (`medir_sesgo.py`).

- **Climatología por estación:** media de los días completos anteriores a 2025.
- **Prueba:** días completos desde 2025. Para cada estación, se quita y se compara con la media de las 6:
  - la media bruta de las otras 5 (lo que hace hoy el backend);
  - la media de anomalías re-centrada: `media(v_i − clim_i) + media(clim)`, que conserva la escala del entrenamiento.
- **Paso a MWh:** coeficientes del modelo de producción (`backend/modelos/lr_eolica.joblib`) desescalados.
  - Un desplazamiento sostenido de 1 m/s en `velmedia` y sus medias móviles mueve la predicción unos −7.534 MWh. En `racha`, unos −1.285 MWh.
  - Una estación ausente un solo día mueve sobre todo `velmedia` y `vel_ma3`, así que el efecto real queda por debajo de ese límite.

## Resultados

Huecos por estación en `velmedia`: `6001` 95 días, `8175` 40, `4589X` 24, `9299X` 11, `3013` 1, `9031C` 0. En los últimos 60 días hay 7 días con menos de 6 estaciones.

| Estación ausente | Sesgo bruto `velmedia` (m/s) | Con anomalías (m/s) | Efecto aprox. en la predicción |
|---|---|---|---|
| `6001` (Tarifa, la más ventosa) | −0,569 | −0,033 | hasta ~+5.200 MWh |
| `3013` | +0,348 | +0,022 | hasta ~−3.100 MWh |
| `9299X` | +0,195 | +0,035 | hasta ~−1.700 MWh |
| `8175` (la de los huecos de noviembre) | −0,040 | +0,006 | ~+300 MWh |
| `4589X`, `9031C` | +0,002 / +0,064 | −0,025 / −0,004 | < 500 MWh |

**Hallazgo aparte: desfase entre entrenamiento y producción.** El notebook (celda 56) promedia 7 series: Borja y La Muela son la misma estación, `9299X`, que cuenta doble. El backend promedia 6 estaciones. En los días completos, la media de producción queda **+0,125 m/s** por encima de la del entrenamiento en `velmedia` y +0,078 en `racha`. Eso supone unos **−1.000 MWh cada día**.

## Conclusión

- Todos los efectos son pequeños frente al error del modelo (RMSE 59.151 MWh): el peor caso, un día sin Tarifa, es ~9 % del RMSE, y los huecos de la `8175` no importan.
- **No hace falta reentrenar.** La media de anomalías re-centrada mantiene la escala con la que se entrenó el modelo.
- Opciones para el autor:
  1. **No hacer nada.** El efecto medido es menor que el ruido del modelo.
  2. **Corregir en producción sin reentrenar** (backend y `src/pipeline/prevision.py`, con paridad):
     - media de anomalías re-centrada cuando falte alguna estación;
     - contar `9299X` dos veces, como en el entrenamiento.
     Es un cambio de cálculo de las variables, no de `FEATURE_COLS`.
  3. **Corregirlo en el entrenamiento** (quitar la `9299X` duplicada y reentrenar). Sobrescribe el modelo de producción y requiere aprobación expresa (AGENTS.md).
