"""Simulador público para reproducir alertas a medida que avanza la campaña."""
import streamlit as st

import config
import graficos
import indicadores
import simulador
import ui


@st.cache_data(show_spinner=False)
def cargar(campana):
    return simulador.cargar(campana)


@st.cache_data(ttl=3600, max_entries=128, show_spinner=False)
def reproducir(campana, fecha, cultivo):
    diario, clima = cargar(campana)
    return simulador.reproducir(diario, clima, campana, fecha, cultivo)


ui.titulo("Simulador de campañas", "Mové la fecha y mirá en qué momento habría avisado Agrotango.")

col_campana, col_cultivo = st.columns([3, 2])
nombre = col_campana.selectbox("Campaña", simulador.CAMPANAS)
cultivo = col_cultivo.selectbox("Cultivo", config.CULTIVOS, format_func=lambda k: config.CULTIVOS[k]["nombre"])
campana = simulador.CAMPANAS[nombre]
fecha = st.slider(
    "Fecha de la simulación", min_value=campana.inicio, max_value=campana.fin,
    value=campana.corte_presentacion, format="DD/MM/YYYY", key=f"simulador_fecha_{campana.anio}",
)

try:
    hasta, serie, ind, ev, curva, primera_alerta = reproducir(campana, fecha, cultivo)
except (OSError, ValueError, KeyError):
    st.warning("Por ahora no podemos abrir los registros de esta campaña.")
    st.stop()

st.caption(f"Al {fecha:%d/%m/%Y}, la simulación usa datos hasta el {hasta:%d/%m/%Y}. "
           f"El semáforo mira los últimos {simulador.VENTANA} días disponibles.")
color, puntaje = st.columns([3, 2], vertical_alignment="center")
with color:
    ui.semaforo(ev, chico=True)
puntaje.metric("Riesgo climático", f"{ev['score']}/100" if ev["score"] is not None else "—")
if primera_alerta is None:
    st.info("Todavía no apareció una alerta roja en esta campaña.")
else:
    mensaje = f"**Primera alerta roja de la campaña · {primera_alerta:%d/%m/%Y}**"
    if continua := indicadores.alerta_desde(curva):
        if continua != primera_alerta:
            mensaje += f"\n\nLa alerta actual se mantiene desde el {continua:%d/%m/%Y}."
    st.markdown(mensaje)

ui.tarjetas(ind, ev)
for aviso in ev["advertencias"]:
    st.caption(aviso)

if not curva.empty:
    ui.subtitulo("Cómo cambió el riesgo")
    st.plotly_chart(graficos.evolucion(curva, primera_alerta, etiqueta_alerta="Primera alerta"),
                    config=graficos.CONFIG_PLOTLY, width="stretch")
with st.expander("Qué prueba esta simulación"):
    st.write(
        f"Reproduce alertas con registros históricos de NASA POWER. La lluvia habitual se calcula con "
        f"{simulador.PERIODO_BASE}, antes de las dos campañas. Cada día se usa un rezago simulado de "
        f"{simulador.REZAGO.days} días. Los registros históricos pueden incluir revisiones posteriores."
    )
    st.write("La fecha de la primera alerta muestra cuándo se habrían acumulado señales de riesgo. "
             "Para medir si el semáforo anticipa daños, hace falta probarlo en más campañas y compararlo con observaciones de campo.")
