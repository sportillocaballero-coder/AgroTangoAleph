"""Nivel 1 · El tiempo y el pronóstico de localidades argentinas."""
from datetime import timedelta

import streamlit as st

import config
import consulta_publica
import localidades
import nasa_power
import panel_tiempo
import ui


ui.titulo("El clima de tu zona", "Tiempo, pronóstico y lluvia reciente en localidades argentinas.")

estado = st.session_state
with st.form("buscar_localidad"):
    consulta = st.text_input("Ciudad o pueblo", placeholder="Por ejemplo, Purmamarca", max_chars=70)
    buscar = st.form_submit_button("Buscar", type="primary")
if buscar:
    nombre = consulta.strip()
    if len(nombre) < 2:
        st.info("Escribí al menos dos letras para buscar.")
    else:
        estado.busqueda_clima = nombre

if busqueda := estado.get("busqueda_clima"):
    with st.spinner("Buscando la localidad…"):
        resultados = localidades.buscar(busqueda)
    pendiente = False
    if resultados is None:
        respuesta = consulta_publica.desde_navegador(
            localidades.URL, localidades.parametros(busqueda), clave=f"localidad_{busqueda}", ttl=3600,
        )
        pendiente = respuesta is None
        resultados = localidades.interpretar(respuesta)
    if pendiente:
        st.caption("Buscando la localidad…")
    else:
        estado.pop("busqueda_clima")
        if resultados is None:
            st.warning("Georef no respondió. Podés consultar las localidades de la lista.")
        elif not resultados:
            st.info("No encontramos esa localidad. Probá con otro nombre.")
        else:
            estado.resultados_clima = resultados
            estado.pop("localidad_clima", None)

opciones = estado.get("resultados_clima", config.PUEBLOS)
nombre = st.selectbox("Ver el tiempo en", opciones, key="localidad_clima")
lat, lon = opciones[nombre]
ui.subtitulo(nombre)
panel_tiempo.mostrar(lat, lon, pronostico=True)

if st.checkbox("Ver lluvia reciente de NASA POWER"):
    with st.spinner("Buscando los registros de lluvia…"):
        try:
            df, origen = nasa_power.obtener_diario(lat, lon, nasa_power.fecha_actual(), dias=15)
            lluvia = df["lluvia"].dropna()
        except nasa_power.NasaPowerError:
            lluvia = None
    if lluvia is None or lluvia.empty:
        st.info("Por ahora no tenemos registros recientes de lluvia para esta zona.")
    else:
        fin = lluvia.index[-1]
        semana = lluvia.loc[fin - timedelta(days=6):fin]
        if len(semana) == 7:
            st.metric("Lluvia en los 7 días hasta el último registro", f"{ui.num(semana.sum(), 1)} mm")
        else:
            st.info(f"Hay registros de {len(semana)} de los últimos 7 días disponibles.")
        respaldo = " · copia guardada" if origen == "respaldo" else ""
        st.caption(f"NASA POWER · Datos de la zona hasta el {fin:%d/%m/%Y}{respaldo}.")

with st.expander("Cómo usar estos datos en el campo"):
    st.markdown(
        "**Lluvia en mm.** 1 mm equivale a 1 litro de agua por metro cuadrado. "
        "Compará la estimación con el pluviómetro del lote.\n\n"
        "**Probabilidad de lluvia.** Indica la chance de que precipite. Los milímetros estiman cuánto podría caer.\n\n"
        "**Ráfagas.** Son los golpes más fuertes del viento. Miralas si estás organizando una labor a campo.\n\n"
        "**Humedad.** Mide la humedad del aire. Para saber cómo está de húmeda la tierra, revisá el suelo.\n\n"
        "**Temperatura mínima.** Si se acerca a 0 °C, prestá atención a los sectores bajos del campo y a los cultivos sensibles."
    )

st.page_link(ui.PAGINA_CAMPO, label="Ingresar a Mi campo")
