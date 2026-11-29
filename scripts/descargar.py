"""Descarga datos desde la API del reto y los guarda en data/ (local, ignorado por git).

Uso:
    export X_API_KEY="tu_clave"
    export API_URL_BASE="https://..."          # URL base de la API del reto
    python scripts/descargar.py /RUTA salida.json
Límite del reto: 240 peticiones/minuto COMPARTIDO -> usamos ~100/min por defecto.
"""
import json
import os
import sys
import time

import requests

URL_BASE = os.environ.get("API_URL_BASE", "").rstrip("/")
KEY = os.environ.get("X_API_KEY")
PAUSA = float(os.environ.get("PAUSA_SEG", "0.6"))   # 0.6 s ≈ 100 peticiones/min
MAX_INTENTOS = 6
DATA_DIR = os.path.join(os.path.dirname(__file__), "..", "data")


def get(ruta, params=None):
    if not KEY or not URL_BASE:
        sys.exit("Define X_API_KEY y API_URL_BASE en el entorno.")
    for intento in range(MAX_INTENTOS):
        try:
            r = requests.get(f"{URL_BASE}{ruta}", params=params,
                             headers={"X-API-Key": KEY}, timeout=30)
        except requests.RequestException as e:
            espera = 2 ** intento
            print(f"Error de red ({e}); reintento en {espera}s")
            time.sleep(espera)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            espera = float(r.headers.get("Retry-After", 2 ** intento))
            print(f"HTTP {r.status_code}; reintento en {espera}s")
            time.sleep(espera)
            continue
        r.raise_for_status()
        time.sleep(PAUSA)
        return r.json()
    raise RuntimeError(f"Falló {ruta} tras {MAX_INTENTOS} intentos")


if __name__ == "__main__":
    ruta = sys.argv[1] if len(sys.argv) > 1 else "/"
    salida = sys.argv[2] if len(sys.argv) > 2 else "descarga.json"
    os.makedirs(DATA_DIR, exist_ok=True)
    datos = get(ruta)          # si hay paginación, itera aquí llamando get() varias veces
    with open(os.path.join(DATA_DIR, salida), "w", encoding="utf-8") as f:
        json.dump(datos, f, ensure_ascii=False)
    print(f"Guardado en data/{salida}")
