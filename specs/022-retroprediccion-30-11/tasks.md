# Tareas — Spec 022

Pruebas primero (constitución, «Tests como puerta»): fallan por la razón esperada y después se escribe el código mínimo.

- [x] **T-22-1 — Spec.** Diagnóstico, previsión de REE recuperada de ESIOS y decisiones.
- [x] **T-22-2 — Pruebas del backend (rojo).** `corte_previsiones` en `build_prediction_map` (CA-1, CA-2) y `reconstruct_prediction` (CA-3).
- [x] **T-22-3 — Backend (verde).** Parámetro `corte_previsiones` y `reconstruct_prediction` en `forecast_cache.py`.
- [x] **T-22-4 — Pruebas del frontend (rojo).** Detección de reconstruidas (CA-4).
- [x] **T-22-5 — Frontend (verde).** Función pura, punto hueco, tooltip y nota en `PredictionChart.astro` (D-22-6).
- [x] **T-22-8 — Predicción de hoy en la gráfica (D-22-9).** `pendingPredictionDays` en `evolution.mjs` con pruebas previas; la gráfica añade hoy con «· hoy» y la nota. Comprobado en local con el snapshot del 01/12: «1/12 · hoy | — | 62,0».
- [ ] **T-22-6 — Calcular y publicar.** Retropredicción del 30/11 con la previsión de ESIOS. Añadirla a `grafico.predicciones_propias` del snapshot, desplegar, lanzar el workflow con `force` y comprobar CA-5.
- [ ] **T-22-7 — Cierre.** `MEMORY.md`.
