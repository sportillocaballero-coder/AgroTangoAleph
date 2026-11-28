import pytest
from shapely.geometry import Point, Polygon, shape

from lotes import punto_de_consulta


def test_lote_concavo_consulta_un_punto_interior():
    borde = [(-65, -34), (-64, -34), (-64, -33.9), (-64.9, -33.9), (-64.9, -33), (-65, -33), (-65, -34)]
    poligono = Polygon(borde)
    assert not poligono.contains(poligono.centroid)

    lat, lon, contorno = punto_de_consulta({"geometry": poligono.__geo_interface__})
    assert poligono.contains(Point(lon, lat))
    assert shape(contorno).equals(poligono)


def test_marca_del_mapa_respeta_latitud_y_longitud():
    datos = {"type": "Point", "coordinates": [-60.57, -33.89]}
    lat, lon, _ = punto_de_consulta({"geometry": datos})
    assert (lat, lon) == (-33.89, -60.57)


@pytest.mark.parametrize("datos", [
    {"type": "Point", "coordinates": [195, -33.89]},
    {"type": "Polygon", "coordinates": [[(-60, -33), (-59, -32), (-59, -33), (-60, -32), (-60, -33)]]},
])
def test_dibujo_invalido_no_reemplaza_la_consulta(datos):
    with pytest.raises(ValueError):
        punto_de_consulta({"geometry": datos})


def test_hectareas_de_un_lote_de_un_kilometro_por_un_kilometro():
    from lotes import hectareas

    lat0, dlat = -33.0, 1000 / 110_574
    dlon = 1000 / (111_320 * 0.8386705679454239)  # cos(33°)
    cuadrado = Polygon([(-60, lat0), (-60 + dlon, lat0), (-60 + dlon, lat0 + dlat), (-60, lat0 + dlat)])
    assert hectareas(cuadrado.__geo_interface__) == pytest.approx(100, rel=0.01)
    assert hectareas({"type": "Point", "coordinates": [-60, -33]}) is None
    assert hectareas(None) is None
