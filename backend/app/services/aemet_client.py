import requests
import logging
from typing import Optional, List, Dict
from datetime import date, datetime, timedelta
import os
import threading
import time
import numpy as np

from .redaction import redact_secrets

logger = logging.getLogger(__name__)

AEMET_API_KEY = os.environ.get("AEMET_API_KEY", "")
AEMET_BASE_URL = "https://opendata.aemet.es/opendata/api"

HEADERS = {"Accept": "application/json"}

ESTACIONES_EOLICAS = [
    "4589X",  # ALOSNO, THARSIS (Huelva)
    "8175",   # ALBACETE BASE AÉREA
    "3013",   # MOLINA DE ARAGÓN (Guadalajara)
    "6001",   # TARIFA (Cádiz)
    "9299X",  # TARAZONA (Zaragoza)
    "9031C",  # BRIVIESCA (Burgos)
]
ESTACIONES_SOLARES = ["3469A", "4452", "7228", "5783", "9434"]
ESTACIONES_OBSERVACION = list(dict.fromkeys(ESTACIONES_EOLICAS + ESTACIONES_SOLARES))


# Spec 028: AEMET corta con 429 por encima de unas 40-50 peticiones por minuto.
INTERVALO_AEMET = 1.5   # segundos mínimos entre el inicio de dos peticiones
_ultima_peticion = None
_cerrojo_ritmo = threading.Lock()


def esperar_turno(reloj=None, dormir=None) -> None:
    """Espera lo necesario para no pedir a AEMET más rápido que INTERVALO_AEMET.

    Común a todos los clientes de AEMET del proceso (previsión, observaciones y
    backfill, que va en otro hilo).
    """
    global _ultima_peticion
    reloj = reloj or time.monotonic
    dormir = dormir or time.sleep
    with _cerrojo_ritmo:
        ahora = reloj()
        if _ultima_peticion is not None:
            espera = _ultima_peticion + INTERVALO_AEMET - ahora
            if espera > 0:
                dormir(espera)
                ahora += espera
        _ultima_peticion = ahora


# Spec 030: si AEMET falla varias veces seguidas (red o 429), se deja de pedir un
# rato. Sin esto, un corte de red costaba ~15 s por petición y el refresco
# superaba los 15 minutos que Render mantiene viva la instancia.
FALLOS_PARA_CORTE = 3
PAUSA_CORTE_MIN = 30
_fallos_seguidos = 0
_pausa_hasta = None


# Spec 031 (D-31-7): el 403 abre una pausa solo para su canal. La previsión
# recibe 403 de CloudFront mientras las observaciones responden con normalidad;
# la red y el 429 siguen abriendo la pausa común.
CANALES = ("prevision", "observaciones")
_403_seguidos = {}
_pausa_403_hasta = {}


def aemet_en_pausa(reloj=None, canal: str | None = None) -> bool:
    """True mientras dure la pausa común o, con `canal`, la de ese canal."""
    reloj = reloj or time.monotonic
    with _cerrojo_ritmo:
        ahora = reloj()
        if _pausa_hasta is not None and ahora < _pausa_hasta:
            return True
        hasta = _pausa_403_hasta.get(canal)
        return hasta is not None and ahora < hasta


def registrar_fallo_aemet(reloj=None) -> bool:
    """Cuenta un fallo (red o 429). Devuelve True si con él se abre la pausa."""
    global _fallos_seguidos, _pausa_hasta
    reloj = reloj or time.monotonic
    with _cerrojo_ritmo:
        _fallos_seguidos += 1
        if _fallos_seguidos < FALLOS_PARA_CORTE:
            return False
        _pausa_hasta = reloj() + PAUSA_CORTE_MIN * 60
        logger.warning(
            "AEMET en pausa %d min tras %d fallos seguidos", PAUSA_CORTE_MIN, _fallos_seguidos
        )
        _fallos_seguidos = 0
        return True


def registrar_respuesta_aemet(canal: str | None = None) -> None:
    """Una respuesta que no es 429 ni 403 reinicia el contador común y el del canal."""
    global _fallos_seguidos
    with _cerrojo_ritmo:
        _fallos_seguidos = 0
        _403_seguidos.pop(canal, None)


def _registrar_403(canal: str, reloj=None, motivo: str = "respuestas 403") -> bool:
    """Cuenta un 403 del canal. Devuelve True si con él se abre su pausa."""
    reloj = reloj or time.monotonic
    with _cerrojo_ritmo:
        _403_seguidos[canal] = _403_seguidos.get(canal, 0) + 1
        if _403_seguidos[canal] < FALLOS_PARA_CORTE:
            return False
        _pausa_403_hasta[canal] = reloj() + PAUSA_CORTE_MIN * 60
        logger.warning(
            "AEMET %s en pausa %d min tras %d %s seguidas",
            canal, PAUSA_CORTE_MIN, _403_seguidos[canal], motivo,
        )
        _403_seguidos[canal] = 0
        return True


