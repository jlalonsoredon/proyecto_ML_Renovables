# Spec 025 — Diagrama de arquitectura en Proceso

Estado: implementada y verificada (01/12/2026). Aprobada por el autor («Sí, impleméntala»). Petición del autor: «intégralo en el apartado de proceso de front», con un componente Astro y un bloque propio.

## Contexto

- El 01/12 se generó con la skill `stack-diagram` un diagrama de toda la arquitectura: `docs/arquitectura/arquitectura.html`, que sale del borrador `arquitectura.src.html`.
  - Fuentes: AEMET y REE (REData, ESIOS 1777 y tiempo real).
  - Render: APScheduler, FastAPI, SQLite y el modelo LR-19.
  - GitHub: cron-job.org, Actions y el repositorio con el snapshot y el volcado.
  - Vercel: Astro, Chart.js y Leaflet.
  - Desarrollo local: `src/pipeline`, `main.ipynb` y sus librerías Python.
- Es un HTML autocontenido de 250 KB, con su propio tema y sus fuentes (Geist y JetBrains Mono) incrustados en base64. No sigue el tema claro u oscuro de la web.
- Proceso tiene cuatro bloques (`eda`, `modelos`, `prediccion`, `sdd`) y el glosario. Los bloques se recorren desde el índice de la cabecera (`indice` en `proceso.astro`).

## Decisiones

- **D-25-1 — Componente propio.** `frontend/src/components/proceso/DiagramaArquitectura.astro` (archivo nuevo) reproduce el diagrama:
  - mismo lienzo de 1300 × 1110 px, con nodos, grupos y flechas en las mismas coordenadas;
  - las flechas, en un SVG superpuesto, como en el original.
  - Usa los tokens de la web (`--ink`, `--muted`, `--line`, `--surface`, `--surface2`, `--accent`, `--warm`, `--grid`) y las fuentes de la web, así que sigue los temas claro y oscuro. Sin fuentes incrustadas.
  - Los recuadros de los logos siguen blancos en los dos temas, como en el original, porque los logos están pensados para fondo claro. En las etiquetas de GitHub, Render y Vercel se usa la variante `_dark` en el tema oscuro.
- **D-25-2 — Iconos como archivos estáticos.** Los 28 iconos van a `frontend/public/arquitectura/` (carpeta nueva) y el componente los carga con `<img>`. Así el HTML de la página no crece con base64.
  - Origen: los descargados con `fetch_icons.py` (svgl, devicon, gilbarbara/logos, Lucide y los repos oficiales de XGBoost, LightGBM y statsmodels).
  - Los créditos van bajo el diagrama.
- **D-25-3 — Bloque nuevo.** `<Bloque id="arquitectura" titulo="Cómo está montado">`, entre «Predecir cada día» y SDD, con su entrada en el índice. La entradilla explica en una frase qué hace cada parte, y la leyenda de las flechas va debajo del diagrama.
- **D-25-4 — Móvil.** El lienzo va dentro de un contenedor con scroll horizontal (`overflow-x: auto`), con una nota «desliza para ver el diagrama completo» que solo aparece cuando no cabe. Escalarlo del todo dejaría el texto ilegible en un móvil.
  - *Ajuste durante la implementación:* el ancho útil de la web es de 1240 px y el lienzo mide 1300, así que en escritorio también habría scroll. Un script pequeño lo reduce para que quepa, pero nunca por debajo del 75 %; por debajo de ese tamaño se desplaza.
  - El diagrama va a todo el ancho, bajo las dos columnas del bloque. Para eso `Bloque.astro` gana un slot opcional `ancho`, que los demás bloques no usan.
- **D-25-5 — El contenido no cambia.** Mismos nodos, textos y flechas que la versión actual de `docs/arquitectura/arquitectura.html`, incluido el nodo Leaflet (el autor decidió dejarlo). `docs/arquitectura/` se mantiene como fuente para regenerar el diagrama.
- **D-25-6 — Prueba.** `frontend/tests/arquitectura.test.mjs` (archivo nuevo, `node --test`) comprueba que todo icono que cita el componente existe en `public/arquitectura/` y que no sobra ninguno.

## Criterios de aceptación

- **CA-1:** Proceso muestra el bloque «Cómo está montado» entre «Predecir cada día» y SDD, y el índice lleva a él.
- **CA-2:** El diagrama se ve igual que `docs/arquitectura/arquitectura.html` en el tema claro, y se lee bien en el oscuro, con todos los logos visibles.
- **CA-3:** En móvil (375 px), el diagrama se desplaza en horizontal sin desbordar la página, y la nota de deslizar aparece.
- **CA-4:** `node --test` pasa, incluida la prueba de D-25-6.
- **CA-5:** `npm run build` (con `astro check`) termina sin errores.

## Fuera de alcance

- Cambiar el contenido del diagrama (por ejemplo, el nodo Leaflet).
- Borrar los componentes que no se usan (`WindMap`, `EolicaScaledCharts`, `RenewableLineChart`, `FeatureImportanceChart`).
- Hacer interactivo el diagrama.
