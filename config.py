"""Configuración de Agrotango: umbrales, pesos, cultivos y textos.

Todo lo que haya que ajustar durante la hackathon se toca acá, sin meterse en la lógica.
"""
import os
from datetime import date

# ── Marca ────────────────────────────────────────────────────────────────────
APP_NOMBRE = "Agrotango"
APP_LEMA = "El clima de tu zona, en criollo"
CREDITO_PROYECTO = "Agrotango Aleph lo crearon Santiago Portillo y Thiago Gomez para participar en la Hackathon de Aleph."
API_AGROTANGO_ORIGINAL = "https://agrotango.onrender.com"


def secreto(nombre: str) -> str | None:
    """Lee la configuración privada de Streamlit o del entorno del servidor."""
    import streamlit as st

    try:
        valor = st.secrets.get(nombre)
    except (FileNotFoundError, ValueError):
        valor = None
    return str(valor or os.getenv(nombre) or "").strip() or None

# ── Ubicación y fechas ───────────────────────────────────────────────────────
LAT_DEFECTO = -32.95   # Rosario
LON_DEFECTO = -60.65
ZOOM_MAPA = 8

VENTANAS = [30, 60, 90]          # días hacia atrás desde la fecha de análisis
VENTANA_DEFECTO = 60
VENTANA_TEXTO = {30: "1 mes", 60: "2 meses", 90: "3 meses"}

# Pueblos para ubicar el campo sin dibujar (centro aproximado). El dato de la NASA cubre ~50 km,
# así que elegir el pueblo más cercano ya da una buena idea del clima de la zona.
PUEBLOS = {
    "Rosario": (-32.95, -60.65),
    "Pergamino": (-33.89, -60.57),
    "Venado Tuerto": (-33.75, -61.97),
    "Casilda": (-33.04, -61.17),
    "Cañada de Gómez": (-32.82, -61.39),
    "Firmat": (-33.46, -61.49),
    "San Nicolás": (-33.33, -60.22),
    "Marcos Juárez": (-32.70, -62.10),
    "Villa María": (-32.41, -63.24),
    "Río Cuarto": (-33.12, -64.35),
    "Rafaela": (-31.25, -61.49),
    "Santa Fe": (-31.63, -60.70),
    "Paraná": (-31.73, -60.52),
    "Junín": (-34.59, -60.95),
    "9 de Julio": (-35.44, -60.88),
    "Tandil": (-37.32, -59.13),
    "Bahía Blanca": (-38.72, -62.27),
}
VENTANA_MAX = max(VENTANAS)
MAX_DIAS_RESPALDO = 7           # Antigüedad máxima de una copia local para la vista actual.
DIAS_DESCARGA = VENTANA_MAX + 30 + MAX_DIAS_RESPALDO
# Gráfico "evolución del riesgo": score día a día con una ventana móvil de 30 días
EVOLUCION_DIAS = 90
EVOLUCION_VENTANA = 30

# Celda de NASA POWER (grilla meteorológica MERRA-2): el dato representa toda esa zona
CELDA_LAT = 0.5
CELDA_LON = 0.625

# ── Caso real para la demo ───────────────────────────────────────────────────
CASO_PERGAMINO = {
    "nombre": "Sequía Pergamino 2022-23",
    "lat": -33.89,
    "lon": -60.57,
    "fecha": date(2023, 1, 15),
    "ventana": 60,
    "cultivo": "soja",
}

# ── Cultivos ─────────────────────────────────────────────────────────────────
# t_estres: temperatura máxima (°C) a partir de la cual contamos un "día de estrés térmico".
CULTIVOS = {
    "soja": {
        "nombre": "Soja",
        "t_estres": 35,
        "periodo_critico": "llenado de granos (R5-R6), entre febrero y marzo en soja de primera",
    },
    "maiz": {
        "nombre": "Maíz",
        "t_estres": 35,
        "periodo_critico": "floración (dos semanas antes y después de que aparecen las barbas), "
                           "fines de diciembre en maíz temprano y febrero en maíz tardío",
    },
    "trigo": {
        "nombre": "Trigo",
        "t_estres": 35,
        "periodo_critico": "espigazón y llenado de grano, entre octubre y noviembre",
    },
}

# ── Semáforo por indicador ───────────────────────────────────────────────────
DIA_SECO_MM = 1.0  # un día con menos de 1 mm cuenta como seco

UMBRALES = {
    # Lluvia acumulada como % de lo normal para esas fechas
    "lluvia_pct": {"amarillo": 80, "rojo": 50, "exceso": 200},
    # Días con máxima por encima de t_estres, normalizados cada 30 días
    "dias_estres_30d": {"amarillo": 3, "rojo": 8},
    # Balance hídrico (lluvia − ETo), promedio en mm por día
    "balance_mm_dia": {"amarillo": -2.0, "rojo": -3.5},
    # Racha más larga de días secos seguidos
    "racha_seca": {"amarillo": 12, "rojo": 21},
}

# ── Score de riesgo 0-100 (modo Finanzas) ───────────────────────────────────
# Cada indicador se pasa a un riesgo 0-100 interpolando entre (valor sin riesgo, valor de riesgo máximo).
RIESGO_RANGOS = {
    "lluvia_pct": (100, 30),          # 100 % de lo normal = 0 riesgo; 30 % = riesgo máximo
    "lluvia_exceso_pct": (180, 350),  # demasiada agua también es riesgo (anegamiento)
    "dias_estres_30d": (0, 12),
    "balance_mm_dia": (-1.0, -5.0),
    "racha_seca": (7, 30),
}
PESOS = {"lluvia": 0.35, "balance": 0.30, "racha": 0.20, "estres": 0.15}
CORTES_SCORE = {"amarillo": 25, "rojo": 55}   # score >= corte → ese color