# Spec 033 (D-33-5): el XML público de www.aemet.es es otro servidor. Sus fallos
# (red, 403, 429, 5xx) solo pausan su canal, y la pausa común de la API no le afecta.
def canal_en_pausa(canal: str, reloj=None) -> bool:
    """True mientras dure la pausa propia del canal, sin mirar la común."""
    reloj = reloj or time.monotonic
    with _cerrojo_ritmo:
        hasta = _pausa_403_hasta.get(canal)
        return hasta is not None and reloj() < hasta


def registrar_fallo_canal(canal: str, reloj=None) -> bool:
    """Cuenta un fallo del canal. Devuelve True si con él se abre su pausa."""
    return _registrar_403(canal, reloj, motivo="respuestas fallidas")


def registrar_exito_canal(canal: str) -> None:
    """Una respuesta válida reinicia solo el contador del canal."""
    with _cerrojo_ritmo:
        _403_seguidos.pop(canal, None)


# Spec 031 (D-31-4): el 403 que AEMET devuelve a una IP bloqueada cuenta como
# fallo; repetir la petición no lo arregla. Abre la pausa de su canal (D-31-7).
CODIGOS_DE_FALLO = (403,)


def registrar_estado_aemet(codigo: int, canal: str = "observaciones") -> bool:
    """Cuenta una respuesta HTTP que no es 429. Devuelve True si abre la pausa."""
    if codigo in CODIGOS_DE_FALLO:
        return _registrar_403(canal)
    registrar_respuesta_aemet(canal)
    return False


def describir_respuesta(respuesta, *secretos) -> str:
    """Código, servidor, caché y comienzo del cuerpo de una respuesta, en una línea.

    Spec 031 (D-31-1): distingue un bloqueo de CloudFront de un error de AEMET.
    """
    cabeceras = getattr(respuesta, "headers", None) or {}
    try:
        cuerpo = getattr(respuesta, "text", "") or ""
    except Exception:
        cuerpo = ""
    cuerpo = " ".join(str(cuerpo).split())[:200]
    texto = (
        f"HTTP {respuesta.status_code} (server={cabeceras.get('Server') or '?'}, "
        f"x-cache={cabeceras.get('X-Cache') or '?'})"
    )
    if cuerpo:
        texto += f": {cuerpo}"
    return redact_secrets(texto, *secretos)


def _parse_aemet_float(valor):
    """Convierte un campo diario; conserva cero y trata Ip/Acum como ausente."""
    if valor is None:
        return None
    texto = str(valor).strip()
    if not texto or texto in ("Ip", "Acum"):
        return None
    try:
        numero = float(texto.replace(",", "."))
    except ValueError:
        return None
    return numero if np.isfinite(numero) else None


def parse_daily_record(record: dict) -> dict:
    """Normaliza una observación al esquema completo de `aemet_diario`."""
    return {
        "fecha": record.get("fecha"),
        "indicativo": record.get("indicativo"),
        "nombre": record.get("nombre"),
        "provincia": record.get("provincia"),
        "tmed": _parse_aemet_float(record.get("tmed")),
        "tmin": _parse_aemet_float(record.get("tmin")),
        "tmax": _parse_aemet_float(record.get("tmax")),
        "velmedia": _parse_aemet_float(record.get("velmedia")),
        "racha": _parse_aemet_float(record.get("racha")),
        "prec": _parse_aemet_float(record.get("prec")),
        "sol": _parse_aemet_float(record.get("sol")),
    }

# Códigos INE de municipios próximos a los parques eólicos (igual que en api.ipynb)
MUNICIPIOS_EOLICOS = {
    "Gecama (Cuenca)":       "16078",
    "Maranchón (Guadalaj.)": "19169",
    "Borja (Zaragoza)":      "50053",
    "Tarifa (Cádiz)":        "11033",
    "Briviesca (Burgos)":    "09059",
    "La Muela (Zaragoza)":   "50157",
    "El Andévalo (Huelva)":  "21041",
}


