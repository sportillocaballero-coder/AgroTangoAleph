"""Reproduce campañas históricas con una referencia previa y un rezago de publicación."""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, timedelta
from math import isfinite
from pathlib import Path
from statistics import mean

import indicadores
import nasa_power


DATOS = Path(__file__).parent / "data" / "simulador"
LAT, LON = -33.89, -60.57
ANIO_BASE_INICIO, ANIO_BASE_FIN = 2001, 2017
PERIODO_BASE = f"{ANIO_BASE_INICIO}–{ANIO_BASE_FIN}"
REZAGO = timedelta(days=3)
VENTANA = 30


@dataclass(frozen=True)
class Campana:
    anio: int

    @property
    def inicio(self) -> date:
        return date(self.anio, 10, 1)

    @property
    def fin(self) -> date:
        return date(self.anio + 1, 3, 31)

    @property
    def corte_presentacion(self) -> date:
        return date(self.anio + 1, 1, 15)


CAMPANAS = {
    "Pergamino · Sequía 2022/23": Campana(2022),
    "Pergamino · Campaña 2018/19": Campana(2018),
}


def normal_previa(valores: dict) -> dict:
    """Promedia el dato en mm/día de cada mes, solo entre los años de referencia."""
    lluvia = {}
    for mes in range(1, 13):
        serie = [valores.get(f"{anio}{mes:02}") for anio in range(ANIO_BASE_INICIO, ANIO_BASE_FIN + 1)]
        if any(type(x) not in (int, float) or not isfinite(x) or x < 0 for x in serie):
            raise ValueError("Faltan registros en el promedio histórico de Pergamino.")
        lluvia[mes] = mean(serie)
    return {"lluvia": lluvia, "periodo": PERIODO_BASE}


def cargar(campana: Campana):
    mensual = json.loads((DATOS / f"pergamino_mensual_{ANIO_BASE_INICIO}_{ANIO_BASE_FIN}.json").read_text(encoding="utf-8"))
    diario = json.loads((DATOS / f"pergamino_diario_{campana.anio}.json").read_text(encoding="utf-8"))
    datos = nasa_power._diario_a_df(diario)
    if datos.empty:
        raise ValueError("La campaña no tiene registros diarios.")
    return datos, normal_previa(mensual["properties"]["parameter"]["PRECTOTCORR"])


def reproducir(diario, clima: dict, campana: Campana, fecha: date, cultivo: str):
    if not campana.inicio <= fecha <= campana.fin or campana.anio <= ANIO_BASE_FIN:
        raise ValueError("La fecha y la referencia histórica deben corresponder a la campaña.")

    hasta = fecha - REZAGO
    disponibles = diario.loc[:hasta.isoformat()]
    if disponibles.empty:
        raise ValueError("No hay registros disponibles para esa fecha.")
    serie, ind, evaluacion = indicadores.analizar(
        disponibles, clima, lat=LAT, fecha_fin=hasta, ventana=VENTANA, cultivo=cultivo,
    )
    evolucion = indicadores.evolucion_riesgo(
        disponibles, clima, lat=LAT, fecha_fin=hasta, cultivo=cultivo,
        dias=(fecha - campana.inicio).days + 1, ventana=VENTANA,
    )
    evolucion.index = evolucion.index + REZAGO
    rojos = evolucion.index[evolucion["nivel"] == "rojo"]
    primera_alerta = rojos[0].date() if len(rojos) else None
    return hasta, serie, ind, evaluacion, evolucion, primera_alerta
