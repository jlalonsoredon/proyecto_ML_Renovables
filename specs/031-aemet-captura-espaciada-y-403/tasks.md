# Tareas — Spec 031

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-31-1 — Spec.** Diagnóstico del 403 (#133, #134), volumen de peticiones y horas de elaboración medidas en el archivo.
- [x] **T-31-2 — Aprobación del autor**, con D-31-4 (10/12: «Sí, con D-31-4»).
- [x] **T-31-3 — Pruebas (rojo).** `backend/tests/aemet_captura_espaciada.test.mjs` con acciones de `logic_probe.py`:
  - `locations_due` (CA-1);
  - captura con el archivo reciente y parcial (CA-2);
  - registro del 403 (CA-3);
  - 403 y 404 en la pausa (CA-4).
- [x] **T-31-4 — Código (verde).**
  - `INTERVALO_CAPTURA_H` y `locations_due`, y su uso en `aemet_forecast.capture_forecast`, con la consulta de la última captura por ubicación en `forecast_db`.
  - `capture_failed` para las capturas sin nada que pedir.
  - Aviso con cabeceras y cuerpo en los dos clientes; el 403 en `registrar_fallo_aemet`.
- [x] **T-31-5 — Verificación local** (CA-5), el 10/12: backend 80/81 (solo el hash del modelo, previo), frontend 77/77, `src/pipeline` con los mismos 24 fallos previos. Las pruebas antiguas de captura recapturan a propósito y pasan `intervalo_h=0`.
- [ ] **T-31-6 — Producción** (CA-6). Parcial el 10/12:
  - #135 (19:19 UTC) dio la causa del 403: llega en el **segundo paso**, la URL firmada de datos (`sh/predic/...?Expires&Signature`), con `server=CloudFront` y `<Code>AccessDenied</Code>`. El primer paso, con la clave, responde 200.
  - Esa ejecución también reveló dos fallos, corregidos en 66e777a con su prueba:
    - el 200 de la meta-URL reiniciaba el contador y la pausa no se abría;
    - el aviso incluía la firma temporal de la URL.
  - #136 (19:35 UTC): 3 respuestas 403, «AEMET en pausa 30 min tras 3 fallos seguidos», el resto omitido. La ejecución tardó 35 s, frente a 87-115 s antes.
  - Pendiente: «0 pedidas» en una ejecución a menos de 6 h de una captura buena. No se puede ver mientras dure el 403, porque ninguna captura sale bien.
- [x] **T-31-8 — D-31-7, pausa por canal.** Prueba CA-7 en rojo y luego en verde. Backend 82/83 (solo el hash del modelo, previo); `src/pipeline` igual que antes. En producción (#138): pausa de la previsión y observaciones pedidas después.
- [x] **T-31-9 — D-31-8, corte del bucle.** CA-8 primero en rojo y después en verde; backend 83/84 (solo el hash del modelo, previo); `src/pipeline` igual que antes. En producción (#139): «pausa tras Maranchón (Guadalaj.): 10 ubicaciones sin pedir».
- [ ] **T-31-7 — Cierre.** `MEMORY.md`.