def get_daily_forecast(municipio_id: str, nombre: str) -> Optional[Dict]:
    """
    Consulta la predicción diaria de un municipio AEMET.
    Devuelve (velmedia_ms, racha_ms) para mañana en m/s, o None si falla.
    """
    if not AEMET_API_KEY:
        logger.warning("AEMET_API_KEY no configurada")
        return None

    manana = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    url = f"{AEMET_BASE_URL}/prediccion/especifica/municipio/diaria/{municipio_id}"

    try:
        r1 = requests.get(url, params={"api_key": AEMET_API_KEY}, headers=HEADERS, timeout=15)
        if r1.status_code != 200:
            logger.warning(f"AEMET [{nombre}] HTTP {r1.status_code}")
            return None

        data_url = r1.json().get("datos")
        if not data_url:
            return None

        time.sleep(0.5)
        r2 = requests.get(data_url, headers=HEADERS, timeout=15)
        if r2.status_code != 200:
            return None

        pred = r2.json()
        if not isinstance(pred, list) or not pred:
            return None

        dias = pred[0].get("prediccion", {}).get("dia", [])
        for dia in dias:
            if str(dia.get("fecha", "")).startswith(manana):
                vientos = dia.get("viento", [])
                rachas  = dia.get("rachaMax", [])

                velocidades = [
                    float(v["velocidad"]) for v in vientos
                    if v.get("velocidad") not in (None, "")
                ]
                rachas_val = [
                    float(r["value"]) for r in rachas
                    if r.get("value") not in (None, "")
                ]

                vel_media = float(np.mean(velocidades)) if velocidades else None
                racha_max = float(np.max(rachas_val))   if rachas_val  else None

                if vel_media is None:
                    return None

                # AEMET devuelve km/h → convertir a m/s (igual que en el notebook)
                return {
                    "velmedia": round(vel_media / 3.6, 3),
                    "racha":    round(racha_max / 3.6, 3) if racha_max else 0.0,
                }

        logger.debug(f"No se encontró predicción para mañana en municipio {municipio_id}")
        return None

    except Exception as e:
        logger.error(
            "Error consultando AEMET [%s]: %s",
            nombre,
            redact_secrets(e, AEMET_API_KEY),
        )
        return None


