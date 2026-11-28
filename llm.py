"""Tango, el agrónomo virtual de Agrotango.

- `ask_tango(contexto, pregunta)` → str. `ask_tango_stream(...)` → va devolviendo el texto de a pedacitos.
- Las preguntas usan el Azure OpenAI de Agrotango original por defecto. LLM_PROVIDER permite elegir un proveedor directo.
- LLM_MODEL permite elegir el modelo o, en Azure, el nombre del deployment.
- El resumen inicial y las respuestas de respaldo también se pueden generar con reglas.
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from typing import Callable, Iterator
from unicodedata import combining, normalize
from urllib.parse import urlsplit

import config

# ── Configuración del proveedor ──────────────────────────────────────────────
PROVEEDOR_DEFECTO = "claude"
MODELOS_DEFECTO = {"azure": "gpt-5-mini", "claude": "claude-opus-5-5", "openai": "gpt-5-mini",
                  "gemini": "gemini-2.5-flash"}
VARIABLE_CLAVE = {"azure": "AZURE_OPENAI_API_KEY", "claude": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY",
                  "gemini": "GEMINI_API_KEY"}
NOMBRE_PROVEEDOR = {"azure": "Azure OpenAI", "claude": "Claude", "openai": "OpenAI", "gemini": "Gemini"}
TIMEOUT_IA = 90  # segundos

PEDIDO_INFORME = "Armame el informe del lote con estos indicadores."
PEDIDO_FINANZAS = "Armame la lectura de riesgo climático de este lote para la entidad financiera."
AVISO_RESPUESTA_AUTOMATICA = "_La charla no se pudo conectar. Te dejo una respuesta automática._\n\n"


def _azure_endpoint(endpoint: str) -> str:
    """Acepta el enlace del proyecto o el dominio del recurso, igual que Agrotango original."""
    try:
        url = urlsplit(endpoint)
        host = url.hostname or ""
    except ValueError:
        return ""
    if url.scheme == "https" and url.netloc.lower() == host and host.endswith(
        (".openai.azure.com", ".services.ai.azure.com")
    ):
        return f"https://{host}/openai/v1/chat/completions"
    return ""


def configuracion() -> dict:
    azure_clave = config.secreto("AZURE_OPENAI_API_KEY")
    azure_url = _azure_endpoint(config.secreto("AZURE_OPENAI_ENDPOINT") or "")
    por_defecto = "azure" if azure_url and azure_clave else PROVEEDOR_DEFECTO
    proveedor = (config.secreto("LLM_PROVIDER") or por_defecto).lower()
    if proveedor not in MODELOS_DEFECTO:
        proveedor = por_defecto
    es_azure = proveedor == "azure"
    clave = azure_clave if es_azure else config.secreto(VARIABLE_CLAVE[proveedor])
    modelo_azure = config.secreto("AZURE_OPENAI_MODEL") if es_azure else None
    return {
        "proveedor": proveedor,
        "nombre": NOMBRE_PROVEEDOR[proveedor],
        "modelo": config.secreto("LLM_MODEL") or modelo_azure or MODELOS_DEFECTO[proveedor],
        "clave": clave,
        "url": azure_url if es_azure else "",
        "activo": bool(clave and (azure_url or not es_azure)),
    }


# ── Prompts ──────────────────────────────────────────────────────────────────
IDENTIDAD_TANGO = (
    f"Estás en Agrotango Aleph. {config.CREDITO_PROYECTO} "
    "Usá estos créditos cuando pregunten por el equipo o el evento. "
    "NASA POWER aporta el historial y Open-Meteo el tiempo actual. Escribí sin emojis."
)
INSTRUCCION_TIEMPO = (
    "Para preguntas sobre el tiempo ahora usá tiempo_actual de Open-Meteo. "
    "Son estimaciones para la hora local indicada. Conservá los decimales del panel. Si un dato falta, decilo. "
    "Reservá los datos diarios de NASA POWER para la lectura de los últimos días."
)

SYSTEM_GENERAL = IDENTIDAD_TANGO + """

Sos Tango, el asistente de Agrotango. Hablale a un productor argentino con voseo, frases cortas y palabras de todos los días. Usá «días de mucho calor» y «lo habitual» en lugar de siglas o términos técnicos.

