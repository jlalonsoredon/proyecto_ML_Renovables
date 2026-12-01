# Spec 022 — Retropredicción marcada del 30/11/2026

Estado: implementada y publicada (01/12/2026). Aprobada por el autor: «Retropredicción marcada».

## Contexto

La gráfica de predicción no tiene modelo para el 30/11. La predicción de un día se emite el día anterior, y el 29/11 fallaron todas las ejecuciones (#61-#66): REData estaba parada y V7 impedía publicar (spec 020). La primera ejecución buena (#70, 30/11) ya apuntaba al 01/12.

No se puede reproducir lo que el sistema habría publicado el 29/11:

- **AEMET.** El archivo durable del snapshot guarda solo la última elaboración por día y ubicación. Las 24 filas que hay para el 30/11 se elaboraron el 30/11, y la API de AEMET solo sirve la previsión vigente.
- **REE.** La previsión D+1 del 30/11 no se capturó el 29/11, pero **ESIOS la conserva**: indicador 1777, 46.142,1 MWh, elaborada el 29/11 a las 10:50:58. Es la misma que habría usado el sistema.

## Decisiones

- **D-22-1 — Retropredicción, no predicción.** Se calcula con el modelo de producción (`modelos/lr_eolica.joblib`, LR-19) y la misma lógica que la predicción diaria (`build_prediction_map`), como si se emitiera el 29/11: `fecha_emision` = 29/11 y retardos anclados en el 29/11. La única excepción es la previsión de AEMET.
- **D-22-2 — Entradas.**
  - Generación y observaciones de AEMET del `historico` del snapshot, solo hasta el 29/11.
  - Previsión de REE: la de ESIOS elaborada el 29/11.
  - Previsión de AEMET: la del archivo del snapshot elaborada el 30/11. Es más reciente que la que habría habido el 29/11, y se declara.
- **D-22-3 — Corte de previsiones explícito.** `build_prediction_map` recibe un parámetro opcional `corte_previsiones` (fecha) que sustituye a `hoy` solo en la elegibilidad de las elaboraciones de AEMET. Sin él, el comportamiento es el actual. REE conserva su regla (elaborada antes del día objetivo).
- **D-22-4 — Marcada sin cambiar el esquema.** La retropredicción se guarda como una predicción propia más, con su `emitida_en` real (01/12). Una predicción es **reconstruida** si su `emitida_en`, en hora de Madrid, no es anterior a su `fecha_objetivo`. Las emisiones normales siempre lo son, porque se emiten la víspera. No cambian la tabla `prediccion_propia` ni el contrato del snapshot.
- **D-22-5 — Publicación por el camino normal.** Se añade el registro a `grafico.predicciones_propias` del snapshot publicado. La siguiente ejecución del workflow lo restaura en la BD de Render (`restore_predictions`), le asigna el real (`reconcile_reals`) y lo incluye en `historico` y en la gráfica. Las ejecuciones posteriores lo conservan porque cada una restaura del snapshot anterior.
- **D-22-6 — En la gráfica.** El día reconstruido se ve en la línea del modelo con un punto hueco. El tooltip dice «Modelo (reconstruida)» y la nota explica que se calculó después del día, con la previsión de REE del 29/11 y la de AEMET del 30/11.
- **D-22-9 — La predicción de hoy también se ve (añadida al implementar).** La gráfica terminaba en el último día con real, así que la predicción del día en curso nunca aparecía hasta que llegaba su real. Ahora se añaden tras el último real los días con predicción y sin real anteriores al objetivo de mañana (hoy): etiqueta «· hoy», sin real, y una nota que dice que su generación aún no se ha publicado.
- **D-22-7 — Fuera de las métricas.** Ni el backend ni el frontend agregan hoy errores de las predicciones propias. Si se añaden, las reconstruidas quedan fuera.
- **D-22-8 — Solo backend y frontend.** Es una operación sobre los datos de producción. No cambian `src/`, el notebook, `FEATURE_COLS` ni el `.joblib`.

## Criterios de aceptación

- **CA-1** Sin `corte_previsiones`, `build_prediction_map` da el mismo resultado que antes (pruebas actuales en verde).
- **CA-2** Con `corte_previsiones` = objetivo, una previsión de AEMET elaborada el día objetivo es elegible, y una elaborada después no.
- **CA-3** `reconstruct_prediction` usa solo generación y observaciones hasta el día anterior al objetivo: un real del día objetivo en el `historico` no cambia el resultado. Devuelve un registro con `fecha_emision` = objetivo − 1 y `emitida_en` = el instante dado.
- **CA-4** El frontend identifica como reconstruida una predicción con `emitida_en` el mismo día o después de su objetivo, y como normal la emitida la víspera.
- **CA-5** Tras publicar, la gráfica de producción muestra el 30/11 con real, modelo reconstruido (punto hueco) y la nota.
- **CA-7** La gráfica muestra la predicción de hoy, sin real, entre el último real y el rombo de mañana (D-22-9).
- **CA-6** `node --test` en backend y frontend y `npm run build` pasan.