# ── Confiabilidad: sin datos suficientes no hay color ────────────────────────
# Un indicador se evalúa solo si tiene su dato en al menos este % de los días de la ventana
# (lluvia para lluvia y días secos; máxima para el calor; lluvia, máxima y mínima para el agua).
MIN_COBERTURA_PCT = 80
# El semáforo general necesita indicadores evaluados que sumen al menos este peso del puntaje.
# 0,65 exige la lluvia y algo de temperatura: con solo lluvia (0,55) no da color.
MIN_PESO_EVALUADO = 0.65
# Aunque alcance para evaluar, avisamos si faltan datos en más de este % de los días
MAX_FALTANTES_PCT = 10

# ── Textos de los niveles ────────────────────────────────────────────────────
NIVELES = {
    "verde": {
        "titulo": "Tranqui",
        "frase": "Por ahora, hay pocas señales de alerta.",
        "color": "#5BD28C",
        "fondo": "rgba(91, 210, 140, .12)",
        "finanzas": "Riesgo climático bajo",
    },
    "amarillo": {
        "titulo": "Atención",
        "frase": "Vale la pena mirar cómo sigue el clima.",
        "color": "#F5B94A",
        "fondo": "rgba(245, 185, 74, .13)",
        "finanzas": "Riesgo climático moderado",
    },
    "rojo": {
        "titulo": "Alerta",
        "frase": "Vale la pena revisar cómo está el campo.",
        "color": "#FF7B6E",
        "fondo": "rgba(255, 123, 110, .13)",
        "finanzas": "Riesgo climático alto",
    },
    "sin_datos": {
        "titulo": "Datos insuficientes",
        "frase": "No alcanzan los datos de la NASA para evaluar esta zona.",
        "color": "#8D99A6",
        "fondo": "rgba(141, 153, 166, .12)",
        "finanzas": "Datos insuficientes para evaluar",
    },
}

# ── Modo Finanzas: lectura para bancos, aseguradoras y acopios ───────────────
# Es un insumo para el análisis de riesgo, nunca un veredicto de aprobar o rechazar.
FINANZAS = {
    "verde": {
        "lectura": "El clima de la zona no agrega riesgo extra al lote en este momento.",
        "credito": "Condiciones estándar: el clima no justifica pedir garantías adicionales.",
        "seguro": "Sin señales de siniestro climático en curso; cobertura estándar.",
        "adelanto": "Sin restricciones climáticas para adelantar sobre la cosecha esperada.",
        "condiciones": "Revisar el score en el próximo hito del cultivo.",
    },
    "amarillo": {
        "lectura": "Hay señales climáticas que pueden afectar el rinde si se sostienen.",
        "credito": "Sumar seguimiento: pedir una actualización del estado del lote antes de desembolsar el total.",
        "seguro": "Riesgo en aumento: revisar la cobertura de sequía y evitar ampliar la suma asegurada sin inspección.",
        "adelanto": "Adelantar con prudencia, sobre un porcentaje menor de la cosecha esperada.",
        "condiciones": "Recalcular el score en 15 días o después de la próxima lluvia importante.",
    },
    "rojo": {
        "lectura": "El estrés climático en la zona es fuerte y puede pegar de lleno en el rinde.",
        "credito": "Evaluar desembolsos escalonados, garantías adicionales o un plan de reprogramación.",
        "seguro": "Probabilidad de siniestro elevada: inspeccionar antes de suscribir o ampliar coberturas en la zona.",
        "adelanto": "Alto riesgo de rinde: limitar los adelantos o atarlos a un seguro vigente.",
        "condiciones": "Monitoreo semanal y contacto con el productor para conocer su plan de contingencia.",
    },
}

# ── Recomendaciones por reglas (respaldo cuando no hay IA) ───────────────────
# Tres ejes pedidos: siembra, rotación y contingencia hídrica.
RECOMENDACIONES = {
    "verde": {
        "siembra": "Antes de sembrar, fijate si la tierra está húmeda a la profundidad de la semilla.",
        "rotacion": "Pensá qué cultivo sigue y cuánto tiempo queda el suelo cubierto entre uno y otro.",
        "hidrica": "Si tenés pluviómetro, compará lo que mediste con la lluvia que muestra la app.",
        "monitoreo": "Seguí cuánta lluvia cae esta semana y si se repiten los días de mucho calor.",
    },
    "amarillo": {
        "siembra": "Si estás por sembrar, revisá la humedad donde va la semilla y mirá el pronóstico local.",
        "rotacion": "Si venís con poca agua, revisá con tu agrónomo qué cultivo encaja en cada campo.",
        "hidrica": "Después de la próxima lluvia, fijate hasta dónde se humedeció la tierra.",
        "monitoreo": "Revisá la humedad de la tierra y anotá cuánto llueve en los próximos días.",
    },
    "rojo": {
        "siembra": "Revisá la humedad donde va la semilla antes de definir si sembrás o esperás.",
        "rotacion": "Si el agua escasea, repasá con tu agrónomo las opciones para la próxima siembra.",
        "hidrica": "Recorré los sectores más secos y fijate cómo están la tierra y las plantas.",
        "monitoreo": "Recorré el campo y revisá cómo están la tierra y las plantas, sobre todo después de días de mucho calor.",
    },
}
