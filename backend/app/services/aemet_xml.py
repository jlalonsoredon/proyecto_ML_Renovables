"""Previsión municipal de AEMET en XML, como respaldo de la API (spec 033).

Desde el 10/12/2026, CloudFront devuelve 403 en los partes de la API OpenData
con cualquier clave y desde cualquier IP. AEMET publica la misma previsión en
XML público, sin clave. Este módulo la descarga y la convierte a la forma del
parte JSON, para que `parse_daily_parte` y `parse_hourly_parte` no cambien.
"""

import logging
import xml.etree.ElementTree as ET

import requests

from .aemet_client import (
    canal_en_pausa, esperar_turno, registrar_exito_canal, registrar_fallo_canal,
)

logger = logging.getLogger(__name__)

XML_BASE_URL = "https://www.aemet.es/xml"
RUTAS_XML = {
    "diaria": "municipios/localidad_{municipio}.xml",
    "horaria": "municipios_h/localidad_h_{municipio}.xml",
}
CANAL_XML = "xml"
HEADERS_XML = {"User-Agent": "aero-predictor/1.0 (prevision eolica con datos de AEMET)"}
TIEMPO_ESPERA = 20


def _texto(elemento) -> str:
    return (elemento.text or "").strip() if elemento is not None else ""


def _con_periodo(elemento, valores: dict) -> dict:
    """Añade `periodo` solo si el XML lo trae: sin él vale para todo el día."""
    periodo = elemento.get("periodo")
    return {**valores, "periodo": periodo} if periodo is not None else valores


def _raiz(contenido: bytes):
    """Raíz del documento. Lanza ValueError si no es XML o no trae previsión."""
    try:
        raiz = ET.fromstring(contenido)
    except (ET.ParseError, TypeError) as error:
        raise ValueError(f"XML no válido: {error}") from error
    if raiz.find("prediccion/dia") is None:
        raise ValueError("XML sin previsión")
    return raiz


def _cabecera(raiz) -> dict:
    return {
        "origen": "xml",
        "id": raiz.get("id"),
        "elaborado": _texto(raiz.find("elaborado")) or None,
        "nombre": _texto(raiz.find("nombre")),
        "provincia": _texto(raiz.find("provincia")),
    }


def _cielo(dia) -> list:
    return [
        _con_periodo(e, {"value": _texto(e), "descripcion": e.get("descripcion", "")})
        for e in dia.findall("estado_cielo")
    ]


def xml_a_parte_diario(contenido: bytes) -> dict:
    """XML de `municipios/localidad_<INE>.xml` → parte diario con las claves del JSON."""
    raiz = _raiz(contenido)
    dias = []
    for dia in raiz.findall("prediccion/dia"):
        temperatura = dia.find("temperatura")
        dias.append({
            "fecha": dia.get("fecha"),
            "viento": [
                _con_periodo(v, {
                    "direccion": _texto(v.find("direccion")),
                    "velocidad": _texto(v.find("velocidad")),
                })
                for v in dia.findall("viento")
            ],
            "rachaMax": [_con_periodo(r, {"value": _texto(r)}) for r in dia.findall("racha_max")],
            "estadoCielo": _cielo(dia),
            "temperatura": {
                "maxima": _texto(temperatura.find("maxima")) if temperatura is not None else "",
                "minima": _texto(temperatura.find("minima")) if temperatura is not None else "",
            },
            "uvMax": _texto(dia.find("uv_max")),
        })
    return {**_cabecera(raiz), "prediccion": {"dia": dias}}


def xml_a_parte_horario(contenido: bytes) -> dict:
    """XML de `municipios_h/localidad_h_<INE>.xml` → parte horario con las claves del JSON."""
    raiz = _raiz(contenido)
    dias = []
    for dia in raiz.findall("prediccion/dia"):
        # El JSON intercala viento y racha en `vientoAndRachaMax`.
        viento_y_racha = [
            _con_periodo(v, {
                "direccion": [_texto(v.find("direccion"))],
                "velocidad": [_texto(v.find("velocidad"))],
            })
            for v in dia.findall("viento")
        ] + [_con_periodo(r, {"value": _texto(r)}) for r in dia.findall("racha_max")]
        dias.append({
            "fecha": dia.get("fecha"),
            "orto": dia.get("orto"),
            "ocaso": dia.get("ocaso"),
            "estadoCielo": _cielo(dia),
            "temperatura": [
                _con_periodo(e, {"value": _texto(e)}) for e in dia.findall("temperatura")
            ],
            "vientoAndRachaMax": viento_y_racha,
        })
    return {**_cabecera(raiz), "prediccion": {"dia": dias}}


CONVERSORES = {"diaria": xml_a_parte_diario, "horaria": xml_a_parte_horario}


def descargar_parte_xml(municipio: str, ruta: str, sesion=requests):
    """Descarga y convierte un parte del XML. Devuelve (parte, error); nunca lanza."""
    if canal_en_pausa(CANAL_XML):
        return None, "XML en pausa tras fallos seguidos"
    url = f"{XML_BASE_URL}/{RUTAS_XML[ruta].format(municipio=municipio)}"
    try:
        esperar_turno()
        respuesta = sesion.get(url, headers=HEADERS_XML, timeout=TIEMPO_ESPERA)
    except requests.exceptions.RequestException as error:
        registrar_fallo_canal(CANAL_XML)
        return None, f"red: {error}"

    if respuesta.status_code != 200:
        registrar_fallo_canal(CANAL_XML)
        return None, f"HTTP {respuesta.status_code}"

    try:
        parte = CONVERSORES[ruta](getattr(respuesta, "content", None))
    except ValueError as error:
        registrar_fallo_canal(CANAL_XML)
        return None, str(error)

    registrar_exito_canal(CANAL_XML)
    return parte, None
