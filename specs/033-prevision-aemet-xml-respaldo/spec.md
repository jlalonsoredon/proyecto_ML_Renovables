# Spec 033 — Previsión de AEMET en XML como respaldo de la API

Estado: en producción (12/12/2026). La causa real del 403 era nuestra (`api_key` añadido a la URL firmada, T-33-6b); con el arreglo la API vuelve a ser la fuente y el XML queda de respaldo. Pendiente: T-33-8. El autor la pidió el 12/12: «prepara la spec de previsión en xml si la API principal no trae los datos».

## Contexto

Desde el 10/12, la previsión municipal de AEMET OpenData falla en el segundo paso: la URL firmada de CloudFront (`sh/predic/...`) devuelve `403 AccessDenied`.

- Pasa desde Render y desde GitHub, con la clave antigua y con una nueva (specs 031 y 032, ejecuciones #143 y #146).
- Las URL firmadas apuntan siempre a los mismos objetos (`00ae75f2`, `5b5d2daa`, `e845f7d4`…). **El fallo es de AEMET**, no de la clave ni de la IP.
- Las observaciones (`valores/climatologicos`) siguen funcionando con la misma clave.
- La predicción usa previsiones archivadas del 07/12 al 09/12. Cuando se agote el horizonte de 7 días, no habrá predicción.

**AEMET publica la misma previsión municipal en XML público, sin clave:**

| Parte | URL |
|---|---|
| diaria | `https://www.aemet.es/xml/municipios/localidad_<INE>.xml` |
| horaria | `https://www.aemet.es/xml/municipios_h/localidad_h_<INE>.xml` |

Comprobado el 12/12: las 24 URL de las 12 ubicaciones del catálogo responden 200, con `elaborado` 2026-12-12T09:03:07 (elaboración del mismo día) y 7 días en la diaria. Codificación ISO-8859-15.

**El contenido es el mismo que el del JSON, con otros nombres:**

| Lo que usa la captura (JSON) | XML diaria | XML horaria |
|---|---|---|
| `elaborado` | `<elaborado>` | `<elaborado>` |
| `dia[].fecha` | `<dia fecha>` | `<dia fecha>` |
| `viento[].velocidad` + `periodo` | `<viento periodo><velocidad>` | `<viento periodo><velocidad>` (por hora) |
| `rachaMax[].value` + `periodo` | `<racha_max periodo>` (texto) | `<racha_max periodo>` (por hora) |
| `estadoCielo[].value` + `periodo` | `<estado_cielo periodo>` (código) | `<estado_cielo periodo>` |
| `temperatura.maxima/minima` | `<temperatura><maxima>/<minima>` | `<temperatura periodo>` (por hora) |
| `uvMax` | `<uv_max>` | — |
| `orto` / `ocaso` | — | atributos de `<dia>` |

Los periodos usan el mismo formato (`00-06`, `12-24`, `07`), y los valores vacíos también son texto vacío. Por eso `parse_daily_parte` y `parse_hourly_parte` pueden seguir igual si el XML se convierte antes a la forma del JSON.

## Decisiones

- **D-33-1 — El XML es un respaldo, no la fuente principal.**
  - Para cada ubicación y parte (`diaria`, `horaria`), se pide primero a la API, como hoy.
  - Solo si la API no trae ese parte (403, error, pausa del canal `prevision`, «sin URL de datos»…) se pide el XML de esa ubicación y parte.
  - Con el canal `prevision` en pausa no se llama a la API: se va directo al XML. Así, mientras dure el 403, cada ejecución hace 3 peticiones fallidas a la API (las que abren la pausa) y el resto va al XML.
- **D-33-2 — Un adaptador convierte el XML a la forma del parte JSON.**
  - `xml_a_parte_diario(bytes)` y `xml_a_parte_horario(bytes)` devuelven un dict con `elaborado`, `nombre`, `provincia` y `prediccion.dia[]` con las claves del JSON (`viento`, `rachaMax`, `estadoCielo`, `temperatura`, `uvMax`; en la horaria `vientoAndRachaMax`, `estadoCielo`, `temperatura`, `orto`, `ocaso`).
  - El parte convertido lleva `"origen": "xml"` para saber de dónde vino.
  - Se usa `xml.etree.ElementTree` de la biblioteca estándar, que respeta la codificación declarada. **No hay dependencias nuevas.**
  - Un XML malformado o sin `<prediccion>` se trata como un error de ese parte, igual que un parte JSON vacío.
- **D-33-3 — El respaldo vive dentro de `descargar_partes`.**
  - Así lo usan los dos sitios que descargan: el backend en Render y el script de GitHub (`app.tasks.aemet_partes`, spec 032).
  - Las ubicaciones que el runner traiga desde el XML llegan al backend como `partes_aemet`, igual que las de la API.
- **D-33-4 — Mismo archivo y misma fuente.**
  - Las filas se guardan con `fuente = "aemet"`: es la misma previsión, con su propio `elaborado`. La clave primaria `(fuente, elaborado, objetivo, ubicacion)` no cambia.
  - El parte archivado es el convertido, con `origen: "xml"`. Basta para recalcular el indicador.
  - **Sin cambios de esquema, del volcado ni del contrato de la API.**
- **D-33-5 — Ritmo y fallos del XML.**
  - Entre peticiones al XML se espera lo mismo que entre las de la API (`ESPERA_ENTRE_PETICIONES`).
  - El XML tiene su propio canal de pausa, `xml`: tres fallos seguidos (red, 403, 429 o 5xx) lo pausan 30 minutos. Un fallo del XML no pausa la API ni las observaciones.
  - Las peticiones al XML llevan un `User-Agent` del proyecto, sin datos personales.
- **D-33-6 — Trazabilidad.**
  - El resumen de la captura añade cuántas ubicaciones salieron del XML: «N de la API, M del XML».
  - Los registros dicen, por ubicación y parte, cuándo se usa el respaldo y por qué.
  - Sin cambios en el snapshot publicado ni en el frontend.
- **D-33-7 — Archivo nuevo:** `backend/app/services/aemet_xml.py`, con el adaptador y la descarga del XML. Las pruebas usan XML reales del 12/12 guardados en `backend/tests/fixtures/aemet_xml/`. Los archivos nuevos necesitan la aprobación del autor (AGENTS.md).
- **D-33-8 — Solo backend y workflow**, como las specs 026 a 032: el notebook no captura la previsión. Sin cambios en el modelo ni en las features.

## Efecto esperado

| | Hoy (403 de AEMET) | Con la spec |
|---|---|---|
| Previsión nueva | ninguna desde el 09/12 | la del día, desde el XML |
| Peticiones a la API de previsión | 3 fallidas por ejecución | las mismas 3: abren la pausa |
| Peticiones al XML | 0 | hasta 24 por ejecución, solo las ubicaciones que tocan (regla de 6 h) |
| Cuando la API se recupere | — | vuelve a ser la fuente; el XML deja de pedirse solo |

## Riesgos

- **Que el XML y el JSON no sean exactamente iguales** (redondeos, periodos). Mitigación: la conversión se prueba con XML reales, y cuando la API vuelva se comparará una misma elaboración en los dos formatos (T-33-8).
- **Que AEMET cambie o retire el XML.** Es un producto público y antiguo de la web de AEMET. Si cambiara, el adaptador fallaría como error del parte y la captura seguiría como hoy.
- **Que Render no alcance `www.aemet.es`.** No se ha probado desde Render, solo desde aquí. Si fallara, el runner de GitHub lo traería igualmente (D-33-3); la primera ejecución lo mostrará.
- **Condiciones de uso:** los datos de AEMET son reutilizables citando la fuente, que el proyecto ya cita. El volumen es bajo.

## Criterios de aceptación

- **CA-1** El adaptador convierte los XML reales de Gecama (16078) del 12/12:
  - la diaria da 7 días con `elaborado` 2026-12-12T09:03:07;
  - para el 13/12, `parse_daily_parte` da `viento_kmh` 10 (media de los tramos de 6 h: 10, 5, 10, 15);
  - la horaria da, para el 12/12, 16 horas de viento y de racha, y orto 08:20.
- **CA-2** Un XML malformado o sin `<prediccion>` devuelve un error de ese parte y no lanza.
- **CA-3** `descargar_partes` con una sesión falsa:
  - si la API trae los dos partes, no se pide el XML;
  - si la API da 403 en la diaria, la diaria sale del XML y la horaria de la API;
  - con el canal `prevision` en pausa, no hay ninguna petición a la API y los dos partes salen del XML.
- **CA-4** `capture_forecast` con partes del XML guarda filas `fuente = "aemet"` con el `elaborado` del XML, y el resumen dice «M del XML».
- **CA-5** Tres fallos seguidos del XML pausan solo el canal `xml`: la API y las observaciones no se pausan.
- **CA-6** `node --test` pasa en backend y frontend, y `src/pipeline` queda igual que antes.
- **CA-7** En producción, la primera ejecución:
  - guarda filas nuevas con la elaboración del día;
  - la predicción de mañana usa esa elaboración;
  - el resumen dice cuántas ubicaciones salieron del XML.
