import json
import requests
import pandas as pd
import logging
import time
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Tuple
from zoneinfo import ZoneInfo

from .redaction import redact_secrets

logger = logging.getLogger(__name__)

REE_URL = "https://apidatos.ree.es/es/datos/generacion/estructura-generacion"
REE_HEADERS = {
    "Accept": "application/json",
    "Content-Type": "application/json",
    "Host": "apidatos.ree.es",
}

RENOVABLES = {
    "Eólica", "Solar fotovoltaica", "Solar térmica",
    "Hidráulica", "Hidroeólica", "Otras renovables", "Residuos renovables",
}

# Respaldo de la eólica cuando REData no publica (spec 020, D-20-1).
REALTIME_URL = (
    "https://demanda.ree.es/WSvisionaMovilesPeninsulaRest/resources/demandaGeneracionPeninsula"
)

DAYS_PER_REQUEST = 30   # la API REE soporta rangos amplios con time_trunc=day
SLEEP_BETWEEN   = 1.0   # segundos entre peticiones consecutivas
REVISION_DIAS   = 4     # últimos días que REE puede revisar tras publicarlos (spec 027)
MADRID = ZoneInfo("Europe/Madrid")


def _local_date(value) -> date:
    if isinstance(value, datetime):
        stamp = value
    else:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return stamp.astimezone(MADRID).date()


def _missing_ranges(missing: list[date]) -> list[tuple[date, date]]:
    if not missing:
        return []
    days = sorted(set(missing))
    ranges = []
    start = previous = days[0]
    for day in days[1:]:
        if day != previous + timedelta(days=1) or (day - start).days >= DAYS_PER_REQUEST:
            ranges.append((start, previous))
            start = day
        previous = day
    ranges.append((start, previous))
    return ranges


def missing_generation_dates(present, hoy, days: int = 30, pending=()) -> list[date]:
    """Fechas locales ausentes en la ventana reciente que termina ayer.

    `pending` son días presentes pero tomados del respaldo de tiempo real: siguen
    pendientes del dato oficial de REData (spec 020, D-20-5).
    """
    hoy = _local_date(hoy)
    ayer = hoy - timedelta(days=1)
    inicio = ayer - timedelta(days=max(1, int(days)) - 1)
    pendientes = {_local_date(day) for day in (pending or [])}
    presentes = {_local_date(day) for day in (present or [])} - pendientes
    return [
        inicio + timedelta(days=offset)
        for offset in range((ayer - inicio).days + 1)
        if inicio + timedelta(days=offset) not in presentes
    ]


def expected_realtime_records(fecha) -> int:
    """Registros de 5 minutos de un día local de Madrid: 288, o 276/300 con cambio de hora."""
    dia = date.fromisoformat(str(fecha)[:10])
    inicio = datetime(dia.year, dia.month, dia.day, tzinfo=MADRID)
    siguiente = dia + timedelta(days=1)
    fin = datetime(siguiente.year, siguiente.month, siguiente.day, tzinfo=MADRID)
    # En UTC: restar dos horas de la misma zona ignora el cambio de hora.
    segundos = (fin.astimezone(timezone.utc) - inicio.astimezone(timezone.utc)).total_seconds()
    return int(segundos // 300)


def parse_wind_realtime(texto, fecha) -> Optional[float]:
    """MWh eólicos de `fecha` a partir de la respuesta JSONP de tiempo real (spec 020).

    Solo cuenta un día completo (D-20-4): todos sus registros de 5 minutos con
    `eol` numérico. Cualquier respuesta inesperada devuelve None (D-20-9).
    """
    try:
        texto = str(texto or "")
        datos = json.loads(texto[texto.index("{"):texto.rindex("}") + 1])
        registros = datos["valoresHorariosGeneracion"]
        prefijo = str(fecha)[:10]
        del_dia = [r for r in registros if str(r.get("ts", "")).startswith(prefijo)]
        if len(del_dia) != expected_realtime_records(prefijo):
            return None
        valores = [r.get("eol") for r in del_dia]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in valores):
            return None
        return sum(valores) * 5 / 60
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def fetch_wind_realtime(fecha: str, session=requests) -> Optional[float]:
    """MWh eólicos de `fecha` del servicio de tiempo real de REE, o None (spec 020)."""
    params = {"callback": "", "curva": "DEMANDAAU", "fecha": fecha}
    try:
        r = session.get(REALTIME_URL, params=params, timeout=30)
    except requests.exceptions.RequestException as e:
        logger.warning("REE tiempo real error de red: %s", redact_secrets(e))
        return None
    if r.status_code != 200:
        logger.warning(f"REE tiempo real HTTP {r.status_code} para {fecha}")
        return None
    valor = parse_wind_realtime(r.text, fecha)
    if valor is None:
        logger.warning(f"REE tiempo real sin día completo para {fecha}")
    return valor


