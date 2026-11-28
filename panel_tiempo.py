"""Bloque de tiempo actual, listo para montar dentro de la página del lote."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import streamlit as st

import consulta_publica
import open_meteo


@st.cache_data(ttl=600, max_entries=256, show_spinner=False)
def _consultar(parametros: dict) -> dict | None:
    try:
        respuesta = open_meteo.descargar(parametros)
    except open_meteo.TiempoNoDisponible:
        return None
    if isinstance(respuesta, dict) and (respuesta.get("current") or respuesta.get("daily")):
        return respuesta
    return None


def _reiniciar_consulta(parametros: dict, clave: str) -> None:
    _consultar.clear(parametros)
    st.session_state[clave] = st.session_state.get(clave, 0) + 1


def _boton_reintentar(parametros: dict, clave: str) -> None:
    st.button("Reintentar consulta", key=f"boton_{clave}", on_click=_reiniciar_consulta,
              args=(parametros, clave))


def _formato(valor: float | None, unidad: str = "") -> str:
    if valor is None:
        return "—"
    return f"{valor:.1f}".removesuffix(".0").replace(".", ",") + unidad


def _mostrar_pronostico(respuesta: dict) -> bool:
    st.subheader("Próximos días", anchor=False)
    diario = respuesta.get("daily")
    fechas = diario.get("time") if isinstance(diario, dict) else None
    if not isinstance(fechas, list) or not fechas:
        st.caption("Por ahora no pudimos traer el pronóstico.")
        return False

    def valor(clave: str, i: int, unidad: str = "") -> str:
        serie = diario.get(clave)
        dato = serie[i] if isinstance(serie, list) and i < len(serie) else None
        return _formato(dato if type(dato) in (float, int) else None, unidad)

    filas = []
    offset = respuesta.get("utc_offset_seconds", 0)
    zona = timezone(timedelta(seconds=offset)) if type(offset) is int and abs(offset) < 86400 else timezone.utc
    for i, fecha in enumerate(fechas[:3]):
        try:
            fecha_local = datetime.fromtimestamp(fecha, zona).date() if type(fecha) is int else date.fromisoformat(fecha)
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        filas.append({
            "Día": f"{('Hoy', 'Mañana', 'Pasado')[i]} · {fecha_local:%d/%m}",
            "Mín.": valor("temperature_2m_min", i, " °C"),
            "Máx.": valor("temperature_2m_max", i, " °C"),
            "Lluvia estimada": valor("precipitation_sum", i, " mm"),
            "Prob. máx.": valor("precipitation_probability_max", i, " %"),
            "Ráfagas": valor("wind_gusts_10m_max", i, " km/h"),
        })
    if filas:
        st.dataframe(filas, hide_index=True, width="stretch")
        st.caption("Pronóstico de Open-Meteo. La probabilidad indica el momento del día con más chance de precipitación.")
        return True
    st.caption("Por ahora no pudimos traer el pronóstico.")
    return False


def mostrar(lat: float, lon: float, *, pronostico: bool = False) -> open_meteo.TiempoActual | None:
    """Muestra el tiempo de la zona y devuelve la misma estimación para el asistente."""
    with st.container(key="tiempo_actual"):
        st.subheader("El tiempo ahora", anchor=False)
        lat, lon = round(lat, 2), round(lon, 2)
        parametros = open_meteo.parametros(lat, lon, pronostico)
        clave = f"reintento_tiempo_{lat}_{lon}_{pronostico}"
        reintentos = st.session_state.get(clave, 0)
        respuesta = _consultar(parametros)
        if respuesta is None:
            respuesta = consulta_publica.desde_navegador(
                open_meteo.URL, parametros, clave=f"{clave}_{reintentos}", reintentar=True,
            )
            if respuesta is None:
                st.caption("Buscando el tiempo actual…")
                return None
        if not respuesta:
            st.info("La ubicación está identificada. Open-Meteo no entregó datos del tiempo en esta consulta.")
            _boton_reintentar(parametros, clave)
            return None
        try:
            datos = open_meteo.interpretar_respuesta(respuesta)
        except open_meteo.TiempoNoDisponible:
            st.caption("Por ahora no pudimos traer el tiempo actual.")
            if pronostico:
                _mostrar_pronostico(respuesta if isinstance(respuesta, dict) else {})
            _boton_reintentar(parametros, clave)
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
        if pronostico and not _mostrar_pronostico(respuesta):
            _boton_reintentar(parametros, clave)
    return datos
