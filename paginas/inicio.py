"""Inicio: qué es, cómo está tu campo (si ya lo marcaste) y cómo se usa."""
import streamlit as st

import ui

estado = st.session_state

ui.titulo("El clima de tu campo,<br>en palabras simples",
          "Con datos de satélites de la NASA. Gratis y sin vender nada.")

lote = ui.lote_activo()
if lote:
    with st.container(key="resumen_inicio"):
        ui.subtitulo(f"Tu campo hoy · {lote['nombre']}")
        resultado = ui.analizar_lote(lote, estado.ventana, estado.cultivo)
        if isinstance(resultado, str):
            st.warning(resultado)
        else:
            ui.semaforo(resultado.ev)
            ui.nota_datos(resultado)
        with st.container(key="boton_grande"):
            st.page_link(ui.PAGINA_CAMPO, label="Ver mi campo")
else:
    with st.container(key="boton_grande"):
        st.page_link(ui.PAGINA_CAMPO, label="Empezar: marcar mi campo")

ui.subtitulo("Cómo se usa")
pasos = [
    ("Marcá tu campo", "Elegí tu pueblo o dibujá el lote en el mapa."),
    ("Mirá el semáforo", "Te dice en un color cómo viene el clima."),
    ("Preguntale a Tango", "Te contesta en criollo, escrito o hablando."),
]
ui.html('<div class="pasos">' + "".join(
    f'<div class="paso"><div class="paso-num">{i:02d}</div>'
    f'<div class="paso-titulo">{t}</div><div class="paso-texto">{txt}</div></div>'
    for i, (t, txt) in enumerate(pasos, start=1)
) + "</div>")

ui.subtitulo("Qué quiere decir cada color")
ui.colores_del_semaforo()
