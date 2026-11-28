from datetime import date

import pandas as pd

import simulador


def test_pergamino_alerta_solo_con_datos_hasta_el_corte():
    campana = simulador.Campana(2022)
    diario, clima = simulador.cargar(campana)
    fecha = date(2023, 1, 15)
    hasta, serie, indicadores, evaluacion, curva, alerta = simulador.reproducir(diario, clima, campana, fecha, "soja")

    assert hasta == date(2023, 1, 12) and serie.index.max().date() == hasta
    assert evaluacion["nivel"] == "rojo" and alerta < fecha
    assert curva.index.max().date() == fecha

    alterado = diario.copy()
    alterado.loc[alterado.index > pd.Timestamp(hasta), ["lluvia", "tmax", "tmin"]] = 1000.0
    _, _, recalculados, nueva, nueva_curva, nueva_alerta = simulador.reproducir(alterado, clima, campana, fecha, "soja")
    pd.testing.assert_frame_equal(curva, nueva_curva)
    assert indicadores == recalculados and evaluacion == nueva and alerta == nueva_alerta
    assert simulador.reproducir(diario, clima, campana, campana.inicio, "soja")[-1] is None


def test_referencia_ignora_meses_futuros_y_el_resumen_anual():
    valores = {
        f"{anio}{mes:02}": 3.0
        for anio in range(simulador.ANIO_BASE_INICIO, simulador.ANIO_BASE_FIN + 1)
        for mes in range(1, 13)
    }
    valores["201713"] = valores["201801"] = 999.9
    assert simulador.normal_previa(valores)["lluvia"] == {mes: 3.0 for mes in range(1, 13)}
