# Tareas — Spec 021

Cada parte empieza por sus pruebas (constitución, «Tests como puerta»): se escriben o se cambian primero, se ejecutan y deben **fallar** (rojo) por la razón esperada; después se escribe el código mínimo para ponerlas en verde. Con pruebas en rojo no se pasa a la tarea siguiente.

Orden de la constitución: primero `src/`, después el backend.

- [x] **T-21-1 — Spec.** `spec.md` con la evidencia (19 % de días reales por debajo del umbral, caso de origen 29-30/10 consolidado por REData, persistencia +60 % de error en los días afectados), las decisiones y los criterios.

## src

- [x] **T-21-2 — Pruebas de `forecast.py` (rojo).** En `src/pipeline/tests/test_forecast.py`:
  - `test_dia_muy_por_debajo_de_su_entorno_se_senala` pasa a esperar el ancla en el día bajo, `descartados == []` y aviso `None` (CA-2);
  - nueva prueba con la serie real del 20/11 al 29/11 y objetivo 01/12: ancla 29/11 y `eolica_lag1` = 71.474 MWh (CA-1);
  - las pruebas de huecos no cambian (CA-3).
  - Hecho cuando: fallan por la regla actual.
- [x] **T-21-3 — `forecast.py` (verde).** Quitar el bucle de descarte de `generation_lags` y el aviso de `generation_freshness` (D-21-1, D-21-3).
- [x] **T-21-4 — Pruebas de `reales_pendientes` (rojo) y código (verde).** Un último día bajo recibe su real (CA-4, D-21-4).
- [x] **T-21-5 — Notebook.** Ejecutar las dos celdas de `main.ipynb` que usan `generation_lags` y comprobar el ancla (CA-6). Sin reentrenar (D-21-6).
  - Las fuentes de las celdas 79 y 101 no cambian: llaman a `forecast.generation_lags`. No se reejecutó el notebook: esas celdas dependen del entrenamiento (celdas 82-97) y del volcado del `.joblib` (celda 103), y ejecutarlo de arriba abajo reentrena y sobrescribe el modelo (D-21-6). Sus salidas guardadas siguen siendo las del 15/11.
  - Se reprodujo su lógica con los datos de `src` y la regla antigua al lado. Con la BD de `src` (último día 15/11) no cambia nada. Con la serie real del 20 al 29/11 y objetivo 01/12, antes: ancla 26/11, `lag1` 253.286, 3 días descartados; ahora: ancla 29/11, `lag1` 71.474, sin descartes.

## backend

- [x] **T-21-6 — Pruebas del backend (rojo).** En `backend/tests/` (con `logic_probe.py`): ancla en el día bajo con la serie real de noviembre (CA-1) y `reconcile_reals` asigna el real de un último día bajo (CA-4).
- [x] **T-21-7 — `forecast_logic.py` y `prediction_service.py` (verde).** Misma lógica que `src/pipeline/forecast.py` (CA-5).

## frontend (añadido al implementar, D-21-8)

- [x] **T-21-10 — Pruebas de la ventana (rojo) y código (verde).** `frontend/tests/evolution.test.mjs`: un día de calma es completo, sin entorno suficiente también, la serie real de noviembre llega al 29/11 y solo omite el 30/11 sin dato (CA-8). `isCompleteDay` solo descarta un día sin dato o a cero. Comprobado en local: la gráfica dibuja del 27 al 29/11 con real y modelo.

## Cierre

- [x] **T-21-8 — Verificación.** Pruebas de `src`, `node --test` en backend y frontend, y `npm run build`. Tras desplegar, lanzar el workflow y comprobar CA-7.
  - Ejecución #71 (`force`, 30/11): snapshot `2026-11-30T161854Z` para el 01/12 con `eolica_lag1` = 71.474 (29/11), `lag2` = 83.515, `lag3` = 149.277; predicción 61.407 MWh (antes 72.958 con el retardo del 26/11).
- [x] **T-21-9 — Cierre.** `MEMORY.md`.
