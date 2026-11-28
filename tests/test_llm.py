from unittest.mock import Mock

import pytest

import llm


@pytest.mark.parametrize("pregunta", ["¿Hizo mucho calor?", "¿Qué puede explicar que mi medición sea distinta?"])
def test_chat_escrito_usa_azure_del_servicio_original_sin_claves(monkeypatch, pregunta):
    monkeypatch.setattr(llm, "configuracion", lambda: {"activo": False})
    azure = Mock(return_value="La estimación representa toda la zona.")
    monkeypatch.setattr(llm, "_azure_original", azure)
    contexto = {"modo": "general"}
    historial = [{"role": "user", "content": "Mi pluviómetro midió 38 mm."}]

    assert llm.ask_tango(contexto, pregunta, historial) == "La estimación representa toda la zona."
    azure.assert_called_once_with(contexto, pregunta, historial)


def test_resumen_inicial_carga_sin_consultar_azure(monkeypatch):
    monkeypatch.setattr(llm, "configuracion", lambda: {"activo": False})
    azure = Mock()
    monkeypatch.setattr(llm, "_azure_original", azure)
    monkeypatch.setattr(llm, "respuesta_por_reglas", lambda *_: "Resumen del clima.")

    assert llm.ask_tango({"modo": "general"}, llm.PEDIDO_INFORME) == "Resumen del clima."
    azure.assert_not_called()


def test_el_chat_avisa_si_usa_una_respuesta_automatica(monkeypatch):
    monkeypatch.setattr(llm, "configuracion", lambda: {"activo": False})
    monkeypatch.setattr(llm, "_azure_original", Mock(side_effect=TimeoutError))
    monkeypatch.setattr(llm, "respuesta_por_reglas", lambda *_: "Revisá cómo está la tierra.")

    respuesta = llm.ask_tango({"modo": "general"}, "¿Qué miro esta semana?", [])
    assert "respuesta automática" in respuesta
    assert "Revisá cómo está la tierra." in respuesta


@pytest.mark.parametrize("pregunta", [
    "¿Quién te creó?",
    "¿Quién hizo esta app?",
    "¿Quiénes son tus creadores?",
    "¿Quién creó Agrotango Aleph?",
    "¿Para qué hackathon te hicieron?",
    "¿Sos de la NASA?",
    "¿Quién sos, Tango?",
])
def test_creditos_de_aleph_salen_de_la_app(monkeypatch, pregunta):
    proveedor = Mock(side_effect=AssertionError("La autoría se responde desde los créditos locales."))
    monkeypatch.setattr(llm, "configuracion", proveedor)

    respuesta = llm.ask_tango({"modo": "general"}, pregunta)
    assert "Santiago Portillo y Thiago Gomez" in respuesta
    assert "Hackathon de Aleph" in respuesta
    assert "Celeste y Blanca Space" not in respuesta
    if "NASA" in pregunta:
        assert "NASA POWER aporta los datos del clima" in respuesta
    proveedor.assert_not_called()


@pytest.mark.parametrize("pregunta", [
    "¿Quién creó la NASA?",
    "¿La lluvia fue la que hizo la costra?",
    "¿Qué hizo la app con los datos diarios?",
])
def test_otras_preguntas_no_se_confunden_con_los_creditos(pregunta):
    assert llm._respuesta_autoria(pregunta) is None


@pytest.fixture
def tiempo_del_lote():
    return {
        "fecha_local": "2026-11-28T12:15:00-03:00", "cielo": "Despejado",
        "temperatura_c": 29.5, "sensacion_c": 33.1, "humedad_pct": 42, "uv": 8.8,
        "nubosidad_pct": 1, "viento_kmh": 8.5, "rafagas_kmh": 28.1,
        "precipitacion_mm": 0, "intervalo_minutos": 15,
    }


def test_respaldo_de_tango_usa_el_tiempo_del_panel(tiempo_del_lote):
    respuesta = llm.respuesta_por_reglas({"tiempo_actual": tiempo_del_lote}, "¿Temperatura, humedad y UV ahora?")
    assert "28/11 a las 12:15" in respuesta
    assert all(dato in respuesta for dato in ("29,5 °C", "42 %", "8,8", "Open-Meteo"))


def test_consultar_un_valor_del_panel_conserva_los_decimales(monkeypatch, tiempo_del_lote):
    configurar = Mock(side_effect=AssertionError("Los valores exactos se leen del panel."))
    monkeypatch.setattr(llm, "configuracion", configurar)
    respuesta = llm.ask_tango({"tiempo_actual": tiempo_del_lote}, "¿Cuál es la sensación térmica?")
    assert "33,1 °C" in respuesta and "29,5 °C" not in respuesta
    configurar.assert_not_called()


def test_pedir_una_explicacion_del_tiempo_usa_azure(monkeypatch, tiempo_del_lote):
    monkeypatch.setattr(llm, "configuracion", lambda: {"activo": False})
    azure = Mock(return_value="La sensación incluye el efecto del viento y la humedad.")
    monkeypatch.setattr(llm, "_azure_original", azure)
    contexto = {"tiempo_actual": tiempo_del_lote}
    pregunta = "¿Por qué la sensación térmica es más alta?"
    assert llm.ask_tango(contexto, pregunta) == azure.return_value
    azure.assert_called_once_with(contexto, pregunta, None)


def test_tango_diferencia_la_falta_de_tiempo_actual_del_historial():
    respuesta = llm.respuesta_por_reglas({"tiempo_actual": None}, "¿Qué tiempo hace ahora?")
    assert "no hay datos del tiempo actual" in respuesta


def test_servicio_original_recibe_el_tiempo_y_la_serie_diaria(monkeypatch, tiempo_del_lote):
    import requests

    llamar = Mock()
    llamar.return_value.json.return_value = {"modo": "ia", "respuesta": "Ahora hacen 29,5 grados."}
    monkeypatch.setattr(requests, "post", llamar)
    contexto = {
        "tiempo_actual": tiempo_del_lote, "ventana": {"dias": 60}, "fecha_analisis": "2026-11-25",
        "cultivo": {"nombre": "Soja"}, "semaforo_general": "amarillo", "score_riesgo_0_100": 29,
        "datos_faltantes": {"dias": 0},
        "indicadores": {
            "lluvia": {"acumulada_mm": 151.4, "normal_mm": 220.9, "porcentaje_de_lo_normal": 69},
            "estres_termico": {"dias": 0, "dias_con_maxima_mayor_a_c": 35},
            "racha_seca": {"dias_seguidos_con_menos_de_1mm": 12},
            "balance_hidrico": {"lluvia_menos_eto_mm": -130.2},
        },
    }

    assert llm._azure_original(contexto, "¿Qué temperatura hace ahora?", None) == "Ahora hacen 29,5 grados."
    solicitud = llamar.call_args.kwargs["json"]
    mensajes = " ".join(turno["texto"] for turno in solicitud["historial"])
    assert all(dato in mensajes for dato in ("Open-Meteo", "29,5 °C", "42 %", "NASA POWER", "151.4 mm"))
