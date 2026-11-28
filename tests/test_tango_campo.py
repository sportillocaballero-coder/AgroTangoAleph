"""Tango responde sobre ESTE campo: sin pronóstico inventado, sin lotes ajenos y con el orden de recorrida."""
from unittest.mock import Mock

import pytest

import llm

CTX = {"modo": "general"}


def _sin_ia(monkeypatch, remoto=None):
    monkeypatch.setattr(llm, "configuracion", lambda: {"activo": False})
    monkeypatch.setattr(llm, "_azure_original", remoto or Mock(side_effect=AssertionError("no debía consultar")))


@pytest.mark.parametrize("pregunta", ["¿Va a llover mañana?", "¿Cuál es el pronóstico?", "¿Llueve pasado mañana?",
                                      "¿Va a helar esta noche?", "¿Qué pasa los próximos días?"])
def test_preguntas_sobre_el_futuro_se_contestan_sin_inventar(monkeypatch, pregunta):
    _sin_ia(monkeypatch)
    assert llm.ask_tango(CTX, pregunta, []) == llm.RESPUESTA_SIN_PRONOSTICO


@pytest.mark.parametrize("pregunta", ["¿Qué miro esta semana?", "¿Hizo frío a la mañana?", "¿Cuánto llovió?"])
def test_preguntas_sobre_lo_que_ya_paso_no_son_pronostico(pregunta):
    assert not llm._FUTURO.search(pregunta)


def test_si_el_servicio_original_nombra_su_campo_de_ejemplo_contestan_las_reglas(monkeypatch):
    _sin_ia(monkeypatch, Mock(return_value="Primero L1, La Loma: en sequía las partes altas se ponen tensas."))
    monkeypatch.setattr(llm, "respuesta_por_reglas", lambda *_: "Revisá la humedad de la tierra.")
    respuesta = llm.ask_tango(CTX, "¿Qué reviso?", [])
    assert respuesta == "Revisá la humedad de la tierra."
    assert "La Loma" not in respuesta


def test_una_respuesta_sobre_este_campo_pasa_tal_cual(monkeypatch):
    _sin_ia(monkeypatch, Mock(return_value="En tu zona llovieron 151 mm, el 69 % de lo habitual."))
    assert llm.ask_tango(CTX, "¿Cuánto llovió?", []) == "En tu zona llovieron 151 mm, el 69 % de lo habitual."


@pytest.mark.parametrize("pregunta", ["¿Qué lote recorro primero?", "¿Por dónde empiezo?", "¿Cuál lote miro antes?"])
def test_reconoce_la_pregunta_de_recorrida(pregunta):
    assert llm.es_pregunta_de_recorrida(pregunta)


def test_la_recorrida_empieza_por_el_lote_con_mas_riesgo(monkeypatch):
    _sin_ia(monkeypatch)
    lotes = [{"nombre": "Lote Norte", "nivel": "amarillo", "score": 30, "celda": (1, 1)},
             {"nombre": "Lote Sur", "nivel": "rojo", "score": 70, "celda": (2, 2)}]
    respuesta = llm.ask_tango({**CTX, "lotes": lotes}, "¿Qué lote recorro primero?", [])
    assert respuesta.startswith("Empezá por Lote Sur (alerta, 70/100)")
    assert "Después Lote Norte (atención, 30/100)" in respuesta


def test_lotes_en_la_misma_zona_no_se_distinguen():
    lotes = [{"nombre": "A", "nivel": "amarillo", "score": 30, "celda": (1, 1)},
             {"nombre": "B", "nivel": "amarillo", "score": 30, "celda": (1, 1)}]
    assert "misma zona de datos" in llm.recorrida_por_reglas(lotes)


def test_un_solo_lote_y_lotes_sin_datos():
    assert "un solo lote" in llm.recorrida_por_reglas([{"nombre": "A", "nivel": "verde", "score": 10}])
    assert "datos suficientes" in llm.recorrida_por_reglas([{"nombre": "A", "nivel": "sin_datos", "score": None}])
