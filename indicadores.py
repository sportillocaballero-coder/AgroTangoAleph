"""Indicadores agroclimáticos de Agrotango.

Funciones puras: no tocan la red ni Streamlit, así se pueden testear con datos armados a mano.
Unidades: lluvia y ETo en mm/día, temperaturas en °C, radiación en MJ/m²/día.
"""
from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

import config

GSC = 0.0820  # constante solar, MJ/m²/min (FAO-56)


# ── Física básica ────────────────────────────────────────────────────────────
def radiacion_extraterrestre(lat_grados: float, dia_del_anio) -> np.ndarray:
    """Radiación solar en el tope de la atmósfera, Ra (MJ/m²/día). FAO-56, ecuación 21."""
    j = np.asarray(dia_del_anio, dtype=float)
    phi = math.radians(lat_grados)
    dr = 1 + 0.033 * np.cos(2 * np.pi * j / 365)              # distancia relativa Tierra-Sol
    delta = 0.409 * np.sin(2 * np.pi * j / 365 - 1.39)        # declinación solar
    ws = np.arccos(np.clip(-math.tan(phi) * np.tan(delta), -1, 1))  # ángulo horario de la puesta de sol
    return (24 * 60 / np.pi) * GSC * dr * (
        ws * math.sin(phi) * np.sin(delta) + math.cos(phi) * np.cos(delta) * np.sin(ws)
    )


def eto_hargreaves(tmax, tmin, ra) -> np.ndarray:
    """Evapotranspiración de referencia (mm/día), Hargreaves-Samani. FAO-56, ecuación 52.

    Ra entra en MJ/m²/día y se pasa a mm/día de agua evaporada multiplicando por 0,408.
    Si falta Tmax o Tmin, el resultado queda NaN (no inventamos).
    """
    tmax = np.asarray(tmax, dtype=float)
    tmin = np.asarray(tmin, dtype=float)
    tmedia = (tmax + tmin) / 2
    amplitud = np.sqrt(np.clip(tmax - tmin, 0, None))
    eto = 0.0023 * (tmedia + 17.8) * amplitud * 0.408 * np.asarray(ra, dtype=float)
    return np.where(np.isnan(eto), np.nan, np.clip(eto, 0, None))


def lluvia_normal_diaria(fechas: pd.DatetimeIndex, lluvia_mensual: dict) -> pd.Series:
    """Lluvia normal (mm) de cada día = promedio histórico de ese mes en mm/día (prorrateo diario)."""
    return pd.Series([lluvia_mensual.get(f.month) for f in fechas], index=fechas, dtype=float)


def racha_seca(lluvia: pd.Series, umbral: float = config.DIA_SECO_MM) -> tuple[int, date | None, date | None]:
    """Racha más larga de días seguidos con lluvia < umbral: (días, fecha inicio, fecha fin).

    Un dato faltante corta la racha: preferimos quedarnos cortos antes que inventar días secos.
    """
    mejor, ini_mejor, fin_mejor = 0, None, None
    actual, ini_actual = 0, None
    for fecha, v in lluvia.items():
        if pd.notna(v) and v < umbral:
            if actual == 0:
                ini_actual = fecha
            actual += 1
            if actual > mejor:
                mejor, ini_mejor, fin_mejor = actual, ini_actual, fecha
        else:
            actual = 0
    a_fecha = lambda f: f.date() if f is not None else None  # noqa: E731
    return mejor, a_fecha(ini_mejor), a_fecha(fin_mejor)


# ── Serie de la ventana ──────────────────────────────────────────────────────
def preparar_serie(df: pd.DataFrame, clima: dict, lat: float, fecha_fin: date, ventana: int) -> pd.DataFrame:
    """Recorta la ventana y agrega Ra, ETo, lluvia normal, balance y acumulados (para gráficos e indicadores)."""
    fin = pd.Timestamp(fecha_fin)
    idx = pd.date_range(fin - pd.Timedelta(days=ventana - 1), fin, freq="D")
    s = df.reindex(idx).copy()  # los días que no vinieron quedan como NaN
    s.index.name = "fecha"
    s["ra"] = radiacion_extraterrestre(lat, idx.day_of_year)
    s["eto"] = eto_hargreaves(s["tmax"], s["tmin"], s["ra"])
    s["lluvia_normal"] = lluvia_normal_diaria(idx, clima["lluvia"])
    s["balance"] = s["lluvia"] - s["eto"]
    # Acumulados solo sobre días con dato de lluvia, así la comparación con lo normal es justa
    con_lluvia = s["lluvia"].notna()
    s["lluvia_acum"] = s["lluvia"].where(con_lluvia, 0).cumsum()
    s["normal_acum"] = s["lluvia_normal"].where(con_lluvia, 0).cumsum()
    s["balance_acum"] = s["balance"].fillna(0).cumsum()
    return s


