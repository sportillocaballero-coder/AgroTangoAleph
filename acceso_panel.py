"""Acceso por invitación al panel y aislamiento de la sesión al salir."""
import hashlib
from hmac import compare_digest

import streamlit as st

import config
import ui


CLAVE_SECRETO = "AGROTANGO_PANEL_CODE"


def permitir_entrada() -> bool:
    codigo = config.secreto(CLAVE_SECRETO)
    if codigo:
        huella = hashlib.sha256(codigo.encode()).hexdigest()
        if compare_digest(st.session_state.get("panel_autorizado", ""), huella):
            return True

    ui.titulo("Mi campo", "Nivel 2 · Panel privado para tus lotes y el asistente Tango.")
    if not codigo:
        st.info("El acceso por invitación está pendiente de activación.")
        st.page_link(ui.PAGINA_INICIO, label="Consultar el clima")
        return False

    with st.form("acceso_panel", clear_on_submit=True):
        candidato = st.text_input("Código de acceso", type="password", max_chars=128)
        entrar = st.form_submit_button("Entrar a mi campo", type="primary")
    if entrar:
        if compare_digest(candidato.strip().encode(), codigo.encode()):
            st.session_state.panel_autorizado = huella
            st.rerun()
        st.error("Ese código no coincide. Revisalo y probá de nuevo.")
    st.page_link(ui.PAGINA_INICIO, label="Consultar el clima")
    return False


def cerrar_sesion() -> None:
    st.session_state.clear()
