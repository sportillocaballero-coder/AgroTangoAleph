"""Dibujo de lotes y elección del punto de consulta dentro del contorno."""
from __future__ import annotations

import json
import math
from datetime import date

from branca.element import Element, MacroElement
from folium import FeatureGroup, Map
from folium.plugins import Draw
from folium.template import Template
from shapely import affinity
from shapely.errors import GEOSException
from shapely.geometry import shape

import config

RIEGO_OPCIONES = ("Sin informar", "Secano", "Con riego")
SUELO_OPCIONES = ("Sin informar", "Arenoso", "Franco", "Arcilloso", "Otro")

# Botones del mapa más grandes y con su nombre escrito al lado, para que se entienda qué hace cada uno.
ESTILO_HERRAMIENTAS = """
<style>
.leaflet-bar, .leaflet-bar a, .leaflet-draw-actions a, .leaflet-control-layers { border-radius: 0 !important; }
.leaflet-control-zoom a { width: 42px !important; height: 42px !important; line-height: 42px !important; font-size: 24px !important; }
/* Toda la barra de dibujo un 40 % más grande (íconos, textos y zona para tocar) */
.leaflet-draw { transform: scale(1.4); transform-origin: top left; margin-top: 12px !important; }
.leaflet-draw-toolbar a { position: relative; overflow: visible !important; }
.leaflet-draw-toolbar a::after { position: absolute; left: 36px; top: 2px; padding: 0 9px; height: 26px;
  background: #000; color: #F0F0FA; border: 1px solid #F0F0FA; white-space: nowrap; letter-spacing: .12em;
  text-transform: uppercase; font: 700 10px/24px "Barlow", "Arial Narrow", system-ui, sans-serif; }
.leaflet-draw-draw-polygon::after { content: "Dibujar lote"; }
.leaflet-draw-draw-marker::after { content: "Marcar un punto"; }
.leaflet-draw-edit-edit::after { content: "Corregir"; }
.leaflet-draw-edit-remove::after { content: "Borrar"; }
.leaflet-draw-toolbar a.leaflet-disabled::after { display: none; }
.leaflet-draw-toolbar-button-enabled::after { display: none; }
.leaflet-draw-actions a { font-size: 12px !important; }
.leaflet-draw-tooltip { font-size: 15px !important; padding: 6px 10px !important; }
</style>
"""


def agregar_herramientas(mapa: Map) -> None:
    mapa.get_root().header.add_child(Element(ESTILO_HERRAMIENTAS))
    dibujos = FeatureGroup(control=False).add_to(mapa)
    ajustes = MacroElement()
    ajustes.dibujos = dibujos
    ajustes._template = Template("""
        {% macro script(this, kwargs) %}
        L.drawLocal.draw.toolbar.buttons.polygon = "Dibujar lote";
        L.drawLocal.draw.toolbar.buttons.marker = "Marcar un punto";
        L.drawLocal.draw.toolbar.actions.text = "Cancelar";
        L.drawLocal.draw.toolbar.actions.title = "Cancelar el dibujo";
        L.drawLocal.draw.toolbar.finish.text = "Cerrar lote";
        L.drawLocal.draw.toolbar.finish.title = "Cerrar el contorno";
        L.drawLocal.draw.toolbar.undo.text = "Deshacer";
        L.drawLocal.draw.toolbar.undo.title = "Borrar el último punto";
        L.drawLocal.draw.handlers.polygon.tooltip.start = "Tocá el primer punto del lote.";
        L.drawLocal.draw.handlers.polygon.tooltip.cont = "Tocá para seguir el borde.";
        L.drawLocal.draw.handlers.polygon.tooltip.end = "Tocá el primer punto para cerrar.";
        L.drawLocal.draw.handlers.marker.tooltip.start = "Tocá el punto que querés consultar.";
        L.drawLocal.draw.handlers.polyline.error = "Los bordes no pueden cruzarse.";
        L.drawLocal.edit.toolbar.buttons.edit = "Editar el dibujo";
        L.drawLocal.edit.toolbar.buttons.editDisabled = "Todavía no hay un dibujo para editar";
        L.drawLocal.edit.toolbar.buttons.remove = "Borrar el dibujo";
        L.drawLocal.edit.toolbar.buttons.removeDisabled = "Todavía no hay un dibujo para borrar";
        L.drawLocal.edit.toolbar.actions.save.text = "Guardar";
        L.drawLocal.edit.toolbar.actions.save.title = "Guardar los cambios";
        L.drawLocal.edit.toolbar.actions.cancel.text = "Cancelar";
        L.drawLocal.edit.toolbar.actions.cancel.title = "Cancelar los cambios";
        L.drawLocal.edit.toolbar.actions.clearAll.text = "Borrar todo";
        L.drawLocal.edit.toolbar.actions.clearAll.title = "Borrar el dibujo";
        L.drawLocal.edit.handlers.edit.tooltip.text = "Arrastrá los puntos para ajustar el borde.";
        L.drawLocal.edit.handlers.edit.tooltip.subtext = "Tocá Guardar cuando termines.";
        L.drawLocal.edit.handlers.remove.tooltip.text = "Tocá el dibujo para borrarlo.";

        // El control agrega el dibujo nuevo después de este evento.
        {{ this._parent.get_name() }}.on(L.Draw.Event.CREATED, function () {
            {{ this.dibujos.get_name() }}.clearLayers();
        });
        {% endmacro %}
    """)
    ajustes.add_to(mapa)
    Draw(
        feature_group=dibujos,
        position="topleft",
        show_geometry_on_click=False,
        draw_options={
            "polygon": {
                "allowIntersection": False,
                "showArea": False,
                "shapeOptions": {"color": "#5BD28C", "weight": 3, "fillOpacity": 0.16},
            },
            "marker": True,
            "polyline": False,
            "rectangle": False,
            "circle": False,
            "circlemarker": False,
        },
        edit_options={"poly": {"allowIntersection": False}},
    ).add_to(mapa)