def _r(x, n: int = 1):
    """Redondeo que deja pasar None/NaN como None (para el JSON de Tango)."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    return round(float(x), n)


def calcular_indicadores(serie: pd.DataFrame, cultivo: str = "soja") -> dict:
    """Los 4 indicadores (más algo de contexto) sobre la serie de la ventana.

    Cada indicador se calcula solo si tiene su dato en al menos MIN_COBERTURA_PCT de los días.
    Si no, queda en None: preferimos decir "no sabemos" antes que dar un número armado con pocos días.
    """
    n = len(serie)
    t_estres = config.CULTIVOS[cultivo]["t_estres"]

    ok_lluvia = serie["lluvia"].notna()
    ok_tmax = serie["tmax"].notna()
    ok_balance = serie["balance"].notna()  # necesita lluvia, máxima y mínima
    dias_lluvia, dias_tmax, dias_balance = int(ok_lluvia.sum()), int(ok_tmax.sum()), int(ok_balance.sum())
    completos = int((ok_lluvia & ok_tmax & serie["tmin"].notna()).sum())

    def alcanza(dias: int) -> bool:
        return n > 0 and 100 * dias / n >= config.MIN_COBERTURA_PCT

    hay_lluvia, hay_calor, hay_balance = alcanza(dias_lluvia), alcanza(dias_tmax), alcanza(dias_balance)

    # 1) Lluvia acumulada vs. lo normal para esas mismas fechas  +  4) racha seca más larga
    lluvia_mm = normal_mm = lluvia_pct = mayor_lluvia = fecha_mayor_lluvia = dias_con_lluvia = None
    racha, racha_ini, racha_fin = None, None, None
    if hay_lluvia:
        lluvia_mm = float(serie.loc[ok_lluvia, "lluvia"].sum())
        valores_normales = serie.loc[ok_lluvia, "lluvia_normal"]
        if valores_normales.notna().all():
            normal_mm = float(valores_normales.sum())
            lluvia_pct = 100 * lluvia_mm / normal_mm if normal_mm > 0.5 else None
        dias_con_lluvia = int((serie["lluvia"] >= config.DIA_SECO_MM).sum())
        mayor_lluvia = float(serie["lluvia"].max())
        fecha_mayor_lluvia = serie["lluvia"].idxmax().date() if mayor_lluvia > 0 else None
        racha, racha_ini, racha_fin = racha_seca(serie["lluvia"])

    # 2) Días de estrés térmico
    dias_estres = dias_estres_30d = tmax_promedio = tmax_pico = fecha_pico = None
    if hay_calor:
        dias_estres = int((serie["tmax"] > t_estres).sum())
        dias_estres_30d = dias_estres * 30 / dias_tmax
        tmax_promedio, tmax_pico = serie["tmax"].mean(), serie["tmax"].max()
        fecha_pico = serie["tmax"].idxmax().date()

    # 3) Balance hídrico simple: lluvia − ETo (Hargreaves)
    eto_mm = balance_mm = balance_mm_dia = None
    if hay_balance:
        eto_mm = float(serie.loc[ok_balance, "eto"].sum())
        balance_mm = float(serie.loc[ok_balance, "balance"].sum())
        balance_mm_dia = balance_mm / dias_balance

    # Faltante = día sin alguno de los tres datos que usamos (lluvia, máxima o mínima)
    faltantes = n - completos

    return {
        "ventana_dias": n,
        "desde": serie.index[0].date().isoformat(),
        "hasta": serie.index[-1].date().isoformat(),
        "lluvia_mm": _r(lluvia_mm),
        "lluvia_normal_mm": _r(normal_mm),
        "lluvia_pct": _r(lluvia_pct, 0),
        "dias_con_lluvia": dias_con_lluvia,
        "mayor_lluvia_mm": _r(mayor_lluvia),
        "fecha_mayor_lluvia": fecha_mayor_lluvia.isoformat() if fecha_mayor_lluvia else None,
        "t_estres": t_estres,
        "dias_estres": dias_estres,
        "dias_estres_30d": _r(dias_estres_30d),
        "tmax_promedio": _r(tmax_promedio),
        "tmax_pico": _r(tmax_pico),
        "fecha_tmax_pico": fecha_pico.isoformat() if fecha_pico else None,
        "eto_mm": _r(eto_mm),
        "balance_mm": _r(balance_mm),
        "balance_mm_dia": _r(balance_mm_dia, 2),
        "racha_seca": racha,
        "racha_seca_desde": racha_ini.isoformat() if racha_ini else None,
        "racha_seca_hasta": racha_fin.isoformat() if racha_fin else None,
        "dias_con_dato": {"lluvia": dias_lluvia, "maxima": dias_tmax, "agua": dias_balance},
        "dias_completos": completos,
        "dias_faltantes": faltantes,
        "faltantes_pct": _r(100 * faltantes / n if n else 100, 0),
    }


# ── Semáforo y score ─────────────────────────────────────────────────────────
def nivel_indicador(nombre: str, valor) -> str:
    """Color de un indicador según config.UMBRALES."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return "sin_datos"
    u = config.UMBRALES[nombre]
    if nombre == "lluvia_pct":
        if valor < u["rojo"]:
            return "rojo"
        if valor < u["amarillo"] or valor > u["exceso"]:
            return "amarillo"
        return "verde"
    if nombre == "balance_mm_dia":  # más negativo = peor
        return "rojo" if valor <= u["rojo"] else "amarillo" if valor <= u["amarillo"] else "verde"
    # dias_estres_30d y racha_seca: más alto = peor
    return "rojo" if valor >= u["rojo"] else "amarillo" if valor >= u["amarillo"] else "verde"


