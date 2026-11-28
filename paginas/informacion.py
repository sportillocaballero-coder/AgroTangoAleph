"""Información: para qué existe Agrotango, en qué se diferencia y de dónde salen los datos."""
from __future__ import annotations

from datetime import timedelta

import streamlit as st

import config
import indicadores
import llm
import nasa_power
import ui


@st.cache_data(show_spinner=False)
def prueba_pergamino() -> tuple[str, int] | None:
    """Desde cuándo marcaba rojo Agrotango en la sequía de Pergamino, con los datos guardados (sin internet)."""
    c = config.CASO_PERGAMINO
    diario = nasa_power._leer_respaldo("diario", c["lat"], c["lon"])
    clima = nasa_power._leer_respaldo("clima", c["lat"], c["lon"])
    if not diario or not clima:
        return None
    recorte = nasa_power._recortar_diario(diario, c["fecha"] - timedelta(days=config.DIAS_DESCARGA - 1), c["fecha"])
    if recorte is None:
        return None
    df, clima = nasa_power._diario_a_df(recorte), nasa_power._clima_a_dict(clima)
    evol = indicadores.evolucion_riesgo(df, clima, lat=c["lat"], fecha_fin=c["fecha"], cultivo=c["cultivo"])
    desde = indicadores.alerta_desde(evol)
    return (f"{desde:%d/%m/%Y}", (c["fecha"] - desde).days) if desde else None


def tarjetas_info(items: list[tuple[str, str]]) -> None:
    ui.html('<div class="tarjetas-info">' + "".join(
        f'<div class="info"><div class="info-titulo">{t}</div><div class="info-texto">{txt}</div></div>'
        for t, txt in items
    ) + "</div>")


ui.titulo("Información", "Qué es Agrotango, en qué es distinto y de dónde salen los datos.")

ui.subtitulo("¿Para qué existe?")
tarjetas_info([
    ("Para anticiparse", "A una sequía, a una ola de calor o a un exceso de agua."),
    ("Para decidir con datos", "No solo mirando el cielo: con lo que miden los satélites."),
    ("Para que llegue a todos", "Sin palabras técnicas, para cualquier productor."),
])

ui.subtitulo("¿En qué nos diferenciamos?")
prueba = prueba_pergamino()
# Es una reconstrucción histórica: se usan los datos diarios hasta esa fecha, pero "lo habitual" sale del
# promedio 2001-2025, que incluye años posteriores. Por eso no decimos "solo con los datos de ese día".
texto_prueba = (f"Reconstruimos la sequía de Pergamino 2022-23 con los datos diarios de esas fechas: el semáforo "
                f"marcaba <b>rojo desde el {prueba[0]}</b>, {prueba[1]} días antes del 15/01/2023."
                if prueba else "Lo probamos reconstruyendo la sequía de Pergamino 2022-23, una de las peores de la "
                               "zona núcleo.")
tarjetas_info([
    ("No te vendemos nada",
     "Las plataformas de las grandes empresas, como Cropwise (Syngenta), xarvio (BASF) o John Deere, también "
     "venden insumos o maquinaria. Agrotango no: Tango solo te cuenta lo que muestran los datos."),
    ("Hecho para el productor",
     "Muchas plataformas, como Auravant, están pensadas para agrónomos. Acá marcás tu campo y entendés el "
     "semáforo en 30 segundos, sin palabras técnicas."),
    ("Probado con un caso histórico", texto_prueba),
])

ui.subtitulo("¿De dónde salen los datos?")
cfg = llm.configuracion()
ia = cfg["nombre"] if cfg.get("activo") else "Azure OpenAI"
fuentes = [
    ("NASA POWER", "Lluvia y temperatura de cada día, y el promedio de 2001 a 2025 para saber qué es lo "
                   "habitual. Es gratis y abierto. Cada dato cubre una zona de unos 50 km."),
    ("Esri", "La foto satelital del mapa donde marcás tu campo."),
    (ia, "La inteligencia artificial que le da conversación a Tango. Si no responde, Tango contesta con "
         "reglas fijas."),
    ("ElevenLabs", "La voz argentina de Tango y entender lo que le preguntás hablando."),
]
ui.html('<div class="fuentes">' + "".join(
    f'<div class="fuente"><b>{nombre}</b><span>{txt}</span></div>' for nombre, txt in fuentes
) + "</div>")

with st.expander("Cómo calculamos el semáforo"):
    u, cultivo = config.UMBRALES, config.CULTIVOS["soja"]
    st.markdown(f"""
| Qué miramos | Cómo se calcula | Atención (amarillo) | Alerta (rojo) |
|---|---|---|---|
| Lluvia | lluvia caída / lluvia habitual de esas fechas | menos de {u['lluvia_pct']['amarillo']} % o más de {u['lluvia_pct']['exceso']} % | menos de {u['lluvia_pct']['rojo']} % |
| Días de mucho calor | días con máxima de más de {cultivo['t_estres']} °C, cada 30 días | {u['dias_estres_30d']['amarillo']} o más | {u['dias_estres_30d']['rojo']} o más |
| Agua en la zona | lluvia menos lo que se evapora (ETo de Hargreaves), por día | {ui.num(u['balance_mm_dia']['amarillo'], 1)} mm o menos | {ui.num(u['balance_mm_dia']['rojo'], 1)} mm o menos |
| Días secos seguidos | días con menos de {ui.num(config.DIA_SECO_MM)} mm | {u['racha_seca']['amarillo']} o más | {u['racha_seca']['rojo']} o más |

El semáforo general sale de un puntaje de 0 a 100 que suma los cuatro (lluvia {int(config.PESOS['lluvia'] * 100)} %,
agua {int(config.PESOS['balance'] * 100)} %, días secos {int(config.PESOS['racha'] * 100)} %,
calor {int(config.PESOS['estres'] * 100)} %): amarillo desde {config.CORTES_SCORE['amarillo']} y rojo desde
{config.CORTES_SCORE['rojo']}, o cuando dos de los cuatro están en rojo.

Sin datos no hay color: cada indicador se evalúa solo si tiene datos en al menos el {config.MIN_COBERTURA_PCT} %
de los días. Si no alcanzan para la lluvia y alguna temperatura, el semáforo dice «Datos insuficientes».
""")
