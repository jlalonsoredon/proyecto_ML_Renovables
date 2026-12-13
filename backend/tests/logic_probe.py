"""Puente de test JSON → lógica Python real. No contiene reglas del dominio."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
from datetime import date, datetime, timedelta
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))


def _serializar(valor):
    if isinstance(valor, (date, datetime)):
        return valor.isoformat()
    if isinstance(valor, dict):
        return {str(clave): _serializar(dato) for clave, dato in valor.items()}
    if isinstance(valor, (list, tuple, set)):
        return [_serializar(dato) for dato in valor]
    return valor


def _ejecutar(request):
    accion = request["action"]

    if accion == "create_legacy_db":
        ruta = request["db_path"]
        with sqlite3.connect(ruta) as conn:
            conn.execute(
                "CREATE TABLE legacy_sentinel (valor TEXT NOT NULL)"
            )
            conn.execute(
                "INSERT INTO legacy_sentinel (valor) VALUES ('solo_render')"
            )
            conn.execute(
                "CREATE TABLE predictions (fecha TEXT, prediccion_mwh REAL)"
            )
            conn.execute(
                "INSERT INTO predictions VALUES ('2026-01-01', 123.0)"
            )
        return {"created": True}

    if accion == "inspect_db":
        ruta = request["db_path"]
        with sqlite3.connect(ruta) as conn:
            tablas = {
                fila[0]
                for fila in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            conteos = {}
            for tabla in (
                "generacion", "aemet_diario", "prediccion_diaria",
                "prediccion_propia", "legacy_sentinel",
            ):
                if tabla in tablas:
                    conteos[tabla] = conn.execute(
                        f"SELECT COUNT(*) FROM {tabla}"
                    ).fetchone()[0]
        return {"tablas": sorted(tablas), "conteos": conteos}

    if accion == "model_contract":
        from app.services.model_loader import ModelService

        servicio = ModelService(
            model_path=request["model_path"],
            expected_features=request["expected_features"],
        )
        resultado = {
            "familia": servicio.family,
            "features": servicio.features,
            "usa_scaler": servicio.uses_scaler,
            "loaded": servicio.model is not None,
            "n_features_in": getattr(servicio.model, "n_features_in_", None),
        }
        if servicio.ready and request.get("reference_db"):
            from contextlib import closing

            source = Path(request["reference_db"]).resolve()
            uri = source.as_uri() + "?mode=ro"
            with closing(sqlite3.connect(uri, uri=True)) as conn:
                row = conn.execute(
                    """SELECT vector_entrada, prediccion_mwh
                       FROM prediccion_propia
                       WHERE vector_entrada IS NOT NULL
                       ORDER BY fecha_objetivo DESC, fecha_emision DESC,
                                emitida_en DESC
                       LIMIT 1"""
                ).fetchone()
            if row is None:
                raise ValueError("la BD de referencia no contiene vector propio")
            vector = json.loads(row[0])
            ordered = {name: float(vector[name]) for name in servicio.features}
            prediction = servicio.predict_vector(ordered)
            resultado["inference"] = {
                "reference_mwh": float(row[1]),
                "backend_mwh": prediction,
                "abs_diff": abs(prediction - float(row[1])),
            }
        return resultado

    if accion == "resolve_window":
        from app.services.prediction_features import resolve_window

        return resolve_window(
            request["observaciones"],
            request["previsiones"],
            request["objetivo"],
            request["dias"],
            request["hoy"],
        )

    if accion == "freshness":
        from app.services.prediction_features import latest_complete_generation

        return latest_complete_generation(request["generacion"], request["hoy"])

    if accion == "ree_realtime_parse":
        from app.services.ree_client import parse_wind_realtime

        fixtures = Path(__file__).resolve().parent / "fixtures"
        resultados = []
        for caso in request["casos"]:
            texto = caso.get("texto")
            if caso.get("fixture"):
                texto = (fixtures / caso["fixture"]).read_text(encoding="utf-8")
            resultados.append(parse_wind_realtime(texto, caso["fecha"]))
        return resultados

    if accion == "ree_realtime_integration":
        from datetime import timedelta
        from urllib.parse import parse_qs, urlparse
        from zoneinfo import ZoneInfo
        from app.services import db_ree, ree_client

        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para probar el respaldo REE")
        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        madrid = ZoneInfo("Europe/Madrid")

        class Response:
            def __init__(self, status_code, payload=None, text=""):
                self.status_code = status_code
                self.payload = payload
                self.text = text

            def json(self):
                return self.payload

        class Session:
            def __init__(self, redata, tiempo_real):
                self.redata = redata
                self.tiempo_real = tiempo_real
                self.redata_pedidos = []
                self.tiempo_real_pedidos = []

            def get(self, url, params=None, headers=None, timeout=None):
                if url.startswith(ree_client.REE_URL):
                    query = parse_qs(urlparse(url).query)
                    ini, fin = query["start_date"][0][:10], query["end_date"][0][:10]
                    self.redata_pedidos.append([ini, fin])
                    valores = [
                        {
                            "datetime": datetime.fromisoformat(dia).replace(tzinfo=madrid).isoformat(),
                            "value": valor,
                            "percentage": 0.5,
                        }
                        for dia, valor in sorted(self.redata.items())
                        if ini <= dia <= fin
                    ]
                    if not valores:
                        return Response(200, {"included": []})
                    return Response(200, {"included": [{"attributes": {
                        "title": "Eólica", "type": "Renovable", "values": valores,
                    }}]})
                if url == ree_client.REALTIME_URL:
                    fecha = params["fecha"]
                    self.tiempo_real_pedidos.append(fecha)
                    if fecha not in self.tiempo_real:
                        return Response(500, text="error simulado")
                    registros = [
                        {"ts": f"{fecha} {i // 12 % 24:02d}:{i % 12 * 5:02d}", "eol": self.tiempo_real[fecha]}
                        for i in range(ree_client.expected_realtime_records(fecha))
                    ]
                    return Response(200, text=f"({json.dumps({'valoresHorariosGeneracion': registros})});")
                return Response(404, text="ruta no simulada")

        hoy = date.fromisoformat(request["hoy"])
        desde = hoy - timedelta(days=int(request["dias"]))
        ejecuciones = []
        for paso in request["ejecuciones"]:
            session = Session(paso.get("redata", {}), paso.get("tiempo_real", {}))
            opciones = {"revisar_dias": request["revisar_dias"]} if "revisar_dias" in request else {}
            ree_client.ensure_recent_data(
                days=request["dias"], hoy=hoy, session=session, sleeper=lambda segundos: None,
                **opciones,
            )
            with db_ree._get_conn() as conn:
                filas = conn.execute(
                    "SELECT datetime, tipo, valor_MWh FROM generacion "
                    "WHERE tecnologia = 'Eólica' ORDER BY datetime"
                ).fetchall()
            ejecuciones.append({
                "filas": [
                    {"fecha": ree_client._local_date(fila[0]).isoformat(), "tipo": fila[1], "valor": fila[2]}
                    for fila in filas
                ],
                "redata_pedidos": session.redata_pedidos,
                "tiempo_real_pedidos": sorted(session.tiempo_real_pedidos),
                "respaldo": sorted(db_ree.get_realtime_wind_days(desde, hoy)),
            })
        return ejecuciones

    if accion == "generation_lags":
        from app.services.forecast_logic import generation_lags

        serie = {date.fromisoformat(dia): valor for dia, valor in request["generacion"].items()}
        informe = generation_lags(serie, date.fromisoformat(request["objetivo"]))
        return {
            "ancla": informe["ancla"],
            "valores": informe["valores"],
            "descartados": informe["frescura"]["descartados"],
            "aviso": informe["frescura"]["aviso"],
        }

    if accion == "missing_generation_dates":
        from app.services.ree_client import missing_generation_dates

        return [
            day.isoformat()
            for day in missing_generation_dates(
                request["presentes"], request["hoy"], request["dias"]
            )
        ]

    if accion == "ree_target":
        from app.services.prediction_features import resolve_eolica_prev

        return resolve_eolica_prev(
            request["previsiones_ree"], request["objetivo"], request["hoy"]
        )

    if accion == "national_series":
        from app.services.prediction_features import aemet_national_series

        return aemet_national_series(
            request["rows"], request["uso"], request["hoy"]
        )

    if accion == "build_map":
        from app.services.prediction_features import build_prediction_map

        extra = (
            {"corte_previsiones": request["corte_previsiones"]}
            if "corte_previsiones" in request else {}
        )
        return build_prediction_map(
            obs_meteo=request["obs_meteo"],
            obs_solar=request["obs_solar"],
            obs_gen=request["obs_gen"],
            aemet_rows=request["aemet_rows"],
            ree_rows=request["ree_rows"],
            hoy=request["hoy"],
            **extra,
        )

    if accion == "reconstruct_prediction":
        import tempfile

        os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "reconstruccion.db")
        os.environ["MODEL_PATH"] = str(BACKEND_DIR / "modelos" / "lr_eolica.joblib")
        from app.services import db_ree
        from app.services.forecast_cache import reconstruct_prediction

        db_ree.DB_PATH = os.environ["DB_PATH"]
        return [
            reconstruct_prediction(
                snapshot,
                date.fromisoformat(request["objetivo"]),
                ree_rows=request.get("ree_rows", []),
                ahora=datetime.fromisoformat(request["ahora"]),
            )
            for snapshot in request["snapshots"]
        ]

    if accion == "prediction_error":
        from app.services.prediction_features import prediction_error

        return prediction_error(
            request["fecha_objetivo"],
            request.get("real_mwh"),
            request["prediccion_mwh"],
            request["hoy"],
        )

    if accion == "aemet_capture_simulation":
        from app.services import aemet_client

        class Response:
            def __init__(self, status_code, payload):
                self.status_code = status_code
                self.payload = payload

            def json(self):
                return self.payload

        class Session:
            def __init__(self):
                self.calls = []
                self.first_station_attempts = 0

            def get(self, url, params=None, headers=None, timeout=None):
                self.calls.append({
                    "url": url,
                    "params": params,
                    "headers": headers,
                    "timeout": timeout,
                })
                if url.endswith("/estacion/4589X"):
                    self.first_station_attempts += 1
                    if self.first_station_attempts == 1:
                        return Response(429, {})
                    return Response(200, {"datos": "https://fixture.invalid/datos"})
                if url == "https://fixture.invalid/datos":
                    return Response(200, [{
                        "fecha": request["fecha"],
                        "indicativo": "4589X",
                        "tmed": "10,2",
                        "velmedia": "0",
                        "racha": "Ip",
                        "sol": "5",
                    }])
                return Response(503, {})

        original_key = aemet_client.AEMET_API_KEY
        session = Session()
        pausas = []
        aemet_client.AEMET_API_KEY = "fixture-aemet-key"
        try:
            rows = aemet_client.download_aemet_diario(
                request["fecha"],
                session=session,
                sleeper=pausas.append,
            )
        finally:
            aemet_client.AEMET_API_KEY = original_key
        return {
            "estaciones": aemet_client.ESTACIONES_OBSERVACION,
            "filas": rows,
            "reintento_429": 60 in pausas and session.first_station_attempts == 2,
            "dos_pasos": any(
                call["url"] == "https://fixture.invalid/datos"
                for call in session.calls
            ),
        }

    if accion == "aemet_forecast_capture":
        from app.services import aemet_forecast, db_ree
        from app.services.forecast_logic import UBICACIONES

        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para probar el archivo AEMET")
        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        fixture_dir = (
            BACKEND_DIR.parent / "src" / "pipeline" / "tests" / "fixtures"
        )
        diaria_base = json.loads(
            (fixture_dir / "prediccion_diaria.json").read_text(encoding="utf-8")
        )
        horaria_base = json.loads(
            (fixture_dir / "prediccion_horaria.json").read_text(encoding="utf-8")
        )
        real_datetime = aemet_forecast.datetime
        real_sleep = aemet_forecast.time.sleep

        class Clock:
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 11, 2, 12, 0, tzinfo=tz)

        aemet_forecast.datetime = Clock
        aemet_forecast.time.sleep = lambda seconds: None

        def make_downloader(elaborado, falla_ubicacion=None):
            def descargar(ubicacion):
                if ubicacion["clave"] == falla_ubicacion:
                    raise RuntimeError("fallo parcial simulado")
                diaria = json.loads(json.dumps(diaria_base))
                horaria = json.loads(json.dumps(horaria_base))
                diaria["elaborado"] = elaborado
                horaria["elaborado"] = elaborado
                return {"diaria": diaria, "horaria": horaria, "errores": []}
            return descargar

        try:
            with db_ree._get_conn() as conn:
                primera = aemet_forecast.capture_forecast(
                    hoy=date(2026, 11, 2),
                    descargador=make_downloader("2026-11-02T15:45:08"),
                    conn=conn,
                    clave="fixture-aemet-key",
                    intervalo_h=0,
                )
                count_first = conn.execute(
                    "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                ).fetchone()[0]
                aemet_forecast.capture_forecast(
                    hoy=date(2026, 11, 2),
                    descargador=make_downloader("2026-11-02T15:45:08"),
                    conn=conn,
                    clave="fixture-aemet-key",
                    intervalo_h=0,
                )
                count_same = conn.execute(
                    "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                ).fetchone()[0]
                aemet_forecast.capture_forecast(
                    hoy=date(2026, 11, 2),
                    descargador=make_downloader("2026-11-02T21:10:00"),
                    conn=conn,
                    clave="fixture-aemet-key",
                    intervalo_h=0,
                )
                count_new = conn.execute(
                    "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                ).fetchone()[0]
                parcial = aemet_forecast.capture_forecast(
                    hoy=date(2026, 11, 2),
                    descargador=make_downloader(
                        "2026-11-02T22:10:00",
                        falla_ubicacion=UBICACIONES[0]["clave"],
                    ),
                    conn=conn,
                    clave="fixture-aemet-key",
                    intervalo_h=0,
                )
                count_partial = conn.execute(
                    "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                ).fetchone()[0]
        finally:
            aemet_forecast.datetime = real_datetime
            aemet_forecast.time.sleep = real_sleep
        return {
            "primera": {
                "estado": primera["estado"],
                "filas": count_first,
            },
            "tras_recaptura_igual": count_same,
            "tras_nueva_elaboracion": count_new,
            "parcial": {
                "estado": parcial["estado"],
                "ubicaciones_ok": parcial["ubicaciones_ok"],
            },
            "tras_parcial": count_partial,
        }

    if accion == "aemet_observation":
        from app.services.aemet_client import parse_daily_record

        return parse_daily_record(request["record"])

    if accion == "ree_d1":
        from app.services.ree_forecast_logic import parse_ree_d1

        return parse_ree_d1(
            request["payload"],
            request["objetivo"],
            request["hoy"],
            request["capturado_en"],
        )

    if accion == "ree_capture_simulation":
        from app.services import forecast_db, ree_forecast

        class Response:
            status_code = 200

            def json(self):
                return {
                    "indicator": {
                        "values_updated_at": "2026-01-10T08:00:00+01:00",
                        "values": [{
                            "datetime": "2026-01-11T00:00:00+01:00",
                            "datetime_utc": "2026-01-10T23:00:00Z",
                            "geo_id": 8741,
                            "value": 0,
                        }],
                    },
                }

        class Session:
            def __init__(self):
                self.request = None

            def get(self, url, params=None, headers=None, timeout=None):
                self.request = {
                    "url": url,
                    "params": params,
                    "headers": headers,
                    "timeout": timeout,
                }
                return Response()

        saved = {}
        session = Session()
        original_save = forecast_db.save_forecast_rows

        def capture_saved(conn, rows, fuente, parte=None):
            saved["rows"] = rows
            saved["fuente"] = fuente
            return len(rows)

        forecast_db.save_forecast_rows = capture_saved
        try:
            result = ree_forecast.capture_ree_forecast(
                hoy=request["hoy"],
                session=session,
                api_key="fixture-ree-key",
                captured_at="2026-01-10T09:00:00+01:00",
            )
        finally:
            forecast_db.save_forecast_rows = original_save

        saved_row = saved["rows"][0]
        return {
            **result,
            "clave_en_cabecera": (
                session.request["headers"].get("x-api-key") == "fixture-ree-key"
            ),
            "indicador": 1777 if session.request["url"].endswith("/1777") else None,
            "geo_id": session.request["params"].get("geo_ids[]"),
            "fuente_guardada": saved.get("fuente"),
            "fila_guardada": saved_row,
        }

    if accion == "scheduler_order":
        from app.tasks.scheduler import SchedulerService

        servicio = SchedulerService()
        llamadas = []
        for nombre in (
            "capture_aemet_forecast",
            "capture_ree_forecast",
            "download_ree_data",
            "download_aemet_data",
            "reconcile_own_predictions",
            "run_prediction",
        ):
            setattr(
                servicio,
                nombre,
                lambda hoy=None, nombre=nombre: llamadas.append(nombre),
            )
        servicio.run_daily_task(hoy=request["hoy"])
        return llamadas

    if accion == "scheduler_failure":
        import logging
        from app.tasks.scheduler import SchedulerService

        scheduler_logger = logging.getLogger("app.tasks.scheduler")
        records = []

        class Handler(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Handler()
        previous_level = scheduler_logger.level
        scheduler_logger.setLevel(logging.DEBUG)
        scheduler_logger.addHandler(handler)
        service = SchedulerService()
        calls = []
        names = (
            "capture_aemet_forecast",
            "capture_ree_forecast",
            "download_ree_data",
            "download_aemet_data",
            "reconcile_own_predictions",
            "run_prediction",
        )
        for name in names:
            def run_step(hoy=None, name=name):
                calls.append(name)
                if name == "capture_aemet_forecast":
                    raise RuntimeError("fallo simulado")
                return {"estado": "ok"}

            setattr(service, name, run_step)
        try:
            results = service.run_daily_task(hoy=request["hoy"])
        finally:
            scheduler_logger.removeHandler(handler)
            scheduler_logger.setLevel(previous_level)
        return {
            "llamadas": calls,
            "resultados": results,
            "error_logged": any(
                record.levelno >= logging.ERROR
                and "capture_aemet_forecast" in record.getMessage()
                for record in records
            ),
        }

    if accion == "scheduler_schedule":
        import asyncio

        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para la prueba de scheduler")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        from apscheduler.schedulers import background
        import app.main as main_module

        created = {}

        class FakeScheduler:
            def __init__(self):
                self.jobs = []
                self.started = False
                self.shutdown_called = False
                created["scheduler"] = self

            def add_job(self, function, trigger, **options):
                self.jobs.append({
                    "function": function.__name__,
                    "hour": options["hour"],
                    "minute": options["minute"],
                    "timezone": options["timezone"],
                })

            def start(self):
                self.started = True

            def shutdown(self):
                self.shutdown_called = True

        class FakeThread:
            def __init__(self, target, daemon=False):
                self.target = target
                self.daemon = daemon
                self.started = False

            def start(self):
                self.started = True
                created["backfill_started"] = self.started

        original_scheduler = background.BackgroundScheduler
        original_thread = main_module.threading.Thread
        background.BackgroundScheduler = FakeScheduler
        main_module.threading.Thread = FakeThread
        try:
            app = main_module.create_app(run_background_tasks=True)

            async def exercise_lifespan():
                async with app.router.lifespan_context(app):
                    scheduler = created["scheduler"]
                    jobs = list(scheduler.jobs)
                    started = scheduler.started
                return {
                    "jobs": jobs,
                    "started": started,
                    "shutdown": scheduler.shutdown_called,
                    "backfill_started": created.get("backfill_started", False),
                }

            return asyncio.run(exercise_lifespan())
        finally:
            background.BackgroundScheduler = original_scheduler
            main_module.threading.Thread = original_thread

    if accion == "migration_rollback":
        from types import SimpleNamespace

        import migrate_render_snapshot as migration

        target_db = Path(request["db_path"]).resolve()
        source_report = Path(request["source_report"]).resolve()
        target_report = Path(request["target_report"]).resolve()
        args = SimpleNamespace(
            source_db=request["source_db"],
            target_db=str(target_db),
            source_model=request["source_model"],
            target_model=request["target_model"],
            source_report=str(source_report),
            target_report=str(target_report),
            backup_dir=request["backup_dir"],
            apply=True,
        )
        original_copy = migration._atomic_copy
        error_injected = False

        def fail_once_at_report(source, target):
            nonlocal error_injected
            if (
                not error_injected
                and Path(source).resolve() == source_report
                and Path(target).resolve() == target_report
            ):
                error_injected = True
                raise OSError("fallo de activación simulado")
            return original_copy(source, target)

        migration._atomic_copy = fail_once_at_report
        try:
            try:
                migration.migrate(args)
            except OSError as error:
                if str(error) != "fallo de activación simulado":
                    raise
            else:
                raise AssertionError("se esperaba el fallo de activación simulado")
        finally:
            migration._atomic_copy = original_copy

        with sqlite3.connect(target_db) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            sentinel = conn.execute(
                "SELECT valor FROM legacy_sentinel"
            ).fetchone()
            legacy_prediction = conn.execute(
                "SELECT prediccion_mwh FROM predictions"
            ).fetchone()
        backup_dir = Path(request["backup_dir"])
        backup_files = {path.name for path in backup_dir.iterdir()}
        return {
            "error_injected": error_injected,
            "database_restored": (
                "legacy_sentinel" in tables
                and "predictions" in tables
                and sentinel == ("solo_render",)
                and legacy_prediction == (123.0,)
            ),
            "model_restored": (
                Path(request["target_model"]).read_bytes() == b"modelo-anterior"
            ),
            "report_restored": target_report.read_bytes() == b"acta-anterior",
            "backup_exists": {
                target_db.name,
                Path(request["target_model"]).name,
                target_report.name,
            }.issubset(backup_files),
        }

    if accion == "invalid_model_health":
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para la prueba de health")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree, model_loader

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        original = model_loader.model_service
        model_loader.model_service = model_loader.ModelService(
            model_path=request["model_path"],
            expected_features=tuple(reversed(model_loader.FEATURE_COLS)),
        )
        from app.main import create_app

        try:
            app = create_app(run_background_tasks=False)
            endpoint = next(
                route.endpoint for route in app.routes
                if getattr(route, "path", None) == "/health"
            )
            response = endpoint()
            if hasattr(response, "body"):
                return {
                    "status": response.status_code,
                    "body": json.loads(response.body.decode("utf-8")),
                }
            return {"status": 200, "body": response}
        finally:
            model_loader.model_service = original

    if accion == "api_refresh_preserves":
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para la prueba de refresh")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree
        from app.services.prediction_service import PredictionService
        from app.api import prediction as prediction_api

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        objetivo = "2026-01-11"
        db_ree.save_own_prediction({
            "fecha_objetivo": objetivo,
            "fecha_emision": "2026-01-10",
            "emitida_en": "2026-01-10T03:00:00+01:00",
            "prediccion_mwh": 100,
            "modelo": "Linear Regression",
            "n_variables": 19,
            "vector_entrada": {},
            "origenes": {},
        })

        class Model:
            ready = True
            family = "Linear Regression"
            load_error = None

            def predict_vector(self, vector):
                return 999

        service = PredictionService(
            model=Model(),
            data_store=db_ree,
            clock=lambda: date.fromisoformat(request["hoy"]),
        )
        original = prediction_api.prediction_service
        prediction_api.prediction_service = service
        try:
            response = prediction_api.refresh_prediction()
        finally:
            prediction_api.prediction_service = original

        rows = db_ree.get_own_predictions(fecha_objetivo=objetivo)
        return {
            "status": response.status_code,
            "body": json.loads(response.body.decode("utf-8")),
            "count": len(rows),
            "prediccion_mwh": rows[0]["prediccion_mwh"] if rows else None,
        }

    if accion == "reconcile_incomplete_generation":
        import pandas as pd
        from app.services import db_ree
        from app.services.prediction_service import PredictionService

        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para reconciliar reales")
        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        db_ree.save_generation_data(pd.DataFrame(request["generacion"]))
        for row in request["predicciones"]:
            db_ree.save_own_prediction({
                **row,
                "modelo": "Linear Regression",
                "n_variables": 19,
                "vector_entrada": {},
                "origenes": {},
            })

        service = PredictionService(
            data_store=db_ree,
            clock=lambda: date.fromisoformat(request["hoy"]),
        )
        actualizadas = service.reconcile_reals(request["hoy"])
        rows = db_ree.get_own_predictions(
            desde="2026-01-07",
            hasta="2026-01-09",
        )
        emisiones = {row["fecha_objetivo"]: row for row in rows}
        return {"actualizadas": actualizadas, "emisiones": emisiones}

    if accion == "reconcile_revision":
        # Spec 027 (D-27-3): el real de las predicciones sigue las revisiones de REE.
        from datetime import timedelta
        import pandas as pd
        from app.services import db_ree
        from app.services.prediction_service import PredictionService

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        db_ree.save_generation_data(pd.DataFrame([
            {"datetime": f"{dia}T00:00:00+01:00", "tecnologia": "Eólica", "tipo": "Renovable",
             "valor_MWh": valor, "porcentaje": 0.5}
            for dia, valor in request["generacion"].items()
        ]))
        for objetivo, prediccion, real in request["predicciones"]:
            db_ree.save_own_prediction({
                "fecha_objetivo": objetivo,
                "fecha_emision": (date.fromisoformat(objetivo) - timedelta(days=1)).isoformat(),
                "emitida_en": f"{objetivo}T00:00:00Z",
                "prediccion_mwh": prediccion,
                "modelo": "Linear Regression", "n_variables": 19,
                "vector_entrada": {}, "origenes": {},
            })
            if real is not None:
                db_ree.update_own_prediction_real(objetivo, real)
        service = PredictionService(data_store=db_ree, clock=lambda: date.fromisoformat(request["hoy"]))
        actualizadas = service.reconcile_reals(request["hoy"], revisar_dias=request["revisar_dias"])
        filas = db_ree.get_own_predictions(desde="2000-01-01", hasta="2100-01-01")
        return {
            "actualizadas": actualizadas,
            "reales": {fila["fecha_objetivo"]: [fila["real_mwh"], fila["error_mwh"]] for fila in filas},
        }

    if accion == "aemet_backfill_order":
        # Spec 023 (D-23-1): orden descendente y salto de días completados entretanto.
        from app.services import aemet_client, db_ree
        from app.tasks import scheduler as scheduler_module

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        estaciones = aemet_client.ESTACIONES_OBSERVACION

        def filas(fecha):
            return [{"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in estaciones]

        for fecha in request.get("completos", []):
            db_ree.save_aemet_diario(filas(fecha))
        llamadas = []
        repuestos = list(request.get("repuestos_durante", []))

        def descargar_rango(estacion, desde, hasta, *args, **kwargs):
            # Spec 034: una petición de rango por estación.
            llamadas.append([estacion, desde, hasta])
            # La restauración del snapshot repone otros días mientras se descarga.
            while repuestos:
                db_ree.save_aemet_diario(filas(repuestos.pop()))
            return []

        original_rango = aemet_client.download_aemet_rango
        original_sleep = scheduler_module.time.sleep
        aemet_client.download_aemet_rango = descargar_rango
        scheduler_module.time.sleep = lambda segundos: None
        try:
            scheduler_module.SchedulerService().backfill_aemet_diario(
                days=request["dias"], hoy=date.fromisoformat(request["hoy"]),
            )
        finally:
            aemet_client.download_aemet_rango = original_rango
            scheduler_module.time.sleep = original_sleep
        return llamadas

    if accion == "observation_archive":
        # Spec 023 (D-23-2, D-23-3): archivo de observaciones y restauración.
        from app.services import db_ree, forecast_cache

        hoy = date.fromisoformat(request["hoy"])
        os.environ["DB_PATH"] = request["db_origen"]
        db_ree.DB_PATH = request["db_origen"]
        db_ree.init_db()
        db_ree.save_aemet_diario(request["filas"])
        archivo = forecast_cache._observation_archive_rows(hoy)
        viento_origen = db_ree.get_wind_observations(hoy, days=35)
        solar_origen = db_ree.get_solar_observations(hoy, days=35)

        db_ree.DB_PATH = request["db_destino"]
        os.environ["DB_PATH"] = request["db_destino"]
        db_ree.init_db()
        snapshot = {"archivo_observaciones": {"aemet": archivo["aemet"] + request.get("filas_malas", [])}}
        primera = forecast_cache.restore_observation_archive(snapshot, hoy)
        segunda = forecast_cache.restore_observation_archive(snapshot, hoy)
        return {
            "archivo": archivo,
            "primera": primera,
            "segunda": segunda,
            "viento_igual": db_ree.get_wind_observations(hoy, days=35) == viento_origen,
            "solar_igual": db_ree.get_solar_observations(hoy, days=35) == solar_origen,
            "sin_snapshot": forecast_cache.restore_observation_archive({}, hoy),
        }

    if accion == "validate_observation_archive":
        from app.services import forecast_cache

        hoy = date.fromisoformat(request["hoy"])
        resultado = {
            "problemas": [
                forecast_cache._validate_observation_archive(bloque, hoy)
                for bloque in request["bloques"]
            ],
        }
        if request.get("snapshot_path"):
            snapshot = json.loads(Path(request["snapshot_path"]).read_text(encoding="utf-8"))
            emision = date.fromisoformat(snapshot["fecha_emision"])
            snapshot.pop("archivo_observaciones", None)
            resultado["sin_bloque"] = forecast_cache.validate_snapshot(snapshot, emision)
            snapshot["archivo_observaciones"] = {"aemet": "no es una lista"}
            resultado["bloque_malo"] = forecast_cache.validate_snapshot(snapshot, emision)
        return resultado

    if accion == "pending_backfill_days":
        # Spec 026 (D-26-1, D-26-3): regla pura de días pendientes.
        from app.tasks import scheduler as scheduler_module
        from app.services import aemet_client

        pendientes = scheduler_module.pending_backfill_days(
            {fecha: set(ids) for fecha, ids in request["por_fecha"].items()},
            aemet_client.ESTACIONES_OBSERVACION,
            date.fromisoformat(request["inicio"]),
            date.fromisoformat(request["fin"]),
            date.fromisoformat(request["hoy"]),
            request["reintento_dias"],
        )
        return [[fecha, list(faltan)] for fecha, faltan in pendientes]

    if accion == "aemet_backfill_estaciones":
        # Spec 026 (D-26-2): el backfill pide solo las estaciones que faltan.
        from app.services import aemet_client, db_ree
        from app.tasks import scheduler as scheduler_module

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        for fecha, ids in request["filas"].items():
            db_ree.save_aemet_diario([
                {"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in ids
            ])
        llamadas = []

        def descargar(fecha, estaciones=None, *args, **kwargs):
            pedidas = list(estaciones) if estaciones is not None else list(aemet_client.ESTACIONES_OBSERVACION)
            llamadas.append([fecha, pedidas])
            return [{"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in pedidas]

        def descargar_rango(estacion, desde, hasta, *args, **kwargs):
            # Spec 034: el backfill pide por rango y estación.
            llamadas.append([estacion, desde, hasta])
            return []

        original_descarga = aemet_client.download_aemet_diario
        original_rango = aemet_client.download_aemet_rango
        original_sleep = scheduler_module.time.sleep
        aemet_client.download_aemet_diario = descargar
        aemet_client.download_aemet_rango = descargar_rango
        scheduler_module.time.sleep = lambda segundos: None
        try:
            scheduler_module.SchedulerService().backfill_aemet_diario(
                days=request["dias"], hoy=date.fromisoformat(request["hoy"])
            )
        finally:
            aemet_client.download_aemet_diario = original_descarga
            aemet_client.download_aemet_rango = original_rango
            scheduler_module.time.sleep = original_sleep
        return llamadas

    if accion in ("backfill_rango", "aemet_rango_tramos"):
        # Spec 034: backfill por rango y estación, con plazo de 35 días.
        import types
        from datetime import timedelta as _td
        from app.services import aemet_client, db_ree
        from app.tasks import scheduler as scheduler_module

        reloj = {"t": 1000.0}
        aemet_client.time = types.SimpleNamespace(
            monotonic=lambda: reloj["t"],
            sleep=lambda s: reloj.__setitem__("t", reloj["t"] + s),
        )
        aemet_client._ultima_peticion = None
        aemet_client._fallos_seguidos = 0
        aemet_client._pausa_hasta = None
        aemet_client._403_seguidos.clear()
        aemet_client._pausa_403_hasta.clear()

        if accion == "aemet_rango_tramos":
            pedidos = []

            class _Respuesta:
                def __init__(self, status, cuerpo):
                    self.status_code = status
                    self._cuerpo = cuerpo
                    self.headers = {}
                    self.text = ""

                def json(self):
                    return self._cuerpo

            class _Sesion:
                def get(self, url, **kwargs):
                    if "/opendata/api/" in url:
                        partes = url.split("/")
                        ini = partes[partes.index("fechaini") + 1][:10]
                        fin = partes[partes.index("fechafin") + 1][:10]
                        pedidos.append([ini, fin])
                        return _Respuesta(200, {"datos": f"https://datos.test/{ini}/{fin}"})
                    ini, fin = url.rsplit("/", 2)[-2:]
                    dias = []
                    d = date.fromisoformat(ini)
                    while d <= date.fromisoformat(fin):
                        dias.append({"fecha": d.isoformat(), "indicativo": "8175", "velmedia": "3,0", "racha": "8,0"})
                        d += _td(days=1)
                    return _Respuesta(200, dias)

            aemet_client.AEMET_API_KEY = "k"
            filas = aemet_client.download_aemet_rango(
                request["estacion"], request["desde"], request["hasta"],
                session=_Sesion(), sleeper=lambda s: None,
            )
            return {"tramos": pedidos, "dias": sorted({f["fecha"] for f in filas})}

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        for fecha, ids in request["filas"].items():
            db_ree.save_aemet_diario([
                {"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in ids
            ])
        if request.get("pausa"):
            aemet_client._pausa_403_hasta["observaciones"] = reloj["t"] + 10_000
        rangos, diarios = [], []

        def rango(estacion, desde, hasta, *args, **kwargs):
            rangos.append([estacion, desde, hasta])
            filas, d = [], date.fromisoformat(desde)
            while d <= date.fromisoformat(hasta):
                # Valor distinto del guardado: un día ya presente no debe sobrescribirse.
                filas.append({"fecha": d.isoformat(), "indicativo": estacion, "velmedia": 9.9, "racha": 9.9})
                d += _td(days=1)
            return filas

        def diario(fecha, *args, **kwargs):
            diarios.append(fecha)
            return []

        originales = (aemet_client.download_aemet_rango, aemet_client.download_aemet_diario,
                      scheduler_module.time.sleep)
        aemet_client.download_aemet_rango = rango
        aemet_client.download_aemet_diario = diario
        scheduler_module.time.sleep = lambda s: None
        try:
            scheduler_module.SchedulerService().backfill_aemet_diario(
                days=request["dias"], hoy=date.fromisoformat(request["hoy"])
            )
        finally:
            aemet_client.download_aemet_rango = originales[0]
            aemet_client.download_aemet_diario = originales[1]
            scheduler_module.time.sleep = originales[2]
        with db_ree._get_conn() as conn:
            filas_8175 = conn.execute(
                "SELECT fecha, velmedia FROM aemet_diario WHERE indicativo = '8175' ORDER BY fecha"
            ).fetchall()
        return {
            "rangos": rangos,
            "diarios": diarios,
            "reintento_dias": scheduler_module.REINTENTO_DIAS,
            "filas_8175": [list(f) for f in filas_8175],
        }

    if accion == "download_aemet_data_dia":
        # Spec 030 (D-30-1): la tarea diaria pide hoy − 3 y solo lo que falta.
        from app.services import aemet_client, db_ree
        from app.tasks import scheduler as scheduler_module

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        for fecha, ids in request["filas"].items():
            db_ree.save_aemet_diario([
                {"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in ids
            ])
        llamadas = []

        def descargar(fecha, estaciones=None, *args, **kwargs):
            pedidas = list(estaciones) if estaciones is not None else list(aemet_client.ESTACIONES_OBSERVACION)
            llamadas.append([fecha, pedidas])
            return [{"fecha": fecha, "indicativo": e, "velmedia": 3.0, "racha": 8.0} for e in pedidas]

        original = aemet_client.download_aemet_diario
        aemet_client.download_aemet_diario = descargar
        try:
            resultado = scheduler_module.SchedulerService().download_aemet_data(
                hoy=date.fromisoformat(request["hoy"])
            )
        finally:
            aemet_client.download_aemet_diario = original
        return {"llamadas": llamadas, "estado": resultado["estado"], "fecha": resultado["fecha"]}

    if accion == "locations_due":
        # Spec 031 (D-31-2): ubicaciones que toca recapturar.
        from app.services import aemet_forecast

        ultimas = {
            clave: datetime.fromisoformat(valor) if valor else None
            for clave, valor in request["ultimas"].items()
        }
        ubicaciones = [{"clave": clave} for clave in ultimas]
        return [
            ubicacion["clave"]
            for ubicacion in aemet_forecast.locations_due(
                ultimas, ubicaciones,
                datetime.fromisoformat(request["ahora"]), request["intervalo_h"],
            )
        ]

    if accion == "captura_espaciada":
        # Spec 031 (D-31-2, D-31-3): la captura omite las ubicaciones recientes.
        from datetime import timedelta
        from app.services import aemet_forecast, db_ree, forecast_db
        from app.services.forecast_logic import UBICACIONES

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        fixture_dir = BACKEND_DIR.parent / "src" / "pipeline" / "tests" / "fixtures"
        diaria = json.loads((fixture_dir / "prediccion_diaria.json").read_text(encoding="utf-8"))
        horaria = json.loads((fixture_dir / "prediccion_horaria.json").read_text(encoding="utf-8"))
        reloj = {"ahora": datetime(2026, 11, 2, 7, 30, tzinfo=aemet_forecast.MADRID)}

        class Clock:
            @classmethod
            def now(cls, tz=None):
                return reloj["ahora"].astimezone(tz) if tz else reloj["ahora"]

        real_datetime, real_sleep = aemet_forecast.datetime, aemet_forecast.time.sleep
        aemet_forecast.datetime = Clock
        aemet_forecast.time.sleep = lambda segundos: None
        pedidas = []

        def descargar(ubicacion):
            pedidas.append(ubicacion["clave"])
            return {"diaria": json.loads(json.dumps(diaria)),
                    "horaria": json.loads(json.dumps(horaria)), "errores": []}

        def capturar(conn):
            pedidas.clear()
            resumen = aemet_forecast.capture_forecast(
                hoy=date(2026, 11, 2), descargador=descargar, conn=conn, clave="k",
            )
            return {
                "pedidas": len(pedidas),
                "pedidas_claves": sorted(pedidas),
                "estado": resumen["estado"],
                "fallo": forecast_db.capture_failed(resumen),
                "detalle": resumen["detalle"],
            }

        try:
            with db_ree._get_conn() as conn:
                primera = capturar(conn)
                reloj["ahora"] += timedelta(hours=4)
                reciente = capturar(conn)
                antiguas = sorted(u["clave"] for u in UBICACIONES[:2])
                conn.executemany(
                    "UPDATE prediccion_diaria SET capturado_en = ? WHERE ubicacion = ?",
                    [("2026-11-02T00:30:00+01:00", clave) for clave in antiguas],
                )
                conn.commit()
                resultado = capturar(conn)
                resultado["esperadas"] = antiguas
        finally:
            aemet_forecast.datetime = real_datetime
            aemet_forecast.time.sleep = real_sleep
        return {"primera": primera, "reciente": reciente, "antiguas": resultado}

    if accion == "captura_con_pausa":
        # Spec 031 (D-31-8): la captura deja de recorrer ubicaciones al abrirse la pausa.
        import types
        from app.services import aemet_client, aemet_forecast, db_ree
        from app.services.forecast_logic import UBICACIONES

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        reloj = {"t": 1000.0}
        falso = types.SimpleNamespace(
            monotonic=lambda: reloj["t"],
            sleep=lambda s: reloj.__setitem__("t", reloj["t"] + s),
        )
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None
        aemet_client._fallos_seguidos = 0
        aemet_client._pausa_hasta = None
        aemet_client._403_seguidos.clear()
        aemet_client._pausa_403_hasta.clear()
        red = {"n": 0, "xml": 0}

        class _Respuesta:
            def __init__(self, status, cuerpo):
                self.status_code = status
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        class _Sesion:
            def get(self, url, **kwargs):
                # Spec 033: el respaldo XML se cuenta aparte (aquí también da 403).
                if "www.aemet.es/xml/" in url:
                    red["xml"] += 1
                    return _Respuesta(403, None)
                red["n"] += 1
                if "/opendata/api/" in url:
                    return _Respuesta(200, {"datos": "https://datos.test/prev"})
                return _Respuesta(403, {})

        llamadas = []

        def descargar(ubicacion):
            llamadas.append(ubicacion["clave"])
            return aemet_forecast.descargar_partes(ubicacion, "k", _Sesion())

        with db_ree._get_conn() as conn:
            resumen = aemet_forecast.capture_forecast(
                hoy=date(2026, 11, 2), descargador=descargar, conn=conn, clave="k",
            )
        return {
            "llamadas": llamadas,
            "peticiones_red": red["n"],
            "peticiones_xml": red["xml"],
            "estado": resumen["estado"],
            "sin_pedir": resumen.get("sin_pedir_por_pausa"),
            "detalle": resumen["detalle"],
            "segunda": UBICACIONES[1]["clave"],
        }

    if accion == "aemet_partes_runner":
        # Spec 032 (CA-1): descarga en GitHub Actions con la regla de 6 h.
        import tempfile
        import types
        from app.services import aemet_client, aemet_forecast
        from app.services.forecast_logic import UBICACIONES
        from app.tasks import aemet_partes

        falso = types.SimpleNamespace(monotonic=lambda: 0.0, sleep=lambda s: None)
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None
        fixture_dir = BACKEND_DIR.parent / "src" / "pipeline" / "tests" / "fixtures"
        diaria = json.loads((fixture_dir / "prediccion_diaria.json").read_text(encoding="utf-8"))
        horaria = json.loads((fixture_dir / "prediccion_horaria.json").read_text(encoding="utf-8"))
        red = {"n": 0}

        class _Respuesta:
            def __init__(self, cuerpo):
                self.status_code = 200
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        class _Sesion:
            def get(self, url, **kwargs):
                red["n"] += 1
                if "/opendata/api/" in url:
                    ruta = "horaria" if "/horaria/" in url else "diaria"
                    return _Respuesta({
                        "datos": f"https://opendata.aemet.es/opendata/sh/{ruta}?Expires=1&Signature=FIRMA-SECRETA",
                    })
                return _Respuesta([horaria if "/sh/horaria" in url else diaria])

        ahora = datetime.fromisoformat(request["ahora"])
        filas = [
            {"ubicacion": u["clave"], "capturado_en": request["capturado_en"]}
            for u in UBICACIONES
        ]
        for fila in filas[: request.get("antiguas", 0)]:
            fila["capturado_en"] = "2026-12-01T00:00:00+00:00"
        with tempfile.TemporaryDirectory() as carpeta:
            ruta_snapshot = Path(carpeta) / "snapshot.json"
            ruta_snapshot.write_text(
                json.dumps({"archivo_previsiones": {"aemet": filas}}), encoding="utf-8",
            )
            salida = Path(carpeta) / "partes.json"
            aemet_partes.run(ruta_snapshot, salida, "clave-secreta", ahora=ahora, sesion=_Sesion())
            texto = salida.read_text(encoding="utf-8")
        contenido = json.loads(texto)
        return {
            "peticiones": red["n"],
            "claves": sorted(contenido["partes"]),
            "esperadas": sorted(u["clave"] for u in UBICACIONES[: request.get("antiguas", 0)]),
            "con_clave": "clave-secreta" in texto,
            "con_firma": "Signature" in texto or "FIRMA-SECRETA" in texto,
        }

    if accion == "captura_partes_externos":
        # Spec 032 (CA-2, CA-3): la captura usa los partes traídos de GitHub.
        from app.services import aemet_forecast, db_ree
        from app.services.forecast_logic import UBICACIONES

        fixture_dir = BACKEND_DIR.parent / "src" / "pipeline" / "tests" / "fixtures"
        diaria = json.loads((fixture_dir / "prediccion_diaria.json").read_text(encoding="utf-8"))
        horaria = json.loads((fixture_dir / "prediccion_horaria.json").read_text(encoding="utf-8"))

        def partes():
            return {"diaria": json.loads(json.dumps(diaria)),
                    "horaria": json.loads(json.dumps(horaria)), "errores": []}

        real_sleep = aemet_forecast.time.sleep
        aemet_forecast.time.sleep = lambda s: None
        red = []

        def por_red(ubicacion):
            red.append(ubicacion["clave"])
            return partes()

        def capturar(db_path, externos):
            os.environ["DB_PATH"] = db_path
            db_ree.DB_PATH = db_path
            db_ree.init_db()
            red.clear()
            with db_ree._get_conn() as conn:
                resumen = aemet_forecast.capture_forecast(
                    hoy=date(2026, 11, 2), descargador=por_red, conn=conn, clave="k",
                    partes_externos=externos,
                )
                filas = conn.execute(
                    "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                ).fetchone()[0]
            return {"red": sorted(red), "filas": filas, "detalle": resumen["detalle"],
                    "errores": resumen["errores"], "estado": resumen["estado"]}

        claves = [u["clave"] for u in UBICACIONES]
        try:
            base = request["db_dir"]
            todas = capturar(f"{base}/a.db", {c: partes() for c in claves})
            solo_red = capturar(f"{base}/b.db", None)
            externos = {c: partes() for c in claves[:10]}
            externos[claves[10]] = {"diaria": {"sin": "prediccion"}, "horaria": None}
            externos["Ubicación inventada"] = partes()
            incompletos = capturar(f"{base}/c.db", externos)
        finally:
            aemet_forecast.time.sleep = real_sleep
        return {"todas": todas, "solo_red": solo_red, "incompletos": incompletos,
                "faltan": sorted(claves[10:]), "malformada": claves[10]}

    if accion == "refresh_con_partes":
        # Spec 032 (CA-4): el endpoint interno acepta partes_aemet y limita el tamaño.
        from app.api import internal

        recibido = []
        internal.forecast_cache.refresh = lambda **kw: recibido.append(kw) or {"ok": True}

        class _Peticion:
            def __init__(self, longitud):
                self.headers = {"content-length": str(longitud)}

        resultados = []
        for cuerpo, longitud in request["casos"]:
            modelo = internal.RefreshRequest.model_validate(cuerpo) if cuerpo is not None else None
            respuesta = internal.refresh_forecast(_Peticion(longitud), False, modelo)
            resultados.append(getattr(respuesta, "status_code", 200))
        return {
            "codigos": resultados,
            "partes": [kw.get("partes_aemet") for kw in recibido],
            "anteriores": [kw.get("snapshot_anterior") for kw in recibido],
        }

    if accion == "aemet_respuesta_no_200":
        # Spec 031 (D-31-1): el aviso de una respuesta no 200 dice quién responde.
        import logging
        import types
        from app.services import aemet_client, aemet_forecast

        falso = types.SimpleNamespace(monotonic=lambda: 0.0, sleep=lambda s: None)
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None
        aemet_client._fallos_seguidos = 0
        aemet_client._pausa_hasta = None
        aemet_client._403_seguidos.clear()
        aemet_client._pausa_403_hasta.clear()
        aemet_client.AEMET_API_KEY = "clave-secreta"

        class _Respuesta:
            status_code = 403
            headers = {"Server": "CloudFront", "X-Cache": "Error from cloudfront"}
            text = (
                "<HTML><HEAD>\n<TITLE>ERROR</TITLE></HEAD>\n<BODY>403 ERROR "
                "api_key=clave-secreta request blocked</BODY></HTML>"
            )

            def json(self):
                raise ValueError("no JSON")

        class _Sesion:
            def get(self, url, **kwargs):
                return _Respuesta()

        class _Captura(logging.Handler):
            def __init__(self):
                super().__init__()
                self.lineas = []

            def emit(self, record):
                self.lineas.append(record.getMessage())

        captura = _Captura()
        registro = logging.getLogger("app.services")
        registro.addHandler(captura)
        registro.setLevel(logging.INFO)
        try:
            _, error = aemet_forecast._pedir_json(
                "https://opendata.aemet.es/opendata/api/prediccion/x", "clave-secreta", _Sesion(),
            )
            lineas_prevision = list(captura.lineas)
            captura.lineas.clear()
            aemet_client.download_aemet_diario(
                "2026-12-06", session=_Sesion(), sleeper=lambda s: None, estaciones=["4452"],
            )
            lineas_observacion = list(captura.lineas)
        finally:
            registro.removeHandler(captura)
        return {
            "error": error,
            "lineas_prevision": lineas_prevision,
            "lineas_observacion": lineas_observacion,
        }

    if accion in ("aemet_xml_convertir", "aemet_xml_respaldo", "aemet_xml_captura", "aemet_xml_pausa"):
        # Spec 033: previsión de AEMET en XML como respaldo de la API.
        import types
        from pathlib import Path as _Path
        from app.services import aemet_client, aemet_forecast, aemet_xml, db_ree
        from app.services.forecast_logic import UBICACIONES, parse_daily_parte, parse_hourly_parte

        fixtures = _Path(__file__).parent / "fixtures" / "aemet_xml"
        diaria_xml = (fixtures / "localidad_16078.xml").read_bytes()
        horaria_xml = (fixtures / "localidad_h_16078.xml").read_bytes()
        reloj = {"t": 1000.0}
        falso = types.SimpleNamespace(
            monotonic=lambda: reloj["t"],
            sleep=lambda s: reloj.__setitem__("t", reloj["t"] + s),
        )
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None
        aemet_client._fallos_seguidos = 0
        aemet_client._pausa_hasta = None
        aemet_client._403_seguidos.clear()
        aemet_client._pausa_403_hasta.clear()

        class _Respuesta:
            def __init__(self, status, cuerpo=None, contenido=b""):
                self.status_code = status
                self._cuerpo = cuerpo
                self.content = contenido
                self.headers = {}
                self.text = ""

            def json(self):
                return self._cuerpo

        if accion == "aemet_xml_convertir":
            diario = aemet_xml.xml_a_parte_diario(diaria_xml)
            horario = aemet_xml.xml_a_parte_horario(horaria_xml)
            d = parse_daily_parte(diario)
            h = parse_hourly_parte(horario)
            dia13 = next(x for x in d["dias"] if x["fecha"].isoformat() == "2026-12-13")
            hora12 = next(x for x in h["dias"] if x["fecha"].isoformat() == "2026-12-12")
            errores = {}
            for nombre in ("malformado.xml", "sin_prediccion.xml"):
                contenido = (fixtures / nombre).read_bytes()

                class _Sesion:
                    def get(self, url, **kwargs):
                        return _Respuesta(200, contenido=contenido)

                parte, error = aemet_xml.descargar_parte_xml("16078", "diaria", _Sesion())
                errores[nombre] = {"parte": parte, "error": error}
            return {
                "origen": diario.get("origen"),
                "origen_horario": horario.get("origen"),
                "dias": len(d["dias"]),
                "elaborado": d["elaborado"].isoformat() if d["elaborado"] else None,
                "viento_13": dia13["viento_kmh"],
                "vientos_12": len(hora12["vientos_kmh"]),
                "rachas_12": len(hora12["rachas_kmh"]),
                "orto_12": hora12["orto"],
                "errores": errores,
            }

        if accion == "aemet_xml_pausa":
            class _Sesion:
                def get(self, url, **kwargs):
                    return _Respuesta(500)

            for _ in range(3):
                aemet_xml.descargar_parte_xml("16078", "diaria", _Sesion())
            parte, error = aemet_xml.descargar_parte_xml("16078", "diaria", _Sesion())
            return {
                "pausa_xml": aemet_client.canal_en_pausa("xml"),
                "pausa_prevision": aemet_client.aemet_en_pausa(canal="prevision"),
                "pausa_observaciones": aemet_client.aemet_en_pausa(canal="observaciones"),
                "pausa_comun": aemet_client._pausa_hasta is not None,
                "error_en_pausa": error,
            }

        parte_api = {"elaborado": "2026-12-12T08:00:00", "prediccion": {"dia": [
            {"fecha": "2026-12-12T00:00:00", "viento": [{"periodo": "00-24", "velocidad": "20"}]},
        ]}}

        if accion == "aemet_xml_respaldo":
            modo = request["modo"]
            if modo == "pausa":
                aemet_client._pausa_403_hasta["prevision"] = reloj["t"] + 10_000
            peticiones = {"api": 0, "xml": 0}
            params_datos = []

            class _Sesion:
                def get(self, url, **kwargs):
                    if "www.aemet.es/xml/" in url:
                        peticiones["xml"] += 1
                        return _Respuesta(200, contenido=horaria_xml if "municipios_h" in url else diaria_xml)
                    peticiones["api"] += 1
                    if "/opendata/api/" in url:
                        ruta = "diaria" if "/diaria/" in url else "horaria"
                        return _Respuesta(200, {"datos": f"https://datos.test/prev-{ruta}"})
                    params_datos.append(kwargs.get("params"))
                    if modo == "diaria_403" and url.endswith("prev-diaria"):
                        return _Respuesta(403)
                    return _Respuesta(200, [parte_api])

            partes = aemet_forecast.descargar_partes(UBICACIONES[0], "k", _Sesion())
            return {
                "peticiones": peticiones,
                "params_datos": params_datos,
                "origen_diaria": (partes.get("diaria") or {}).get("origen", "api"),
                "origen_horaria": (partes.get("horaria") or {}).get("origen", "api"),
                "errores": partes["errores"],
            }

        # aemet_xml_captura
        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        diario = aemet_xml.xml_a_parte_diario(diaria_xml)
        horario = aemet_xml.xml_a_parte_horario(horaria_xml)
        with db_ree._get_conn() as conn:
            resumen = aemet_forecast.capture_forecast(
                hoy=date(2026, 12, 12), conn=conn, clave="k",
                descargador=lambda u: {"diaria": diario, "horaria": horario, "errores": []},
            )
            filas = conn.execute(
                "SELECT DISTINCT fuente, elaborado FROM prediccion_diaria"
            ).fetchall()
        return {
            "estado": resumen["estado"],
            "desde_xml": resumen.get("desde_xml"),
            "desde_api": resumen.get("desde_api"),
            "detalle": resumen["detalle"],
            "filas": [list(f) for f in filas],
        }

    if accion == "aemet_corte":
        # Spec 030 (D-30-2): corte de AEMET tras fallos seguidos, con reloj falso.
        import types
        import requests as requests_lib
        from app.services import aemet_client, aemet_forecast
        from app.services.forecast_logic import UBICACIONES

        reloj = {"t": 1000.0}
        esperas_largas = []

        def dormir(segundos):
            if segundos >= 60:
                esperas_largas.append(segundos)
            reloj["t"] += segundos

        falso = types.SimpleNamespace(monotonic=lambda: reloj["t"], sleep=dormir)
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None
        aemet_client._fallos_seguidos = 0
        aemet_client._pausa_hasta = None
        aemet_client._403_seguidos.clear()
        aemet_client._pausa_403_hasta.clear()
        aemet_client.AEMET_API_KEY = "clave-de-prueba"
        respuestas = list(request["respuestas"])
        peticiones = {"n": 0}

        class _Respuesta:
            def __init__(self, status, cuerpo):
                self.status_code = status
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        class _Sesion:
            def get(self, url, **kwargs):
                if "/opendata/api/" not in url:  # paso 2: datos
                    if request.get("datos_status") and url.endswith("/prev"):
                        return _Respuesta(request["datos_status"], {})
                    if "/estacion/" in kwargs.get("_origen", "") or "diario" in url:
                        return _Respuesta(200, [{"fecha": "2026-12-06", "indicativo": "4452", "velmedia": "3,0"}])
                    return _Respuesta(200, [{"prediccion": {"dia": []}}])
                peticiones["n"] += 1
                reloj["t"] += 15 if (respuestas[0] if respuestas else "red") == "red" else 0.05
                actual = respuestas.pop(0) if len(respuestas) > 1 else (respuestas[0] if respuestas else "red")
                if actual == "red":
                    raise requests_lib.exceptions.ConnectionError("Network is unreachable")
                if actual == 429:
                    return _Respuesta(429, {})
                if isinstance(actual, int) and actual != 200:
                    return _Respuesta(actual, {})
                destino = "https://datos.test/diario" if "/estacion/" in url else "https://datos.test/prev"
                return _Respuesta(200, {"datos": destino})

        pasos = []
        for paso in request["pasos"]:
            antes, esperas_antes = peticiones["n"], len(esperas_largas)
            if paso["op"] == "diario":
                aemet_client.download_aemet_diario(
                    "2026-12-06", session=_Sesion(), sleeper=dormir, estaciones=paso["estaciones"],
                )
            elif paso["op"] == "prevision":
                for ubicacion in UBICACIONES[: paso["ubicaciones"]]:
                    aemet_forecast.descargar_partes(ubicacion, "clave-de-prueba", _Sesion())
            elif paso["op"] == "avanzar":
                reloj["t"] += paso["min"] * 60
            pasos.append({
                "peticiones": peticiones["n"] - antes,
                "esperas_60": len(esperas_largas) - esperas_antes,
                "en_pausa": any(
                    aemet_client.aemet_en_pausa(canal=canal) for canal in aemet_client.CANALES
                ),
                "pausa_prevision": aemet_client.aemet_en_pausa(canal="prevision"),
                "pausa_observaciones": aemet_client.aemet_en_pausa(canal="observaciones"),
            })
        return pasos

    if accion == "aemet_download_estaciones":
        # Spec 026 (D-26-2): descarga de AEMET con lista de estaciones opcional.
        from app.services import aemet_client

        pedidas = []

        class _Respuesta:
            def __init__(self, cuerpo):
                self.status_code = 200
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        class _Sesion:
            def get(self, url, **kwargs):
                if "/estacion/" in url:
                    estacion = url.rsplit("/", 1)[-1]
                    pedidas.append(estacion)
                    return _Respuesta({"datos": f"https://datos.test/{estacion}"})
                estacion = url.rsplit("/", 1)[-1]
                return _Respuesta([{
                    "fecha": request["fecha"], "indicativo": estacion,
                    "velmedia": "3,0", "racha": "8,0",
                }])

        aemet_client.AEMET_API_KEY = "clave-de-prueba"
        argumentos = {"session": _Sesion(), "sleeper": lambda segundos: None}
        if "estaciones" in request:
            argumentos["estaciones"] = request["estaciones"]
        filas = aemet_client.download_aemet_diario(request["fecha"], **argumentos)
        return {"pedidas": pedidas, "filas": len(filas)}

    if accion == "aemet_ritmo":
        # Spec 028 (D-28-1): intervalo mínimo entre peticiones con un reloj falso.
        from app.services import aemet_client

        aemet_client._ultima_peticion = None
        reloj = {"t": 0.0}
        esperas = []

        def dormir(segundos):
            esperas.append(round(segundos, 6))
            reloj["t"] += segundos

        for hueco in request["huecos"]:
            reloj["t"] += hueco
            aemet_client.esperar_turno(reloj=lambda: reloj["t"], dormir=dormir)
        return esperas

    if accion == "aemet_ritmo_clientes":
        # Spec 028 (CA-2): los dos clientes respetan el ritmo en cada petición.
        import types
        from app.services import aemet_client, aemet_forecast
        from app.services.forecast_logic import UBICACIONES

        reloj = {"t": 1000.0}
        instantes = []

        def dormir(segundos):
            reloj["t"] += segundos

        falso = types.SimpleNamespace(monotonic=lambda: reloj["t"], sleep=dormir)
        aemet_client.time = falso
        aemet_forecast.time = falso
        aemet_client._ultima_peticion = None

        class _Respuesta:
            status_code = 200

            def __init__(self, cuerpo):
                self._cuerpo = cuerpo

            def json(self):
                return self._cuerpo

        class _Sesion:
            def get(self, url, **kwargs):
                instantes.append(reloj["t"])
                reloj["t"] += 0.05  # latencia simulada
                if "/opendata/api/" in url:
                    return _Respuesta({"datos": "https://datos.test/x"})
                if request["cliente"] == "diario":
                    return _Respuesta([{"fecha": "2026-12-01", "indicativo": "4452", "velmedia": "3,0"}])
                return _Respuesta([{"prediccion": {"dia": []}}])

        if request["cliente"] == "diario":
            aemet_client.AEMET_API_KEY = "clave-de-prueba"
            aemet_client.download_aemet_diario(
                "2026-12-01", session=_Sesion(), sleeper=dormir, estaciones=["4452", "7228", "9434"],
            )
        else:
            for ubicacion in UBICACIONES[:2]:
                aemet_forecast.descargar_partes(ubicacion, "clave-de-prueba", _Sesion())
        huecos = [round(b - a, 6) for a, b in zip(instantes, instantes[1:])]
        return {"peticiones": len(instantes), "hueco_minimo": min(huecos)}

    if accion == "dump_seed":
        # Spec 024 (D-24-5): arranque desde el volcado versionado.
        import logging
        from app.services import db_dump, db_ree

        avisos = []

        class _Captura(logging.Handler):
            def emit(self, registro):
                avisos.append(registro.getMessage())

        logging.getLogger("app.services.db_ree").addHandler(_Captura(level=logging.WARNING))
        carpeta = Path(request["dump_dir"])
        if request.get("volcado") is not None:
            origen = sqlite3.connect(":memory:")
            db_ree.init_db(origen)
            origen.executemany("INSERT INTO generacion VALUES (?, ?, ?, ?, ?)", request["volcado"])
            carpeta.mkdir(parents=True, exist_ok=True)
            for tabla in db_dump.TABLAS:
                (carpeta / f"{tabla}.sql").write_text(
                    db_dump.dump_table(origen, tabla), encoding="utf-8", newline="\n"
                )
        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        if request.get("existente"):
            db_ree.init_db()
            with sqlite3.connect(request["db_path"]) as conn:
                conn.executemany("INSERT INTO generacion VALUES (?, ?, ?, ?, ?)", request["existente"])
        cargado = db_ree.load_seed_dump(carpeta)
        db_ree.init_db()

        def cabecera(texto):
            return [linea for linea in texto.splitlines() if linea.startswith("-- ")]

        with sqlite3.connect(request["db_path"]) as conn:
            conteos = {
                tabla: conn.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone()[0]
                for tabla in db_dump.TABLAS
            }
            generacion = [
                list(fila) for fila in conn.execute(
                    "SELECT * FROM generacion ORDER BY datetime, tecnologia LIMIT 10"
                )
            ]
            estables = cargado and all(
                cabecera(db_dump.dump_table(conn, tabla))
                == cabecera((carpeta / f"{tabla}.sql").read_text(encoding="utf-8"))
                for tabla in db_dump.TABLAS
            )
        return {
            "cargado": cargado, "conteos": conteos, "generacion": generacion,
            "cabeceras_estables": estables, "avisos": avisos,
        }

    if accion == "internal_dump":
        # Spec 024 (D-24-6): volcado de la BD por el endpoint interno.
        from fastapi import HTTPException
        from starlette.requests import Request
        from app.api import internal
        from app.services import db_ree

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        with sqlite3.connect(request["db_path"]) as conn:
            conn.executemany("INSERT OR REPLACE INTO generacion VALUES (?, ?, ?, ?, ?)", request["filas"])
        os.environ["REFRESH_TOKEN"] = request["token"]
        cabeceras = []
        if request.get("authorization"):
            cabeceras.append((b"authorization", request["authorization"].encode("utf-8")))
        peticion = Request({
            "type": "http", "method": "GET", "path": "/api/internal/dump",
            "headers": cabeceras, "client": ("203.0.113.5", 40000), "query_string": b"",
            "server": ("test", 80), "scheme": "http", "root_path": "",
        })
        try:
            internal.require_token(peticion)
        except HTTPException as error:
            return {"status": error.status_code}
        return {"status": 200, "body": internal.database_dump()}

    if accion == "historico_solar":
        # Spec 023 (D-23-5): sol y tmed observados en el histórico.
        from app.api import charts
        from app.services import db_ree

        os.environ["DB_PATH"] = request["db_path"]
        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        db_ree.save_aemet_diario(request["filas"])
        historico = charts.build_historico(request["dias"], date.fromisoformat(request["hoy"]))
        return {row["fecha"]: row["aemet"] for row in historico}

    if accion == "forecast_archive_restore":
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para restaurar previsiones")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree, forecast_db
        from app.services.forecast_cache import restore_forecast_archive

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        hoy = date.fromisoformat(request["hoy"])
        primera = restore_forecast_archive(request["snapshot"], hoy)
        segunda = restore_forecast_archive(request["snapshot"], hoy)
        with db_ree._get_conn() as conn:
            filas = forecast_db.rows_between(
                conn,
                date.fromisoformat(request["desde"]),
                date.fromisoformat(request["hasta"]),
            )
        return {"primera": primera, "segunda": segunda, "filas": filas}

    if accion == "ree_realtime_notice":
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para probar el aviso del respaldo")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree, forecast_cache, ree_client

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        hoy = date.fromisoformat(request["hoy"])
        oficiales = [
            {"datetime": f"{dia}T00:00:00Z", "tecnologia": "Eólica", "tipo": "Renovable",
             "valor_MWh": 200000.0, "porcentaje": 0.5}
            for dia in request.get("oficiales", [])
        ]
        if oficiales:
            import pandas as pd

            db_ree.save_generation_data(pd.DataFrame(oficiales))
        antes = forecast_cache.realtime_notice(hoy)
        respaldo = {date.fromisoformat(dia): 190000.0 for dia in request.get("respaldo", [])}
        if respaldo:
            db_ree.save_generation_data(ree_client._realtime_rows(respaldo))
        despues = forecast_cache.realtime_notice(hoy)
        return {
            "antes": antes,
            "despues": despues,
            "bloqueantes": forecast_cache.blocking_notices(request.get("avisos", []) + [despues]),
        }

    if accion == "forecast_provisional":
        from app.services.forecast_cache import es_provisional, puede_reutilizar

        return {
            "provisional": [es_provisional(snapshot) for snapshot in request["snapshots"]],
            "reutilizar": [
                puede_reutilizar(caso.get("cache"), caso["objetivo"], caso.get("force", False), caso.get("restauradas", 0))
                for caso in request.get("casos", [])
            ],
        }

    if accion == "forecast_archive_rows":
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para el archivo de previsiones")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree, forecast_db
        from app.services.forecast_cache import _forecast_archive_rows

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()
        forecast_db.save_forecast_rows(None, request["rows"], "aemet")
        return _forecast_archive_rows(date.fromisoformat(request["hoy"]))

    if accion in (
        "schema",
        "own_prediction_roundtrip",
        "forecast_roundtrip",
        "forecast_payload",
        "generation_update_roundtrip",
        "generation_madrid_dates",
    ):
        if not request.get("db_path"):
            raise ValueError("db_path es obligatorio para las pruebas de BD")
        os.environ["DB_PATH"] = request["db_path"]
        from app.services import db_ree

        db_ree.DB_PATH = request["db_path"]
        db_ree.init_db()

        with db_ree._get_conn() as conn:
            if accion == "schema":
                tablas = {
                    fila[0]
                    for fila in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
                columnas = {}
                for tabla in (
                    "generacion",
                    "aemet_diario",
                    "prediccion_diaria",
                    "prediccion_propia",
                ):
                    columnas[tabla] = [
                        fila[1]
                        for fila in conn.execute(f"PRAGMA table_info({tabla})")
                    ]
                return {"tablas": sorted(tablas), "columnas": columnas}

            if accion == "own_prediction_roundtrip":
                primera = request["primera"]
                misma_emision = request["misma_emision"]
                siguiente_emision = request["siguiente_emision"]
                db_ree.save_own_prediction(primera, conn=conn)
                db_ree.update_own_prediction_real(
                    primera["fecha_objetivo"], request["real_mwh"], conn=conn
                )
                db_ree.save_own_prediction(misma_emision, conn=conn)
                db_ree.save_own_prediction(siguiente_emision, conn=conn)
                conn.commit()
                return db_ree.get_own_predictions(
                    primera["fecha_objetivo"], conn=conn
                )

            if accion == "forecast_roundtrip":
                from app.services.forecast_db import save_forecast_rows

                for fuente, filas in request["capturas"]:
                    save_forecast_rows(conn, filas, fuente)
                return {
                    "aemet": conn.execute(
                        "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='aemet'"
                    ).fetchone()[0],
                    "ree": conn.execute(
                        "SELECT COUNT(*) FROM prediccion_diaria WHERE fuente='ree'"
                    ).fetchone()[0],
                }

            if accion == "forecast_payload":
                from app.services.forecast_db import save_forecast_rows
                from app.services.prediction_service import PredictionService

                for fuente, filas in request["capturas"]:
                    save_forecast_rows(conn, filas, fuente)
                service = PredictionService(clock=lambda: request["hoy"])
                return service.forecast_payload(request["hoy"])

            if accion == "generation_update_roundtrip":
                import pandas as pd

                db_ree.save_generation_data(
                    pd.DataFrame(request["initial"]), conn=conn
                )
                conn.commit()
                first = db_ree.get_generation_series(hoy=request["hoy"])
                db_ree.save_generation_data(
                    pd.DataFrame(request["update"]), conn=conn
                )
                conn.commit()
                unchanged = db_ree.get_generation_series(hoy=request["hoy"])
                db_ree.save_generation_data(
                    pd.DataFrame(request["update"]),
                    conn=conn,
                    replace_existing_dates={request["replace_date"]},
                )
                conn.commit()
                replaced = db_ree.get_generation_series(hoy=request["hoy"])
                return {
                    "initial": {key.isoformat(): value for key, value in first.items()},
                    "without_authorized_replace": {
                        key.isoformat(): value for key, value in unchanged.items()
                    },
                    "with_authorized_replace": {
                        key.isoformat(): value for key, value in replaced.items()
                    },
                }

            if accion == "generation_madrid_dates":
                import pandas as pd

                db_ree.save_generation_data(
                    pd.DataFrame(request["rows"]), conn=conn
                )
                conn.commit()
                series = db_ree.get_generation_series(hoy="2026-07-11")
                return {day.isoformat(): value for day, value in series.items()}

    if accion in ("api_unavailable", "api_refresh_unavailable", "api_cached"):
        from app.api import prediction
        from app.services.prediction_service import PredictionUnavailable

        class ServicioSimulado:
            def get_prediction(self, hoy=None):
                if accion == "api_unavailable":
                    raise PredictionUnavailable(
                        fecha=request["fecha"],
                        faltan=request.get("faltan", []),
                        avisos=request.get("avisos", []),
                    )
                return request["prediction"]

            def refresh_prediction(self, hoy=None):
                raise PredictionUnavailable(
                    fecha=request["fecha"],
                    faltan=request.get("faltan", []),
                    avisos=request.get("avisos", []),
                )

        original = prediction.prediction_service
        prediction.prediction_service = ServicioSimulado()
        try:
            if accion == "api_refresh_unavailable":
                response = prediction.refresh_prediction()
            else:
                response = prediction.get_prediction()
            if hasattr(response, "body"):
                return {
                    "status": response.status_code,
                    "body": json.loads(response.body.decode("utf-8")),
                }
            return {"status": 200, "body": response}
        finally:
            prediction.prediction_service = original

    if accion == "chart_payload":
        from app.api.charts import build_prediction_chart_payload

        return build_prediction_chart_payload(
            request["historico"],
            request["viento"],
            request["predicciones_propias"],
            request["hoy"],
            avisos=request.get("avisos", []),
        )

    if accion == "model_comparison":
        os.environ["METRICS_PATH"] = request["metrics_path"]
        from app.api.charts import get_model_comparison

        return get_model_comparison()

    raise ValueError(f"acción de prueba desconocida: {accion}")


def main():
    try:
        request = json.load(sys.stdin)
        resultado = _ejecutar(request)
        sys.stdout.write(json.dumps(_serializar(resultado), ensure_ascii=True))
    except Exception as error:
        sys.stderr.write(f"{type(error).__name__}: {error}\n")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