def _riesgo(valor: float, sin_riesgo: float, riesgo_max: float) -> float:
    """Interpola linealmente a 0-100 (sirve para escalas crecientes o decrecientes)."""
    t = (valor - sin_riesgo) / (riesgo_max - sin_riesgo)
    return 100 * min(max(t, 0.0), 1.0)


NOMBRES_INDICADORES = {"lluvia_pct": "la comparación de lluvia", "dias_estres_30d": "los días de mucho calor",
                       "balance_mm_dia": "la lluvia frente a la demanda de agua", "racha_seca": "los días secos seguidos"}


def evaluar(ind: dict) -> dict:
    """Semáforo global, score de riesgo 0-100 y el color de cada indicador.

    Sin datos suficientes no hay color: si los indicadores evaluados no llegan a MIN_PESO_EVALUADO
    del puntaje, el resultado es "sin_datos" (se muestra como «Datos insuficientes»).
    """
    R = config.RIESGO_RANGOS
    niveles = {k: nivel_indicador(k, ind.get(k)) for k in NOMBRES_INDICADORES}

    riesgos = {}
    if ind.get("lluvia_pct") is not None:
        p = ind["lluvia_pct"]
        riesgos["lluvia"] = max(_riesgo(p, *R["lluvia_pct"]), _riesgo(p, *R["lluvia_exceso_pct"]))
    if ind.get("balance_mm_dia") is not None:
        riesgos["balance"] = _riesgo(ind["balance_mm_dia"], *R["balance_mm_dia"])
    if ind.get("racha_seca") is not None:
        riesgos["racha"] = _riesgo(ind["racha_seca"], *R["racha_seca"])
    if ind.get("dias_estres_30d") is not None:
        riesgos["estres"] = _riesgo(ind["dias_estres_30d"], *R["dias_estres_30d"])

    peso_total = sum(config.PESOS[k] for k in riesgos)
    if peso_total < config.MIN_PESO_EVALUADO - 1e-9:
        n, completos = ind.get("ventana_dias", 0), ind.get("dias_completos", 0)
        return {"nivel": "sin_datos", "score": None, "niveles": niveles, "riesgos": {}, "advertencias": [
            f"Datos insuficientes para evaluar: solo {completos} de {n} días tienen lluvia y temperaturas "
            "completas."]}

    # Promedio ponderado, renormalizando si falta algún indicador
    score = round(sum(config.PESOS[k] * v for k, v in riesgos.items()) / peso_total)

    c = config.CORTES_SCORE
    nivel = "rojo" if score >= c["rojo"] else "amarillo" if score >= c["amarillo"] else "verde"
    rojos = sum(1 for v in niveles.values() if v == "rojo")
    if rojos >= 2:
        nivel = "rojo"          # dos indicadores en rojo ya es alerta, diga lo que diga el promedio
    elif rojos == 1 and nivel == "verde":
        nivel = "amarillo"      # uno solo en rojo no puede quedar en verde

    advertencias = []
    sin_evaluar = [NOMBRES_INDICADORES[k] for k, v in niveles.items() if v == "sin_datos"]
    if sin_evaluar:
        advertencias.append("No alcanzan los datos para evaluar " + " ni ".join(sin_evaluar) + ".")
    # Días que faltan en lo que sí se evaluó (lo que no se evaluó ya tiene su aviso arriba)
    n, con_dato = ind.get("ventana_dias", 0), ind.get("dias_con_dato", {})
    grupos = {"lluvia": ("lluvia", "racha"), "maxima": ("estres",), "agua": ("balance",)}
    faltan_evaluados = max((n - con_dato.get(g, n) for g, usan in grupos.items() if set(usan) & set(riesgos)),
                           default=0)
    if n and 100 * faltan_evaluados / n > config.MAX_FALTANTES_PCT:
        advertencias.append(f"Faltan datos en {faltan_evaluados} de {n} días: tomalo con pinzas.")
    if ind.get("lluvia_pct") is not None and ind["lluvia_pct"] > config.UMBRALES["lluvia_pct"]["exceso"]:
        advertencias.append("Llovió mucho más de lo normal: ojo con anegamientos y piso para las máquinas.")

    return {"nivel": nivel, "score": score, "niveles": niveles,
            "riesgos": {k: round(v) for k, v in riesgos.items()}, "advertencias": advertencias,
            "dias_faltantes_evaluados": faltan_evaluados}


