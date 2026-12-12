# Tareas — Spec 032

Pruebas primero (constitución, «Tests como puerta»).

- [x] **T-32-1 — Spec.** Diagnóstico de la spec 031 y diseño reutilizando el descargador inyectable de `capture_forecast`.
- [x] **T-32-2 — Aprobación del autor** (11/12: «Sí, impleméntala»). Incluye el cambio de contrato del endpoint interno (D-32-3) y el secreto `AEMET_API_KEY` en GitHub (D-32-5).
- [x] **T-32-3 — Pruebas (rojo).** `backend/tests/aemet_partes_github.test.mjs` con acciones de `logic_probe.py` para CA-1 a CA-4.
- [x] **T-32-4 — Código (verde).**
  - `backend/app/tasks/aemet_partes.py` (archivo nuevo).
  - `partes_aemet` en `RefreshRequest`, `forecast_cache.refresh`, `run_daily_task`, `capture_aemet_forecast` y `capture_forecast`.
  - Límite de tamaño en el endpoint.
- [x] **T-32-5 — Workflow.** Paso «Descargar la previsión de AEMET» y unión de `partes_aemet` en el cuerpo con `jq --slurpfile`: el snapshot ocupa 310 KB y no cabe en un argumento (`--argjson`). Fila «Partes AEMET desde GitHub» en el resumen.
- [x] **T-32-6 — Verificación local** (CA-5), 11/12:
  - backend 86/87 (solo el hash del modelo, previo), frontend 77/77, `src/pipeline` igual que antes;
  - el script sin clave escribe `partes: {}` y sale con 0;
  - `run_daily_task` solo pasa `partes_aemet` si los hay, así que las pruebas antiguas no cambian;
  - la expresión `jq` del workflow no se ha podido ejecutar en local (no hay `jq`), se verá en la primera ejecución.
- [x] **T-32-7 — Secreto.** El autor añadió `AEMET_API_KEY` a los secretos de Actions el 11/12.
- [x] **T-32-8 — Producción** (CA-6). Cumplido en #148 (12/12): «12 desde GitHub», 84 filas y elaboración del mismo día, tras el arreglo de la spec 033 (T-33-6b). #143 (11/12, 15:41 UTC):
  - El mecanismo funciona: el paso se ejecutó, la expresión `jq` y el workflow fueron bien, y el backend publicó el snapshot.
  - Pero **GitHub también recibe el 403 de CloudFront** (`AccessDenied` en `sh/predic/...`) con la misma clave, tras un primer paso en 200. Abrió la pausa y no trajo ningún parte (0 de 12).
  - Conclusión: el bloqueo no es por la IP de Render. Con dos IP distintas y la misma clave, apunta a la clave (un bloqueo de ese producto tras los 429 del 09/12) o a un fallo de AEMET en la previsión municipal. Una búsqueda el 11/12 no encontró avisos públicos de una caída.
  - Siguiente paso propuesto: probar una clave nueva de AEMET, primero solo en el secreto de GitHub.
  - #146 (12/12, 10:14 UTC), con una **clave nueva** en el secreto de GitHub: el mismo 403 y 0 de 12 partes.
    - Los identificadores de las URL firmadas (`00ae75f2`, `5b5d2daa`, `e845f7d4`) son idénticos con las dos claves, desde Render y desde GitHub, y en días distintos.
    - ~~Conclusión: el fallo es de AEMET~~. **Corregido el 12/12:** el fallo era nuestro, el `api_key` añadido a la URL firmada (spec 033, T-33-6b).
  - **Alternativa encontrada:** AEMET publica la misma previsión municipal en XML público, sin clave: `https://www.aemet.es/xml/municipios/localidad_<INE>.xml` y `.../municipios_h/localidad_h_<INE>.xml`.
    - El 12/12 respondían 200, con la elaboración del mismo día (09:03).
    - Requiere un adaptador XML → parte JSON: una spec nueva.
- [x] **T-32-9 — Cierre.** `MEMORY.md` (12/12).