def get_aggregated_forecast() -> Optional[Dict]:
    """
    Consulta todos los municipios eólicos y devuelve la media de velmedia y racha.
    """
    if not AEMET_API_KEY:
        logger.warning("AEMET_API_KEY no configurada — forecast no disponible")
        return None

    resultados = []
    for nombre, mun_id in MUNICIPIOS_EOLICOS.items():
        forecast = get_daily_forecast(mun_id, nombre)
        if forecast:
            resultados.append(forecast)
            logger.info(f"  ✅ {nombre}: velmedia={forecast['velmedia']} m/s, racha={forecast['racha']} m/s")
        else:
            logger.warning(f"  ⚠️  Sin datos para {nombre} ({mun_id})")
        time.sleep(0.5)

    if not resultados:
        logger.error("No se obtuvieron datos de ninguna estación eólica")
        return None

    velmedia_media = float(np.mean([r["velmedia"] for r in resultados]))
    racha_media    = float(np.mean([r["racha"]    for r in resultados]))

    return {
        "fecha":    (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d"),
        "velmedia": round(velmedia_media, 3),
        "racha":    round(racha_media, 3),
        "estaciones": {str(i): r for i, r in enumerate(resultados)},
    }


def _descargar_estacion(station_id: str, desde: str, hasta: str, session, sleeper) -> list:
    """Valores diarios de una estación entre `desde` y `hasta` (dos pasos de AEMET).

    Común a la descarga de un día y a la de un rango (spec 034). Nunca lanza:
    los fallos se registran y devuelven lo que haya.
    """
    etiqueta = desde if desde == hasta else f"{desde}→{hasta}"
    resultados = []
    url = (
        f"{AEMET_BASE_URL}/valores/climatologicos/diarios/datos"
        f"/fechaini/{desde}T00:00:00UTC"
        f"/fechafin/{hasta}T23:59:59UTC"
        f"/estacion/{station_id}"
    )

    # Paso 1: obtener URL de datos (con un reintento en timeout)
    r1 = None
    for attempt in range(2):
        try:
            esperar_turno(dormir=sleeper)
            r1 = session.get(url, params={"api_key": AEMET_API_KEY},
                             headers=HEADERS, timeout=15)
            break
        except requests.exceptions.Timeout:
            if registrar_fallo_aemet() or attempt == 1:
                logger.error(f"AEMET timeout definitivo [{station_id}]")
                break
            logger.warning(f"AEMET timeout [{station_id}] — reintentando en 3s")
            sleeper(3)
        except requests.exceptions.RequestException as e:
            registrar_fallo_aemet()
            logger.error(
                "AEMET error de red [%s]: %s",
                station_id,
                redact_secrets(e, AEMET_API_KEY),
            )
            break

    if r1 is None:
        sleeper(0.5)
        return resultados

    if r1.status_code == 429:
        if registrar_fallo_aemet():
            return resultados
        logger.warning("AEMET rate limit (429) — esperando 60s")
        sleeper(60)
        try:
            esperar_turno(dormir=sleeper)
            r1 = session.get(url, params={"api_key": AEMET_API_KEY},
                             headers=HEADERS, timeout=15)
        except Exception as e:
            registrar_fallo_aemet()
            logger.error(
                "AEMET fallo tras rate limit [%s]: %s",
                station_id,
                redact_secrets(e, AEMET_API_KEY),
            )
            sleeper(0.5)
            return resultados
        if r1.status_code == 429:
            registrar_fallo_aemet()
            logger.warning(f"AEMET [{station_id}] sigue en 429 tras la espera")
            sleeper(0.5)
            return resultados

    registrar_estado_aemet(r1.status_code)

    if r1.status_code != 200:
        logger.warning(
            "AEMET [%s] paso 1 %s", station_id, describir_respuesta(r1, AEMET_API_KEY)
        )
        sleeper(0.5)
        return resultados

    try:
        datos_url = r1.json().get("datos")
    except Exception as e:
        logger.error(
            "AEMET [%s] JSON inválido paso 1: %s",
            station_id,
            redact_secrets(e, AEMET_API_KEY),
        )
        sleeper(0.5)
        return resultados

    if not datos_url:
        logger.warning(f"AEMET [{station_id}] sin URL de datos para {etiqueta}")
        sleeper(0.5)
        return resultados

    # Paso 2: descargar registros
    sleeper(0.5)
    try:
        esperar_turno(dormir=sleeper)
        r2 = session.get(datos_url, headers=HEADERS, timeout=15)
    except requests.exceptions.RequestException as e:
        registrar_fallo_aemet()
        logger.error(
            "AEMET [%s] error descargando datos: %s",
            station_id,
            redact_secrets(e, AEMET_API_KEY),
        )
        sleeper(0.5)
        return resultados

    if r2.status_code != 200:
        logger.warning(
            "AEMET [%s] paso 2 %s", station_id, describir_respuesta(r2, AEMET_API_KEY)
        )
        sleeper(0.5)
        return resultados

    try:
        registros = r2.json()
    except Exception as e:
        logger.error(
            "AEMET [%s] JSON inválido paso 2: %s",
            station_id,
            redact_secrets(e, AEMET_API_KEY),
        )
        sleeper(0.5)
        return resultados

    if not isinstance(registros, list) or not registros:
        logger.warning(f"AEMET [{station_id}] sin registros para {etiqueta}")
        sleeper(0.5)
        return resultados

    for rec in registros:
        fila = parse_daily_record(rec)
        fila["fecha"] = fila["fecha"] or (desde if desde == hasta else None)
        fila["indicativo"] = fila["indicativo"] or station_id
        if any(
            fila.get(campo) is not None
            for campo in ("tmed", "sol", "velmedia", "racha")
        ):
            resultados.append(fila)

    sleeper(0.5)
    return resultados


def download_aemet_diario(fecha: str, session=requests, sleeper=time.sleep,
                          estaciones=None) -> list:
    """
    Descarga observaciones de las seis estaciones eólicas y cinco solares.
    Usa la API histórica de AEMET (dos pasos: meta-URL → datos).
    Con `estaciones`, solo pide esas (spec 026: el backfill pide las que faltan).
    """
    estaciones = list(ESTACIONES_OBSERVACION if estaciones is None else estaciones)
    if not AEMET_API_KEY:
        logger.warning("AEMET_API_KEY no configurada — omitiendo descarga histórica")
        return []

    resultados = []
    for station_id in estaciones:
        if aemet_en_pausa(canal="observaciones"):
            logger.warning("AEMET en pausa: se omiten %s y las estaciones siguientes", station_id)
            break
        resultados += _descargar_estacion(station_id, fecha, fecha, session, sleeper)

    logger.info(
        f"download_aemet_diario({fecha}): {len(resultados)} registros "
        f"de {len(estaciones)} estaciones"
    )
    return resultados


# Spec 034: AEMET devuelve un rango de días en una sola petición. Se parte en
# tramos de 31 días como mucho (probado con 33 el 13/12/2026; el límite no está
# documentado con claridad).
MAX_DIAS_RANGO = 31


def download_aemet_rango(estacion: str, desde: str, hasta: str, session=requests,
                         sleeper=time.sleep) -> list:
    """Valores diarios de una estación en un rango de fechas ISO, por tramos."""
    if not AEMET_API_KEY:
        logger.warning("AEMET_API_KEY no configurada — omitiendo descarga histórica")
        return []
    inicio, final = date.fromisoformat(desde), date.fromisoformat(hasta)
    resultados = []
    while inicio <= final:
        if aemet_en_pausa(canal="observaciones"):
            logger.warning("AEMET en pausa: se omite el rango de %s desde %s", estacion, inicio)
            break
        tramo_fin = min(final, inicio + timedelta(days=MAX_DIAS_RANGO - 1))
        resultados += _descargar_estacion(
            estacion, inicio.isoformat(), tramo_fin.isoformat(), session, sleeper,
        )
        inicio = tramo_fin + timedelta(days=1)
    return resultados
