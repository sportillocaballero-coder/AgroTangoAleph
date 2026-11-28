# Agrotango · El clima de tu zona, en criollo

Agrotango tiene tres niveles para distintos usos en el campo.

| Nivel | Qué incluye |
|---|---|
| **1 · Acceso libre** | Búsqueda de localidades argentinas con Georef, tiempo y pronóstico con Open-Meteo, lluvia reciente de NASA POWER y guía de términos. |
| **2 · Mi campo** | Panel abierto con lotes dibujados, fichas de cultivo, suelo y riego, revisión del terreno, semáforo climático y Tango. |
| **3 · Monitoreo en campo** | Servicio previsto con asesor humano y sensores instalados en distintos sectores del campo. |

El panel mantiene los lotes dentro de la sesión. La ficha JSON conserva el contorno y los datos ingresados.
Se puede recuperar desde **Agregar lote → Ingresar coordenadas o abrir una ficha**.

El **Simulador** permite recorrer las campañas de Pergamino 2018/19 y 2022/23. Cada fecha aplica el semáforo
a los 30 días previos con un rezago simulado de 3 días. La lluvia habitual usa el período 2001–2017, anterior
a las dos campañas. Los archivos de NASA POWER están en `data/simulador/`, así que la reproducción funciona
sin pedir datos en vivo.

El mismo análisis se puede ver en **Modo Finanzas**: un **score de riesgo climático de 0 a 100** por lote, pensado
para bancos, aseguradoras y acopios que deciden un crédito, un seguro o un adelanto de cosecha.

> Proyecto para el **Aleph Hackathon Rosario** · Track **General** (clima y gestión del campo) + modo **Finanzas**.

---

## Cómo funciona

```
NASA POWER (diario + climatología)  →  indicadores.py  →  semáforo + score 0-100  →  Tango (IA o reglas)
        nasa_power.py                  (funciones puras)        config.py                 llm.py
```

1. **Datos**: se consulta hasta hoy, hora argentina, y se informa la fecha y cobertura de las estimaciones disponibles.
2. **Indicadores** sobre los últimos 30, 60 o 90 días disponibles, con el promedio histórico como referencia:
   - **Lluvia acumulada vs. lo normal** (%), con la climatología mensual prorrateada por día.
   - **Días de estrés térmico** (temperatura máxima > 35 °C).
   - **Balance hídrico simple**: lluvia − ETo. La ETo (evapotranspiración de referencia, el agua que "pide" la
     atmósfera) se estima con **Hargreaves**, con la radiación extraterrestre (Ra) calculada a partir de la latitud
     y el día del año (FAO-56, ecuaciones 21 y 52).
   - **Racha más larga de días secos** (lluvia < 1 mm).
3. **Semáforo y score**: cada indicador tiene umbrales verde/amarillo/rojo y se convierte en un riesgo de 0 a 100;
   el score es un promedio ponderado. Dos indicadores en rojo encienden la alerta aunque el promedio no llegue.
   **Sin datos no hay color**: cada indicador se evalúa solo si tiene datos en al menos el 80 % de los días, y el
   semáforo necesita la lluvia y alguna temperatura; si no alcanza, muestra «Datos insuficientes».
   **Todos los umbrales, pesos y textos están en [`config.py`](config.py)** para ajustarlos sin tocar la lógica.
4. **Tango** arma un resumen rápido y usa Azure OpenAI para conversar sobre el lote, por escrito o por voz.
   Algunas respuestas salen directo de la app, sin IA: **por qué lote empezar la recorrida** (ordena tus lotes por
   riesgo), el aviso de que **todavía no hay pronóstico** cuando preguntan por mañana, y las respuestas por reglas
   si el servicio de conversación falla o habla de un campo que no es el tuyo.
5. **Antes de sembrar** estima la pendiente cerca del punto marcado a partir de nueve alturas de Copernicus DEM
   (90 m de resolución) y calcula la lluvia anual habitual con NASA POWER. Usa filtros preliminares de pendiente
   (revisión desde 15 %, restricción para siembra mecanizada desde 35 %) y secano (hasta 200 mm anuales).
   El semáforo describe el clima reciente por separado. La inspección de suelo, agua y manejo queda a cargo del asesor.

## Correrlo en tu compu

