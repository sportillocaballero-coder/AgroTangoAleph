"""Bloque de tiempo actual, listo para montar dentro de la página del lote."""
from __future__ import annotations

import streamlit as st

import open_meteo


@st.cache_data(ttl=600, max_entries=256, show_spinner=False)
def _consultar(lat: float, lon: float) -> open_meteo.TiempoActual:
    return open_meteo.obtener(lat, lon)


def _formato(valor: float | None, unidad: str = "") -> str:
    if valor is None:
        return "—"
    return f"{valor:.1f}".removesuffix(".0").replace(".", ",") + unidad


def mostrar(lat: float, lon: float) -> open_meteo.TiempoActual | None:
    """Muestra el tiempo de la zona y devuelve la misma estimación para el asistente."""
    with st.container(key="tiempo_actual"):
        st.subheader("El tiempo ahora", anchor=False)
        try:
            datos = _consultar(round(lat, 2), round(lon, 2))
        except open_meteo.TiempoNoDisponible:
            st.caption("Por ahora no pudimos traer el tiempo actual.")
            return None

        if datos.cielo:
            st.markdown(f"**{datos.cielo}**")

        precipitacion = "Precipitación reciente"
        if datos.intervalo_minutos:
            precipitacion = f"Precipitación · {datos.intervalo_minutos} min"
        for fila in (
            (
                ("Temperatura", datos.temperatura_c, " °C"),
                ("Sensación térmica", datos.sensacion_c, " °C"),
                ("Humedad", datos.humedad_pct, " %"),
                ("Índice UV", datos.uv, ""),
            ),
            (
                ("Nubosidad", datos.nubosidad_pct, " %"),
                ("Viento", datos.viento_kmh, " km/h"),
                ("Ráfagas", datos.rafagas_kmh, " km/h"),
                (precipitacion, datos.precipitacion_mm, " mm"),
            ),
        ):
            for columna, (nombre, valor, unidad) in zip(st.columns(4), fila):
                columna.metric(nombre, _formato(valor, unidad))
        st.caption(
            f"Estimación para el {datos.fecha_local:%d/%m a las %H:%M} (hora local). "
            "Fuente [Open-Meteo](https://open-meteo.com/)."
        )
    return datos
