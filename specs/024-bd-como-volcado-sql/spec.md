# Spec 024 — La base de datos en git como volcado SQL

Estado: implementada y verificada (01/12/2026), salvo T-24-11 (retirar las `.db` binarias), descartada el 05/12/2026: el autor quiere conservar las `.db` en git. Aprobada por el autor («Sí, impleméntala»), sin `parte_json` (P-1) y con los cambios locales de la BD de `src` en el volcado inicial (P-2). Idea del autor: «seguir actualizando cada día la BD de backend […] así Render solo pide un día a AEMET y REE».

## Contexto

- **La BD de Render es efímera.** Cada despliegue o arranque en frío vuelve a la semilla versionada `backend/data/ree_generacion.db`, que no se actualiza desde el 17/11 (generación hasta el 14/11, AEMET hasta el 11/11). El backend vuelve a descargar lo que falta:
  - generación de los últimos 30 días (`ensure_recent_data(days=30)`);
  - observaciones de AEMET de 35 días (`backfill_aemet_diario(days=35)`).
  El tope es de 30-35 días, pero se descarga en cada reinicio, alarga el refresco y depende de que REE y AEMET sigan sirviendo días pasados. REData está parada desde el 26/11 y esos días solo salen del respaldo de tiempo real (spec 020).
- **Hoy la durabilidad depende del snapshot.** El snapshot guarda predicciones, `archivo_previsiones` (spec 010) y `archivo_observaciones` (spec 023), pero no la generación, y solo se repone cuando el workflow llama a `/api/internal/refresh`.
- **Subir la `.db` a git cada día no es viable.** Es binaria (44 MB) y git guarda una copia entera por versión: unos 16 GB al año aunque cambie de nombre.
- **SQLite se puede volcar a texto.** Un volcado SQL tiene el esquema y una línea `INSERT` por fila. git guarda solo las líneas que cambian, y la BD se reconstruye en segundos.
- **Las BD de `src/` y `backend/` no están sincronizadas.** Comprobado el 01/12: la de `backend` es un subconjunto exacto de la de `src` en `generacion`, `aemet_diario` y `prediccion_diaria`, sin valores en conflicto. `prediccion_propia` tiene 9 filas frente a 10.

Tamaño de un volcado de la BD de `src` (01/12):

| Tabla | Filas | Volcado |
|---|---|---|
| `generacion` | 10.735 | 1,3 MB |
| `aemet_diario` | 30.564 | 3,5 MB |
| `prediccion_diaria` | 3.226 | **38,4 MB**; sin `parte_json`, unos 0,8 MB |
| `prediccion_propia` | 10 | 0,01 MB |

`parte_json` es el JSON en bruto de cada parte de AEMET y de ESIOS, de unos 11 KB por fila. Solo se guarda para auditoría: el modelo, la gráfica y el snapshot usan las columnas ya extraídas.

## Decisiones

- **D-24-1 — Formato: un volcado SQL por tabla.**
  - Ruta: `backend/data/volcado/<tabla>.sql`, para las cuatro tablas.
  - Cada archivo lleva el `CREATE TABLE` y los `CREATE INDEX` de su tabla y después un `INSERT` por fila, **ordenado por la clave primaria**.
  - Valores con el formato de `sqlite3` (`quote()`).
  - Codificación UTF-8 y saltos `\n`.
  - Así el mismo contenido produce siempre los mismos bytes y un día nuevo solo añade o cambia unas pocas líneas. El `.dump` estándar no sirve: ordena por `rowid` y desordena las filas que se sustituyen, como el respaldo de tiempo real cuando llega el dato oficial.
  - Por qué en `backend/`: Render despliega con `rootDir: backend` y solo ve esa carpeta. El notebook también lo leerá desde ahí (D-24-7).
- **D-24-2 — Sin `parte_json` en el volcado.**
  - Se escribe `NULL` en esa columna: el volcado pasa de unos 43 MB a unos 6 MB.
  - Las filas nuevas se siguen guardando con `parte_json` en la BD de Render mientras dure, pero no pasan a git.
  - *Pregunta abierta P-1*: si el autor quiere conservar el parte en bruto en git, la alternativa es un archivo aparte comprimido por mes.
- **D-24-3 — Funciones puras de volcado y carga, primero en `src/`.**
  - El módulo es `src/pipeline/db_dump.py`, con dos funciones:
    - `dump_table(conn, tabla) -> str`;
    - `load_dump(conn, textos)`, que ejecuta cada volcado en una transacción.
  - La copia del backend es `backend/app/services/db_dump.py`, con una prueba de paridad, igual que `forecast.py` y `forecast_logic.py`.
  - Archivos nuevos: hacen falta los dos módulos, porque el pipeline de `src` y el backend no comparten paquete.
- **D-24-4 — Volcado inicial.**
  - Se genera desde la BD de `src`, que contiene a la de `backend`.
  - Se añaden las filas de `backend` que falten (`INSERT OR IGNORE`), que hoy son solo `prediccion_propia`.
  - Se guarda copia de las dos `.db` antes de tocar nada.
- **D-24-5 — Arranque del backend desde el volcado.**
  - Al arrancar la aplicación (lifespan, antes de `init_db()`), `db_ree.load_seed_dump()` carga `backend/data/volcado/*.sql` en la BD de `DB_PATH`: crea las tablas que falten y añade o sustituye filas por clave (`INSERT OR REPLACE`). El volcado manda.
  - *Ajuste durante la implementación:* la propuesta decía «solo si la BD no existe». Mientras la `.db` binaria siga en git (hasta T-24-11), en Render la BD siempre existe (es la semilla vieja) y el volcado no se cargaría nunca. Cargarlo siempre es idempotente y tarda menos de 1 s.
  - No se carga en el modo de prueba (`run_background_tasks=False`), para no alterar las pruebas que usan BD temporales.
  - Si falta el volcado, la BD queda como estaba y se registra un aviso.
  - Tras un reinicio, la BD nace con los datos del último commit del volcado. `ensure_recent_data` y el backfill de AEMET, que ya saltan los días completos (spec 023), solo descargan los días nuevos. La ventana de 30 y 35 días no cambia.