Recibís datos de NASA POWER sobre el clima reciente de la zona. Cuando te pidan el informe, contá en una o dos frases qué pasó, usando uno o dos números que ayuden a entenderlo. Después, bajo el título **Qué revisar**, sugerí una verificación concreta que pueda hacer en el campo. Todo el informe tiene hasta 70 palabras.

Para preguntas, respondé directo en una o dos frases. Si piden algo que los datos no muestran, explicá qué conviene comprobar. Usá solo los números del JSON. Cuando falta un dato, decí qué falta. Hablá de la zona y reservá las afirmaciones sobre el campo para lo que el usuario haya observado. El balance del clima compara lluvia y demanda estimada de agua. Evitá presentarlo como humedad del suelo. No indiques productos, dosis ni qué sembrar a partir del semáforo."""

SYSTEM_FINANZAS = IDENTIDAD_TANGO + """

Sos Tango, el analista agroclimático de Agrotango. Ahora le escribís a una entidad financiera (banco, aseguradora o acopio) que está decidiendo un crédito, un seguro o un adelanto de cosecha para un productor. Tono profesional pero claro, en español rioplatense, sin jerga innecesaria.

Vas a recibir los indicadores climáticos del lote en JSON (datos satelitales de NASA POWER), con un score de riesgo climático de 0 (sin riesgo) a 100 (riesgo máximo).

Cuando te pidan la lectura de riesgo, respondé en Markdown con estas partes:
**Score de riesgo climático**: el número y su categoría (bajo, moderado o alto según el semáforo).
**Lectura**: 2 o 3 frases que expliquen qué empuja el score, con los números del JSON.
**Implicancias**: tres viñetas: crédito, seguro y adelanto de cosecha.
**Qué monitorear**: condiciones o hitos para revisar el score.