def _realtime_rows(valores: dict[date, float]) -> pd.DataFrame:
    """Filas con el formato de REData: medianoche de Madrid en UTC y origen marcado."""
    from app.services.db_ree import TIPO_TIEMPO_REAL

    filas = []
    for dia, valor in sorted(valores.items()):
        medianoche = datetime(dia.year, dia.month, dia.day, tzinfo=MADRID)
        filas.append({
            "datetime": medianoche.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "tecnologia": "Eólica",
            "tipo": TIPO_TIEMPO_REAL,
            "valor_MWh": valor,
            "porcentaje": None,
        })
    return pd.DataFrame(filas)


def fetch_generation(fecha_inicio: str, fecha_fin: str, session=requests) -> pd.DataFrame:
    """
    Llama a la API REE para el rango [fecha_inicio, fecha_fin] (formato YYYY-MM-DD).
    Devuelve un DataFrame con columnas: datetime, tecnologia, tipo, valor_MWh, porcentaje.
    Solo incluye tecnologías renovables (igual que en api.ipynb).
    datetime se normaliza a 'YYYY-MM-DD' (dato diario).
    """
    url = (
        f"{REE_URL}"
        f"?start_date={fecha_inicio}T00:00"
        f"&end_date={fecha_fin}T23:59"
        f"&time_trunc=day"
        f"&geo_trunc=electric_system"
        f"&geo_limit=peninsular"
        f"&geo_ids=8741"
    )
    try:
        r = session.get(url, headers=REE_HEADERS, timeout=30)
    except requests.exceptions.RequestException as e:
        logger.warning("REE error de red: %s", redact_secrets(e))
        return pd.DataFrame()

    if r.status_code != 200:
        logger.warning(f"REE HTTP {r.status_code} para {fecha_inicio}→{fecha_fin}: {r.text[:120]}")
        return pd.DataFrame()

    registros = []
    for tec in r.json().get("included", []):
        nombre = tec.get("attributes", {}).get("title", "")
        tipo   = tec.get("attributes", {}).get("type", "")
        if nombre not in RENOVABLES:
            continue
        for val in tec.get("attributes", {}).get("values", []):
            dt_raw = val.get("datetime")
            if not dt_raw:
                continue
            # Normalizar a fecha diaria (igual que en api.ipynb → _consultar_api)
            dt_utc = pd.to_datetime(dt_raw, utc=True).to_pydatetime()
            dt_norm = dt_utc.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
                "+00:00", "Z"
            )
            registros.append({
                "datetime":   dt_norm,
                "tecnologia": nombre,
                "tipo":       tipo,
                "valor_MWh":  val.get("value"),
                "porcentaje": val.get("percentage"),
            })

    if not registros:
        logger.warning(f"REE sin registros para {fecha_inicio}→{fecha_fin}")
        return pd.DataFrame()

    return pd.DataFrame(registros)


