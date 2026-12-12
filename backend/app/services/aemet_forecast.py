"""Captura diaria del parte de AEMET (spec 003, RF-1, RF-3, RF-6, RF-13).

Descarga el parte diario y el horario de cada ubicación del catálogo, los
fusiona con `forecast_logic` y los guarda en el archivo propio. Un fallo de una
ubicación no detiene al resto (CA-3.3) y nunca se rellena con otra ubicación,
con la observación ni con una interpolación (CA-6.5).

El parte se pide con la API de dos pasos de AEMET (meta-URL → datos), con pausa
entre peticiones y un reintento ante el límite de peticiones (RNF-7).
"""

import logging
import os
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from . import forecast_db
from .aemet_client import (
    aemet_en_pausa, canal_en_pausa, describir_respuesta, esperar_turno,
    registrar_estado_aemet, registrar_fallo_aemet,
)
from .aemet_xml import CANAL_XML, descargar_parte_xml
from .forecast_logic import (
    HORIZONTE_DIAS,
    UBICACIONES,
    capture_targets,
    forecast_rows,
    parse_daily_parte,
    parse_hourly_parte,
)
from .redaction import redact_secrets

logger = logging.getLogger(__name__)

AEMET_BASE_URL = "https://opendata.aemet.es/opendata/api"
RUTAS = ("diaria", "horaria")

ESPERA_ENTRE_PETICIONES = 0.6   # segundos; AEMET limita el ritmo de peticiones
ESPERA_TRAS_LIMITE = 60         # CA-1.5 / RNF-7: un 429 se reintenta, no se pierde
ESPERA_TRAS_ERROR = 3
INTENTOS = 2
TIEMPO_ESPERA = 20
MADRID = ZoneInfo("Europe/Madrid")

# Spec 031 (D-31-2): una ubicación capturada hace menos de esto no se vuelve a
# pedir. AEMET elabora a horas variables y recapturar en cada ejecución
# multiplicaba las peticiones (y los 429 y 403).
INTERVALO_CAPTURA_H = 6


# ─────────────────────────────────────────────
# Descarga
# ─────────────────────────────────────────────

def _pedir_json(url: str, clave: str, sesion=requests, reinicia: bool = True,
                con_clave: bool = True):
    """Petición JSON con reintento en timeout y en el límite de peticiones.

    Devuelve (json, error). Nunca lanza: el fallo de una ubicación es una
    incidencia que se registra, no una excepción que tumba la captura.
    Con `reinicia=False` (la meta-URL) un 200 no reinicia el contador de fallos:
    el 403 de AEMET llega en el segundo paso y, si el primero lo reiniciara,
    la pausa no se abriría nunca (spec 031).
    Con `con_clave=False` (la URL de datos) no se añade `api_key`: desde el
    10/12/2026 esa URL va firmada por CloudFront y un parámetro de más invalida
    la firma (403 AccessDenied). Las observaciones nunca lo añadieron.
    """
    for intento in range(INTENTOS):
        # Spec 030: con AEMET en pausa no se toca la red.
        if aemet_en_pausa(canal="prevision"):
            return None, "AEMET en pausa tras fallos seguidos"
        try:
            esperar_turno()  # spec 028: ritmo común para no provocar el 429
            params = {"api_key": clave} if con_clave else None
            respuesta = sesion.get(url, params=params, timeout=TIEMPO_ESPERA)
        except requests.exceptions.Timeout:
            if not registrar_fallo_aemet() and intento + 1 < INTENTOS:
                logger.warning(f"AEMET timeout — reintentando en {ESPERA_TRAS_ERROR}s")
                time.sleep(ESPERA_TRAS_ERROR)
                continue
            return None, "timeout"
        except requests.exceptions.RequestException as error:
            registrar_fallo_aemet()
            return None, f"red: {redact_secrets(error, clave)}"

        if respuesta.status_code == 429:
            # El 429 que abre la pausa, o el del último intento, no espera.
            if registrar_fallo_aemet() or intento + 1 >= INTENTOS:
                break
            logger.warning(f"AEMET límite de peticiones (429) — esperando {ESPERA_TRAS_LIMITE}s")
            time.sleep(ESPERA_TRAS_LIMITE)
            continue

        if reinicia or respuesta.status_code != 200:
            registrar_estado_aemet(respuesta.status_code, canal="prevision")

        if respuesta.status_code != 200:
            # Sin la consulta: en el segundo paso lleva la firma temporal.
            logger.warning(
                "AEMET %s: %s",
                url.split("/opendata/")[-1].split("?")[0],
                describir_respuesta(respuesta, clave),
            )
            return None, f"HTTP {respuesta.status_code}"

        try:
            return respuesta.json(), None
        except ValueError:
            return None, "respuesta no es JSON"

    return None, "límite de peticiones persistente"


