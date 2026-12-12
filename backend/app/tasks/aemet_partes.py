"""Descarga de la previsión de AEMET desde GitHub Actions (spec 032).

CloudFront rechaza a Render la URL firmada de los partes (403 AccessDenied,
spec 031). El workflow ejecuta este script en su propia máquina, con otra IP, y
envía los partes al backend en el cuerpo del refresco (`partes_aemet`).

Uso, desde `backend/`:
    python -m app.tasks.aemet_partes <snapshot.json> <salida.json>

La clave se lee de `AEMET_API_KEY`. Sin clave, o si algo falla, escribe
`partes: {}` y termina bien: el backend intentará su propia captura.
"""

import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import requests

from ..services.aemet_forecast import (
    INTERVALO_CAPTURA_H, descargar_partes, locations_due, sin_fuente_de_prevision,
)
from ..services.forecast_logic import UBICACIONES
from ..services.redaction import redact_secrets

logger = logging.getLogger(__name__)


def last_captures(filas) -> dict:
    """Último `capturado_en` de cada ubicación en el archivo del snapshot publicado."""
    ultimas = {}
    for fila in filas or []:
        try:
            instante = datetime.fromisoformat(str(fila["capturado_en"]))
        except (KeyError, TypeError, ValueError):
            continue
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=timezone.utc)
        ubicacion = fila.get("ubicacion")
        if ubicacion not in ultimas or instante > ultimas[ubicacion]:
            ultimas[ubicacion] = instante
    return ultimas


def _leer_archivo(ruta_snapshot: Path) -> list:
    try:
        snapshot = json.loads(Path(ruta_snapshot).read_text(encoding="utf-8"))
        return (snapshot.get("archivo_previsiones") or {}).get("aemet") or []
    except (OSError, ValueError, AttributeError) as error:
        logger.warning("No se pudo leer el snapshot publicado: %s; se piden todas", error)
        return []


def run(ruta_snapshot, salida, clave: str, ahora: datetime | None = None,
        sesion=requests, intervalo_h: float = INTERVALO_CAPTURA_H) -> dict:
    """Descarga los partes de las ubicaciones pendientes y los escribe en `salida`."""
    ahora = ahora or datetime.now(timezone.utc)
    pendientes = locations_due(
        last_captures(_leer_archivo(ruta_snapshot)), UBICACIONES, ahora, intervalo_h,
    )
    partes = {}
    for ubicacion in pendientes:
        if sin_fuente_de_prevision():  # spec 033: la API y el XML en pausa
            logger.warning("AEMET en pausa: no se piden más ubicaciones")
            break
        descargados = descargar_partes(ubicacion, clave, sesion)
        # Solo viajan los partes con el diario: lo que falte lo intentará el backend.
        if descargados.get("diaria"):
            partes[ubicacion["clave"]] = {
                "diaria": descargados["diaria"],
                "horaria": descargados.get("horaria"),
            }

    contenido = {"descargado_en": ahora.isoformat(), "partes": partes}
    Path(salida).write_text(json.dumps(contenido, ensure_ascii=False), encoding="utf-8")
    logger.info(
        "Partes AEMET: %d de %d ubicaciones pendientes descargadas (%d al día)",
        len(partes), len(pendientes), len(UBICACIONES) - len(pendientes),
    )
    return contenido


def main(argv=None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print("Uso: python -m app.tasks.aemet_partes <snapshot.json> <salida.json>")
        return 2
    ruta_snapshot, salida = argv
    clave = os.environ.get("AEMET_API_KEY", "")
    if not clave:
        logger.warning("AEMET_API_KEY no configurada: no se descarga nada")
        Path(salida).write_text(json.dumps({"partes": {}}), encoding="utf-8")
        return 0
    try:
        run(ruta_snapshot, salida, clave)
    except Exception as error:  # el workflow debe seguir aunque esto falle
        logger.error("Descarga de partes fallida: %s", redact_secrets(error, clave))
        Path(salida).write_text(json.dumps({"partes": {}}), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
