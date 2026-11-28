"""Niveles de Agrotango y fuentes de datos."""
import streamlit as st

import config
import ui


ui.titulo("Niveles de Agrotango")

with st.container(horizontal=True, gap="medium"):
    with st.container(border=True):
        st.subheader("1 · Acceso libre", anchor=False)
        st.write("Tiempo actual, pronóstico y lluvia reciente para tu localidad. Incluye una guía para leer los datos del clima a campo.")
        st.page_link(ui.PAGINA_INICIO, label="Consultar el clima")
    with st.container(border=True):
        st.subheader("2 · Mi campo", anchor=False)
        st.write("Panel privado para dibujar lotes, registrar cultivo y riego, revisar el semáforo y conversar con Tango.")
        st.page_link(ui.PAGINA_CAMPO, label="Entrar al panel")
    with st.container(border=True):
        st.subheader("3 · Monitoreo en campo", anchor=False)
        st.write("Incluye el panel, acompañamiento de un asesor de campo y una red de sensores para medir en distintos sectores del lote.")
        st.caption("Servicio previsto para lotes con instalación de sensores.")

ui.subtitulo("Fuentes")
st.markdown(
    "- [Open-Meteo](https://open-meteo.com/en/docs) para el tiempo actual y el pronóstico.\n"
    "- [NASA POWER](https://power.larc.nasa.gov/) para la lluvia y temperatura de los últimos días y los promedios de la zona.\n"
    "- [Georef](https://www.argentina.gob.ar/georef) para buscar localidades argentinas.\n"
    "- [Copernicus DEM y Open-Meteo](https://open-meteo.com/en/docs/elevation-api) para estimar el relieve.\n"
    "- Esri para el mapa satelital. Azure OpenAI y ElevenLabs para la conversación y la voz de Tango."
)

with st.expander("Cómo leer el semáforo"):
    ui.colores_del_semaforo()
    st.markdown(
        "El color resume lluvia, calor, días seguidos sin lluvia y demanda de agua. "
        f"Cada indicador requiere datos en al menos el {config.MIN_COBERTURA_PCT} % de los días. "
        "Si faltan datos para sostener el color, vas a ver **Datos insuficientes**. "
        "El relieve y la aptitud de siembra se muestran por separado."
    )
