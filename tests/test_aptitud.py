import json

import pytest

import aptitud
import llm
import lotes


def test_ladera_se_distingue_del_semaforo_y_tango_usa_la_restriccion():
    relieve = aptitud.interpretar_relieve({"elevation": [2000, 2081, 2162] * 3})
    assert relieve and relieve.pendiente_pct == pytest.approx(45)
    resultado = aptitud.evaluar(relieve, 110, "Con riego", "soja")
    assert resultado.nivel == "restriccion"
    assert "maquinaria" in resultado.titulo
    ctx = {"aptitud": {"titulo": resultado.titulo, "detalle": resultado.detalle}}
    assert "esta ladera" in llm.ask_tango(ctx, "¿Puedo sembrar acá?")


def test_un_valle_arido_distingue_secano_de_riego_y_de_datos_faltantes():
    valle = aptitud.Relieve(2400, 5)
    assert aptitud.evaluar(valle, 120, "Secano", "maíz").nivel == "restriccion"
    assert aptitud.evaluar(valle, 120, "Con riego", "maíz").nivel == "revisar"
    assert aptitud.evaluar(valle, 850, "Con riego", "maíz").nivel == "sin_restriccion"
    assert aptitud.evaluar(None, 850, "Secano", "maíz").nivel == "sin_datos"
    assert aptitud.interpretar_relieve({"elevation": [None] * 9}) is None
    assert aptitud.lluvia_anual({"lluvia": {mes: 2 for mes in range(1, 13)}}) == 730
    assert aptitud.lluvia_anual({"lluvia": {1: 2}}) is None


def test_ficha_recupera_el_manejo_y_rechaza_coordenadas_invalidas():
    original = {"nombre": "Lote norte", "lat": -23.73, "lon": -65.49, "riego": "Secano",
                "suelo": "Franco", "cultivo": "trigo", "fecha_siembra": "2026-10-01"}
    ficha = lotes.leer_ficha(json.dumps({"lote": original}).encode())
    assert ficha["riego"] == "Secano" and ficha["cultivo"] == "trigo"
    assert ficha["fecha_siembra"].isoformat() == "2026-10-01"
    with pytest.raises(ValueError, match="archivo JSON"):
        lotes.leer_ficha(json.dumps({"lote": {**original, "lat": 123}}).encode())