def descargar_parte(municipio: str, ruta: str, clave: str, sesion=requests):
    """Dos pasos de AEMET: la meta-URL y luego el parte. Devuelve (parte, error)."""
    url = f"{AEMET_BASE_URL}/prediccion/especifica/municipio/{ruta}/{municipio}"
    meta, error = _pedir_json(url, clave, sesion, reinicia=False)
    if meta is None:
        return None, error

    datos_url = meta.get("datos")
    if not datos_url:
        return None, meta.get("descripcion") or "sin URL de datos"

    time.sleep(ESPERA_ENTRE_PETICIONES)
    contenido, error = _pedir_json(datos_url, clave, sesion, con_clave=False)
    if contenido is None:
        return None, error

    if isinstance(contenido, list):
        if not contenido:
            return None, "parte vacío"
        contenido = contenido[0]

    if not isinstance(contenido, dict) or not contenido.get("prediccion"):
        return None, "parte sin previsión"
    return contenido, None


def descargar_partes(ubicacion: dict, clave: str, sesion=requests,
                     respaldo_xml: bool = True) -> dict:
    """Los dos partes de una ubicación. Los errores se devuelven, no se lanzan.

    Spec 033 (D-33-1): si la API no trae un parte, se pide el XML público de
    AEMET para ese parte. Con la previsión en pausa no se toca la API.
    """
    partes = {"diaria": None, "horaria": None, "errores": []}
    for ruta in RUTAS:
        parte, error = descargar_parte(ubicacion["municipio"], ruta, clave, sesion)
        if parte is None:
            error = redact_secrets(error, clave)
            logger.warning(f"AEMET [{ubicacion['clave']}] {ruta}: {error}")
            if respaldo_xml:
                parte, error_xml = descargar_parte_xml(ubicacion["municipio"], ruta, sesion)
                if parte is None:
                    logger.warning(f"AEMET [{ubicacion['clave']}] {ruta} XML: {error_xml}")
                    error = f"{error}; XML: {error_xml}"
                else:
                    logger.info(f"AEMET [{ubicacion['clave']}] {ruta}: tomada del XML")
        if parte is None:
            partes["errores"].append(f"{ruta}: {error}")
        else:
            partes[ruta] = parte
        time.sleep(ESPERA_ENTRE_PETICIONES)
    return partes


def sin_fuente_de_prevision() -> bool:
    """True si la API de previsión y el XML están en pausa (specs 031 y 033)."""
    return aemet_en_pausa(canal="prevision") and canal_en_pausa(CANAL_XML)


# ─────────────────────────────────────────────
# Captura
# ─────────────────────────────────────────────

def locations_due(ultimas_capturas: dict, ubicaciones, ahora: datetime,
                  intervalo_h: float = INTERVALO_CAPTURA_H) -> list:
    """Ubicaciones sin captura o con la última hace `intervalo_h` horas o más."""
    limite = timedelta(hours=intervalo_h)
    return [
        ubicacion for ubicacion in ubicaciones
        if ultimas_capturas.get(ubicacion["clave"]) is None
        or ahora - ultimas_capturas[ubicacion["clave"]] >= limite
    ]


def external_parts(partes_externos) -> tuple[dict, list]:
    """Partes válidos traídos de GitHub por clave, y los errores de los demás (spec 032).

    Válido es un `diaria` que sea un dict con `prediccion`; solo se aceptan claves
    del catálogo. Lo que no cumple se registra como error de su ubicación.
    """
    claves = {ubicacion["clave"] for ubicacion in UBICACIONES}
    validos, errores = {}, []
    for clave_ubicacion, partes in (partes_externos or {}).items():
        if clave_ubicacion not in claves:
            logger.warning("Partes de GitHub de una ubicación desconocida: %s", clave_ubicacion)
            continue
        diario = partes.get("diaria") if isinstance(partes, dict) else None
        if isinstance(diario, dict) and diario.get("prediccion"):
            horario = partes.get("horaria")
            validos[clave_ubicacion] = {
                "diaria": diario,
                "horaria": horario if isinstance(horario, dict) and horario.get("prediccion") else None,
                "errores": [],
            }
        else:
            errores.append(f"{clave_ubicacion}: parte de GitHub no válido")
    return validos, errores