# ── Paquete de datos para Tango ──────────────────────────────────────────────
def contexto_tango(ind: dict, ev: dict, *, lat: float, lon: float, fecha: date, cultivo: str,
                   clima_periodo: str = "", origen: str = "nasa", modo: str = "general") -> dict:
    """Todo lo que Tango puede usar, en un dict serializable a JSON. Nada más."""
    c = config.CULTIVOS[cultivo]
    return {
        "modo": modo,
        "lote": {"lat": round(lat, 4), "lon": round(lon, 4),
                 "escala": "zona de ~50 km (celda de NASA POWER), no el lote puntual"},
        "fecha_analisis": fecha.isoformat(),
        "ventana": {"dias": ind["ventana_dias"], "desde": ind["desde"], "hasta": ind["hasta"]},
        "cultivo": {"nombre": c["nombre"], "periodo_critico": c["periodo_critico"]},
        "indicadores": {
            "lluvia": {"acumulada_mm": ind["lluvia_mm"], "normal_mm": ind["lluvia_normal_mm"],
                       "porcentaje_de_lo_normal": ind["lluvia_pct"], "dias_con_lluvia": ind["dias_con_lluvia"],
                       "mayor_lluvia_mm": ind["mayor_lluvia_mm"], "fecha_mayor_lluvia": ind["fecha_mayor_lluvia"],
                       "semaforo": ev["niveles"]["lluvia_pct"]},
            "estres_termico": {"dias_con_maxima_mayor_a_c": ind["t_estres"], "dias": ind["dias_estres"],
                               "dias_cada_30": ind["dias_estres_30d"], "maxima_promedio_c": ind["tmax_promedio"],
                               "maxima_pico_c": ind["tmax_pico"], "fecha_pico": ind["fecha_tmax_pico"],
                               "semaforo": ev["niveles"]["dias_estres_30d"]},
            "balance_hidrico": {"lluvia_menos_eto_mm": ind["balance_mm"], "eto_mm": ind["eto_mm"],
                                "promedio_mm_por_dia": ind["balance_mm_dia"],
                                "metodo_eto": "Hargreaves (Tmax, Tmin y radiación extraterrestre)",
                                "semaforo": ev["niveles"]["balance_mm_dia"]},
            "racha_seca": {"dias_seguidos_con_menos_de_1mm": ind["racha_seca"],
                           "desde": ind["racha_seca_desde"], "hasta": ind["racha_seca_hasta"],
                           "semaforo": ev["niveles"]["racha_seca"]},
        },
        "semaforo_general": ev["nivel"],
        "score_riesgo_0_100": ev["score"],
        "score_componentes": {k: {"riesgo_0_100": v, "peso": config.PESOS[k]} for k, v in ev["riesgos"].items()},
        "datos_faltantes": {"dias": ind["dias_faltantes"], "porcentaje": ind["faltantes_pct"],
                            "dias_completos": ind["dias_completos"],
                            "dias_en_lo_evaluado": ev.get("dias_faltantes_evaluados", 0)},
        "datos_suficientes": ev["nivel"] != "sin_datos",
        "advertencias": ev["advertencias"],
        "fuente": {"datos": "NASA POWER (diario, comunidad AG)" + (" — copia guardada offline" if origen == "respaldo" else ""),
                   "normal": f"climatología mensual NASA POWER {clima_periodo}".strip()},
    }


