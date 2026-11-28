"""Búsqueda de localidades argentinas por nombre en el servicio oficial Georef."""
from math import isfinite

import requests
import streamlit as st


URL = "https://apis.datos.gob.ar/georef/api/localidades"


def parametros(nombre: str) -> dict:
    return {"nombre": nombre, "max": 20, "campos": "id,nombre,provincia,departamento,centroide"}


@st.cache_data(ttl=86400, max_entries=512, show_spinner=False)
def buscar(nombre: str) -> dict[str, tuple[float, float]] | None:
    try:
        r = requests.get(URL, params=parametros(nombre), timeout=(3, 5))
        r.raise_for_status()
        return interpretar(r.json())
    except (requests.RequestException, ValueError):
        return None


def interpretar(datos: dict) -> dict[str, tuple[float, float]] | None:
    filas = datos.get("localidades") if isinstance(datos, dict) else None
    if not isinstance(filas, list):
        return None
    resultados = {}
    for fila in filas:
        if not isinstance(fila, dict) or not fila.get("nombre"):
            continue
        centro = fila.get("centroide") or {}
        lat, lon = centro.get("lat"), centro.get("lon")
        if type(lat) not in (int, float) or type(lon) not in (int, float) or not (isfinite(lat) and isfinite(lon)):
            continue
        nombre = fila["nombre"]
        departamento = (fila.get("departamento") or {}).get("nombre")
        provincia = (fila.get("provincia") or {}).get("nombre")
        etiqueta = " · ".join(dict.fromkeys(s for s in (nombre, departamento, provincia) if s))
        resultados[etiqueta] = (lat, lon)
    return resultados
