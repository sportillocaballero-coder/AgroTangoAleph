"""Condiciones recientes de Open-Meteo para la zona elegida."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
import logging
from math import isfinite

import requests

URL = "https://api.open-meteo.com/v1/forecast"
_LOG = logging.getLogger(__name__)
VARIABLES = (
    "temperature_2m", "apparent_temperature", "relative_humidity_2m", "weather_code",
    "cloud_cover", "uv_index", "wind_speed_10m", "wind_gusts_10m", "precipitation",
)
VARIABLES_DIARIAS = (
    "temperature_2m_min", "temperature_2m_max", "precipitation_sum",
    "precipitation_probability_max", "wind_gusts_10m_max",
)
CIELO = {
    0: "Despejado", 1: "Mayormente despejado", 2: "Algo nublado", 3: "Cubierto",
    45: "Niebla", 48: "Niebla con escarcha",
    51: "Llovizna leve", 53: "Llovizna", 55: "Llovizna fuerte",
    56: "Llovizna helada", 57: "Llovizna helada fuerte",
    61: "Lluvia leve", 63: "Lluvia", 65: "Lluvia fuerte",
    66: "Lluvia helada", 67: "Lluvia helada fuerte",
    71: "Nieve leve", 73: "Nieve", 75: "Nieve intensa", 77: "Granitos de nieve",
    80: "Chaparrones leves", 81: "Chaparrones", 82: "Chaparrones fuertes",
    85: "Chaparrones de nieve", 86: "Chaparrones fuertes de nieve",
    95: "Tormenta", 96: "Tormenta con granizo", 99: "Tormenta fuerte con granizo",
}


class TiempoNoDisponible(Exception):
    """La fuente no respondió con condiciones actuales para mostrar."""


@dataclass(frozen=True)
class TiempoActual:
    fecha_local: datetime
    cielo: str | None
    temperatura_c: float | None
    sensacion_c: float | None
    humedad_pct: float | None
    nubosidad_pct: float | None
    uv: float | None
    viento_kmh: float | None
    rafagas_kmh: float | None
    precipitacion_mm: float | None
    intervalo_minutos: int | None

    def como_contexto(self) -> dict:
        """Valores serializables con la precisión que se muestra en la página."""
        datos = {clave: round(valor, 1) if isinstance(valor, float) else valor
                 for clave, valor in asdict(self).items()}
        datos["fecha_local"] = self.fecha_local.isoformat()
        datos["fuente"] = "Open-Meteo"
        return datos


def _numero(actual: dict, clave: str, minimo: float, maximo: float) -> float | None:
    valor = actual.get(clave)
    if type(valor) in (int, float) and minimo <= valor <= maximo and isfinite(valor):
        return float(valor)
    return None


def _interpretar(datos: dict, ahora: datetime) -> TiempoActual:
    try:
        actual = datos["current"]
        if not isinstance(actual, dict):
            raise TypeError("Se esperaban las condiciones del tiempo actual")
        zona = timezone(timedelta(seconds=datos["utc_offset_seconds"]))
        fecha = datetime.fromtimestamp(actual["time"], zona)
    except (KeyError, TypeError, ValueError, OverflowError, OSError) as error:
        raise TiempoNoDisponible from error

    antiguedad = ahora - fecha
    if not -timedelta(minutes=15) <= antiguedad <= timedelta(hours=1):
        _LOG.warning("Open-Meteo: dato fuera del intervalo (desfase de %.0f minutos)", antiguedad.total_seconds() / 60)
        raise TiempoNoDisponible

    cielo = CIELO.get(_numero(actual, "weather_code", 0, 99))
    intervalo = _numero(actual, "interval", 60, 3600)
    valores = dict(
        temperatura_c=_numero(actual, "temperature_2m", -100, 100),
        sensacion_c=_numero(actual, "apparent_temperature", -120, 120),
        humedad_pct=_numero(actual, "relative_humidity_2m", 0, 100),
        nubosidad_pct=_numero(actual, "cloud_cover", 0, 100),
        uv=_numero(actual, "uv_index", 0, float("inf")),
        viento_kmh=_numero(actual, "wind_speed_10m", 0, float("inf")),
        rafagas_kmh=_numero(actual, "wind_gusts_10m", 0, float("inf")),
        precipitacion_mm=_numero(actual, "precipitation", 0, float("inf")),
    )
    if cielo is None and all(valor is None for valor in valores.values()):
        raise TiempoNoDisponible
    return TiempoActual(
        fecha_local=fecha, cielo=cielo, intervalo_minutos=int(intervalo // 60) if intervalo is not None else None,
        **valores,
    )


def parametros(lat: float, lon: float, pronostico: bool = False) -> dict:
    if not (isfinite(lat) and isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
        raise TiempoNoDisponible
    params = {
        "latitude": lat, "longitude": lon, "current": ",".join(VARIABLES),
        "timezone": "auto", "timeformat": "unixtime", "forecast_days": 1,
        "temperature_unit": "celsius", "wind_speed_unit": "kmh", "precipitation_unit": "mm",
    }
    if pronostico:
        params.update(daily=",".join(VARIABLES_DIARIAS), forecast_days=3)
    return params


def interpretar_respuesta(datos: dict) -> TiempoActual:
    return _interpretar(datos, datetime.now(timezone.utc))


def descargar(parametros: dict) -> dict:
    try:
        respuesta = requests.get(
            URL, params=parametros, timeout=(4, 7),
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
    except requests.HTTPError as error:
        codigo = error.response.status_code if error.response is not None else "desconocido"
        _LOG.warning("Open-Meteo: HTTP %s", codigo)
        raise TiempoNoDisponible from error
    except (requests.RequestException, ValueError) as error:
        _LOG.warning("Open-Meteo: %s", type(error).__name__)
        raise TiempoNoDisponible from error
    return datos


def obtener(lat: float, lon: float) -> TiempoActual:
    """Pide la estimación de la franja actual, en °C, km/h y mm."""
    return interpretar_respuesta(descargar(parametros(lat, lon)))