def analizar(df: pd.DataFrame, clima: dict, *, lat: float, fecha_fin: date, ventana: int, cultivo: str):
    """Atajo: serie + indicadores + evaluación."""
    serie = preparar_serie(df, clima, lat, fecha_fin, ventana)
    ind = calcular_indicadores(serie, cultivo)
    return serie, ind, evaluar(ind)


def evolucion_riesgo(df: pd.DataFrame, clima: dict, *, lat: float, fecha_fin: date, cultivo: str,
                     dias: int = config.EVOLUCION_DIAS, ventana: int = config.EVOLUCION_VENTANA) -> pd.DataFrame:
    """Score y semáforo día a día (ventana móvil), para ver desde cuándo viene la alerta."""
    filas = []
    primer_dato = df.index[0]
    for k in range(dias - 1, -1, -1):
        f = fecha_fin - timedelta(days=k)
        if pd.Timestamp(f) - pd.Timedelta(days=ventana - 1) < primer_dato:
            continue  # no hay datos suficientes para esa fecha
        _, _, ev = analizar(df, clima, lat=lat, fecha_fin=f, ventana=ventana, cultivo=cultivo)
        filas.append({"fecha": pd.Timestamp(f), "score": ev["score"], "nivel": ev["nivel"]})
    return pd.DataFrame(filas, columns=["fecha", "score", "nivel"]).set_index("fecha")


def alerta_desde(evol: pd.DataFrame, nivel: str = "rojo") -> date | None:
    """Si el último día está en `nivel`, desde qué fecha viene así sin cortes."""
    if evol.empty or evol["nivel"].iloc[-1] != nivel:
        return None
    desde = evol.index[-1]
    for fecha, n in evol["nivel"].iloc[::-1].items():
        if n != nivel:
            break
        desde = fecha
    return desde.date()


# ── Prueba rápida (paso 2): caso Pergamino ───────────────────────────────────
if __name__ == "__main__":
    import json

    import nasa_power

    caso = config.CASO_PERGAMINO
    df, origen = nasa_power.diario(caso["lat"], caso["lon"],
                                   caso["fecha"] - timedelta(days=config.VENTANA_MAX - 1), caso["fecha"])
    clima, _ = nasa_power.climatologia(caso["lat"], caso["lon"])
    for v in config.VENTANAS:
        _, ind, ev = analizar(df, clima, lat=caso["lat"], fecha_fin=caso["fecha"], ventana=v, cultivo=caso["cultivo"])
        print(f"\n── Ventana {v} días ({ind['desde']} a {ind['hasta']}) · datos: {origen}")
        print(f"  Lluvia: {ind['lluvia_mm']} mm vs {ind['lluvia_normal_mm']} normal → {ind['lluvia_pct']} %  [{ev['niveles']['lluvia_pct']}]")
        print(f"  Estrés térmico: {ind['dias_estres']} días > {ind['t_estres']} °C  [{ev['niveles']['dias_estres_30d']}]")
        print(f"  Balance: {ind['balance_mm']} mm ({ind['balance_mm_dia']} mm/día, ETo {ind['eto_mm']} mm)  [{ev['niveles']['balance_mm_dia']}]")
        print(f"  Racha seca: {ind['racha_seca']} días ({ind['racha_seca_desde']} a {ind['racha_seca_hasta']})  [{ev['niveles']['racha_seca']}]")
        print(f"  ⇒ SEMÁFORO {ev['nivel'].upper()} · score {ev['score']}/100 · riesgos {ev['riesgos']}")
    ctx = contexto_tango(ind, ev, lat=caso["lat"], lon=caso["lon"], fecha=caso["fecha"], cultivo=caso["cultivo"],
                         clima_periodo=clima.get("periodo", ""), origen=origen)
    print("\nJSON para Tango:\n" + json.dumps(ctx, ensure_ascii=False, indent=1)[:1500])