def capture_forecast(hoy: date | None = None, descargador=None, conn=None,
                     clave: str | None = None,
                     intervalo_h: float = INTERVALO_CAPTURA_H,
                     partes_externos: dict | None = None) -> dict:
    """Captura completa y resumen de la ejecución (CA-13.1, CA-13.2).

    `descargador` permite sustituir la red en las pruebas; recibe la ubicación y
    devuelve `{"diaria", "horaria", "errores"}`. Solo se piden las ubicaciones
    que no se han capturado en las últimas `intervalo_h` horas (spec 031).
    `partes_externos` son los partes descargados en GitHub Actions (spec 032):
    se usan sin tocar la red y solo se pide a AEMET lo que falte.
    """
    ahora = datetime.now(MADRID)
    hoy = hoy or ahora.date()
    clave = clave if clave is not None else os.environ.get("AEMET_API_KEY", "")
    descargador = descargador or (lambda ubicacion: descargar_partes(ubicacion, clave))
    if not clave:
        logger.warning(
            "AEMET_API_KEY no configurada — la captura fallará en todas las ubicaciones"
        )

    forecast_db.ensure_schema(conn)
    capturado_en = ahora

    # Solo se archivan los días del horizonte que el mapa va a consultar. El
    # filtro usa la ventana completa, no la de pendientes: una elaboración nueva
    # de un día ya cubierto también debe guardarse (CA-4.2).
    ventana = set(capture_targets(hoy, set(), horizonte=HORIZONTE_DIAS))
    a_pedir = set(capture_targets(
        hoy, forecast_db.archived_days(conn), horizonte=HORIZONTE_DIAS,
    ))

    externos, errores = external_parts(partes_externos)
    ultimas = forecast_db.last_capture_by_location(conn) if intervalo_h > 0 else {}
    pendientes = {
        ubicacion["clave"] for ubicacion in locations_due(ultimas, UBICACIONES, ahora, intervalo_h)
    }
    # Una elaboración traída de GitHub se guarda aunque la ubicación esté al día.
    a_capturar = [
        ubicacion for ubicacion in UBICACIONES
        if ubicacion["clave"] in pendientes or ubicacion["clave"] in externos
    ]

    guardadas = 0
    ubicaciones_ok = 0
    obtenidos = set()
    elaboraciones = set()
    sin_pedir_por_pausa = 0
    pausa_tras = None
    primera_omitida = None
    anterior = None
    desde_github = 0
    desde_render = 0
    desde_xml = 0

    for ubicacion in a_capturar:
        externo = externos.get(ubicacion["clave"])
        if externo is not None:
            partes = externo
            desde_github += 1
        else:
            # Spec 031 (D-31-8): con la previsión en pausa no se pide nada más;
            # solo se siguen usando los partes que llegaron de GitHub. Spec 033:
            # mientras el XML responda, la pausa de la API no corta la captura.
            if sin_fuente_de_prevision():
                if primera_omitida is None:
                    primera_omitida = ubicacion["clave"]
                    pausa_tras = anterior
                sin_pedir_por_pausa += 1
                continue
            anterior = ubicacion["clave"]
            desde_render += 1
            try:
                partes = descargador(ubicacion) or {}
            except Exception as error:  # una ubicación no puede tumbar la captura
                error = redact_secrets(error, clave)
                errores.append(f"{ubicacion['clave']}: {error}")
                logger.error(f"Captura [{ubicacion['clave']}]: {error}")
                continue

        for error in partes.get("errores") or []:
            errores.append(f"{ubicacion['clave']} {redact_secrets(error, clave)}")

        diario = partes.get("diaria")
        if not diario:
            continue

        horario = partes.get("horaria")
        filas = forecast_rows(
            parse_daily_parte(diario),
            parse_hourly_parte(horario) if horario else None,
            ubicacion["clave"],
            ubicacion["uso"],
            ubicacion["lat"],
            capturado_en,
        )
        filas = [fila for fila in filas if fila["objetivo"] in ventana]

        # Se guardan los dos partes: sin ellos el indicador no se puede recalcular.
        partes_originales = {"diaria": diario, "horaria": horario}
        guardadas += forecast_db.save_forecast(conn, filas, partes_originales)
        ubicaciones_ok += 1
        obtenidos.update(fila["objetivo"] for fila in filas)
        elaboraciones.add(str(diario.get("elaborado") or "sin elaboración"))
        if diario.get("origen") == "xml":
            desde_xml += 1

    if sin_pedir_por_pausa:
        logger.warning(
            "AEMET en pausa: se omiten %d ubicaciones desde %s",
            sin_pedir_por_pausa, primera_omitida,
        )

    # Días del horizonte inmediato que la fuente no ha servido (CA-1.2, CE-6).
    pendientes_de_hoy = sorted(
        dia for dia in a_pedir
        if hoy <= dia <= hoy + timedelta(days=HORIZONTE_DIAS - 1) and dia not in obtenidos
    )

    archivados = forecast_db.archived_days(conn)
    desde = forecast_db.first_capture_day(conn) or hoy
    esperados = forecast_db.expected_days(hoy, desde, horizonte=HORIZONTE_DIAS)
    cobertura = forecast_db.capture_summary(hoy, archivados, esperados)

    estado = _estado(ubicaciones_ok, len(a_capturar))
    resumen = {
        "ejecutada_en": capturado_en,
        "hoy": hoy,
        "ubicaciones_ok": ubicaciones_ok,
        "ubicaciones_error": len(a_capturar) - ubicaciones_ok,
        "ubicaciones_pedidas": len(a_capturar),
        "ubicaciones_omitidas": len(UBICACIONES) - len(a_capturar),
        "sin_pedir_por_pausa": sin_pedir_por_pausa,
        "pausa_tras": pausa_tras,
        "con_partes_externos": partes_externos is not None,
        "desde_github": desde_github,
        "desde_render": desde_render,
        "desde_api": ubicaciones_ok - desde_xml,
        "desde_xml": desde_xml,
        "filas_guardadas": guardadas,
        "horizonte_dias": len({dia for dia in obtenidos if dia >= hoy}),
        "dias_sin_capturar": pendientes_de_hoy,
        "dias_pendientes": cobertura["dias_pendientes"],
        "desde_pendiente": cobertura["desde_pendiente"],
        "errores": errores,
        "elaboraciones": sorted(elaboraciones),
        "estado": estado,
    }
    resumen["detalle"] = _detalle(resumen)

    forecast_db.register_capture(
        conn,
        ejecutada_en=capturado_en,
        ubicaciones_ok=ubicaciones_ok,
        ubicaciones_error=resumen["ubicaciones_error"],
        filas_guardadas=guardadas,
        estado=estado,
        detalle=resumen["detalle"],
        dias_pendientes=resumen["dias_pendientes"],
        desde_pendiente=resumen["desde_pendiente"],
    )

    nivel = logging.ERROR if estado == "fallo" else logging.INFO
    logger.log(nivel, f"Captura AEMET: {resumen['detalle']}")
    return resumen


