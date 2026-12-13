import logging
import threading
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ..services.redaction import redact_secrets

logger = logging.getLogger(__name__)
MADRID = ZoneInfo("Europe/Madrid")
# Spec 026: días durante los que se reintenta un día al que le falta alguna estación.
# AEMET publica con 2-4 días de retraso y alguna estación llega más tarde (la 4452
# del 26/11 apareció seis días después); pasado el plazo, la ausencia es definitiva.
# Spec 034: la 8175 publicó sus días del 11 al 22/11 con más de 10 días de retraso.
# El plazo cubre toda la ventana del backfill.
REINTENTO_DIAS = 35
# Spec 030: AEMET publica las observaciones del día D a partir de D+3 (medido del
# 27/11 al 05/12: 3 o 4 días). Pedir días más recientes solo da «sin URL de datos».
RETRASO_PUBLICACION_DIAS = 3


def pending_backfill_days(por_fecha, estaciones, inicio: date, fin: date, hoy: date,
                          reintento_dias: int = REINTENTO_DIAS) -> list:
    """Días pendientes del backfill, del más reciente al más antiguo (spec 026, D-26-1).

    Pendiente es un día sin ninguna fila (en toda la ventana) o un día al que le
    falta alguna estación y tiene como mucho `reintento_dias` días de antigüedad.
    Devuelve pares (fecha ISO, estaciones que faltan, en el orden de `estaciones`).
    """
    pendientes = []
    dia = fin
    while dia >= inicio:
        fecha = dia.isoformat()
        presentes = por_fecha.get(fecha, set())
        faltan = [estacion for estacion in estaciones if estacion not in presentes]
        if faltan and (not presentes or (hoy - dia).days <= reintento_dias):
            pendientes.append((fecha, faltan))
        dia -= timedelta(days=1)
    return pendientes


