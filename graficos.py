"""Gráficos de Agrotango (plotly), en negro y blanco como el resto de la página.

Reglas: un solo eje por gráfico, líneas de 2 px, leyenda + etiqueta directa al final de cada serie,
tooltip unificado al pasar el mouse. Paleta validada para fondo oscuro.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import plotly.graph_objects as go

import config

# Colores (validados con el chequeo de daltonismo y contraste)
SERIE_AGUA = "#3F9BE0"      # celeste: lluvia
SERIE_CALOR = "#C98B22"     # sol: temperatura máxima / demanda de agua
REFERENCIA = "#8D99A6"      # gris: lo normal / umbrales
TEXTO = "#F0F0FA"
TEXTO_2 = "#A8A8AE"
BORDE = "#2E2E33"
GRILLA = "rgba(255,255,255,.06)"
FUENTE = "Barlow, Segoe UI, system-ui, sans-serif"

CONFIG_PLOTLY = {"displayModeBar": False, "locale": "es"}


def _base(fig: go.Figure, unidad: str = "", alto: int = 320) -> go.Figure:
    fig.update_layout(
        template="plotly_dark", height=alto,
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family=FUENTE, color=TEXTO_2, size=14),
        margin=dict(l=8, r=80, t=36, b=8),
        hovermode="x unified",
        hoverlabel=dict(bgcolor="#111113", bordercolor=BORDE, font=dict(color=TEXTO, family=FUENTE)),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, bgcolor="rgba(0,0,0,0)",
                    font=dict(color=TEXTO_2)),
        separators=",.",
    )
    fig.update_xaxes(showgrid=False, linecolor=BORDE, tickformat="%d/%m", hoverformat="%d/%m/%Y",
                     showspikes=True, spikecolor=REFERENCIA, spikethickness=1, spikedash="dot", spikemode="across")
    fig.update_yaxes(gridcolor=GRILLA, zeroline=False, ticksuffix=unidad, linecolor=BORDE)
    return fig


def _etiqueta_final(fig: go.Figure, x, y, texto: str) -> None:
    """Etiqueta directa al final de una serie (texto en color de texto, no de la serie)."""
    fig.add_annotation(x=x, y=y, text=texto, showarrow=False, xanchor="left", xshift=8,
                       font=dict(color=TEXTO, size=13))


def lluvia_acumulada(serie: pd.DataFrame) -> go.Figure:
    """Lluvia acumulada vs. lo normal para esas fechas, con el faltante sombreado."""
    fig = go.Figure()
    con_lluvia = serie["lluvia"].notna()
    comparable = con_lluvia.any() and serie.loc[con_lluvia, "lluvia_normal"].notna().all()
    if comparable:
        fig.add_trace(go.Scatter(
            x=serie.index, y=serie["normal_acum"], name="Lo habitual para estas fechas",
            line=dict(color=REFERENCIA, width=2, dash="dash"), hovertemplate="%{y:.0f} mm",
        ))
    fig.add_trace(go.Scatter(
        x=serie.index, y=serie["lluvia_acum"], name="Lluvia acumulada",
        line=dict(color=SERIE_AGUA, width=2), fill="tonexty" if comparable else None,
        fillcolor="rgba(63,155,224,.12)",
        hovertemplate="%{y:.0f} mm",
    ))
    x_fin = serie.index[-1]
    _etiqueta_final(fig, x_fin, serie["lluvia_acum"].iloc[-1], f"Llovió {serie['lluvia_acum'].iloc[-1]:.0f} mm")
    if comparable:
        _etiqueta_final(fig, x_fin, serie["normal_acum"].iloc[-1], f"Habitual {serie['normal_acum'].iloc[-1]:.0f} mm")
    return _base(fig, " mm")


def lluvia_diaria(serie: pd.DataFrame) -> go.Figure:
    fig = go.Figure(go.Bar(
        x=serie.index, y=serie["lluvia"], name="Lluvia diaria", marker=dict(color=SERIE_AGUA),
        hovertemplate="%{y:.1f} mm",
    ))
    fig.update_layout(bargap=0.25, showlegend=False,
                      title=dict(text="Lluvia de cada día", font=dict(size=14, color=TEXTO_2), x=0, y=0.97))
    return _base(fig, " mm", alto=200)


def temperatura(serie: pd.DataFrame, t_estres: float) -> go.Figure:
    """Máximas y mínimas, con el umbral de estrés y los días que lo superaron marcados."""
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=serie.index, y=serie["tmin"], name="Mínima",
                             line=dict(color=SERIE_AGUA, width=2), hovertemplate="%{y:.1f} °C"))
    fig.add_trace(go.Scatter(x=serie.index, y=serie["tmax"], name="Máxima",
                             line=dict(color=SERIE_CALOR, width=2), hovertemplate="%{y:.1f} °C"))
    calor = serie[serie["tmax"] > t_estres]
    if not calor.empty:
        fig.add_trace(go.Scatter(
            x=calor.index, y=calor["tmax"], mode="markers", name=f"Días de más de {t_estres:.0f} °C",
            marker=dict(color=SERIE_CALOR, size=9, line=dict(color="#000000", width=2)), hoverinfo="skip",
        ))
    fig.add_hline(y=t_estres, line=dict(color=REFERENCIA, width=1, dash="dot"),
                  annotation=dict(text=f"{t_estres:.0f} °C", font=dict(color=TEXTO_2, size=12)),
                  annotation_position="top left")
    _etiqueta_final(fig, serie.index[-1], serie["tmax"].iloc[-1], "Máxima")
    _etiqueta_final(fig, serie.index[-1], serie["tmin"].iloc[-1], "Mínima")
    return _base(fig, " °C")


def balance(serie: pd.DataFrame) -> go.Figure:
    """Lo que llovió vs. lo que pidió la atmósfera (ETo acumulada): la distancia es el balance.

    Las dos líneas suman solo los días que tienen lluvia, máxima y mínima (los mismos que usa la tarjeta),
    así la distancia final es exactamente el número que se muestra.
    """
    completos = serie["balance"].notna()
    eto_acum = serie["eto"].where(completos, 0).cumsum()
    lluvia_acum = serie["lluvia"].where(completos, 0).cumsum()
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=serie.index, y=eto_acum, name="Demanda de agua estimada",
                             line=dict(color=SERIE_CALOR, width=2), hovertemplate="%{y:.0f} mm"))
    fig.add_trace(go.Scatter(x=serie.index, y=lluvia_acum, name="Lo que llovió",
                             line=dict(color=SERIE_AGUA, width=2), fill="tonexty",
                             fillcolor="rgba(201,139,34,.10)", hovertemplate="%{y:.0f} mm"))
    _etiqueta_final(fig, serie.index[-1], eto_acum.iloc[-1], f"Demanda {eto_acum.iloc[-1]:.0f} mm")
    _etiqueta_final(fig, serie.index[-1], lluvia_acum.iloc[-1], f"Lluvia {lluvia_acum.iloc[-1]:.0f} mm")
    return _base(fig, " mm")


def evolucion(evol: pd.DataFrame, desde_rojo: date | None = None, *,
              etiqueta_alerta: str = "En alerta desde") -> go.Figure:
    """Score de riesgo día a día sobre las bandas del semáforo."""
    c = config.CORTES_SCORE
    fig = go.Figure()
    bandas = [(0, c["amarillo"], "verde"), (c["amarillo"], c["rojo"], "amarillo"), (c["rojo"], 100, "rojo")]
    for y0, y1, nivel in bandas:
        info = config.NIVELES[nivel]
        fig.add_hrect(y0=y0, y1=y1, fillcolor=info["color"], opacity=0.08, line_width=0,
                      annotation=dict(text=info["titulo"], font=dict(color=TEXTO_2, size=12)),
                      annotation_position="right")
    fig.add_trace(go.Scatter(
        x=evol.index, y=evol["score"], name="Riesgo climático", mode="lines+markers",
        line=dict(color=TEXTO, width=2),
        marker=dict(size=4, color=evol["nivel"].map(lambda n: config.NIVELES[n]["color"])),
        customdata=evol["nivel"].map(lambda n: config.NIVELES[n]["titulo"]),
        hovertemplate="%{y:.0f}/100 · %{customdata}<extra></extra>",
    ))
    if desde_rojo is not None:
        x = pd.Timestamp(desde_rojo)
        fig.add_vline(x=x, line=dict(color=config.NIVELES["rojo"]["color"], width=2, dash="dot"))
        fig.add_annotation(x=x, y=98, yanchor="top", xanchor="left", xshift=6, showarrow=False,
                           text=f"{etiqueta_alerta} · {desde_rojo:%d/%m}", font=dict(color=TEXTO, size=13))
    fig.update_yaxes(range=[0, 100])
    fig.update_layout(showlegend=False)
    return _base(fig, "")
