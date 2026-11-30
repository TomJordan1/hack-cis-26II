"""Auditoría automatizada de esquemas v1.2, integridad del CSV y reglas anti-imputación."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import pandas as pd

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

VALID_CARRILES = {"TELEMETRIA_RIESGO", "SALUD_ACTIVO", "ESTRES_FLUJO"}
VALID_MOTIVOS_PROTECCION = {"PREPAGADO", "SILENCIO_GPS_TECNICO"}
VALID_MODOS = {"BASELINE_SOLO_PAGOS", "PAGOS_Y_GPS"}


def validate_all_outputs(
    csv_path: str | Path = ROOT_DIR / "outputs" / "evaluacion_predicciones.csv",
    template_path: str | Path = ROOT_DIR / "plantilla_predicciones.csv",
    serving_dir: str | Path = ROOT_DIR / "data" / "serving",
) -> dict[str, Any]:
    """Valida el CSV oficial y los 3 JSON v1.2; lanza ValueError ante cualquier incumplimiento."""
    csv_p = Path(csv_path)
    tpl_p = Path(template_path)
    srv_p = Path(serving_dir)

    if not csv_p.exists():
        raise ValueError(f"No existe el CSV de predicciones: {csv_p}")
    template = pd.read_csv(tpl_p)
    pred = pd.read_csv(csv_p)

    expected_cols = ["codigo_cliente", "fecha_corte", "probabilidad"]
    if list(pred.columns) != expected_cols:
        raise ValueError(f"Columnas inválidas en CSV: {list(pred.columns)}")
    if len(pred) != len(template):
        raise ValueError(f"Conteo de filas inválido en CSV: {len(pred)} != {len(template)}")
    if pred["probabilidad"].isna().any():
        raise ValueError("El CSV contiene valores NaN en probabilidad.")
    if pred["codigo_cliente"].duplicated().any():
        raise ValueError("El CSV contiene códigos de cliente duplicados.")
    if ((pred["probabilidad"] < 0.0) | (pred["probabilidad"] > 1.0)).any():
        raise ValueError("El CSV contiene probabilidades fuera de [0, 1].")

    alertas_p = srv_p / "alertas_cobranza.json"
    protegidos_p = srv_p / "contratos_protegidos.json"
    resumen_p = srv_p / "resumen_modelo.json"
    for p in (alertas_p, protegidos_p, resumen_p):
        if not p.exists():
            raise ValueError(f"Falta artefacto JSON obligatorio: {p}")

    alertas_doc = json.loads(alertas_p.read_text(encoding="utf-8"))
    protegidos_doc = json.loads(protegidos_p.read_text(encoding="utf-8"))
    resumen_doc = json.loads(resumen_p.read_text(encoding="utf-8"))

    for name, doc in (
        ("alertas_cobranza.json", alertas_doc),
        ("contratos_protegidos.json", protegidos_doc),
        ("resumen_modelo.json", resumen_doc),
    ):
        if doc.get("schema_version") != "1.2":
            raise ValueError(f"{name} no cumple schema_version == '1.2'.")

    if resumen_doc.get("modo_modelo") not in VALID_MODOS:
        raise ValueError(f"modo_modelo inválido: {resumen_doc.get('modo_modelo')}")
    rec_base = resumen_doc.get("metricas", {}).get("recall_top20_solo_pagos")
    if rec_base is None or not (0.0 <= float(rec_base) <= 1.0):
        raise ValueError("recall_top20_solo_pagos inválido en resumen_modelo.json.")

    alertas = alertas_doc.get("alertas", [])
    protegidos = protegidos_doc.get("contratos", [])

    # Orden descendente por probabilidad_atraso
    probs = [float(a["probabilidad_atraso"]) for a in alertas]
    if probs != sorted(probs, reverse=True):
        raise ValueError("alertas_cobranza.json no está ordenado descendentemente por probabilidad.")

    seen_clients: set[str] = set()
    for a in alertas:
        cli = a["codigo_cliente"]
        if cli in seen_clients:
            raise ValueError(f"Cliente duplicado en alertas_cobranza.json: {cli}")
        seen_clients.add(cli)
        if a.get("carril") not in VALID_CARRILES:
            raise ValueError(f"Carril inválido para {cli}: {a.get('carril')}")
        if not (0.0 <= float(a["probabilidad_atraso"]) <= 1.0):
            raise ValueError(f"Probabilidad fuera de [0, 1] para {cli}")
        if not a.get("top_factores_shap"):
            raise ValueError(f"Faltan factores SHAP para {cli}")
        if a.get("estado_gps") == "SIN_SENAL":
            gps_metrics = a.get("metricas_gps", {})
            non_null = {k: v for k, v in gps_metrics.items() if v is not None}
            if non_null:
                raise ValueError(
                    f"Contrato SIN_SENAL {cli} tiene métricas GPS imputadas (no null): {non_null}"
                )

    for p in protegidos:
        cli = p["codigo_cliente"]
        if cli in seen_clients:
            raise ValueError(f"Cliente {cli} aparece simultáneamente en alertas y protegidos.")
        seen_clients.add(cli)
        motivo = p.get("motivo_proteccion")
        if motivo not in VALID_MOTIVOS_PROTECCION:
            raise ValueError(f"motivo_proteccion inválido para {cli}: {motivo}")
        if motivo == "PREPAGADO" and float(p["probabilidad_atraso"]) != 0.0:
            raise ValueError(f"Contrato PREPAGADO {cli} debe tener probabilidad_atraso == 0.0.")

    if len(alertas) + len(protegidos) != len(template):
        raise ValueError(
            f"Partición incompleta: {len(alertas)} alertas + {len(protegidos)} protegidos "
            f"!= {len(template)} clientes en plantilla."
        )

    return {
        "ok": True,
        "n_csv_rows": int(len(pred)),
        "n_alertas": len(alertas),
        "n_protegidos": len(protegidos),
        "modo_modelo": resumen_doc["modo_modelo"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Auditoría de artefactos de salida — Rol 2")
    parser.add_argument("--csv", default=str(ROOT_DIR / "outputs" / "evaluacion_predicciones.csv"))
    parser.add_argument("--template", default=str(ROOT_DIR / "plantilla_predicciones.csv"))
    parser.add_argument("--serving-dir", default=str(ROOT_DIR / "data" / "serving"))
    args = parser.parse_args()

    report = validate_all_outputs(
        csv_path=args.csv,
        template_path=args.template,
        serving_dir=args.serving_dir,
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