def ensure_recent_data(days: int = 30, hoy=None, session=requests,
                       sleeper=time.sleep, revisar_dias: int = 0) -> Tuple[bool, str]:
    """
    Garantiza que la BD tenga datos de los últimos `days` días.
    - Si la BD está al día (< 2 días de retraso) no hace nada.
    - Si hay datos más antiguos, descarga solo los que faltan (incremental).
    - Con `revisar_dias`, vuelve a pedir esos últimos días aunque estén, porque
      REE los revisa después de publicarlos (spec 027, D-27-1).
    Devuelve (actualizado: bool, mensaje: str).
    """
    hoy = hoy or datetime.now(MADRID).date()
    from app.services.db_ree import (
        get_generation_series, get_realtime_wind_days, save_generation_data,
    )
    from app.services.forecast_logic import generation_freshness

    hoy = _local_date(hoy)
    ayer = hoy - timedelta(days=1)
    inicio = ayer - timedelta(days=max(1, int(days)) - 1)
    presentes = get_generation_series(hoy=hoy, desde=inicio)
    respaldo = get_realtime_wind_days(inicio, ayer)
    faltantes = missing_generation_dates(presentes, hoy, days, pending=respaldo)
    diagnostico = generation_freshness(presentes, hoy)
    incompletos = set()
    if diagnostico["anomalo"] and diagnostico["ultimo"] is not None:
        incompletos.add(diagnostico["ultimo"])
        if diagnostico["ultimo"] not in faltantes:
            faltantes.append(diagnostico["ultimo"])
            faltantes.sort()
    # Días oficiales que se vuelven a pedir por si REE los ha revisado (D-27-1).
    revision = {
        ayer - timedelta(days=offset) for offset in range(max(0, int(revisar_dias)))
    } & {_local_date(dia) for dia in presentes}
    revision -= set(faltantes)
    rangos = _missing_ranges(sorted(set(faltantes) | revision))
    if not rangos:
        logger.info("REE data al día en la ventana reciente")
        return False, "al_dia"

    total_guardados = 0
    logger.info(
        "Descargando REE para %d días ausentes y %d en revisión en %d rango(s) (%s → %s)",
        len(faltantes),
        len(revision),
        len(rangos),
        rangos[0][0].isoformat(),
        rangos[-1][1].isoformat(),
    )
    # El dato oficial sustituye al del respaldo (D-20-5) y al de antes de la revisión (D-27-1).
    reemplazar = incompletos | respaldo | revision
    devueltos = set()
    for inicio_rango, fin_rango in rangos:
        t_ini = inicio_rango.isoformat()
        t_fin = fin_rango.isoformat()
        df = fetch_generation(t_ini, t_fin, session=session)
        if not df.empty:
            save_generation_data(df, replace_existing_dates=reemplazar)
            total_guardados += len(df)
            devueltos |= {_local_date(dt) for dt in df.loc[df["tecnologia"] == "Eólica", "datetime"]}
            logger.info(f"  REE guardados {len(df)} registros ({t_ini}→{t_fin})")
        if (inicio_rango, fin_rango) != rangos[-1]:
            sleeper(SLEEP_BETWEEN)

    # Respaldo de tiempo real solo para los días sin eólica oficial (D-20-3): ni los
    # que REData devolvió ni un día oficial incompleto que ya tiene su fila.
    sin_dato = [
        dia for dia in faltantes
        if dia < hoy and dia not in devueltos and (dia not in presentes or dia in respaldo)
    ]
    del_respaldo = 0
    for dia in sin_dato:
        sleeper(SLEEP_BETWEEN)
        valor = fetch_wind_realtime(dia.isoformat(), session=session)
        if valor is None:
            continue
        save_generation_data(_realtime_rows({dia: valor}), replace_existing_dates={dia})
        del_respaldo += 1
    if del_respaldo:
        logger.info("REE: eólica de %d día(s) tomada del servicio de tiempo real", del_respaldo)

    msg = f"faltaban {len(faltantes)} días; {len(revision)} en revisión; guardados {total_guardados} registros"
    if del_respaldo:
        msg += f"; {del_respaldo} día(s) de eólica del respaldo de tiempo real"
    return True, msg
