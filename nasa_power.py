"""Cliente de NASA POWER (sin registro) con cache de Streamlit y respaldo offline.

- Diario: lluvia, temperatura máxima y mínima, humedad y radiación.
- Climatología: promedios mensuales históricos (lo "normal" para cada mes).

Si la API falla (por ejemplo, se cae el Wi-Fi del evento), se usan los archivos guardados en
data/respaldo/ cuando cubren el pedido. Para generarlos: `python nasa_power.py`.

Docs: https://power.larc.nasa.gov/docs/services/api/
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests
import streamlit as st

import config

# Fuera de `streamlit run` (scripts y tests) el cache avisa que no hay runtime: es inofensivo
logging.getLogger("streamlit.runtime.caching.cache_data_api").setLevel(logging.ERROR)

URL_DIARIO = "https://power.larc.nasa.gov/api/temporal/daily/point"
URL_CLIMA = "https://power.larc.nasa.gov/api/temporal/climatology/point"
PARAMS_DIARIO = "PRECTOTCORR,T2M_MAX,T2M_MIN,RH2M,ALLSKY_SFC_SW_DWN"
PARAMS_CLIMA = "PRECTOTCORR,T2M_MAX"
TIMEOUT = (10, 60)  # (conexión, lectura) en segundos
FALTANTE = -999

# Nombres de la NASA → nombres cortos en castellano
COLUMNAS = {
    "PRECTOTCORR": "lluvia",    # mm/día
    "T2M_MAX": "tmax",          # °C
    "T2M_MIN": "tmin",          # °C
    "RH2M": "humedad",          # %
    "ALLSKY_SFC_SW_DWN": "radiacion",  # MJ/m²/día
}
MESES_NASA = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

DIR_RESPALDO = Path(__file__).parent / "data" / "respaldo"


class NasaPowerError(Exception):
    """Error con un mensaje listo para mostrarle al usuario."""


def fecha_actual() -> date:
    """Fecha de la consulta para Argentina, incluso si el servidor está en UTC."""
    return datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()


def _coord(x: float) -> float:
    # 2 decimales (~1 km) alcanzan de sobra: la celda de POWER mide ~50 km. Así el cache se reutiliza.
    return round(float(x), 2)


# ── HTTP ─────────────────────────────────────────────────────────────────────
def _pedir_json(url: str, params: dict, intentos: int = 3) -> dict:
    """GET con reintentos y mensajes de error entendibles."""
    ultimo_error = "La NASA no respondió."
    for i in range(intentos):
        try:
            r = requests.get(url, params=params, timeout=TIMEOUT)
        except requests.Timeout:
            ultimo_error = "La NASA está tardando demasiado en responder. Probá de nuevo en un rato."
            continue
        except requests.ConnectionError:
            raise NasaPowerError("No pudimos conectarnos con la NASA. Revisá la conexión a internet.")

        if r.status_code == 200:
            return r.json()
        if r.status_code in (400, 422):
            # Pedido inválido (fechas fuera de rango, coordenadas raras...): no tiene sentido reintentar
            try:
                detalle = "; ".join(r.json().get("messages") or r.json().get("errors") or [])
            except ValueError:
                detalle = r.text[:200]
            raise NasaPowerError(f"La NASA no aceptó el pedido. {detalle}".strip())
        # 429 o 5xx: esperamos un poco y reintentamos
        ultimo_error = f"El servicio de la NASA está con problemas (código {r.status_code}). Probá en un rato."
        time.sleep(1.5 * (i + 1))
    raise NasaPowerError(ultimo_error)


# ── Parseo ───────────────────────────────────────────────────────────────────
def _diario_a_df(data: dict) -> pd.DataFrame:
    """JSON diario de POWER → DataFrame indexado por fecha, con -999 convertido a NaN."""
    p = data["properties"]["parameter"]
    df = pd.DataFrame(p)
    df.index = pd.to_datetime(df.index, format="%Y%m%d")
    df = df.sort_index().rename(columns=COLUMNAS)
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.mask(df <= FALTANTE + 1)  # -999 = dato faltante
    # Los últimos días pueden venir vacíos porque la NASA todavía no los publicó: los sacamos
    validas = df.dropna(how="all")
    if validas.empty:
        raise NasaPowerError("Todavía no hay datos de la NASA para esta consulta.")
    df = df.loc[: validas.index[-1]]
    df.index.name = "fecha"
    df.attrs["elevacion_m"] = float((data.get("geometry", {}).get("coordinates") or [0, 0, 0])[2] or 0)
    return df


def _clima_a_dict(data: dict) -> dict:
    """JSON de climatología → {"lluvia": {1: mm/día, ..., 12: ...}, "tmax": {...}}."""
    p = data["properties"]["parameter"]
    out = {}
    for nasa, corto in (("PRECTOTCORR", "lluvia"), ("T2M_MAX", "tmax")):
        vals = p.get(nasa, {})
        out[corto] = {}
        for i, mes in enumerate(MESES_NASA, start=1):
            v = vals.get(mes)
            out[corto][i] = None if v is None or v <= FALTANTE + 1 else float(v)
    # "25-year ... (January 2001 - December 2025)" → "2001-2025"
    anios = re.findall(r"\b(?:19|20)\d{2}\b", data.get("header", {}).get("range", ""))
    out["periodo"] = f"{anios[0]}-{anios[-1]}" if anios else ""
    return out


# ── Respaldo offline ─────────────────────────────────────────────────────────
def _archivo_respaldo(tipo: str, lat: float, lon: float) -> Path:
    return DIR_RESPALDO / f"{tipo}_{_coord(lat):.2f}_{_coord(lon):.2f}.json"


def _guardar_respaldo(tipo: str, lat: float, lon: float, data: dict) -> None:
    DIR_RESPALDO.mkdir(parents=True, exist_ok=True)
    _archivo_respaldo(tipo, lat, lon).write_text(json.dumps(data), encoding="utf-8")


def _leer_respaldo(tipo: str, lat: float, lon: float) -> dict | None:
    f = _archivo_respaldo(tipo, lat, lon)
    if not f.exists():
        return None
    return json.loads(f.read_text(encoding="utf-8"))


def _recortar_diario(data: dict, inicio: date, fin: date) -> dict | None:
    """Recorta un JSON diario guardado al rango pedido; None si no lo cubre."""
    p = data["properties"]["parameter"]
    claves = sorted(next(iter(p.values())).keys())
    if not claves or claves[0] > inicio.strftime("%Y%m%d") or claves[-1] < fin.strftime("%Y%m%d"):
        return None
    a, b = inicio.strftime("%Y%m%d"), fin.strftime("%Y%m%d")
    nuevo = {param: {k: v for k, v in serie.items() if a <= k <= b} for param, serie in p.items()}
    return {**data, "properties": {"parameter": nuevo}}


# ── Descargas (sin cache, para scripts y tests) ──────────────────────────────
def descargar_diario_json(lat: float, lon: float, inicio: date, fin: date) -> dict:
    params = {
        "parameters": PARAMS_DIARIO, "community": "AG",
        "latitude": _coord(lat), "longitude": _coord(lon),
        "start": inicio.strftime("%Y%m%d"), "end": fin.strftime("%Y%m%d"), "format": "JSON",
    }
    return _pedir_json(URL_DIARIO, params)


def descargar_clima_json(lat: float, lon: float) -> dict:
    params = {"parameters": PARAMS_CLIMA, "community": "AG",
              "latitude": _coord(lat), "longitude": _coord(lon), "format": "JSON"}
    return _pedir_json(URL_CLIMA, params)


def diario(lat: float, lon: float, inicio: date, fin: date, *,
           tolerancia_respaldo: int = 0) -> tuple[pd.DataFrame, str]:
    """Serie diaria. Devuelve (df, origen) con origen = "nasa" o "respaldo"."""
    if fin < inicio:
        raise NasaPowerError("La fecha de inicio es posterior a la de fin.")
    try:
        return _diario_a_df(descargar_diario_json(lat, lon, inicio, fin)), "nasa"
    except NasaPowerError:
        guardado = _leer_respaldo("diario", lat, lon)
        recorte = _recortar_diario(guardado, inicio, fin) if guardado else None
        if recorte is not None:
            return _diario_a_df(recorte), "respaldo"
        if guardado is not None and tolerancia_respaldo:
            serie = _diario_a_df(guardado).loc[str(inicio):str(fin)]
            if not serie.empty and (fin - serie.index[-1].date()).days <= tolerancia_respaldo:
                return serie, "respaldo"
        raise


def climatologia(lat: float, lon: float) -> tuple[dict, str]:
    """Promedios mensuales históricos. Devuelve (clima, origen)."""
    try:
        return _clima_a_dict(descargar_clima_json(lat, lon)), "nasa"
    except NasaPowerError:
        guardado = _leer_respaldo("clima", lat, lon)
        if guardado is None:
            raise
        return _clima_a_dict(guardado), "respaldo"


# ── Versiones con cache para la app ──────────────────────────────────────────
@st.cache_data(ttl=6 * 3600, show_spinner=False)
def obtener_diario(lat: float, lon: float, fin: date, dias: int = config.DIAS_DESCARGA) -> tuple[pd.DataFrame, str]:
    """Últimos `dias` días hasta `fin` (inclusive). Cacheado 6 horas."""
    inicio = fin - timedelta(days=dias - 1)
    return diario(_coord(lat), _coord(lon), inicio, fin, tolerancia_respaldo=config.MAX_DIAS_RESPALDO)


@st.cache_data(ttl=7 * 86400, show_spinner=False)
def obtener_climatologia(lat: float, lon: float) -> tuple[dict, str]:
    """Climatología mensual. Cambia muy poco: cache de una semana."""
    return climatologia(_coord(lat), _coord(lon))


# ── Script de prueba (paso 1) ────────────────────────────────────────────────
def _precargar(nombre: str, lat: float, lon: float, inicio: date, fin: date, detalle: bool = True) -> None:
    """Baja datos, los imprime y los guarda como respaldo offline."""
    t0 = time.time()
    data = descargar_diario_json(lat, lon, inicio, fin)
    df = _diario_a_df(data)
    clima_json = descargar_clima_json(lat, lon)
    _guardar_respaldo("diario", lat, lon, data)
    _guardar_respaldo("clima", lat, lon, clima_json)
    completos = df.dropna(subset=["lluvia", "tmax", "tmin"])
    ultimo = completos.index[-1].date() if not completos.empty else None
    print(f"{nombre:<28} {len(df):>3} días · último día completo {ultimo} · {time.time() - t0:.1f} s")
    if detalle:
        print(df.tail(10).round(1).to_string())
        clima = _clima_a_dict(clima_json)
        print("Lluvia normal (mm/día) por mes:", {m: clima["lluvia"][m] for m in range(1, 13)})


if __name__ == "__main__":
    caso = config.CASO_PERGAMINO
    fin = fecha_actual()
    # Pergamino: el caso histórico y el pueblo comparten coordenadas (y archivo), así que se baja todo junto:
    # desde antes de la sequía 2022-23 hasta hoy.
    _precargar("Pergamino (2022 a hoy)", caso["lat"], caso["lon"], date(2022, 9, 1), fin, detalle=False)
    # Todos los pueblos de la lista con datos recientes, por si se cae internet durante la demo.
    # Correrlo el día de la presentación: la copia sirve hasta MAX_DIAS_RESPALDO días.
    for nombre, (lat, lon) in config.PUEBLOS.items():
        if (lat, lon) != (caso["lat"], caso["lon"]):
            _precargar(nombre, lat, lon, fin - timedelta(days=200), fin, detalle=False)
    print(f"Respaldo offline guardado en {DIR_RESPALDO}")
