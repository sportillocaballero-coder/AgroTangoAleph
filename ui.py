"""Piezas de interfaz que comparten las secciones de Agrotango (Inicio, Mi campo e Información)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

import config
import indicadores
import nasa_power

RAIZ = Path(__file__).parent
ICONO = RAIZ / "assets" / "icono.png"   # logo del encabezado y de la pestaña del navegador
AVATAR_TANGO = str(RAIZ / "assets" / "tango.svg")
AVATAR_PERSONA = str(RAIZ / "assets" / "persona.svg")

PAGINA_INICIO = "paginas/inicio.py"
PAGINA_CAMPO = "paginas/mi_campo.py"
PAGINA_INFO = "paginas/informacion.py"
PAGINA_SIMULADOR = "paginas/simulador_campanas.py"


# ── Formato ──────────────────────────────────────────────────────────────────
def html(fragmento: str) -> None:
    """Muestra HTML propio. Saca la sangría para que el Markdown no lo tome como bloque de código."""
    st.markdown(re.sub(r"\n\s*", " ", fragmento), unsafe_allow_html=True, anchors=False)


def num(x, dec: int = 0) -> str:
    """Número con formato argentino (1.234,5)."""
    if x is None:
        return "—"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ddmm(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso else "—"


def titulo(texto: str, bajada: str = "") -> None:
    html(f'<h1 class="titulo">{texto}</h1>' + (f'<p class="bajada">{bajada}</p>' if bajada else ""))


def subtitulo(texto: str) -> None:
    html(f'<h2 class="subtitulo">{texto}</h2>')


# ── Lotes guardados en la sesión ─────────────────────────────────────────────
def lote_activo() -> dict | None:
    lotes = st.session_state.get("lotes", [])
    i = st.session_state.get("lote_activo", 0)
    if not lotes:
        return None
    return lotes[i] if isinstance(i, int) and 0 <= i < len(lotes) else lotes[0]


# ── Análisis ─────────────────────────────────────────────────────────────────
@dataclass
class Analisis:
    serie: pd.DataFrame
    ind: dict
    ev: dict
    evol: pd.DataFrame
    desde_rojo: date | None
    fin: date
    fecha: date
    origen: str
    clima: dict


@st.cache_data(show_spinner=False, max_entries=128)
def _evolucion(df, clima, lat: float, fin: date, cultivo: str):
    return indicadores.evolucion_riesgo(df, clima, lat=lat, fecha_fin=fin, cultivo=cultivo)


def analizar_lote(lote: dict, ventana: int, cultivo: str) -> Analisis | str:
    """Análisis del clima del lote o, si no se puede, un mensaje corto para mostrar."""
    lat, lon = float(lote["lat"]), float(lote["lon"])
    fecha = nasa_power.fecha_actual()
    try:
        with st.spinner("Buscando el clima de tu zona…"):
            df, origen = nasa_power.obtener_diario(lat, lon, fecha)
            clima, _ = nasa_power.obtener_climatologia(lat, lon)
    except nasa_power.NasaPowerError as e:
        return str(e)
    con_datos = df.dropna(subset=["lluvia", "tmax", "tmin"], how="all")
    if con_datos.empty:
        return "Faltan datos de lluvia o temperatura para esta zona."
    fin = min(fecha, con_datos.index[-1].date())
    if (fecha - fin).days > config.MAX_DIAS_RESPALDO:
        return f"Los datos más recientes de esta zona son del {fin:%d/%m/%Y}. Por ahora no alcanzan para un semáforo actual."
    serie, ind, ev = indicadores.analizar(df, clima, lat=lat, fecha_fin=fin, ventana=ventana, cultivo=cultivo)
    evol = _evolucion(df, clima, lat, fin, cultivo)
    return Analisis(serie, ind, ev, evol, indicadores.alerta_desde(evol), fin, fecha, origen, clima)


def nota_datos(a: Analisis) -> None:
    """Una sola línea con la fecha de los datos (y si son de la copia guardada)."""
    texto = f"Estimación de la zona (~50 km) · NASA POWER hasta el {a.fin:%d/%m/%Y}"
    if a.ind["dias_completos"] < a.ind["ventana_dias"]:
        texto += f" · {a.ind['dias_completos']} de {a.ind['ventana_dias']} días completos"
    if a.origen == "respaldo":
        texto += " · sin conexión: usamos datos guardados"
    st.caption(texto)


# ── Semáforo, tarjetas y score ───────────────────────────────────────────────
def semaforo(ev: dict, chico: bool = False) -> None:
    n = ev["nivel"]
    info = config.NIVELES[n]
    luces = "".join(f'<span class="luz{" on" if c == n else ""}" style="--l:{config.NIVELES[c]["color"]}"></span>'
                    for c in ("rojo", "amarillo", "verde"))
    html(f"""
    <div class="semaforo{' chico' if chico else ''}" style="--c:{info['color']}" role="status">
      <div class="luces" aria-hidden="true">{luces}</div>
      <div>
        <div class="sem-titulo">{info['titulo']}</div>
        <div class="sem-frase">{info['frase']}</div>
      </div>
    </div>""")


def _tarjeta(titulo: str, valor: str, unidad: str, detalle: str, nivel: str) -> str:
    info = config.NIVELES[nivel]
    return (f'<div class="tarjeta" style="--c:{info["color"]}">'
            f'<div class="t-titulo">{titulo}</div>'
            f'<div class="t-valor">{valor}<span class="t-unidad">{unidad}</span></div>'
            f'<div class="t-detalle">{detalle}</div>'
            f'<div class="t-chip"><i></i>{info["titulo"]}</div></div>')


def tarjetas(ind: dict, ev: dict) -> None:
    nv, n = ev["niveles"], ind["ventana_dias"]
    con_dato = ind.get("dias_con_dato", {})

    def faltan(clave: str) -> str:
        return f"Hay datos de {con_dato.get(clave, 0)} de {n} días"

    if ind["lluvia_pct"] is not None:
        lluvia = _tarjeta("Lluvia", num(ind["lluvia_pct"]), "%", f"de lo habitual · cayeron {num(ind['lluvia_mm'])} mm",
                          nv["lluvia_pct"])
    elif ind["lluvia_mm"] is not None:  # hay datos, pero no se puede comparar con lo habitual
        lluvia = _tarjeta("Lluvia", num(ind["lluvia_mm"]), "mm", "Sin comparación con lo habitual", "sin_datos")
    else:
        lluvia = _tarjeta("Lluvia", "—", "", faltan("lluvia"), "sin_datos")

    if ind["dias_estres"] is not None:
        calor = _tarjeta("Días de mucho calor", str(ind["dias_estres"]), "días", f"con más de {ind['t_estres']} °C",
                         nv["dias_estres_30d"])
    else:
        calor = _tarjeta("Días de mucho calor", "—", "", faltan("maxima"), "sin_datos")

    if ind["balance_mm"] is not None:
        agua = _tarjeta("Lluvia y demanda de agua", num(ind["balance_mm"]), "mm", "lluvia menos la demanda estimada del clima",
                        nv["balance_mm_dia"])
    else:
        agua = _tarjeta("Lluvia y demanda de agua", "—", "", faltan("agua"), "sin_datos")

    if ind["racha_seca"] is not None:
        secos = _tarjeta("Días secos seguidos", str(ind["racha_seca"]), "días", "sin lluvia que sirva (menos de 1 mm)",
                         nv["racha_seca"])
    else:
        secos = _tarjeta("Días secos seguidos", "—", "", faltan("lluvia"), "sin_datos")

    html('<div class="tarjetas">' + lluvia + calor + agua + secos + "</div>")


def score_finanzas(ev: dict) -> None:
    info = config.NIVELES[ev["nivel"]]
    c = config.CORTES_SCORE
    tramos = "".join(
        f'<div class="tramo" style="width:{ancho}%;background:{config.NIVELES[k]["color"]}"></div>'
        for k, ancho in (("verde", c["amarillo"]), ("amarillo", c["rojo"] - c["amarillo"]), ("rojo", 100 - c["rojo"]))
    )
    html(f"""
    <div class="score" style="--c:{info['color']}">
      <div class="score-fila">
        <div class="score-num">{ev['score']}<span> de 100</span></div>
        <div class="score-cat"><i></i>{info['finanzas']}</div>
      </div>
      <div class="medidor">{tramos}<div class="aguja" style="left:{ev['score']}%"></div></div>
      <div class="medidor-etq"><span>0 · poco riesgo</span><span>100 · mucho riesgo</span></div>
    </div>""")


def colores_del_semaforo() -> None:
    """Qué quiere decir cada color, en una línea cada uno."""
    filas = "".join(
        f'<div class="color-fila"><span class="luz on" style="--l:{config.NIVELES[n]["color"]}"></span>'
        f'<b>{config.NIVELES[n]["titulo"]}</b><span>{config.NIVELES[n]["frase"]}</span></div>'
        for n in ("verde", "amarillo", "rojo")
    )
    html(f'<div class="colores">{filas}</div>')
