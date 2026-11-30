"""Pruebas TDD del validador automatizado de artefactos v1.2 y cambio de regla en vivo."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ml.config_loader import DEFAULT_RULES_PATH
from ml.run_pipeline import run_pipeline
from ml.validate_outputs import validate_all_outputs
from tests.test_pipeline import _make_synthetic_excel


def test_validate_all_outputs_passes_on_valid_run_and_catches_zero_imputation(
    tmp_path: Path,
) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    tpl_path = tmp_path / "plantilla.csv"
    pd.DataFrame(
        {"codigo_cliente": clients, "fecha_corte": "2026-11-01", "probabilidad": np.nan}
    ).to_csv(tpl_path, index=False)

    out_csv = tmp_path / "outputs" / "pred.csv"
    serving_dir = tmp_path / "serving"

    run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
    )

    report = validate_all_outputs(
        csv_path=out_csv,
        template_path=tpl_path,
        serving_dir=serving_dir,
    )
    assert report["ok"] is True
    assert report["n_csv_rows"] == 30

    # Inyectar un 0.0 ilícito en un contrato SIN_SENAL -> el auditor debe fallar
    alertas_path = serving_dir / "alertas_cobranza.json"
    alertas = json.loads(alertas_path.read_text(encoding="utf-8"))
    alertas["alertas"][0]["metricas_gps"]["km_diarios_7d"] = 0.0
    alertas_path.write_text(json.dumps(alertas), encoding="utf-8")

    with pytest.raises(ValueError, match="SIN_SENAL"):
        validate_all_outputs(
            csv_path=out_csv,
            template_path=tpl_path,
            serving_dir=serving_dir,
        )


def test_live_rule_change_updates_serving_outputs_in_one_run(tmp_path: Path) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    tpl_path = tmp_path / "plantilla.csv"
    pd.DataFrame(
        {"codigo_cliente": clients, "fecha_corte": "2026-11-01", "probabilidad": np.nan}
    ).to_csv(tpl_path, index=False)

    custom_rules = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
    custom_rules["umbrales"]["riesgo_alto_prob"] = 0.01
    custom_rules_path = tmp_path / "reglas_live.json"
    custom_rules_path.write_text(json.dumps(custom_rules), encoding="utf-8")

    out_csv = tmp_path / "outputs" / "pred.csv"
    serving_dir = tmp_path / "serving"

    run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
        rules_path=custom_rules_path,
    )

    alertas = json.loads((serving_dir / "alertas_cobranza.json").read_text(encoding="utf-8"))
    altos = [a for a in alertas["alertas"] if a["nivel_riesgo"] == "alto"]
    assert len(altos) == len(alertas["alertas"])
    assert validate_all_outputs(out_csv, tpl_path, serving_dir)["ok"] is True
