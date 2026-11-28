"""Filtros preliminares de siembra a partir del relieve y la lluvia de la zona."""
from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from math import cos, hypot, isfinite, radians
from statistics import median

import requests


URL_ELEVACION = "https://api.open-meteo.com/v1/elevation"
PASO_M = 180
PENDIENTE_LADERA = 35
PENDIENTE_REVISAR = 15
LLUVIA_SECA_MM = 200


@dataclass(frozen=True)
class Relieve:
    altura_m: float
    pendiente_pct: float


@dataclass(frozen=True)
class Evaluacion:
    nivel: str
    titulo: str
    detalle: str


def parametros_relieve(lat: float, lon: float) -> dict:
    delta_lat = PASO_M / 111_320
    delta_lon = delta_lat / cos(radians(lat))
    puntos = [(lat + y * delta_lat, lon + x * delta_lon)
              for y in (-1, 0, 1) for x in (-1, 0, 1)]
    return {
        "latitude": ",".join(f"{y:.5f}" for y, _ in puntos),
        "longitude": ",".join(f"{x:.5f}" for _, x in puntos),
    }


def interpretar_relieve(datos: dict) -> Relieve | None:
    alturas = datos.get("elevation") if isinstance(datos, dict) else None
    if not isinstance(alturas, list) or len(alturas) != 9:
        return None
    if any(type(h) not in (int, float) or not -500 <= h <= 9000 for h in alturas):
        return None
    pendientes = []
    for i in (0, 1, 3, 4):
        a, b, c, d = (alturas[j] for j in (i, i + 1, i + 3, i + 4))
        dx = (b + d - a - c) / (2 * PASO_M)
        dy = (c + d - a - b) / (2 * PASO_M)
        pendientes.append(100 * hypot(dx, dy))
    return Relieve(alturas[4], median(pendientes))


def consultar_relieve(parametros: dict) -> Relieve | None:
    try:
        respuesta = requests.get(URL_ELEVACION, params=parametros, timeout=(3, 5))
        respuesta.raise_for_status()
        return interpretar_relieve(respuesta.json())
    except (requests.RequestException, ValueError):
        return None


def lluvia_anual(clima: dict) -> float | None:
    """La climatología POWER expresa cada promedio mensual en mm por día."""
    mensual = clima.get("lluvia", {})
    valores = [mensual.get(mes) for mes in range(1, 13)]
    if any(v is None or not isfinite(v) or v < 0 for v in valores):
        return None
    return sum(v * monthrange(2001, mes)[1] for mes, v in enumerate(valores, 1))


def evaluar(relieve: Relieve | None, lluvia_mm: float | None, riego: str, cultivo: str) -> Evaluacion:
    if relieve and relieve.pendiente_pct >= PENDIENTE_LADERA:
        return Evaluacion("restriccion", f"No recomendamos sembrar {cultivo} con maquinaria en esta ladera",
                          "La pendiente estimada es muy fuerte. Aumenta el riesgo de erosión y dificulta el trabajo con maquinaria.")
    if lluvia_mm is not None and lluvia_mm <= LLUVIA_SECA_MM and riego == "Secano":
        return Evaluacion("restriccion", f"No recomendamos sembrar {cultivo} en secano acá",
                          "El promedio anual de lluvia es muy bajo para plantear una siembra sin riego en esta zona.")
    if lluvia_mm is not None and lluvia_mm <= LLUVIA_SECA_MM:
        return Evaluacion("revisar", "Revisá el agua antes de sembrar",
                          "El promedio anual de lluvia es muy bajo. Verificá la disponibilidad de riego y el suelo.")
    if relieve and relieve.pendiente_pct >= PENDIENTE_REVISAR:
        return Evaluacion("revisar", "Revisá la pendiente antes de sembrar",
                          "La ladera requiere una revisión en el campo para definir manejo y riesgo de erosión.")
    if relieve is None or lluvia_mm is None:
        return Evaluacion("sin_datos", "Faltan datos para evaluar la siembra",
                          "Para esta revisión necesitamos el relieve y el promedio anual de lluvia de la zona.")
    return Evaluacion("sin_restriccion", "Sin restricciones fuertes de relieve o lluvia anual",
                      "Antes de sembrar, revisá el suelo, el agua disponible y las condiciones del cultivo.")