Requiere Python 3.11 o superior.

```bash
python -m venv .venv
# Windows:      .venv\Scripts\activate
# Linux / Mac:  source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Se abre en <http://localhost:8501>.


### Usar la voz de Tango

Abrí **Hablar con Tango** para grabar una pregunta o escuchar la respuesta más reciente. Con la configuración
por defecto, el navegador transcribe el audio y el servidor de Agrotango original responde con Azure OpenAI
y la voz argentina **Natali** de ElevenLabs. Para grabar usá Chrome o Edge, permití el micrófono y abrí la app
desde localhost o HTTPS.

Para usar las APIs directamente, copiá `.streamlit/secrets.toml.example` como `.streamlit/secrets.toml` y
completá `ELEVENLABS_API_KEY` con acceso a texto a voz y voz a texto y las variables de Azure de la tabla.

### Cambiar de proveedor de IA

La conversación usa el **Azure OpenAI del Agrotango original** cuando no hay un proveedor directo configurado.
Para conectarse directamente a Azure, configurá su clave y la URL del proyecto de Microsoft Foundry o del recurso.
Para elegir otro proveedor directo, definí `LLM_PROVIDER` en los secretos o como variable de entorno.

| Proveedor | `LLM_PROVIDER` | Clave | Modelo por defecto |
|---|---|---|---|
| Azure OpenAI | `azure` | `AZURE_OPENAI_API_KEY` y `AZURE_OPENAI_ENDPOINT` | `AZURE_OPENAI_MODEL` (por defecto `gpt-5-mini`) |
| Claude (Anthropic) | `claude` | `ANTHROPIC_API_KEY` | `claude-opus-5-5` |
| OpenAI | `openai` | `OPENAI_API_KEY` | `gpt-5-mini` |
| Gemini (Google) | `gemini` | `GEMINI_API_KEY` | `gemini-2.5-flash` |

`LLM_MODEL` pisa el modelo por defecto. Para sumar otro proveedor, se agrega una función en `llm.py` y se registra
en el diccionario `PROVEEDORES`.

### Tests y scripts de prueba

```bash
pip install -r requirements-dev.txt
python -m pytest -q        # indicadores (Ra de FAO-56, semáforo, caso Pergamino), lotes y Tango
python nasa_power.py       # actualiza el respaldo offline de todos los pueblos (y del caso Pergamino)
python indicadores.py      # semáforo de Pergamino para las 3 ventanas + el JSON que recibe Tango
```

## Deploy en Streamlit Community Cloud

1. Subí esta carpeta a un repositorio de GitHub (público o privado). `.streamlit/secrets.toml` queda afuera gracias
   al `.gitignore`; la carpeta `data/respaldo/` **sí** tiene que subirse.
2. Entrá a <https://share.streamlit.io>, iniciá sesión con GitHub y tocá **Create app → Deploy a public app from
   GitHub**.
3. Elegí el repositorio, la rama (`main`) y como archivo principal **`app.py`**.
4. En **Advanced settings**:
   - **Python version**: 3.11 (o más nueva).
   - **Secrets**: pegá el contenido de `.streamlit/secrets.toml.example` con tu clave completa.
5. **Deploy**. La primera instalación tarda unos minutos. Después, cada `git push` actualiza la app sola.

Los secretos se pueden cambiar más tarde desde la app → **Settings → Secrets** (la app se reinicia sola).

**Antes de la presentación**: corré `python nasa_power.py` y subí `data/respaldo/`. Guarda los datos recientes de
todos los pueblos de la lista: si se cae internet, la app usa esa copia (con hasta siete días de antigüedad) y avisa
en pantalla. Los lotes dibujados a mano necesitan conexión; los que se marcan con **Usar mi pueblo** no.

## Datos usados

| Fuente | Qué usamos | Detalle |
|---|---|---|
| [NASA POWER](https://power.larc.nasa.gov/) · API diaria (comunidad AG) | `PRECTOTCORR` (lluvia), `T2M_MAX`, `T2M_MIN`, `RH2M`, `ALLSKY_SFC_SW_DWN` | Grilla de ~0,5° × 0,625° (unos 50 km). El mapa muestra la zona que representa el dato. La app informa la última fecha publicada con lluvia y temperaturas completas. El valor `-999` se trata como dato faltante. |
| NASA POWER · API de climatología | `PRECTOTCORR` mensual | Promedios mensuales 2001-2025, prorrateados por día como "lo normal" para esas fechas. |
| [Open-Meteo](https://open-meteo.com/) | Tiempo actual de la zona | Temperatura, sensación térmica, humedad, viento, nubosidad, UV y lluvia reciente para **El tiempo ahora**. |
| Esri World Imagery | Fondo satelital del mapa | Solo visualización. |

Todas las llamadas a la NASA se cachean (`st.cache_data`): 6 horas para los datos diarios y una semana para la
climatología.

## Estructura

```
app.py               # armazón: barra con las 3 secciones, estado de la sesión y pie
paginas/             # inicio.py, mi_campo.py (lotes, semáforo, Tango, modo Finanzas) e informacion.py
ui.py                # piezas compartidas: semáforo, tarjetas, score y análisis del lote
lotes.py             # herramientas de dibujo del mapa, punto de consulta y hectáreas
nasa_power.py        # cliente de NASA POWER + cache + respaldo offline (y script de prueba)
indicadores.py       # cálculos puros: Ra, ETo Hargreaves, indicadores, semáforo, score, evolución
llm.py               # Tango: Azure / Claude / OpenAI / Gemini + respuestas por reglas y orden de recorrida
voz.py               # micrófono y voz de Tango por ElevenLabs
open_meteo.py        # tiempo actual de la zona (Open-Meteo)
panel_tiempo.py      # bloque «El tiempo ahora» de Mi campo
iconos.py            # íconos propios (SVG) de los botones y avatares
config.py            # umbrales, pesos, cultivos y textos
graficos.py          # gráficos plotly (tema oscuro, paleta validada para daltonismo)
assets/              # logo y hoja de estilos
data/respaldo/       # copia offline de NASA POWER para la demo
tests/               # pytest
.streamlit/          # tema y ejemplo de secretos
```

## Limitaciones (dichas con honestidad)

- NASA POWER es un **reanálisis de ~50 km**: describe la zona, no un lote puntual. Una lluvia muy localizada puede
  no aparecer.
- El balance hídrico es simple: no considera el tipo de suelo, el agua acumulada en el perfil ni la etapa del
  cultivo (coeficiente Kc).
- El score es una **herramienta de apoyo** para el análisis de riesgo, no un veredicto de crédito o seguro.

## Qué hicimos para Aleph y qué reutilizamos

Agrotango nació en el NASA Space Apps Challenge 2026. Para esta hackathon armamos una aplicación nueva, en
Streamlit, enfocada en el productor que no es técnico.

**Hecho durante la Hackathon de Aleph**: toda esta aplicación. Las tres secciones, el dibujo de lotes con su
superficie, el cliente de NASA POWER con respaldo offline, los indicadores y el semáforo (con el control de datos
insuficientes), el score para Finanzas, los gráficos, el tiempo actual con Open-Meteo, las respuestas de Tango por
reglas (incluido el orden de recorrida de los lotes) y los tests.

**Reutilizado del Agrotango original**: el personaje Tango, el servicio de conversación con Azure OpenAI que responde
cuando no hay una clave propia configurada (`agrotango.onrender.com`), la voz argentina de Tango (Natali, de
ElevenLabs) a través de ese mismo servicio, y el ícono provisorio de la pestaña y la barra.

## Equipo

Agrotango Aleph lo crearon **Santiago Portillo** y **Thiago Gomez** para participar en la **Hackathon de Aleph**.

## Próximos pasos

- **Sensores de campo**: sondas de humedad y estaciones meteorológicas de bajo costo en el lote, para pasar del
  dato de zona al dato del lote y calibrar los indicadores satelitales.
- **SMAP (NASA)**: humedad del suelo medida desde el espacio, para reemplazar el balance simple por agua real en
  el perfil.
- **ECOSTRESS (NASA)**: temperatura de la superficie y estrés hídrico de la vegetación a ~70 m, para ver qué lotes
  sufren primero.
- **Asistente por voz**: Tango por WhatsApp o por teléfono, para el productor que está arriba del tractor.
- Pronóstico de 14 días, índice verde (NDVI) por lote y alertas automáticas cuando el semáforo cambia de color.