Reglas:
- Usá solo los números del JSON. No inventes rindes, precios, tasas, pronósticos ni montos.
- El score es un insumo para el análisis, no un veredicto: nunca digas "aprobar" o "rechazar".
- Si faltan datos o hay advertencias, decilo. Los datos son de la zona (~50 km), no del lote puntual.
- No pasa de 200 palabras. En preguntas de seguimiento contestá corto (2 a 5 frases)."""


def _mensajes(contexto: dict, pregunta: str, historial: list[dict] | None) -> list[dict]:
    """El JSON va siempre en el primer mensaje del usuario; después, la charla."""
    bloque = "Indicadores del lote (JSON):\n```json\n" + json.dumps(contexto, ensure_ascii=False, indent=1) + "\n```\n\n"
    historial = [m for m in (historial or []) if m.get("content")]
    if not historial:
        return [{"role": "user", "content": bloque + pregunta}]
    primero, *resto = historial
    return [{"role": "user", "content": bloque + primero["content"]}, *resto,
            {"role": "user", "content": pregunta}]


# ── Proveedores ──────────────────────────────────────────────────────────────
# Modelos de Claude que aceptan el respaldo del lado del servidor ante una negativa por seguridad
_CLAUDE_CON_FALLBACK = ("claude-opus-5", "claude-fable-5", "claude-sonnet-5-5")


def _claude(cfg: dict, system: str, mensajes: list[dict]) -> Iterator[str]:
    import anthropic

    client = anthropic.Anthropic(api_key=cfg["clave"], timeout=TIMEOUT_IA, max_retries=1)
    extra = {}
    if cfg["modelo"].startswith(_CLAUDE_CON_FALLBACK):
        # Si el modelo declina por un filtro de seguridad, la API reintenta sola con otro modelo
        extra = {"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
    with client.beta.messages.stream(
        model=cfg["modelo"],
        max_tokens=16000,
        system=system,
        messages=mensajes,
        output_config={"effort": "low"},  # charla e informes cortos: rápido y barato
        **extra,
    ) as stream:
        yield from stream.text_stream
        final = stream.get_final_message()
    if final.stop_reason == "refusal":
        yield "\n\n_Esta consulta no la puedo responder. Probá preguntarlo de otra forma._"
    elif final.stop_reason == "max_tokens":
        yield "\n\n_(Me quedé sin espacio para terminar la respuesta.)_"


def _openai(cfg: dict, system: str, mensajes: list[dict]) -> Iterator[str]:
    import requests

    r = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {cfg['clave']}"},
        json={"model": cfg["modelo"], "messages": [{"role": "system", "content": system}, *mensajes]},
        timeout=TIMEOUT_IA,
    )
    r.raise_for_status()
    yield r.json()["choices"][0]["message"]["content"]


def _azure(cfg: dict, system: str, mensajes: list[dict]) -> Iterator[str]:
    import requests

    datos = {"model": cfg["modelo"], "messages": [{"role": "system", "content": system}, *mensajes]}
    if cfg["modelo"].startswith("gpt-5"):
        datos["reasoning_effort"] = "low"
    r = requests.post(cfg["url"], headers={"api-key": cfg["clave"]}, json=datos,
                      timeout=(5, 35), allow_redirects=False)
    r.raise_for_status()
    texto = r.json()["choices"][0]["message"].get("content")
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError("Azure no devolvió texto.")
    yield texto


def _gemini(cfg: dict, system: str, mensajes: list[dict]) -> Iterator[str]:
    import requests

    r = requests.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['modelo']}:generateContent",
        headers={"x-goog-api-key": cfg["clave"]},
        json={
            "system_instruction": {"parts": [{"text": system}]},
            "contents": [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                         for m in mensajes],
        },
        timeout=TIMEOUT_IA,
    )
    r.raise_for_status()
    partes = r.json()["candidates"][0]["content"]["parts"]
    yield "".join(p.get("text", "") for p in partes)


PROVEEDORES: dict[str, Callable[[dict, str, list[dict]], Iterator[str]]] = {
    "azure": _azure, "claude": _claude, "openai": _openai, "gemini": _gemini,
}


# ── Respuestas que se arman acá, sin depender de la IA ───────────────────────
# Todavía no hay pronóstico conectado: si preguntan por el futuro, lo decimos claro y al instante.
_FUTURO = re.compile(
    r"(?<!la )\bma[ñn]ana\b|pron[oó]stic|va a (?:llover|hacer|helar|refrescar|granizar|soplar)|llover[áa]\b|"
    r"(?:semana|mes) que viene|pr[oó]xim[oa]s? (?:d[ií]as|semana|horas)|esta noche",
    re.IGNORECASE,
)
RESPUESTA_SIN_PRONOSTICO = (
    "Todavía no tengo el pronóstico para este campo. Lo que sí te puedo contar es cómo vino el clima en la zona "
    "hasta ahora y qué tiempo hace en este momento."
)
# Nombres del campo de ejemplo del servicio original: si aparecen, esa respuesta no es sobre este campo
_CAMPO_AJENO = re.compile(r"\bL[1-4]\b|\bLa Celeste\b|\bLa Pastura\b|\bEl Molino\b|\bLa Loma\b")
_RECORRIDA = re.compile(r"recorr|(?:qu[eé]|cu[aá]l) lote|lote.*(?:primero|antes)|d[oó]nde (?:empiezo|arranco)",
                        re.IGNORECASE)


def es_pregunta_de_recorrida(pregunta: str) -> bool:
    return bool(_RECORRIDA.search(pregunta))


def recorrida_por_reglas(lotes: list[dict]) -> str:
    """Por qué lote empezar a recorrer: del que muestra más señales de riesgo al más tranquilo.

    Cada lote: {"nombre", "nivel", "score", "celda"} (celda = zona de datos de la NASA, opcional).
    """
    evaluados = [l for l in lotes if l.get("score") is not None]
    if not evaluados:
        return "Todavía no tengo datos suficientes para ordenar tus lotes. Volvé a mirar en unos días."
    orden = sorted(evaluados, key=lambda l: l["score"], reverse=True)
    primero = orden[0]
    que_mirar = config.RECOMENDACIONES[primero["nivel"]]["monitoreo"]
    que_mirar = que_mirar[0].lower() + que_mirar[1:]

    def nombre(l: dict) -> str:
        return f"{l['nombre']} ({config.NIVELES[l['nivel']]['titulo'].lower()}, {l['score']}/100)"

    if len(lotes) == 1:
        return (f"Tenés un solo lote marcado: {nombre(primero)}. Cuando vayas, {que_mirar} "
                "Si sumás otros lotes, te digo por cuál empezar.")
    sin_datos = [l["nombre"] for l in lotes if l.get("score") is None]
    aviso = f" De {', '.join(sin_datos)} todavía no tengo datos suficientes." if sin_datos else ""
    celdas = {l.get("celda") for l in evaluados}
    if len(evaluados) > 1 and len(celdas) == 1 and None not in celdas:
        return (f"Tus lotes caen en la misma zona de datos de la NASA (unos 50 km), así que el clima no los "
                f"distingue: todos dan {config.NIVELES[primero['nivel']]['titulo'].lower()} ({primero['score']}/100). "
                f"Empezá por el que veas más comprometido en el campo. Cuando llegues, {que_mirar}{aviso}")
    texto = f"Empezá por {nombre(primero)}: es el que muestra más señales de riesgo."
    if len(orden) > 1:
        texto += " Después " + ", después ".join(nombre(l) for l in orden[1:]) + "."
    return f"{texto} Cuando llegues, {que_mirar}{aviso}"


# ── API pública ──────────────────────────────────────────────────────────────
def _respuesta_autoria(pregunta: str) -> str | None:
    """Resuelve las preguntas de presentación y autoría con los créditos de esta versión."""
    texto = "".join(letra for letra in normalize("NFD", pregunta.casefold()) if not combining(letra))
    presentacion = r"\W*(?:(?:quien|que) sos(?:,? tango)?|presentate(?:,? tango)?|que es agrotango(?: aleph)?)\W*"
    if re.fullmatch(presentacion, texto):
        return (
            f"Soy Tango. {config.CREDITO_PROYECTO} "
            "Podés dibujar tu lote y preguntarme cómo viene el clima de la zona."
        )

    acciones = r"creo|crearon|cread[oa]s?|hizo|hicieron|hech[oa]s?|desarrollo|desarrollaron|programo|programaron|armo|armaron"
    autor = rf"\b(?:{acciones}|autor(?:es)?|creador(?:es)?)\b"
    proyecto = r"\b(?:tango|agrotango|(?:esta|la) (?:app|aplicacion|pagina)|esta version|este proyecto)\b"
    pregunta_directa = (
        rf"\b(?:quien(?:es)?|que equipo)\s+(?:te|lo|la)\s+(?:{acciones})\b"
        r"|\b(?:te (?:creo|crearon|programo|programaron)|(?:tu|tus) (?:autor(?:es)?|creador(?:es)?))\b"
    )
    origen = r"\b(?:sos de (?:la nasa|celeste y blanca space)|de que equipo sos|cual es tu equipo)\b"
    evento = r"^\W*(?:para|en) que hackathon\b"
    pregunta_equipo = r"\b(?:quien(?:es)?|que equipo|nasa|celeste y blanca space|cread[oa]s?|creador(?:es)?|autor(?:es)?)\b"
    autoria_proyecto = re.search(autor, texto) and re.search(proyecto, texto) and re.search(pregunta_equipo, texto)
    if autoria_proyecto or re.search(pregunta_directa, texto) or re.search(origen, texto) or re.search(evento, texto):
        fuente = " NASA POWER aporta los datos del clima." if re.search(r"\bnasa\b", texto) else ""
        return config.CREDITO_PROYECTO + fuente
    return None


def _resumen_tiempo(datos: dict | None, pregunta: str = "") -> str:
    if not datos:
        return "Por ahora no hay datos del tiempo actual para esta zona."

    hora = datetime.fromisoformat(datos["fecha_local"])
    minutos = datos.get("intervalo_minutos")
    precipitacion = f"precipitación en {minutos} min" if minutos else "precipitación reciente"
    campos = (
        ("cielo", "cielo", "", r"cielo|despejado|nublado|cubierto"),
        ("temperatura_c", "temperatura", " °C", r"temperatura|cu[aá]ntos grados|calor"),
        ("sensacion_c", "sensación térmica", " °C", r"sensaci[oó]n|t[eé]rmica"),
        ("humedad_pct", "humedad del aire", " %", r"humedad"),
        ("nubosidad_pct", "nubosidad", " %", r"nubosidad|nubes"),
        ("uv", "índice UV", "", r"\buv\b"),
        ("viento_kmh", "viento", " km/h", r"viento"),
        ("rafagas_kmh", "ráfagas", " km/h", r"r[aá]fagas"),
        ("precipitacion_mm", precipitacion, " mm", r"precipit|lluev|llov|lluvia"),
    )
    solicitados = [campo for campo in campos if re.search(campo[3], pregunta)]
    detalles = []
    for clave, nombre, unidad, _ in solicitados or campos:
        valor = datos.get(clave)
        if valor is None:
            medida = "sin dato"
        elif clave == "cielo":
            medida = valor.lower()
        else:
            medida = _n(valor, 1).removesuffix(",0") + unidad
        detalles.append(f"{nombre} {medida}")
    lectura = ", ".join(detalles)
    return f"Estimación de Open-Meteo del {hora:%d/%m a las %H:%M} (hora local). {lectura[0].upper()}{lectura[1:]}."


def _lectura_tiempo_actual(contexto: dict, pregunta: str) -> str | None:
    if "tiempo_actual" not in contexto:
        return None
    p = pregunta.lower()
    if re.search(
        r"\b(?:ayer|anteayer|últimos|ultimos|mañana)\b|semana pasada|pron[oó]stico|humedad (?:del suelo|de la tierra)", p
    ):
        return None
    tiene_momento = re.search(r"\b(?:ahora|hoy)\b|en este momento", p)
    tema_del_tiempo = re.search(r"tiempo|clima|temperatura|calor|lluev|llov|lluvia|precipit|humedad", p)
    pide_datos_actuales = re.search(
        r"\buv\b|sensaci[oó]n t[eé]rmica|humedad del aire|nubosidad|despejado|nublado|viento|r[aá]fagas"
        r"|temperatura (?:hace|hay|marca)|(?:cu[aá]l es la|decime la|qu[eé]) temperatura"
        r"|cu[aá]nta humedad|llueve|est[aá] lloviendo", p
    )
    if pide_datos_actuales or (tiene_momento and tema_del_tiempo):
        return _resumen_tiempo(contexto["tiempo_actual"], p)
    return None


def _azure_original(contexto: dict, pregunta: str, historial: list[dict] | None) -> str:
    """Usa el Azure del servicio original con los indicadores calculados por esta página."""
    import requests

    ind = contexto["indicadores"]
    lluvia, calor = ind["lluvia"], ind["estres_termico"]
    racha, balance = ind["racha_seca"], ind["balance_hidrico"]

    def dato(valor, unidad: str = "") -> str:  # sin dato suficiente, lo decimos con palabras
        return "sin datos suficientes" if valor is None else f"{valor}{unidad}"

    lluvia_habitual = "sin comparación con lo habitual"
    if lluvia["porcentaje_de_lo_normal"] is not None:
        lluvia_habitual = f"habitual {lluvia['normal_mm']} mm ({lluvia['porcentaje_de_lo_normal']}%)"
    faltan = contexto["datos_faltantes"]
    if contexto.get("datos_suficientes", True):
        semaforo = f"semáforo {contexto['semaforo_general']}, indicador {contexto['score_riesgo_0_100']}/100. "
    else:
        semaforo = ("semáforo sin color: los datos no alcanzan para evaluar la zona; decilo y no saques "
                    "conclusiones sobre sequía o calor. ")
    resumen = (
        f"Ficha del campo que el productor ya marcó en Agrotango Aleph, NASA POWER (~50 km). "
        f"{contexto['ventana']['dias']} días hasta {contexto['fecha_analisis']}; "
        f"cultivo elegido: {contexto['cultivo']['nombre']}. "
        f"Lluvia {dato(lluvia['acumulada_mm'], ' mm')}, {lluvia_habitual}; "
        f"calor {dato(calor['dias'], ' días')} arriba de {calor['dias_con_maxima_mayor_a_c']} °C; "
        f"balance del clima {dato(balance['lluvia_menos_eto_mm'], ' mm')}; "
        f"racha seca {dato(racha['dias_seguidos_con_menos_de_1mm'], ' días')}; "
        f"{semaforo}"
        f"Días completos: {faltan.get('dias_completos', '?')} de {contexto['ventana']['dias']}. "
        "El balance compara lluvia con demanda de agua. La humedad del suelo se revisa en el campo."
    )
    historial = historial or []
    if historial and historial[0]["content"] in (PEDIDO_INFORME, PEDIDO_FINANZAS):
        historial = historial[2:]
    turnos = [
        {"rol": "usuario" if turno["role"] == "user" else "yarbis", "texto": turno["content"][:600]}
        for turno in historial[-6:]
    ]
    if turnos and turnos[0]["rol"] == "usuario":
        turnos[0]["texto"] = f"{resumen}\n\n{turnos[0]['texto']}"[:600]
    else:
        turnos.insert(0, {"rol": "usuario", "texto": resumen})
    identidad = IDENTIDAD_TANGO
    if "tiempo_actual" in contexto:
        identidad += "\n" + _resumen_tiempo(contexto["tiempo_actual"])
    turnos.insert(0, {"rol": "usuario", "texto": identidad})
    instruccion = (
        "El campo ya está elegido. Para el tiempo ahora, usá la última estimación de Open-Meteo de esta charla. "
        "Conservá los decimales. Usá NASA POWER para los últimos días. Contestá en criollo y sin emojis. "
        "Evitá pedir número de lote o consultar otros campos. "
        "Hablá solo de este campo: no nombres otros campos ni lotes de ejemplo. "
        "Si falta un dato, decilo. Pregunta: "
    )
    if contexto.get("modo") == "finanzas":
        instruccion += "Describí las señales del clima y evitá decidir sobre crédito o seguro. "
    cuerpo = {"pregunta": instruccion + pregunta[:500 - len(instruccion)], "historial": turnos}
    r = requests.post(
        f"{config.API_AGROTANGO_ORIGINAL}/api/ask", json=cuerpo, timeout=(5, 25), allow_redirects=False
    )
    r.raise_for_status()
    datos = r.json()
    texto = datos.get("respuesta")
    if datos.get("modo") != "ia" or not isinstance(texto, str):
        raise ValueError("El servicio original no devolvió una respuesta de Azure.")
    texto = texto.replace("[FIN]", "").strip()
    if not texto:
        raise ValueError("Azure devolvió una respuesta vacía.")
    return texto


def ask_tango_stream(contexto: dict, pregunta: str, historial: list[dict] | None = None) -> Iterator[str]:
    """Respuesta de Tango de a pedacitos (para st.write_stream). Nunca levanta excepciones."""
    autoria = _respuesta_autoria(pregunta)
    if autoria:
        yield autoria
        return
    aptitud = contexto.get("aptitud")
    if aptitud and re.search(r"\b(?:sembr\w*|plantar|aptitud|ladera|pendiente|relieve)\b", pregunta, re.I):
        yield f"{aptitud['titulo']}. {aptitud['detalle']}"
        return
    if _FUTURO.search(pregunta):
        yield RESPUESTA_SIN_PRONOSTICO
        return
    if contexto.get("lotes") and es_pregunta_de_recorrida(pregunta):
        yield from _de_a_poco(recorrida_por_reglas(contexto["lotes"]))
        return
    pide_lectura = not re.search(
        r"por qu[eé]|explic|qu[eé] (?:significa|implica|hago)|conviene|riesgo|puedo|deber[ií]a", pregunta.lower()
    )
    if pide_lectura and (lectura := _lectura_tiempo_actual(contexto, pregunta)):
        yield lectura
        return
    cfg = configuracion()
    es_conversacion = historial is not None or pregunta not in (PEDIDO_INFORME, PEDIDO_FINANZAS)
    if not cfg["activo"]:
        if es_conversacion:
            try:
                texto = _azure_original(contexto, pregunta, historial)
            except Exception:
                yield AVISO_RESPUESTA_AUTOMATICA
            else:
                if not _CAMPO_AJENO.search(texto):
                    yield texto
                    return
                # Habló del campo de ejemplo del servicio original: contestan las reglas, con datos de este campo
        yield from _de_a_poco(respuesta_por_reglas(contexto, pregunta))
        return
    system = SYSTEM_FINANZAS if contexto.get("modo") == "finanzas" else SYSTEM_GENERAL
    if "tiempo_actual" in contexto:
        system += "\n\n" + INSTRUCCION_TIEMPO
    hubo_texto = False
    try:
        for pedazo in PROVEEDORES[cfg["proveedor"]](cfg, system, _mensajes(contexto, pregunta, historial)):
            hubo_texto = True
            yield pedazo
    except Exception:  # Si el proveedor falla, la lectura por reglas sigue disponible.
        if hubo_texto:
            yield "\n\n_La respuesta quedó a medias. Probá de nuevo._"
        else:
            if es_conversacion:
                yield AVISO_RESPUESTA_AUTOMATICA
            yield from _de_a_poco(respuesta_por_reglas(contexto, pregunta))


def ask_tango(contexto: dict, pregunta: str, historial: list[dict] | None = None) -> str:
    """Respuesta completa de Tango como texto."""
    return "".join(ask_tango_stream(contexto, pregunta, historial))


def _de_a_poco(texto: str) -> Iterator[str]:
    # Partimos en palabras para que el respaldo también "se escriba" en pantalla
    yield from re.findall(r"\S+\s*", texto)


# ── Respaldo por reglas ──────────────────────────────────────────────────────
def _fecha(iso: str | None) -> str:
    return f"{iso[8:10]}/{iso[5:7]}" if iso else "?"


def _n(x, dec: int = 0) -> str:
    """Número con coma decimal, como se escribe acá."""
    if x is None:
        return "s/d"
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _frases_situacion(ctx: dict) -> list[str]:
    ind, dias = ctx["indicadores"], ctx["ventana"]["dias"]
    ll, te, bh, rs = ind["lluvia"], ind["estres_termico"], ind["balance_hidrico"], ind["racha_seca"]
    frases = []
    pct = ll["porcentaje_de_lo_normal"]
    if pct is None:
        if ll["mayor_lluvia_mm"] is None:
            frases.append(f"Faltan datos de lluvia para esos {dias} días.")
        else:
            frases.append(f"En los días con datos cayeron {_n(ll['acumulada_mm'])} mm. Falta la comparación con lo habitual.")
    else:
        frases.append(f"En {dias} días llovieron {_n(ll['acumulada_mm'])} mm en la zona, "
                      f"el {_n(pct)} % de lo habitual.")
    if te["dias_cada_30"] is None:
        frases.append("Faltan datos de temperatura.")
    elif te["dias"]:
        frases.append(f"Hizo más de {te['dias_con_maxima_mayor_a_c']} °C durante {te['dias']} días. "
                      f"La máxima fue de {_n(te['maxima_pico_c'], 1)} °C el {_fecha(te['fecha_pico'])}.")
    else:
        frases.append(f"En los días con datos, la máxima se mantuvo en {te['dias_con_maxima_mayor_a_c']} °C o menos.")
    if bh["promedio_mm_por_dia"] is not None:
        frases.append(f"La diferencia entre la lluvia y lo que pidió la atmósfera fue de "
                      f"{_n(bh['lluvia_menos_eto_mm'])} mm.")
    if rs["semaforo"] in ("amarillo", "rojo"):
        frases.append(f"La racha seca más larga fue de {rs['dias_seguidos_con_menos_de_1mm']} días seguidos "
                      f"(del {_fecha(rs['desde'])} al {_fecha(rs['hasta'])}).")
    return frases


def _motivos(ctx: dict) -> str:
    ind = ctx["indicadores"]
    nombres = {"lluvia": "la falta de lluvia", "estres_termico": "el calor", "balance_hidrico": "el balance hídrico",
               "racha_seca": "la racha seca"}
    rojos = [nombres[k] for k, v in ind.items() if v["semaforo"] == "rojo"]
    amarillos = [nombres[k] for k, v in ind.items() if v["semaforo"] == "amarillo"]
    if (ind["lluvia"]["porcentaje_de_lo_normal"] or 0) > config.UMBRALES["lluvia_pct"]["exceso"]:
        return "llovió mucho más de lo normal y puede haber excesos de agua"
    if rojos:
        return "pesan " + " y ".join(rojos[:2]) + (f", y además {amarillos[0]}" if amarillos else "")
    if amarillos:
        return "hay que mirar " + " y ".join(amarillos[:2])
    return "los cuatro indicadores están dentro de lo esperable"


def informe_por_reglas(ctx: dict) -> str:
    nivel = ctx["semaforo_general"]
    if nivel == "sin_datos":
        faltan = ctx["datos_faltantes"]
        return (f"Todavía no puedo evaluar esta zona: solo {faltan.get('dias_completos', 0)} de "
                f"{ctx['ventana']['dias']} días tienen lluvia y temperaturas completas. "
                "Volvé a mirar en unos días, cuando la NASA publique los datos que faltan.")
    lectura = " ".join(_frases_situacion(ctx)[:2])
    faltan, dias = ctx["datos_faltantes"].get("dias_en_lo_evaluado", 0), ctx["ventana"]["dias"]
    if dias and 100 * faltan / dias > config.MAX_FALTANTES_PCT:
        lectura += f" Ojo: faltan datos en {faltan} de {dias} días."
    revision = config.RECOMENDACIONES[nivel]["monitoreo"]
    return f"{lectura}\n\n**Qué revisar**\n\n{revision}"


def finanzas_por_reglas(ctx: dict) -> str:
    nivel = ctx["semaforo_general"]
    if nivel == "sin_datos":
        return "No hay datos suficientes para calcular el score de riesgo climático de este lote."
    f = config.FINANZAS[nivel]
    categoria = {"verde": "bajo", "amarillo": "moderado", "rojo": "alto"}[nivel]
    partes = [
        f"**Score de riesgo climático**: {ctx['score_riesgo_0_100']}/100, riesgo {categoria}",
        f"**Lectura**: {f['lectura']} " + " ".join(_frases_situacion(ctx)[:3]),
        "**Implicancias**",
        f"- **Crédito**: {f['credito']}",
        f"- **Seguro**: {f['seguro']}",
        f"- **Adelanto de cosecha**: {f['adelanto']}",
        f"**Qué monitorear**: {f['condiciones']} Datos de zona (~50 km): complementar con inspección del lote.",
    ]
    return "\n\n".join(partes)


def respuesta_por_reglas(ctx: dict, pregunta: str) -> str:
    """Informe o respuesta corta a una pregunta, sin IA."""
    if pregunta in (PEDIDO_INFORME, PEDIDO_FINANZAS):
        return finanzas_por_reglas(ctx) if ctx.get("modo") == "finanzas" else informe_por_reglas(ctx)
    if lectura := _lectura_tiempo_actual(ctx, pregunta):
        return lectura
    nivel = ctx["semaforo_general"]
    if nivel == "sin_datos":
        return "Me faltan datos para contestar sobre esos días."
    rec, frases = config.RECOMENDACIONES[nivel], _frases_situacion(ctx)
    fin = config.FINANZAS[nivel]
    p = pregunta.lower()
    nombres = {"lluvia": "lluvia", "balance": "balance hídrico", "racha": "racha seca", "estres": "estrés térmico"}
    if (ctx.get("modo") == "finanzas" or "score" in p) and re.search(
        r"empuja|por qu|explic|compon|pesa", p
    ) and ctx.get("score_componentes"):
        comps = sorted(ctx["score_componentes"].items(), key=lambda kv: -kv[1]["riesgo_0_100"] * kv[1]["peso"])
        detalle = ", ".join(f"{nombres[k]} {v['riesgo_0_100']}/100 (pesa {int(v['peso'] * 100)} %)" for k, v in comps)
        texto = (f"El score da {ctx['score_riesgo_0_100']}/100 porque {_motivos(ctx)}. Por componente: {detalle}.")
    elif re.search(r"segur|póliza|poliza|cobertura", p):
        texto = f"{fin['seguro']} {fin['lectura']}"
    elif re.search(r"condici|pedir|garant|crédit|credit|banco|préstamo|prestamo", p):
        texto = f"{fin['credito']} {fin['condiciones']}"
    elif ctx.get("modo") == "finanzas" and re.search(r"adelant|acopio|cosecha", p):
        texto = fin["adelanto"]
    elif re.search(r"llov|lluvia|seca|sequ", p):
        texto = frases[0]
    elif re.search(r"agua|humedad", p):
        texto = rec["hidrica"]
    elif re.search(r"calor|temperatura|grados|máxima|maxima", p):
        texto = frases[1]
    elif re.search(r"sembr|siembra|fecha", p):
        texto = rec["siembra"]
    elif re.search(r"rotaci|cultivo|maíz|maiz|soja|trigo|girasol|sorgo", p):
        texto = rec["rotacion"]
    elif re.search(r"riesgo|score", p):
        texto = f"El score de riesgo climático da {ctx['score_riesgo_0_100']}/100. {fin['lectura']}"
    elif re.search(r"monitor|mir[aoá]|seguir|controlar|revis", p):
        texto = fin["condiciones"] if ctx.get("modo") == "finanzas" else rec["monitoreo"]
    else:
        texto = "Puedo contarte cuánto llovió, cómo vino el calor o qué revisar en el campo."
    return texto
