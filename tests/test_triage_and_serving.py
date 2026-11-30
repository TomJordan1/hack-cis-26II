"""Pruebas TDD de reglas parametrizables, explicabilidad SHAP, triage y contratos JSON v1.2."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.config_loader import load_rules
from ml.run_pipeline import run_pipeline
from tests.test_pipeline import _make_synthetic_excel


def test_load_default_rules_has_required_sections() -> None:
    rules = load_rules()
    assert rules.schema_version == "1.2"
    assert 0.0 < rules.umbrales.top_riesgo_frac <= 0.5
    assert "TELEMETRIA_RIESGO" in rules.guiones_whatsapp
    assert "SALUD_ACTIVO" in rules.guiones_whatsapp
    assert "ESTRES_FLUJO" in rules.guiones_whatsapp
    assert len(rules.opciones_rescate) >= 1


def test_baseline_pipeline_exports_full_v12_serving_bundle_with_shap_and_shield(
    tmp_path: Path,
) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    tpl_path = tmp_path / "plantilla.csv"
    pd.DataFrame(
        {"codigo_cliente": clients, "fecha_corte": "2026-11-01", "probabilidad": np.nan}
    ).to_csv(tpl_path, index=False)

    out_csv = tmp_path / "outputs" / "pred.csv"
    serving_dir = tmp_path / "serving"

    res = run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
    )

    alertas_path = serving_dir / "alertas_cobranza.json"
    protegidos_path = serving_dir / "contratos_protegidos.json"
    resumen_path = serving_dir / "resumen_modelo.json"

    assert alertas_path.exists()
    assert protegidos_path.exists()
    assert resumen_path.exists()
    assert res["n_predictions"] == 30

    alertas = json.loads(alertas_path.read_text(encoding="utf-8"))
    protegidos = json.loads(protegidos_path.read_text(encoding="utf-8"))
    resumen = json.loads(resumen_path.read_text(encoding="utf-8"))

    assert alertas["schema_version"] == "1.2"
    assert protegidos["schema_version"] == "1.2"
    assert resumen["schema_version"] == "1.2"

    # CLI10000 prepagó todas sus cuotas futuras -> debe ir a contratos_protegidos, NO a alertas
    prot_ids = {c["codigo_cliente"]: c for c in protegidos["contratos"]}
    alert_ids = [c["codigo_cliente"] for c in alertas["alertas"]]
    assert "CLI10000" in prot_ids
    assert prot_ids["CLI10000"]["motivo_proteccion"] == "PREPAGADO"
    assert prot_ids["CLI10000"]["probabilidad_atraso"] == 0.0
    assert "CLI10000" not in alert_ids
    assert len(alert_ids) + len(prot_ids) == 30

    # Orden descendente por probabilidad_atraso
    probs = [c["probabilidad_atraso"] for c in alertas["alertas"]]
    assert probs == sorted(probs, reverse=True)

    # Cada alerta tiene Top 3 factores SHAP legibles, carril y guión
    first = alertas["alertas"][0]
    assert first["carril"] == "ESTRES_FLUJO"
    assert len(first["top_factores_shap"]) == 3
    assert all("factor" in f and "descripcion" in f and "impacto_shap" in f for f in first["top_factores_shap"])
    assert first["estado_gps"] == "SIN_SENAL"
    assert first["metricas_gps"]["km_diarios_7d"] is None
    assert first["guion_whatsapp"]
    assert "distribucion_carriles" in resumen


def test_full_gps_pipeline_routes_three_lanes_shield_and_rescue_target(tmp_path: Path) -> None:
    from tests.test_gps_features_and_uplift import _make_synthetic_gps_data

    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    tpl_path = tmp_path / "plantilla.csv"
    pd.DataFrame(
        {"codigo_cliente": clients, "fecha_corte": "2026-11-01", "probabilidad": np.nan}
    ).to_csv(tpl_path, index=False)

    tramos, eventos, ingesta_log = _make_synthetic_gps_data(n_clients=30)
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    tramos_path = raw_dir / "gps_tramos.parquet"
    eventos_path = raw_dir / "gps_eventos.parquet"
    log_path = raw_dir / "ingesta_log.json"
    tramos.to_parquet(tramos_path, index=False)
    eventos.to_parquet(eventos_path, index=False)
    log_path.write_text(json.dumps(ingesta_log), encoding="utf-8")

    out_csv = tmp_path / "outputs" / "pred.csv"
    serving_dir = tmp_path / "serving"

    res = run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
        gps_tramos_path=tramos_path,
        gps_eventos_path=eventos_path,
        ingesta_log_path=log_path,
    )

    assert res["val_summary"]["modo_modelo"] == "PAGOS_Y_GPS"

    alertas = json.loads((serving_dir / "alertas_cobranza.json").read_text(encoding="utf-8"))
    protegidos = json.loads((serving_dir / "contratos_protegidos.json").read_text(encoding="utf-8"))
    resumen = json.loads((serving_dir / "resumen_modelo.json").read_text(encoding="utf-8"))

    assert resumen["modo_modelo"] == "PAGOS_Y_GPS"
    assert resumen["metricas"]["recall_top20_pagos_y_gps"] is not None
    assert resumen["metricas"]["uplift_puntos_porcentuales"] is not None

    prot_by_cli = {c["codigo_cliente"]: c for c in protegidos["contratos"]}
    alert_by_cli = {c["codigo_cliente"]: c for c in alertas["alertas"]}

    # Escudo Anti-Fricción: PREPAGADO y SILENCIO_GPS_TECNICO
    assert prot_by_cli["CLI10000"]["motivo_proteccion"] == "PREPAGADO"
    assert prot_by_cli["CLI10007"]["motivo_proteccion"] == "SILENCIO_GPS_TECNICO"
    assert "CLI10007" not in alert_by_cli

    # 3 Carriles: TELEMETRIA_RIESGO > SALUD_ACTIVO > ESTRES_FLUJO
    assert alert_by_cli["CLI10006"]["carril"] == "TELEMETRIA_RIESGO"
    assert alert_by_cli["CLI10003"]["carril"] == "SALUD_ACTIVO"
    assert alert_by_cli["CLI10009"]["carril"] == "SALUD_ACTIVO"
    assert alert_by_cli["CLI10004"]["carril"] == "ESTRES_FLUJO"

    # SIN_SENAL mantiene null en métricas GPS y en km_objetivo_diario
    assert alert_by_cli["CLI10004"]["estado_gps"] == "SIN_SENAL"
    assert alert_by_cli["CLI10004"]["metricas_gps"]["km_diarios_7d"] is None
    assert alert_by_cli["CLI10004"]["meta_rescate"]["km_objetivo_diario"] is None

    # Unidad activa calcula Meta de Rescate positiva
    assert alert_by_cli["CLI10002"]["estado_gps"] == "ACTIVO"
    assert alert_by_cli["CLI10002"]["meta_rescate"]["km_objetivo_diario"] > 0