def _estado(ubicaciones_ok: int, total: int) -> str:
    if total == 0:
        return "ok"  # spec 031: todas al día, no había nada que pedir
    if ubicaciones_ok == 0:
        return "fallo"
    return "ok" if ubicaciones_ok == total else "parcial"


def _detalle(resumen: dict) -> str:
    partes = []
    if resumen.get("sin_pedir_por_pausa"):
        tras = f" tras {resumen['pausa_tras']}" if resumen.get("pausa_tras") else ""
        partes.append(
            f"pausa{tras}: {resumen['sin_pedir_por_pausa']} ubicaciones sin pedir"
        )
    if resumen.get("con_partes_externos"):
        partes.append(
            f"{resumen['desde_github']} desde GitHub, {resumen['desde_render']} desde Render"
        )
    if resumen.get("desde_xml"):
        partes.append(f"{resumen['desde_api']} de la API, {resumen['desde_xml']} del XML")
    if resumen.get("ubicaciones_omitidas"):
        partes.append(
            f"{resumen['ubicaciones_omitidas']} ubicaciones al día, "
            f"{resumen['ubicaciones_pedidas']} pedidas"
        )
    partes += [
        f"{resumen['ubicaciones_ok']} ubicaciones capturadas",
        f"{resumen['filas_guardadas']} filas guardadas",
    ]
    if resumen["horizonte_dias"]:
        partes.append(f"horizonte de {resumen['horizonte_dias']} días")
    if resumen["dias_pendientes"]:
        desde = resumen["desde_pendiente"]
        partes.append(
            f"{resumen['dias_pendientes']} días pendientes"
            + (f" desde {desde.isoformat()}" if desde else "")
        )
    if resumen.get("elaboraciones"):
        partes.append("elaboración " + ", ".join(resumen["elaboraciones"]))
    if resumen["errores"]:
        partes.append(f"{len(resumen['errores'])} errores: " + "; ".join(resumen["errores"][:5]))
    return " · ".join(partes)
