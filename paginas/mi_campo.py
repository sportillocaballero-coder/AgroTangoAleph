"""Mi campo: marcar o dibujar los lotes y ver cómo viene el clima en cada uno."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import date
from html import escape

import folium
import streamlit as st
from streamlit_folium import st_folium

import acceso_panel
import aptitud
import config
import consulta_publica
import graficos
import indicadores
import llm
import lotes
import panel_tiempo
import ui
import voz

estado = st.session_state
AVATAR_TANGO = ui.AVATAR_TANGO
AVATAR_PERSONA = ui.AVATAR_PERSONA
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/{}/MapServer/tile/{{z}}/{{y}}/{{x}}"


# ── Acciones de los botones ──────────────────────────────────────────────────
def _agregar_lote(nombre: str | None, lat: float, lon: float, contorno: dict | None = None, *,
                  origen: str = "lote", cultivo: str = "soja", riego: str = "Sin informar",
                  suelo: str = "Sin informar", fecha_siembra: date | None = None) -> None:
    estado.siguiente_id = estado.get("siguiente_id", 0) + 1
    estado.lotes.append({
        "id": estado.siguiente_id,
        "nombre": nombre or f"Lote {len(estado.lotes) + 1}",
        "lat": lat, "lon": lon, "contorno": contorno, "hectareas": lotes.hectareas(contorno),
        "origen": origen, "cultivo": cultivo, "riego": riego, "suelo": suelo, "fecha_siembra": fecha_siembra,
    })
    estado.update(lote_activo=len(estado.lotes) - 1, agregando=False, error_dibujo=None)


def guardar_dibujo(clave_mapa: str) -> None:
    if clave_mapa != f"mapa_dibujo_{estado.mapa_revision}":
        return
    dibujos = (estado.get(clave_mapa) or {}).get("all_drawings")
    if not dibujos:
        return
    try:
        lat, lon, geometria = lotes.punto_de_consulta(dibujos[-1])
    except ValueError as error:
        estado.error_dibujo = str(error)
        return
    _agregar_lote(None, lat, lon, geometria if geometria["type"] == "Polygon" else None)


def usar_pueblo() -> None:
    lat, lon = config.PUEBLOS[estado.pueblo]
    _agregar_lote(f"Zona de {estado.pueblo}", lat, lon, origen="zona")


def ir_al_pueblo() -> None:
    estado.update(centro_mapa=config.PUEBLOS[estado.pueblo], mapa_revision=estado.mapa_revision + 1,
                  error_dibujo=None)


def empezar_a_agregar() -> None:
    estado.update(agregando=True, mapa_revision=estado.mapa_revision + 1, error_dibujo=None)


def cancelar() -> None:
    estado.update(agregando=False, error_dibujo=None)


def _indice(id_lote: int) -> int | None:
    return next((i for i, l in enumerate(estado.lotes) if l["id"] == id_lote), None)


def borrar_lote(id_lote: int) -> None:
    i = _indice(id_lote)
    if i is not None:
        estado.lotes.pop(i)
    estado.lote_activo = 0


def renombrar(id_lote: int) -> None:
    i, nuevo = _indice(id_lote), (estado.get(f"nombre_{id_lote}") or "").strip()
    if i is not None and nuevo:
        estado.lotes[i]["nombre"] = nuevo[:40]


# ── Mapas ────────────────────────────────────────────────────────────────────
def _fondo(m: folium.Map) -> None:
    folium.TileLayer(tiles=ESRI.format("World_Imagery"), attr="Esri, Maxar", name="Satélite").add_to(m)
    folium.TileLayer(tiles=ESRI.format("Reference/World_Boundaries_and_Places"), attr="Esri",
                     name="Nombres", overlay=True).add_to(m)


def mapa_para_dibujar() -> None:
    m = folium.Map(location=estado.centro_mapa, zoom_start=12, tiles=None, control_scale=True)
    _fondo(m)
    for otro in estado.lotes:  # los lotes que ya tenés, en gris, como referencia
        if otro["contorno"]:
            folium.GeoJson(otro["contorno"], tooltip=escape(otro["nombre"]),
                           style_function=lambda _: {"color": "#AEB8C4", "weight": 2, "fillOpacity": 0.05}).add_to(m)
    lotes.agregar_herramientas(m)
    clave = f"mapa_dibujo_{estado.mapa_revision}"
    st_folium(m, height=540, use_container_width=True, returned_objects=["all_drawings"], key=clave,
              on_change=lambda: guardar_dibujo(clave))


def mapa_del_lote(lote: dict) -> None:
    m = folium.Map(location=[lote["lat"], lote["lon"]], zoom_start=14 if lote["contorno"] else 11, tiles=None,
                   scrollWheelZoom=False)
    _fondo(m)
    if lote["contorno"]:
        borde = folium.GeoJson(lote["contorno"], style_function=lambda _: {"color": "#5BD28C", "weight": 3,
                                                                            "fillOpacity": 0.15})
        borde.add_to(m)
        m.fit_bounds(borde.get_bounds(), padding=(30, 30))
    else:  # un círculo simple marca el centro de la zona
        folium.CircleMarker([lote["lat"], lote["lon"]], radius=9, color="#FFFFFF", weight=3, fill=True,
                            fill_color="#5BD28C", fill_opacity=1).add_to(m)
    st_folium(m, height=320, use_container_width=True, returned_objects=[], key=f"mapa_lote_{lote['id']}")


# ── Vista 1: marcar el campo ─────────────────────────────────────────────────
def vista_para_marcar() -> None:
    hay_lotes = bool(estado.lotes)
    ui.titulo("Agregá otro lote" if hay_lotes else "Marcá tu campo",
              "Así Tango sabe de qué zona contarte el clima.")
    pasos = [
        ("Buscá tu zona", "Elegí tu pueblo abajo o acercá el mapa con el botón <b>+</b>."),
        ("Tocá «Dibujar lote»", "Está arriba, a la izquierda del mapa."),
        ("Marcá las esquinas", "Tocá cada esquina del campo. Para terminar, tocá el primer punto."),
    ]
    ui.html('<div class="pasos chicos">' + "".join(
        f'<div class="paso"><div class="paso-num">{i:02d}</div><div class="paso-titulo">{t}</div>'
        f'<div class="paso-texto">{txt}</div></div>' for i, (t, txt) in enumerate(pasos, start=1)
    ) + "</div>")

    c1, c2 = st.columns([3, 2], vertical_alignment="bottom")
    c1.selectbox("Tu pueblo", list(config.PUEBLOS), key="pueblo", on_change=ir_al_pueblo)
    c2.button("Usar mi pueblo", on_click=usar_pueblo, width="stretch", type="primary",
              help="Si no querés dibujar, usamos la zona de tu pueblo.")
    if estado.error_dibujo:
        st.warning(estado.error_dibujo)
    mapa_para_dibujar()
    with st.expander("Ingresar coordenadas o abrir una ficha"):
        with st.form("coordenadas_lote"):
            x, y = st.columns(2)
            lat = x.text_input("Latitud", placeholder="-23,73", max_chars=24)
            lon = y.text_input("Longitud", placeholder="-65,49", max_chars=24)
            usar = st.form_submit_button("Marcar estas coordenadas")
        if usar:
            try:
                punto = {"type": "Point", "coordinates": [float(lon.replace(",", ".")), float(lat.replace(",", "."))]}
                lat, lon, _ = lotes.punto_de_consulta({"geometry": punto})
            except ValueError:
                st.warning("Revisá la latitud y la longitud.")
            else:
                _agregar_lote(None, lat, lon)
                st.rerun()
        archivo = st.file_uploader("Abrir una ficha de Agrotango", type=["json"], max_upload_size=1)
        if st.button("Abrir ficha", disabled=archivo is None, key="btn_abrir_ficha") and archivo is not None:
            try:
                ficha = lotes.leer_ficha(archivo.getvalue())
            except ValueError as error:
                st.warning(str(error))
            else:
                _agregar_lote(**ficha)
                st.rerun()
    if hay_lotes:
        st.button("Cancelar", on_click=cancelar)


# ── Vista 2: el clima de un lote ─────────────────────────────────────────────
@st.cache_data(ttl=86400, max_entries=256, show_spinner=False)
def _relieve(parametros: dict) -> aptitud.Relieve | None:
    return aptitud.consultar_relieve(parametros)


def mostrar_aptitud(lote: dict, analisis: ui.Analisis | str) -> aptitud.Evaluacion | None:
    ui.subtitulo("Antes de sembrar")
    if lote.get("origen") == "zona":
        st.info("Marcá el lote en el mapa para revisar su relieve. La consulta por pueblo muestra el clima de la zona.")
        return None
    if abs(lote["lat"]) >= 85:
        st.info("No tenemos una lectura de relieve para ese punto.")
        return None

    lat, lon = round(lote["lat"], 5), round(lote["lon"], 5)
    parametros = aptitud.parametros_relieve(lat, lon)
    relieve = _relieve(parametros)
    cargando = False
    if relieve is None:
        respuesta = consulta_publica.desde_navegador(
            aptitud.URL_ELEVACION, parametros, clave=f"relieve_{lat}_{lon}", ttl=3600,
        )
        cargando = respuesta is None
        relieve = aptitud.interpretar_relieve(respuesta)
    lluvia = aptitud.lluvia_anual(analisis.clima) if not isinstance(analisis, str) else None
    evaluacion = aptitud.evaluar(relieve, lluvia, lote["riego"], config.CULTIVOS[lote["cultivo"]]["nombre"].lower())
    if cargando and evaluacion.nivel == "sin_datos":
        st.caption("Buscando el relieve…")
        return None

    avisos = {"restriccion": st.error, "revisar": st.warning,
              "sin_datos": st.info, "sin_restriccion": st.info}
    avisos[evaluacion.nivel](f"**{evaluacion.titulo}**\n\n{evaluacion.detalle}")
    x, y, z = st.columns(3)
    x.metric("Altura estimada", f"{ui.num(relieve.altura_m)} m" if relieve else "—")
    y.metric("Pendiente cerca del punto", f"{ui.num(relieve.pendiente_pct, 1)} %" if relieve else "—")
    z.metric("Lluvia anual de la zona", f"{ui.num(lluvia)} mm" if lluvia is not None else "—")
    st.caption("Lectura preliminar. Relieve de Copernicus DEM (90 m) vía Open-Meteo. "
               "Lluvia promedio de NASA POWER. Revisá en el campo el suelo y el agua disponible.")
    return evaluacion


def vista_del_lote(lote: dict) -> None:
    with st.container(horizontal=True, vertical_alignment="bottom", key="fila_lotes"):
        if len(estado.lotes) > 1:
            st.segmented_control("Tus lotes", list(range(len(estado.lotes))), key="lote_activo", required=True,
                                 format_func=lambda i: estado.lotes[i]["nombre"])
        st.button("Agregar lote", on_click=empezar_a_agregar, key="btn_agregar")

    superficie = (f"{ui.num(lote['hectareas'], 1)} hectáreas" if lote["hectareas"]
                  else "Zona del pueblo" if lote.get("origen") == "zona" else "Punto marcado")
    ui.titulo(escape(lote["nombre"]), superficie)
    st.caption(f"Latitud {ui.num(lote['lat'], 5)} · longitud {ui.num(lote['lon'], 5)}")
    id_lote = lote["id"]

    c1, c2 = st.columns(2)
    lote["cultivo"] = c1.segmented_control(
        "Cultivo sembrado o previsto", list(config.CULTIVOS), key=f"cultivo_{id_lote}", required=True,
        default=lote.get("cultivo", "soja"), format_func=lambda k: config.CULTIVOS[k]["nombre"],
    )
    c2.segmented_control("¿Cuánto tiempo mirar?", config.VENTANAS, key="ventana", required=True,
                         format_func=config.VENTANA_TEXTO.get)

    with st.expander("Ficha del lote"):
        st.text_input("Nombre del lote", value=lote["nombre"], key=f"nombre_{id_lote}", max_chars=40,
                      on_change=renombrar, args=(id_lote,))
        x, y, z = st.columns(3)
        lote["riego"] = x.selectbox("Disponibilidad de riego", lotes.RIEGO_OPCIONES,
                                   index=lotes.RIEGO_OPCIONES.index(lote["riego"]), key=f"riego_{id_lote}")
        lote["suelo"] = y.selectbox("Tipo de suelo", lotes.SUELO_OPCIONES,
                                   index=lotes.SUELO_OPCIONES.index(lote["suelo"]), key=f"suelo_{id_lote}")
        lote["fecha_siembra"] = z.date_input("Fecha de siembra", value=lote["fecha_siembra"],
                                            key=f"siembra_{id_lote}", format="DD/MM/YYYY")
        ficha = {k: v for k, v in lote.items() if k != "id"}
        st.download_button("Guardar ficha", json.dumps({"lote": ficha}, ensure_ascii=False, indent=2, default=str),
                           file_name=f"agrotango_lote_{id_lote}.json", mime="application/json")
        st.caption("El lote queda en esta sesión. Guardá la ficha para abrirlo de nuevo más adelante.")
        st.button("Borrar este lote", on_click=borrar_lote, args=(id_lote,))

    a = ui.analizar_lote(lote, estado.ventana, lote["cultivo"])
    evaluacion = mostrar_aptitud(lote, a)
    if isinstance(a, str):
        st.warning(a)
        panel_tiempo.mostrar(lote["lat"], lote["lon"])
        mapa_del_lote(lote)
        return

    ui.subtitulo("Semáforo climático")
    izq, der = st.columns([3, 2], gap="large")
    with izq:
        ui.semaforo(a.ev)
        if estado.finanzas and a.ev["score"] is not None:
            ui.score_finanzas(a.ev)
        ui.tarjetas(a.ind, a.ev)
        ui.nota_datos(a)
        for aviso in a.ev["advertencias"]:
            st.warning(aviso)
    with der:
        mapa_del_lote(lote)

    tiempo = panel_tiempo.mostrar(lote["lat"], lote["lon"])
    tango(lote, a, tiempo.como_contexto() if tiempo is not None else None, evaluacion)

    with st.expander("Ver gráficos"):
        t1, t2, t3, t4 = st.tabs(["Lluvia", "Calor", "Agua", "Cómo cambió"])
        with t1:
            st.plotly_chart(graficos.lluvia_acumulada(a.serie), config=graficos.CONFIG_PLOTLY, width="stretch")
        with t2:
            st.plotly_chart(graficos.temperatura(a.serie, a.ind["t_estres"]), config=graficos.CONFIG_PLOTLY,
                            width="stretch")
        with t3:
            st.plotly_chart(graficos.balance(a.serie), config=graficos.CONFIG_PLOTLY, width="stretch")
        with t4:
            if a.evol.empty:
                st.caption("Faltan datos para mostrar los cambios.")
            else:
                st.plotly_chart(graficos.evolucion(a.evol, a.desde_rojo), config=graficos.CONFIG_PLOTLY,
                                width="stretch")

    with st.expander("Más opciones"):
        st.toggle("Modo Finanzas: riesgo de 0 a 100 para bancos y aseguradoras", key="finanzas")
        st.download_button("Descargar planilla del clima", a.serie.round(2).to_csv().encode("utf-8"),
                           file_name=f"agrotango_lote_{id_lote}_{a.fin}.csv", mime="text/csv")


# ── Tango ────────────────────────────────────────────────────────────────────
def resumen_de_lotes() -> list[dict]:
    """Semáforo de cada lote marcado, para que Tango diga por cuál empezar la recorrida."""
    filas = []
    for otro in estado.lotes:
        r = ui.analizar_lote(otro, estado.ventana, otro["cultivo"])
        evaluado = not isinstance(r, str) and r.ev["score"] is not None
        filas.append({
            "nombre": otro["nombre"],
            "nivel": r.ev["nivel"] if evaluado else "sin_datos",
            "score": r.ev["score"] if evaluado else None,
            "celda": (round(otro["lat"] / config.CELDA_LAT), round(otro["lon"] / config.CELDA_LON)),
        })
    return filas


def tango(lote: dict, a: ui.Analisis, tiempo_actual: dict | None, evaluacion: aptitud.Evaluacion | None) -> None:
    """Resumen de Tango, preguntas sugeridas, chat y voz."""
    finanzas = estado.finanzas
    ui.subtitulo("Lectura para bancos y aseguradoras" if finanzas else "Tango te explica")
    ctx = indicadores.contexto_tango(a.ind, a.ev, lat=lote["lat"], lon=lote["lon"], fecha=a.fin, cultivo=lote["cultivo"],
                                     clima_periodo=a.clima.get("periodo", ""), origen=a.origen,
                                     modo="finanzas" if finanzas else "general")
    if evaluacion:
        ctx["aptitud"] = asdict(evaluacion)
    ctx["manejo"] = {"riego": lote["riego"], "suelo": lote["suelo"],
                     "fecha_siembra": lote["fecha_siembra"].isoformat() if lote["fecha_siembra"] else None}
    if evaluacion and evaluacion.nivel == "restriccion" and not finanzas:
        st.caption(f"{evaluacion.titulo}. El resumen de Tango describe el clima de la zona.")
    pedido = llm.PEDIDO_FINANZAS if finanzas else llm.PEDIDO_INFORME
    clave = hashlib.sha1(json.dumps(ctx, sort_keys=True, default=str).encode()).hexdigest()
    # La hora del tiempo se actualiza durante una misma charla.
    ctx["tiempo_actual"] = tiempo_actual
    if estado.ctx_clave != clave:  # cambió el lote, el cultivo, el tiempo o el modo: charla nueva
        estado.update(ctx_clave=clave, chat=[])
        estado.pop("audio_tango", None)

    with st.container(key="charla"):
        with st.chat_message("assistant", avatar=AVATAR_TANGO):
            if clave in estado.informes:
                st.markdown(estado.informes[clave])
            else:
                estado.informes[clave] = st.write_stream(llm.ask_tango_stream(ctx, pedido))
        informe = estado.informes[clave]

        for m in estado.chat:
            with st.chat_message(m["role"], avatar=AVATAR_TANGO if m["role"] == "assistant" else AVATAR_PERSONA):
                st.markdown(m["content"])
        respuesta_nueva = st.container()  # la pregunta nueva se muestra acá, seguida de la charla anterior

        sugerencias = (["¿Por qué dio ese valor?", "¿Qué mirar del seguro?", "¿Cuándo revisarlo?"] if finanzas else
                       ["¿Qué lote recorro primero?", "¿Qué tiempo hace ahora?", "¿Puedo sembrar acá?"]
                       if evaluacion else ["¿Qué lote recorro primero?", "¿Qué tiempo hace ahora?", "¿Cuánto llovió?"])
        sugerida = None
        with st.container(horizontal=True, key="sugerencias"):
            for i, s in enumerate(sugerencias):
                if st.button(s, key=f"sug_{i}"):
                    sugerida = s

        pregunta_voz = ""
        with st.container(key="panel_voz"):
            panel_voz = st.expander("Preguntar hablando o escuchar a Tango")
        with panel_voz:
            if voz.usa_api_directa():
                grabacion = st.audio_input("Grabá tu pregunta", sample_rate=16000, key=f"grabacion_{clave}")
                if st.button("Enviar audio", disabled=grabacion is None) and grabacion is not None:
                    try:
                        with st.spinner("Escuchando tu pregunta…"):
                            pregunta_voz = voz.transcribir(grabacion.getvalue())
                    except voz.VozError as error:
                        st.warning(str(error))
            else:
                pregunta_voz = voz.microfono_navegador(clave)
            escuchar = st.button("Escuchar a Tango", key="btn_escuchar")

        pregunta = pregunta_voz or st.chat_input("O escribí tu pregunta acá") or sugerida
        if pregunta:
            historial = [{"role": "user", "content": pedido}, {"role": "assistant", "content": informe}, *estado.chat]
            estado.chat.append({"role": "user", "content": pregunta})
            with respuesta_nueva:
                with st.chat_message("user", avatar=AVATAR_PERSONA):
                    st.markdown(pregunta)
                with st.chat_message("assistant", avatar=AVATAR_TANGO):
                    with st.spinner("Tango está pensando…"):
                        if llm.es_pregunta_de_recorrida(pregunta):
                            ctx["lotes"] = resumen_de_lotes()  # para ordenar la recorrida entre todos tus lotes
                        respuesta = st.write_stream(llm.ask_tango_stream(ctx, pregunta, historial))
            estado.chat.append({"role": "assistant", "content": respuesta})

    ultimo_texto = estado.chat[-1]["content"] if estado.chat else informe
    reproducir = escuchar or bool(pregunta_voz)
    audio_guardado = estado.get("audio_tango")
    with panel_voz:
        if reproducir and (audio_guardado is None or audio_guardado[0] != ultimo_texto):
            try:
                with st.spinner("Preparando la voz de Tango…"):
                    audio, formato = voz.sintetizar(ultimo_texto)
                    audio_guardado = (ultimo_texto, audio, formato)
                estado.audio_tango = audio_guardado
            except voz.VozError as error:
                st.warning(str(error))
        if audio_guardado is not None and audio_guardado[0] == ultimo_texto:
            st.audio(audio_guardado[1], format=audio_guardado[2], autoplay=reproducir)


# ── Página ───────────────────────────────────────────────────────────────────
if not acceso_panel.permitir_entrada():
    st.stop()
st.button("Cerrar sesión", on_click=acceso_panel.cerrar_sesion)

if estado.agregando or not estado.lotes:
    vista_para_marcar()
else:
    vista_del_lote(ui.lote_activo())
