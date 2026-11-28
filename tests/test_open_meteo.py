from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest
import requests

import open_meteo


def test_condiciones_con_cero_y_hora_local():
    ahora = datetime(2026, 11, 28, 15, 17, tzinfo=timezone.utc)
    resultado = open_meteo._interpretar({
        "utc_offset_seconds": -10800,
        "current": {
            "time": (ahora - timedelta(minutes=2)).timestamp(),
            "interval": 900, "weather_code": 0, "temperature_2m": 29.5,
            "apparent_temperature": 33.1, "relative_humidity_2m": 42, "cloud_cover": 1,
            "wind_speed_10m": 8.5, "wind_gusts_10m": 28.1, "precipitation": 0, "uv_index": 0,
        },
    }, ahora)
    assert resultado.cielo == "Despejado"
    assert resultado.fecha_local.strftime("%H:%M %z") == "12:15 -0300"
    assert resultado.temperatura_c == 29.5 and resultado.sensacion_c == 33.1
    assert resultado.uv == 0 and resultado.precipitacion_mm == 0
    assert resultado.intervalo_minutos == 15
    contexto = resultado.como_contexto()
    assert contexto["fecha_local"] == "2026-11-28T12:15:00-03:00"
    assert contexto["fuente"] == "Open-Meteo"


def test_conserva_datos_disponibles_si_falta_el_indice_uv():
    ahora = datetime.now(timezone.utc)
    resultado = open_meteo._interpretar({
        "utc_offset_seconds": -10800,
        "current": {"time": ahora.timestamp(), "weather_code": 3, "temperature_2m": 13.0, "uv_index": None},
    }, ahora)
    assert resultado.uv is None
    assert resultado.cielo == "Cubierto" and resultado.temperatura_c == 13.0


@pytest.mark.parametrize(("antiguedad", "temperatura"), [(61, 20), (0, "sin dato"), (-16, 20)])
def test_descarta_horarios_fuera_de_rango_y_respuestas_sin_datos(antiguedad, temperatura):
    ahora = datetime.now(timezone.utc)
    with pytest.raises(open_meteo.TiempoNoDisponible):
        open_meteo._interpretar({
            "utc_offset_seconds": -10800,
            "current": {"time": (ahora - timedelta(minutes=antiguedad)).timestamp(), "temperature_2m": temperatura},
        }, ahora)


def test_una_caida_del_proveedor_se_puede_manejar_en_la_pagina(monkeypatch):
    monkeypatch.setattr(open_meteo.requests, "get", Mock(side_effect=requests.Timeout))
    with pytest.raises(open_meteo.TiempoNoDisponible):
        open_meteo.obtener(-32.95, -60.65)