class SchedulerService:
    def __init__(self):
        # Activado salvo que el arranque lance el backfill (ver `main.py`).
        self.backfill_done = threading.Event()
        self.backfill_done.set()

    def run_daily_snapshot(self):
        """Job de las 03:00: mismo camino y misma caché que el endpoint interno."""
        from ..services import forecast_cache

        try:
            resultado = forecast_cache.refresh()
        except forecast_cache.RunInProgress:
            logger.warning("Snapshot diario omitido: ya hay una generación en curso")
            return None
        except forecast_cache.SnapshotInvalid as error:
            logger.error("Snapshot diario no publicable: %s", error)
            return None
        logger.info(
            "Snapshot diario %s: run_id=%s duracion_s=%s avisos=%s",
            resultado["estado"],
            resultado["run_id"],
            resultado["duracion_s"],
            resultado["avisos"],
        )
        return resultado

    def run_daily_task(self, hoy: date | None = None, partes_aemet: dict | None = None):
        hoy = hoy or datetime.now(MADRID).date()
        logger.info("=" * 50)
        logger.info("INICIANDO TAREA PROGRAMADA DIARIA")
        logger.info("=" * 50)

        pasos = (
            # Spec 032: los partes de GitHub solo se pasan si los hay.
            ("capture_aemet_forecast", lambda: (
                self.capture_aemet_forecast(hoy) if partes_aemet is None
                else self.capture_aemet_forecast(hoy, partes_aemet)
            )),
            ("capture_ree_forecast", lambda: self.capture_ree_forecast(hoy)),
            ("download_ree_data", lambda: self.download_ree_data(hoy)),
            ("download_aemet_data", lambda: self.download_aemet_data(hoy)),
            ("reconcile_own_predictions", lambda: self.reconcile_own_predictions(hoy)),
            ("run_prediction", lambda: self.run_prediction(hoy)),
        )
        resultados = {}
        for nombre, accion in pasos:
            try:
                resultados[nombre] = accion()
            except Exception as error:
                resultados[nombre] = None
                logger.error(
                    "Fallo en paso programado (%s): %s",
                    nombre,
                    redact_secrets(error),
                )
        fallidos = [
            nombre for nombre, resultado in resultados.items()
            if resultado is None
            or (
                isinstance(resultado, dict)
                and resultado.get("estado") in ("fallo", "no_disponible")
            )
        ]
        if fallidos:
            logger.warning("Tarea diaria con incidencias: %s", ", ".join(fallidos))
        else:
            logger.info("Tarea diaria completada")
        return resultados

    def capture_aemet_forecast(self, hoy: date | None = None, partes_aemet: dict | None = None):
        """Archiva la previsión vigente de las 12 ubicaciones (RF-1, RF-3).

        `partes_aemet` son los partes descargados en GitHub Actions (spec 032).
        """
        from ..services import forecast_db
        from ..services.aemet_forecast import capture_forecast

        resumen = capture_forecast(hoy=hoy, partes_externos=partes_aemet)
        if forecast_db.capture_failed(resumen):
            raise RuntimeError(
                f"captura sin ninguna ubicación: {len(resumen['errores'])} errores"
            )
        if resumen["estado"] == "parcial":
            logger.warning(
                f"Captura AEMET parcial: {len(resumen['errores'])} incidencias"
            )
        return resumen

    def capture_ree_forecast(self, hoy: date | None = None):
        from ..services.ree_forecast import capture_ree_forecast

        resumen = capture_ree_forecast(hoy=hoy)
        if resumen["estado"] != "ok":
            logger.warning("Captura REE no completada: %s", resumen["errores"])
        return resumen

    def retry_forecast_capture(self, hoy: date | None = None):
        """Reintento del mismo día si la captura de madrugada no cubrió el día (CA-1.5)."""
        from ..services import forecast_db
        from ..services.prediction_service import prediction_service

        ultima = forecast_db.last_capture()
        hoy = hoy or datetime.now(MADRID).date()
        if (
            ultima
            and ultima["estado"] == "ok"
            and ultima["desde_pendiente"] is None
            and ultima["ejecutada_en"] is not None
            and ultima["ejecutada_en"].date() == hoy
        ):
            logger.info("Captura AEMET ya completa hoy — sin reintento")
            return

        logger.info("Reintentando la captura de previsiones del día")
        try:
            resumen = self.capture_aemet_forecast(hoy)
            if resumen and resumen["filas_guardadas"]:
                try:
                    prediction_service.refresh_prediction(hoy)
                except Exception as error:
                    logger.warning(
                        "Reintento sin predicción válida: %s",
                        redact_secrets(error),
                    )
        except Exception as e:
            logger.error(
                "Reintento de captura AEMET fallido: %s",
                redact_secrets(e),
            )

    def backfill_aemet_diario(self, days: int = 35, hoy: date | None = None):
        """Rellena faltantes estación/día de la ventana local, sin recapturar lo completo."""
        from ..services import aemet_client
        from ..services.aemet_client import ESTACIONES_OBSERVACION
        from ..services.db_ree import save_aemet_diario, _get_conn

        hoy = hoy or datetime.now(MADRID).date()
        fin = hoy - timedelta(days=RETRASO_PUBLICACION_DIAS)
        inicio = hoy - timedelta(days=days)
        with _get_conn() as conn:
            rows = conn.execute(
                """SELECT fecha, indicativo FROM aemet_diario
                   WHERE fecha >= ? AND fecha <= ?""",
                (inicio.isoformat(), fin.isoformat()),
            ).fetchall()
        por_fecha = {}
        for row in rows:
            por_fecha.setdefault(row[0], set()).add(row[1])
        pendientes = pending_backfill_days(
            por_fecha, ESTACIONES_OBSERVACION, inicio, fin, hoy
        )

        if not pendientes:
            logger.info("aemet_diario ya al día — sin backfill necesario")
            return

        logger.info(f"Backfill AEMET: {len(pendientes)} días pendientes")
        # Spec 034 (D-34-2): una petición de rango por estación, del primer al último
        # día que le falta, en lugar de una por día. Spec 026: solo las estaciones
        # que faltan; primero las eólicas, en el orden de ESTACIONES_OBSERVACION.
        por_estacion = {}
        for fecha, faltan in pendientes:
            for estacion in faltan:
                por_estacion.setdefault(estacion, set()).add(fecha)

        for estacion in [e for e in ESTACIONES_OBSERVACION if e in por_estacion]:
            if aemet_client.aemet_en_pausa(canal="observaciones"):
                logger.warning("Backfill AEMET interrumpido: AEMET en pausa tras fallos seguidos")
                break
            # Spec 023: la restauración del snapshot puede haber repuesto algún día.
            with _get_conn() as conn:
                presentes = {
                    row[0] for row in conn.execute(
                        "SELECT fecha FROM aemet_diario WHERE indicativo = ?", (estacion,)
                    ).fetchall()
                }
            fechas = sorted(por_estacion[estacion] - presentes)
            if not fechas:
                continue
            desde, hasta = fechas[0], fechas[-1]
            try:
                records = aemet_client.download_aemet_rango(estacion, desde, hasta)
                # Solo los días que faltaban; los presentes no se tocan (INSERT OR IGNORE).
                records = [r for r in records if r.get("fecha") in fechas]
                if records:
                    save_aemet_diario(records)
                logger.info(
                    "Backfill AEMET %s %s→%s: %d de %d días recuperados",
                    estacion, desde, hasta, len(records), len(fechas),
                )
            except Exception as e:
                logger.error(
                    "Backfill AEMET error [%s]: %s",
                    estacion,
                    redact_secrets(e),
                )
            time.sleep(1.0)
        return {"estado": "ok", "dias_pendientes": len(pendientes)}

    def download_ree_data(self, hoy: date | None = None):
        from ..services.ree_client import REVISION_DIAS, ensure_recent_data

        logger.info("Descargando datos de generación de REE...")
        updated, msg = ensure_recent_data(days=30, hoy=hoy, revisar_dias=REVISION_DIAS)
        if updated:
            logger.info(f"Datos REE actualizados: {msg}")
        else:
            logger.info("Datos REE ya al día")
        return {"estado": "ok", "actualizado": updated, "detalle": msg}

    def download_aemet_data(self, hoy: date | None = None):
        from ..services import aemet_client
        from ..services.db_ree import save_aemet_diario, _get_conn

        hoy = hoy or datetime.now(MADRID).date()
        # Spec 030 (D-30-1): el último día que AEMET puede tener publicado, y solo
        # las estaciones que falten.
        fecha = (hoy - timedelta(days=RETRASO_PUBLICACION_DIAS)).isoformat()
        with _get_conn() as conn:
            presentes = {
                row[0] for row in conn.execute(
                    "SELECT indicativo FROM aemet_diario WHERE fecha = ?", (fecha,)
                ).fetchall()
            }
        faltan = [e for e in aemet_client.ESTACIONES_OBSERVACION if e not in presentes]
        if not faltan:
            logger.info(f"AEMET diario: {fecha} ya completo")
            return {"estado": "ok", "fecha": fecha, "filas": 0}
        logger.info(f"Descargando mediciones AEMET de {fecha} ({len(faltan)} estaciones)...")
        records = aemet_client.download_aemet_diario(fecha, estaciones=faltan)
        if records:
            save_aemet_diario(records)
            logger.info(f"AEMET diario: {len(records)} registros guardados para {fecha}")
            return {"estado": "ok", "fecha": fecha, "filas": len(records)}
        logger.warning(f"AEMET diario: ningún registro para {fecha}")
        return {"estado": "parcial", "fecha": fecha, "filas": 0}

    def reconcile_own_predictions(self, hoy: date | None = None):
        from ..services.prediction_service import prediction_service

        from ..services.ree_client import REVISION_DIAS

        actualizadas = prediction_service.reconcile_reals(hoy, revisar_dias=REVISION_DIAS)
        logger.info("Predicciones propias actualizadas con real: %d emisiones", actualizadas)
        return {"estado": "ok", "emisiones_actualizadas": actualizadas}

    def run_prediction(self, hoy: date | None = None):
        from ..services.prediction_service import PredictionUnavailable, prediction_service

        logger.info("Ejecutando predicción diaria LR-19...")
        try:
            result = prediction_service.refresh_prediction(hoy)
        except PredictionUnavailable as error:
            logger.warning(
                "Predicción no emitida para %s; faltan=%s avisos=%s",
                error.fecha,
                error.faltan,
                error.avisos,
            )
            return {
                "estado": "no_disponible",
                "fecha": error.fecha,
                "faltan": error.faltan,
                "avisos": error.avisos,
            }
        logger.info(
            "Predicción guardada: %s MWh para %s con %d variables",
            result["prediccionMWh"],
            result["fecha"],
            result["n_variables"],
        )
        return {"estado": "ok", **result}


scheduler_service = SchedulerService()
