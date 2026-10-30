"""Carga única del histórico horario de calidad del aire (2016-2022).
Guarda todo como texto, sin alterar valores. Solo normaliza nombres de columna.
Uso:  python historico_aire.py [--forzar]
"""
import argparse
import re
import shutil
import unicodedata
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

RAIZ = Path(__file__).resolve().parent.parent   # ajusta según dónde pongas el script
DESTINO = RAIZ / "data" / "raw" / "calidad_aire" / "historico"

CKAN = "https://opendata.vlci.valencia.es"     
RECURSOS = {
    "2016_2021": "4be7248b-9597-4017-89af-82a9b6e2382f",
    #"2021_2022": "PEGA_AQUI_EL_ID_2021_2022",
}
PAGINA = 10000


def normalizar(nombre: str) -> str:
    """'PM2.5' -> 'pm2_5'; minúsculas, sin tildes ni espacios."""
    s = unicodedata.normalize("NFKD", nombre)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def descargar(origen: str, resource_id: str) -> int:
    carpeta = DESTINO / f"origen={origen}"
    carpeta.mkdir(parents=True, exist_ok=True)
    url = f"{CKAN}/api/3/action/datastore_search"
    offset, total, writer = 0, 0, None
    try:
        while True:
            r = requests.get(url, params={"resource_id": resource_id,
                                          "limit": PAGINA, "offset": offset}, timeout=120)
            r.raise_for_status()
            res = r.json()["result"]
            registros = res["records"]
            if not registros:
                break
            if writer is None:
                cols = [f["id"] for f in res["fields"]]
                nombres = [normalizar(c) for c in cols]
                esquema = pa.schema([(n, pa.string()) for n in nombres])
                writer = pq.ParquetWriter(carpeta / f"{origen}.parquet", esquema,
                                          compression="snappy")
            filas = {n: [None if x.get(c) is None else str(x[c]) for x in registros]
                     for c, n in zip(cols, nombres)}
            writer.write_table(pa.table(filas, schema=esquema))
            offset += len(registros)
            total += len(registros)
            print(f"  {origen}: {total} filas")
    finally:
        if writer:
            writer.close()
    return total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--forzar", action="store_true", help="repetir aunque ya existan datos")
    args = ap.parse_args()

    for origen, rid in RECURSOS.items():
        carpeta = DESTINO / f"origen={origen}"
        if carpeta.exists() and any(carpeta.glob("*.parquet")) and not args.forzar:
            print(f"{origen}: ya existe, se omite (usa --forzar para repetir)")
            continue
        if carpeta.exists():
            shutil.rmtree(carpeta)
        print(f"Descargando {origen}...")
        n = descargar(origen, rid)
        print(f"{origen}: {n} filas guardadas")


if __name__ == "__main__":
    main()