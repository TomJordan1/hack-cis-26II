"""Capa de datos. HOY: contratos inventados. LUEGO: cambiar cargar() para leer
el CSV de predicciones en data/ (ver comentario al final)."""
import random

random.seed(7)
PRODUCTOS = ["Leasing vehicular", "Leasing maquinaria", "Leasing inmobiliario"]
MOTIVOS = [
    ("Dos cuotas seguidas pagadas con retraso", "Llamar y ofrecer reprogramación"),
    ("Caída fuerte del saldo promedio del cliente", "Contacto del ejecutivo de cuenta"),
    ("Cuota actual sin pago a 5 días del vencimiento", "Recordatorio por WhatsApp y llamada"),
    ("Antigüedad baja del contrato y primera mora", "Visita de cobranza preventiva"),
    ("Aumento de endeudamiento en otras entidades", "Revisar capacidad de pago con el cliente"),
]

CONTRATOS = []
for i in range(60):
    p = round(random.random() ** 1.4, 2)
    motivo, accion = random.choice(MOTIVOS)
    CONTRATOS.append({
        "id": f"C{1000 + i}",
        "producto": random.choice(PRODUCTOS),
        "probabilidad": p,
        "riesgo": "alto" if p >= 0.7 else "medio" if p >= 0.4 else "bajo",
        "estado": "pendiente",
        "motivo": motivo,
        "accion": accion,
        "cuotas_pagadas": random.randint(1, 30),
        "dias_atraso_max": random.randint(0, 25),
    })


def cargar():
    """Devuelve la lista de contratos (lista de dicts)."""
    return CONTRATOS


def senales(c):
    s = [c["motivo"]]
    if c["dias_atraso_max"] >= 7:
        s.append(f"Atraso máximo previo de {c['dias_atraso_max']} días")
    if c["probabilidad"] >= 0.7:
        s.append("Probabilidad de superar 7 días de atraso: alta")
    return s


def recorrido(c):
    """Recorrido ILUSTRATIVO de las últimas cuotas (inventado)."""
    rnd = random.Random(c["id"])
    return [
        {"cuota": n, "dias_atraso": max(0, int(c["dias_atraso_max"] * rnd.random()))}
        for n in range(1, 7)
    ]

# --- Cuando tengas el CSV de predicciones ---
# import csv, os
# def cargar():
#     ruta = os.path.join(os.path.dirname(__file__), "..", "data", "predicciones.csv")
#     with open(ruta, newline="", encoding="utf-8") as f:
#         return [dict(r, probabilidad=float(r["probabilidad"])) for r in csv.DictReader(f)]