- **D-24-6 — El workflow actualiza el volcado en el mismo commit del snapshot.**
  - **Endpoint nuevo `GET /api/internal/dump`.** Exige el mismo token y la misma protección que `/api/internal/refresh` y no forma parte del contrato público (`include_in_schema=False`). Devuelve `{"tablas": {"<tabla>": "<volcado>"}, "filas": {"<tabla>": n}}`, generado con `dump_table` sobre la BD de Render después del refresco.
  - **Paso nuevo en `forecast-refresh.yml`**, tras validar el snapshot: pide el volcado, lo valida (V15) y escribe los archivos. El paso de publicación añade `backend/data/volcado/` al `git add` del snapshot. Si V15 falla, se publica el snapshot sin tocar el volcado y queda un aviso en el resumen.
  - **V15** es una función pura en `frontend/src/utils/db-dump-check.mjs` (archivo nuevo), probada con `node --test`. Exige:
    - las cuatro tablas presentes;
    - ninguna tabla con menos filas que el volcado versionado;
    - ninguna clave primaria del volcado versionado desaparecida;
    - el mismo encabezado de esquema.
    Así un Render con la BD vacía o rota nunca borra el histórico de git.
  - Crecimiento esperado: unas 50 líneas al día (6 de generación, 11-14 de AEMET, 20-30 de previsiones y 1 de predicción), menos de 10 KB.
- **D-24-7 — El notebook usa el mismo volcado.**
  - Una celda al principio de `main.ipynb` reconstruye `src/data/ree_generacion.db` desde `backend/data/volcado/` con `load_dump` si la BD local no existe. Las descargas del notebook siguen yendo a su BD local.
  - El volcado solo lo escribe el workflow: es la fuente de verdad.
- **D-24-8 — Retirada de las `.db` binarias de git (última fase y con aprobación expresa).** *Descartada el 05/12/2026 (ver T-24-11): las `.db` siguen en git junto al volcado.*
  - Cuando CA-8 esté verificada, se quitan de git `backend/data/ree_generacion.db` y `src/data/ree_generacion.db`. Se añaden a `.gitignore` y se generan desde el volcado.
  - Antes se guarda copia. El historial de git conserva las versiones antiguas.
  - *Pregunta abierta P-2*: la `.db` de `src` tiene hoy cambios locales sin confirmar con más filas que la versionada. Se incorporan al volcado inicial (D-24-4) antes de retirarla.
- **D-24-9 — Sin cambios en el modelo, el frontend ni el snapshot.**
  - No cambian `FEATURE_COLS`, el `.joblib`, el contrato de `/api/*` ni el formato del snapshot.
  - `archivo_previsiones` y `archivo_observaciones` se mantienen como segunda red. Retirarlos sería una spec aparte.

## Fuera de alcance

- Disco persistente o BD externa en Render.
- Cambiar las ventanas de 30 y 35 días.
- Reentrenar.
- Sincronizar hacia el volcado lo que descargue el notebook.

## Criterios de aceptación

- **CA-1** `dump_table` es determinista: dos volcados de la misma tabla son idénticos byte a byte aunque las filas se hayan insertado en otro orden. Una fila nueva cambia solo su línea.
- **CA-2** `load_dump` sobre una BD vacía reproduce las cuatro tablas, con las mismas filas y el mismo esquema e índices, salvo `parte_json`, que queda `NULL`. Volcar de nuevo da el mismo texto.
- **CA-3** Las copias de `src/pipeline/db_dump.py` y `backend/app/services/db_dump.py` dan el mismo volcado (paridad).
- **CA-4** `init_db()` con la BD ausente la crea desde el volcado. Con la BD presente no la modifica. Sin volcado crea el esquema vacío y avisa.
- **CA-5** `GET /api/internal/dump` rechaza peticiones sin token o con un token incorrecto, igual que `refresh`, y con el token devuelve las cuatro tablas y su recuento.
- **CA-6** V15 acepta un volcado que solo añade o actualiza filas. Rechaza uno al que le falta una tabla, que tiene menos filas, en el que desaparece una clave o que trae otro esquema.
- **CA-7** `node --test` (backend y frontend), las pruebas de `src/pipeline` y `npm run build` pasan.
- **CA-8** Tras desplegar:
  - el primer refresco publica el snapshot y el volcado en un solo commit, cuyo diff del volcado son solo las filas nuevas;
  - tras un reinicio de Render, el siguiente refresco no descarga más que los días posteriores al volcado, y los registros no muestran un backfill de 35 días ni descargas de generación de 30.
- **CA-9** Si V15 falla, el snapshot se publica igual, el volcado no cambia y el resumen del workflow lo indica.

## Preguntas abiertas

- **P-1** ¿Se acepta perder `parte_json` en git (D-24-2)?
- **P-2** ¿Se incorporan al volcado inicial los cambios locales sin confirmar de `src/data/ree_generacion.db` (D-24-4 y D-24-8)?
- **P-3** Hay que comprobar en el servicio real `api_ML`:
  - que `DB_PATH` es la ruta relativa `data/ree_generacion.db` y no la `/app/data/…` de `render.yaml`;
  - si Render redespliega en cada commit de `main`. Si es así, cada commit de datos reinicia el servicio con el volcado nuevo, lo que no estorba, y se puede limitar con los filtros de ruta de Render.