def punto_de_consulta(dibujo: dict) -> tuple[float, float, dict]:
    """Devuelve latitud, longitud y geometría. El punto siempre queda dentro del lote."""
    try:
        datos = dibujo["geometry"]
        if datos["type"] not in ("Point", "Polygon"):
            raise ValueError
        geometria = shape(datos)
        if geometria.is_empty or not geometria.is_valid:
            raise ValueError
        oeste, sur, este, norte = geometria.bounds
        if not (-180 <= oeste <= este <= 180 and -90 <= sur <= norte <= 90):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, GEOSException) as error:
        raise ValueError("Cerrá el contorno con al menos tres puntos y revisá que los bordes no se crucen.") from error
    punto = geometria.centroid
    if not geometria.contains(punto):
        punto = geometria.representative_point()
    return punto.y, punto.x, geometria.__geo_interface__


def hectareas(geometria: dict | None) -> float | None:
    """Superficie aproximada de un lote dibujado, en hectáreas (None si es un punto)."""
    if not geometria or geometria.get("type") != "Polygon":
        return None
    figura = shape(geometria)
    # Pasamos grados a metros alrededor del centro del lote: alcanza de sobra para lotes de campo.
    lat0 = math.radians(figura.centroid.y)
    metros = affinity.scale(figura, xfact=111_320 * math.cos(lat0), yfact=110_574, origin=(0, 0))
    return metros.area / 10_000


def leer_ficha(contenido: bytes) -> dict:
    """Recupera fichas exportadas por el panel, incluidas las de la versión anterior."""
    if len(contenido) > 500_000:
        raise ValueError("La ficha supera el tamaño de un lote.")
    try:
        ficha = json.loads(contenido)
        lote = ficha["lote"]
        punto = {"type": "Point", "coordinates": [lote.get("lon"), lote.get("lat")]}
        lat, lon, geometria = punto_de_consulta({"geometry": lote.get("contorno") or punto})
        nombre = str(lote.get("nombre", "")).strip()[:40]
        cultivo = lote.get("cultivo")
        if not cultivo:
            anterior = (ficha.get("cultivo") or {}).get("nombre")
            cultivo = next((clave for clave, datos in config.CULTIVOS.items() if datos["nombre"] == anterior), "soja")
        fecha_siembra = date.fromisoformat(lote["fecha_siembra"]) if lote.get("fecha_siembra") else None
    except (AttributeError, KeyError, TypeError, ValueError, RecursionError) as error:
        raise ValueError("No pudimos leer la ficha. Elegí un archivo JSON exportado desde Mi campo.") from error
    return {
        "nombre": nombre or None, "lat": lat, "lon": lon,
        "contorno": geometria if geometria["type"] == "Polygon" else None,
        "origen": "zona" if lote.get("origen", "zona" if nombre.startswith("Zona de ") else "lote") == "zona" else "lote",
        "cultivo": cultivo if isinstance(cultivo, str) and cultivo in config.CULTIVOS else "soja",
        "riego": lote.get("riego") if lote.get("riego") in RIEGO_OPCIONES else RIEGO_OPCIONES[0],
        "suelo": lote.get("suelo") if lote.get("suelo") in SUELO_OPCIONES else SUELO_OPCIONES[0],
        "fecha_siembra": fecha_siembra,
    }
