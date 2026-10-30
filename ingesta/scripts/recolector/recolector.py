import csv
import logging
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("recolector")

RAIZ = Path(__file__).resolve().parent.parent.parent.parent  
load_dotenv(RAIZ / ".env")
DATA_DIR = RAIZ / "data" / "raw"

GEOPORTAL = "https://geoportal.valencia.es/server/rest/services/OPENDATA"
AEMET_URL = "https://opendata.aemet.es/opendata/api/prediccion/especifica/municipio/diaria/46250"

FUENTES = {
    "espiras": {"capa": "Trafico/MapServer/208", "ruta": "trafico/espiras"},
    "tramos":  {"capa": "Trafico/MapServer/188", "ruta": "trafico/tramos"},
    "estado":  {"capa": "Trafico/MapServer/192", "ruta": "trafico/estado"},
    "aire":    {"capa": "MedioAmbiente/MapServer/156", "ruta": "calidad_aire/estaciones"},
    "meteo":   {"capa": "MedioAmbiente/MapServer/157", "ruta": "meteo/municipal"},
}


def get_con_reintentos(url, params=None, headers=None, reintentos=3):
    """GET con reintentos ante errores de red, 429 y 5xx."""
    for intento in range(reintentos):
        try:
            r = requests.get(url, params=params, headers=headers, timeout=60)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            r.raise_for_status()
            return r
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError):
            if intento == reintentos - 1:
                raise
            time.sleep(10 * (intento + 1))


def _plano(f: dict) -> dict:
    """Atributos + coordenadas (solo capas de puntos; en líneas quedan None)."""
    fila = dict(f["attributes"])
    g = f.get("geometry") or {}
    fila["longitud"] = g.get("x")
    fila["latitud"] = g.get("y")
    return fila


def descargar_capa(capa: str) -> list[dict]:
    """Todos los registros de una capa ArcGIS (con paginación)."""
    url = f"{GEOPORTAL}/{capa}/query"
    params = {"where": "1=1", "outFields": "*", "f": "json", "resultOffset": 0}
    registros = []
    while True:
        datos = get_con_reintentos(url, params).json()
        if "error" in datos:
            raise RuntimeError(f"ArcGIS error: {datos['error']}")
        registros += [_plano(f) for f in datos["features"]]
        if not datos.get("exceededTransferLimit"):
            return registros
        params["resultOffset"] = len(registros)


def _prob_dia(lista: list[dict]):
    """Probabilidad de precipitación del día completo (%)."""
    for p in lista:                       # 1) tramo "00-24"
        if p.get("periodo") == "00-24":
            return p.get("value")
    for p in lista:                       # 2) entrada única sin 'periodo'
        if "periodo" not in p:
            return p.get("value")
    return None                           # solo hay tramos parciales


def descargar_aemet() -> list[dict]:
    """AEMET en dos pasos: 1) pide la URL, 2) descarga la predicción."""
    clave = os.getenv("API_KEY_AEMET")
    if not clave:
        raise RuntimeError("Falta API_KEY_AEMET en el .env")
    paso1 = get_con_reintentos(AEMET_URL, headers={"api_key": clave}).json()
    if "datos" not in paso1:
        raise RuntimeError(f"AEMET sin 'datos': {paso1}")
    prediccion = get_con_reintentos(paso1["datos"]).json()

    filas = []
    for dia in prediccion[0]["prediccion"]["dia"]:
        temp = dia.get("temperatura") or {}
        filas.append({
            "fecha": dia["fecha"][:10],
            "temperatura_maxima": temp.get("maxima"),
            "temperatura_minima": temp.get("minima"),
            "probabilidad_precipitacion": _prob_dia(dia.get("probPrecipitacion", [])),
        })
    return filas


def guardar_parquet(registros, ruta, nombre, captura) -> Path:
    tabla = pa.Table.from_pylist(registros)
    tabla = tabla.append_column("captura_utc", pa.array([captura] * tabla.num_rows))
    carpeta = DATA_DIR / ruta / f"fecha={captura:%Y-%m-%d}"
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / f"{nombre}_{captura:%Y%m%dT%H%M%SZ}.parquet"
    pq.write_table(tabla, destino, compression="snappy")
    return destino


def registrar(captura, fuente, ok, filas, error="") -> None:
    fichero = DATA_DIR / "_registro" / "ejecuciones.csv"
    fichero.parent.mkdir(parents=True, exist_ok=True)
    nuevo = not fichero.exists()
    with fichero.open("a", newline="") as f:
        w = csv.writer(f)
        if nuevo:
            w.writerow(["captura_utc", "fuente", "ok", "filas", "error"])
        w.writerow([captura.isoformat(), fuente, int(ok), filas, error[:300]])


def recoger(nombre: str) -> None:
    captura = datetime.now(timezone.utc)
    try:
        if nombre == "aemet":
            registros, ruta = descargar_aemet(), "meteo/aemet"
        else:
            registros, ruta = descargar_capa(FUENTES[nombre]["capa"]), FUENTES[nombre]["ruta"]
        destino = guardar_parquet(registros, ruta, nombre, captura)
        registrar(captura, nombre, True, len(registros))
        log.info("%s: %d filas -> %s", nombre, len(registros), destino)
    except Exception as e:
        registrar(captura, nombre, False, 0, str(e))
        log.exception("Fallo en %s", nombre)


if __name__ == "__main__":
    for fuente in sys.argv[1:]:
        recoger(fuente) 