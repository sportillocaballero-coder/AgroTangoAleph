"""Tests de indicadores.py. Correr con:  python -m pytest -q

El test del caso Pergamino usa el respaldo offline de data/respaldo/ (lo genera `python nasa_power.py`),
así no depende de internet.
"""
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import config  # noqa: E402
import indicadores as ind  # noqa: E402
import nasa_power  # noqa: E402

CLIMA_PLANO = {"lluvia": {m: 3.0 for m in range(1, 13)}, "tmax": {m: 30.0 for m in range(1, 13)}}


def _df(dias, lluvia, tmax=30.0, tmin=15.0, fin=date(2023, 1, 15)):
    idx = pd.date_range(end=pd.Timestamp(fin), periods=dias, freq="D")
    return pd.DataFrame({"lluvia": lluvia, "tmax": tmax, "tmin": tmin}, index=idx)


def test_ra_ejemplo_fao56():
    # FAO-56, ejemplo 8: 20° S, 3 de septiembre (día 246) → Ra = 32,2 MJ/m²/día
    assert ind.radiacion_extraterrestre(-20, 246) == pytest.approx(32.2, abs=0.1)


def test_ra_verano_mayor_que_invierno_en_el_sur():
    assert ind.radiacion_extraterrestre(-33, 15) > 2 * ind.radiacion_extraterrestre(-33, 180)


def test_eto_hargreaves_rango_razonable():
    ra = ind.radiacion_extraterrestre(-33, 15)  # enero en la pampa húmeda
    eto = ind.eto_hargreaves(32, 18, ra)
    assert 5 < float(eto) < 8
    assert np.isnan(ind.eto_hargreaves(np.nan, 18, ra))


def test_lluvia_normal_prorrateada():
    fechas = pd.date_range("2023-01-30", "2023-02-02")
    normal = ind.lluvia_normal_diaria(fechas, {1: 4.0, 2: 5.0})
    assert list(normal) == [4.0, 4.0, 5.0, 5.0]


def test_racha_seca_con_faltante_que_corta():
    s = pd.Series([0, 0, 5, 0, 0, 0, np.nan, 0, 0.5], index=pd.date_range("2023-01-01", periods=9))
    dias, desde, hasta = ind.racha_seca(s)
    assert dias == 3 and desde == date(2023, 1, 4) and hasta == date(2023, 1, 6)


def test_lote_normal_da_verde():
    df = _df(60, lluvia=[3.0, 0.0, 6.0] * 20, tmax=28, tmin=15)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=date(2023, 1, 15), ventana=60, cultivo="soja")
    assert i["lluvia_pct"] == pytest.approx(100, abs=1)
    assert i["racha_seca"] == 1
    assert ev["nivel"] == "verde"


def test_sequia_con_calor_da_rojo():
    df = _df(60, lluvia=0.0, tmax=38, tmin=20)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=date(2023, 1, 15), ventana=30, cultivo="maiz")
    assert i["lluvia_pct"] == 0 and i["dias_estres"] == 30 and i["racha_seca"] == 30
    assert ev["nivel"] == "rojo" and ev["score"] >= 90


def test_exceso_de_lluvia_avisa():
    df = _df(30, lluvia=12.0)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=date(2023, 1, 15), ventana=30, cultivo="soja")
    assert ev["niveles"]["lluvia_pct"] == "amarillo"
    assert any("anegamiento" in a for a in ev["advertencias"])


def test_no_compara_lluvia_con_un_promedio_mensual_incompleto():
    df = _df(30, lluvia=3)
    _, i, ev = ind.analizar(df, {"lluvia": {1: 3}}, lat=-33, fecha_fin=date(2023, 1, 15),
                           ventana=30, cultivo="soja")
    assert i["lluvia_mm"] == 90 and i["lluvia_pct"] is None
    assert ev["niveles"]["lluvia_pct"] == "sin_datos"


def test_datos_faltantes_se_informan():
    lluvia = [3.0] * 10 + [np.nan] * 20
    df = _df(30, lluvia=lluvia)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=date(2023, 1, 15), ventana=30, cultivo="soja")
    assert i["faltantes_pct"] == pytest.approx(67, abs=1)
    assert ev["advertencias"]


