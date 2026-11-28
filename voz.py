"""Entrada por micrófono y la voz rioplatense de Tango."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote

import requests

from config import API_AGROTANGO_ORIGINAL, secreto

API = "https://api.elevenlabs.io/v1"
VOZ_NATALI = "xLJeSgze3ILKo6rGXhqH"  # La voz del Agrotango original.
MODELO_VOZ = "eleven_v4_turbo"
MAX_AUDIO_BYTES = 60 * 16_000 * 2 + 44  # Un minuto de WAV PCM de 16 bits a 16 kHz en mono.
TIMEOUT = (5, 30)


class VozError(Exception):
    """Error que se puede explicar en la página."""


def usa_api_directa() -> bool:
    return bool(secreto("ELEVENLABS_API_KEY"))


def microfono_navegador(clave: str) -> str:
    import streamlit as st

    script = Path(__file__).with_name("assets") / "microfono.js"
    componente = st.components.v2.component(
        "microfono_tango",
        html='<button type="button">Grabá tu pregunta</button><span role="status"></span>',
        css="""button { font: inherit; color: var(--st-text-color); background: transparent;
            border: 1px solid var(--st-text-color); border-radius: .4rem; padding: .4rem .8rem; cursor: pointer; }
            button:disabled { opacity: .65; cursor: default; } span { display: block; margin-top: .4rem; }""",
        js=script.read_text(encoding="utf-8"),
    )
    resultado = componente(key=f"microfono_{clave}", on_pregunta_change=lambda: None)
    return resultado.pregunta or ""


def _pedir(ruta: str, **datos) -> requests.Response:
    clave = secreto("ELEVENLABS_API_KEY")
    if not clave:
        raise VozError("La voz de Tango todavía no está disponible.")
    respuesta = requests.post(
        f"{API}/{ruta}", headers={"xi-api-key": clave}, timeout=TIMEOUT, allow_redirects=False, **datos
    )
    if respuesta.status_code != 200:
        raise VozError("La voz de Tango no está disponible en este momento.")
    return respuesta


def transcribir(audio: bytes) -> str:
    if len(audio) > MAX_AUDIO_BYTES:
        raise VozError("Grabá una pregunta de menos de un minuto.")
    if len(audio) <= 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise VozError("No pudimos leer la grabación. Probá de nuevo.")
    try:
        respuesta = _pedir(
            "speech-to-text",
            files={"file": ("pregunta.wav", audio, "audio/wav")},
            data={"model_id": "scribe_v2", "language_code": "es", "tag_audio_events": "false"},
        )
        cuerpo = respuesta.json()
        texto = cuerpo.get("text") if isinstance(cuerpo, dict) else None
    except (requests.RequestException, ValueError, VozError) as exc:
        raise VozError("No pudimos escuchar la pregunta. Probá de nuevo o escribila abajo.") from exc
    if not isinstance(texto, str) or not texto.strip():
        raise VozError("No se entendió la pregunta. Probá grabarla otra vez.")
    return texto.strip()


def sintetizar(texto: str) -> tuple[bytes, str]:
    texto = re.sub(r"[*_`#]", "", texto.replace("[FIN]", ""))
    texto = " ".join(texto.split())[:1500]
    if not texto:
        raise VozError("Todavía no hay una respuesta para escuchar.")
    try:
        respuesta = _sintetizar_directo(texto) if usa_api_directa() else requests.get(
            f"{API_AGROTANGO_ORIGINAL}/api/tts", params={"texto": texto}, headers={"Accept-Language": "es-AR"},
            timeout=(5, 45), allow_redirects=False,
        )
        respuesta.raise_for_status()
    except (requests.RequestException, VozError) as exc:
        raise VozError("No pudimos reproducir la voz. La respuesta está escrita en el chat.") from exc
    formato = respuesta.headers.get("Content-Type", "").split(";", 1)[0]
    if not respuesta.content or not formato.startswith("audio/"):
        raise VozError("No pudimos reproducir la voz. La respuesta está escrita en el chat.")
    return respuesta.content, formato


def _sintetizar_directo(texto: str) -> requests.Response:
    voz = quote(secreto("ELEVENLABS_VOICE_ES") or VOZ_NATALI, safe="")
    modelo = secreto("ELEVENLABS_MODEL") or MODELO_VOZ
    datos = {"text": texto, "model_id": modelo}
    if modelo not in {"eleven_multilingual_v1", "eleven_multilingual_v2"}:
        datos["language_code"] = "es"
    return _pedir(f"text-to-speech/{voz}", params={"output_format": "mp3_44100_128"}, json=datos)
