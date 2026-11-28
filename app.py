"""Agrotango: el clima de tu campo, en palabras simples.

Correr:  streamlit run app.py

Este archivo arma lo que se repite en todas las secciones (barra de arriba y pie).
Cada sección vive en su archivo dentro de paginas/.
"""
from __future__ import annotations

import streamlit as st

import config
import iconos
import ui

# Íconos propios (sin emojis), solo en los botones de acción. Clave del botón → ícono.
ICONOS_BOTONES = {"btn_agregar": "mas", "panel_voz": "microfono", "btn_escuchar": "parlante"}

st.set_page_config(
    page_title=f"{config.APP_NOMBRE} · {config.APP_LEMA}",
    page_icon=str(ui.ICONO) if ui.ICONO.exists() else None,
    layout="wide",
    initial_sidebar_state="collapsed",
)

VALORES_INICIALES = {
    "lotes": [],              # cada lote: {"nombre", "lat", "lon", "contorno", "hectareas"}
    "lote_activo": 0,
    "agregando": False,       # True mientras se dibuja un lote nuevo
    "error_dibujo": None,
    "mapa_revision": 0,       # sube cada vez que hay que volver a armar el mapa de dibujo
    "centro_mapa": config.PUEBLOS["Rosario"],
    "pueblo": "Rosario",
    "ventana": config.VENTANA_DEFECTO,
    "finanzas": False,
    "chat": [],
    "informes": {},
    "ctx_clave": None,
}
# Opciones que se eligen con controles: así no se pierden al pasar de una sección a otra
PERSISTENTES = ("lote_activo", "pueblo", "ventana", "finanzas")

for clave in PERSISTENTES:
    if clave in st.session_state:
        st.session_state[clave] = st.session_state[clave]
for clave, valor in VALORES_INICIALES.items():
    st.session_state.setdefault(clave, valor)

css = (ui.RAIZ / "assets" / "estilo.css").read_text(encoding="utf-8")
st.markdown(f"<style>{css}\n{iconos.css_botones(ICONOS_BOTONES)}</style>", unsafe_allow_html=True)

paginas = [
    st.Page(ui.PAGINA_INICIO, title="Clima", default=True),
    st.Page(ui.PAGINA_CAMPO, title="Mi campo"),
    st.Page(ui.PAGINA_SIMULADOR, title="Simulador", url_path="simulador"),
    st.Page(ui.PAGINA_INFO, title="Niveles"),
]
actual = st.navigation(paginas, position="hidden")

# Barra de arriba: logo y navegación.
with st.container(horizontal=True, vertical_alignment="center", key="barra"):
    if ui.ICONO.is_file():
        with st.container(width="content", key="identidad_agrotango"):
            st.image(str(ui.ICONO), width=48)
    for i, pagina in enumerate(paginas):
        activa = pagina.title == actual.title
        with st.container(key=f"nav_{i}_activa" if activa else f"nav_{i}", width="content"):
            st.page_link(pagina, label=pagina.title)

actual.run()

ui.html(f'<div class="pie">{config.CREDITO_PROYECTO}<br>Datos del clima: NASA POWER y Open-Meteo. '
        'Para decisiones importantes, charlalo con tu agrónomo.</div>')