def test_caso_pergamino_da_rojo():
    caso = config.CASO_PERGAMINO
    diario = nasa_power._leer_respaldo("diario", caso["lat"], caso["lon"])
    clima = nasa_power._leer_respaldo("clima", caso["lat"], caso["lon"])
    if not diario or not clima:
        pytest.skip("Falta el respaldo offline: correr `python nasa_power.py`")
    inicio = caso["fecha"] - timedelta(days=config.VENTANA_MAX - 1)
    df = nasa_power._diario_a_df(nasa_power._recortar_diario(diario, inicio, caso["fecha"]))
    clima = nasa_power._clima_a_dict(clima)
    for ventana in config.VENTANAS:
        _, i, ev = ind.analizar(df, clima, lat=caso["lat"], fecha_fin=caso["fecha"], ventana=ventana,
                                cultivo=caso["cultivo"])
        assert ev["nivel"] == "rojo", f"ventana {ventana}: {ev}"
        assert i["lluvia_pct"] < 50
        assert ev["score"] >= config.CORTES_SCORE["rojo"]


# ── Confiabilidad del semáforo: sin datos suficientes no hay color ───────────
FIN = date(2023, 1, 15)
NAN = float("nan")


def test_un_solo_dia_completo_no_da_color():
    # Antes daba rojo 80/100 con un solo día de 30
    df = _df(30, lluvia=[NAN] * 29 + [0.0], tmax=[NAN] * 29 + [38.0], tmin=[NAN] * 29 + [20.0])
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=FIN, ventana=30, cultivo="soja")
    assert ev["nivel"] == "sin_datos" and ev["score"] is None
    assert i["faltantes_pct"] == pytest.approx(97, abs=1)
    assert i["lluvia_pct"] is None and i["dias_estres_30d"] is None and i["balance_mm_dia"] is None
    assert any("insuficientes" in a for a in ev["advertencias"])


def test_los_faltantes_cuentan_la_temperatura_minima():
    # Antes informaba 0 % de faltantes aunque faltaran 29 mínimas
    df = _df(30, lluvia=[3.0, 0.0, 6.0] * 10, tmax=30.0, tmin=[15.0] + [NAN] * 29)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=FIN, ventana=30, cultivo="soja")
    assert i["faltantes_pct"] == pytest.approx(97, abs=1)
    assert i["balance_mm_dia"] is None and ev["niveles"]["balance_mm_dia"] == "sin_datos"
    assert ev["nivel"] != "sin_datos"  # lluvia, días secos y calor tienen todos sus días
    assert ev["advertencias"]


def test_sin_temperaturas_no_alcanza_para_un_color():
    df = _df(30, lluvia=[3.0, 0.0, 6.0] * 10, tmax=NAN, tmin=NAN)
    _, i, ev = ind.analizar(df, CLIMA_PLANO, lat=-33, fecha_fin=FIN, ventana=30, cultivo="soja")
    assert ev["nivel"] == "sin_datos"


def test_con_pocos_dias_faltantes_si_da_color():
    lluvia = [3.0, 0.0, 6.0] * 10
    for k in (3, 9, 15, 21, 27):  # 25 de 30 días completos (83 %)
        lluvia[k] = NAN
    _, i, ev = ind.analizar(_df(30, lluvia=lluvia), CLIMA_PLANO, lat=-33, fecha_fin=FIN, ventana=30, cultivo="soja")
    assert ev["nivel"] in ("verde", "amarillo", "rojo") and ev["score"] is not None
    assert i["faltantes_pct"] == pytest.approx(17, abs=1)
    assert any("5 de 30 días" in a for a in ev["advertencias"])  # da color, pero avisa


def test_la_evolucion_no_inventa_colores_donde_faltan_datos():
    lluvia = [NAN] * 40 + [3.0, 0.0, 6.0] * 10
    evol = ind.evolucion_riesgo(_df(70, lluvia=lluvia), CLIMA_PLANO, lat=-33, fecha_fin=FIN, cultivo="soja",
                                dias=40, ventana=30)
    assert evol["nivel"].iloc[0] == "sin_datos" and pd.isna(evol["score"].iloc[0])
    assert evol["nivel"].iloc[-1] != "sin_datos"


def test_el_grafico_de_agua_coincide_con_la_tarjeta():
    import graficos

    tmin = [15.0] * 30
    tmin[5] = tmin[12] = NAN  # dos días sin mínima: no se puede calcular cuánto se evaporó
    serie, i, _ = ind.analizar(_df(30, lluvia=[3.0, 0.0, 6.0] * 10, tmin=tmin), CLIMA_PLANO, lat=-33,
                               fecha_fin=FIN, ventana=30, cultivo="soja")
    fig = graficos.balance(serie)
    eto_final, lluvia_final = fig.data[0].y[-1], fig.data[1].y[-1]
    assert lluvia_final - eto_final == pytest.approx(i["balance_mm"], abs=0.1)
