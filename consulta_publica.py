"""Consulta una fuente pública desde el navegador cuando el servidor no llega."""
from pathlib import Path
from time import time

import streamlit as st


_componente = st.components.v2.component(
    "consulta_publica",
    html="<span hidden></span>",
    js=(Path(__file__).with_name("assets") / "tiempo_actual.js").read_text(encoding="utf-8"),
)


def desde_navegador(url: str, parametros: dict, *, clave: str, ttl: int = 600,
                    reintentar: bool = False) -> dict | None:
    """None mientras carga, un diccionario vacío cuando falla."""
    resultado = _componente(
        key=f"{clave}_{int(time() // ttl)}",
        data={"url": url, "parametros": parametros, "reintentar": reintentar},
        default={"respuesta": None},
        on_respuesta_change=lambda: None,
    )
    return resultado.respuesta
