"""Orquestador único del pipeline Data & ML (Baseline Solo Pagos o Pagos + GPS)."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any

import pandas as pd

# Permite ejecutar tanto `python ml/run_pipeline.py` como `python -m ml.run_pipeline`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from ml.clean_excel import load_and_clean_excel
from ml.config_loader import DEFAULT_RULES_PATH, load_rules
from ml.explain_and_triage import build_triage_and_explanations
from ml.export_artifacts import export_predictions_csv, export_serving_bundle
from ml.train_validate import train_and_score_full_pipeline
from ml.validate_outputs import validate_all_outputs

DEFAULT_EXCEL_PATH = (
    ROOT_DIR / "data" / "raw" / "millennium-cuotas-y-pagos-1nov.xlsx"
    if (ROOT_DIR / "data" / "raw" / "millennium-cuotas-y-pagos-1nov.xlsx").exists()
    else ROOT_DIR / "millennium-cuotas-y-pagos-1nov.xlsx"
)
DEFAULT_GPS_TRAMOS_PATH = ROOT_DIR / "data" / "raw" / "gps_tramos.parquet"
DEFAULT_GPS_EVENTOS_PATH = ROOT_DIR / "data" / "raw" / "gps_eventos.parquet"
DEFAULT_INGESTA_LOG_PATH = ROOT_DIR / "data" / "raw" / "ingesta_log.json"


def _load_optional_gps_inputs(
    gps_tramos_path: str | Path | None,
    gps_eventos_path: str | Path | None,
    ingesta_log_path: str | Path | None,
) -> tuple[pd.DataFrame | None, pd.DataFrame | None, dict[str, Any] | None]:
    """Carga los artefactos de telemetría GPS si existen en disco."""
    tramos_df: pd.DataFrame | None = None
    eventos_df: pd.DataFrame | None = None
    ingesta_log: dict[str, Any] | None = None

    if gps_tramos_path is not None and Path(gps_tramos_path).exists():
        tramos_df = pd.read_parquet(gps_tramos_path)
    if gps_eventos_path is not None and Path(gps_eventos_path).exists():
        eventos_df = pd.read_parquet(gps_eventos_path)
    if ingesta_log_path is not None and Path(ingesta_log_path).exists():
        ingesta_log = json.loads(Path(ingesta_log_path).read_text(encoding="utf-8"))
    return tramos_df, eventos_df, ingesta_log


def run_pipeline(
    excel_path: str | Path = DEFAULT_EXCEL_PATH,
    template_path: str | Path = ROOT_DIR / "plantilla_predicciones.csv",
    output_csv_path: str | Path = ROOT_DIR / "outputs" / "evaluacion_predicciones.csv",
    serving_dir: str | Path = ROOT_DIR / "data" / "serving",
    rules_path: str | Path = DEFAULT_RULES_PATH,
    gps_tramos_path: str | Path | None = None,
    gps_eventos_path: str | Path | None = None,
    ingesta_log_path: str | Path | None = None,
) -> dict[str, Any]:
    """Ejecuta el pipeline end-to-end y devuelve un resumen de métricas y rutas generadas."""
    t0 = time.perf_counter()
    rules = load_rules(rules_path)
    df_clean = load_and_clean_excel(excel_path)
    template = pd.read_csv(template_path)
    template_clients = template["codigo_cliente"].astype(str).str.strip().tolist()

    tramos_df, eventos_df, ingesta_log = _load_optional_gps_inputs(
        gps_tramos_path=gps_tramos_path,
        gps_eventos_path=gps_eventos_path,
        ingesta_log_path=ingesta_log_path,
    )

    score_df, final_model, feature_cols, val_summary = train_and_score_full_pipeline(
        df_clean=df_clean,
        template_clients=template_clients,
        tramos_df=tramos_df,
        eventos_df=eventos_df,
        ingesta_log=ingesta_log,
        top_frac=rules.umbrales.top_riesgo_frac,
        km_minimo_operativo=rules.umbrales.km_minimo_operativo_diario,
    )

    alertas, protegidos, distribucion_carriles = build_triage_and_explanations(
        score_df=score_df,
        model=final_model,
        feature_cols=feature_cols,
        rules=rules,
    )

    out_csv = export_predictions_csv(
        score_df=score_df,
        template_path=template_path,
        output_csv_path=output_csv_path,
    )
    json_paths = export_serving_bundle(
        alertas=alertas,
        protegidos=protegidos,
        distribucion_carriles=distribucion_carriles,
        val_summary=val_summary,
        serving_dir=serving_dir,
    )
    validate_all_outputs(
        csv_path=output_csv_path,
        template_path=template_path,
        serving_dir=serving_dir,
    )

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "elapsed_seconds": elapsed,
        "output_csv_path": str(output_csv_path),
        "alertas_json_path": str(json_paths["alertas_cobranza"]),
        "protegidos_json_path": str(json_paths["contratos_protegidos"]),
        "summary_json_path": str(json_paths["resumen_modelo"]),
        "n_predictions": int(len(out_csv)),
        "n_alertas": len(alertas),
        "n_protegidos": len(protegidos),
        "val_summary": val_summary,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Pipeline Data & ML — Millennium")
    parser.add_argument(
        "--excel",
        default=str(DEFAULT_EXCEL_PATH),
        help="Ruta al Excel de cuotas y pagos.",
    )
    parser.add_argument(
        "--template",
        default=str(ROOT_DIR / "plantilla_predicciones.csv"),
        help="Ruta a plantilla_predicciones.csv.",
    )
    parser.add_argument(
        "--output-csv",
        default=str(ROOT_DIR / "outputs" / "evaluacion_predicciones.csv"),
        help="Ruta del CSV de predicciones de salida.",
    )
    parser.add_argument(
        "--serving-dir",
        default=str(ROOT_DIR / "data" / "serving"),
        help="Carpeta destino para los JSON de serving.",
    )
    parser.add_argument(
        "--rules",
        default=str(DEFAULT_RULES_PATH),
        help="Ruta a config/reglas_cobranza.json.",
    )
    parser.add_argument(
        "--gps-tramos",
        default=str(DEFAULT_GPS_TRAMOS_PATH),
        help="Ruta a gps_tramos.parquet (opcional; si no existe corre Baseline).",
    )
    parser.add_argument(
        "--gps-eventos",
        default=str(DEFAULT_GPS_EVENTOS_PATH),
        help="Ruta a gps_eventos.parquet (opcional).",
    )
    parser.add_argument(
        "--ingesta-log",
        default=str(DEFAULT_INGESTA_LOG_PATH),
        help="Ruta a ingesta_log.json (opcional).",
    )
    args = parser.parse_args()

    result = run_pipeline(
        excel_path=args.excel,
        template_path=args.template,
        output_csv_path=args.output_csv,
        serving_dir=args.serving_dir,
        rules_path=args.rules,
        gps_tramos_path=args.gps_tramos,
        gps_eventos_path=args.gps_eventos,
        ingesta_log_path=args.ingesta_log,
    )
    vs = result["val_summary"]
    print(f"Pipeline ({vs['modo_modelo']}) completado en {result['elapsed_seconds']}s")
    print(f"Predicciones exportadas: {result['n_predictions']} filas -> {result['output_csv_path']}")
    print(
        f"Serving v1.2 exportado: {result['n_alertas']} alertas, "
        f"{result['n_protegidos']} protegidos -> {Path(result['summary_json_path']).parent}"
    )
    print(f"Recall@20% Baseline (Solo Pagos): {vs['recall_top20_solo_pagos']:.4f}")
    if vs.get("recall_top20_pagos_y_gps") is not None:
        print(f"Recall@20% Pagos + GPS:           {vs['recall_top20_pagos_y_gps']:.4f}")
        print(f"Uplift GPS (p.p.):                {vs['uplift_puntos_porcentuales']:+.2f}")
    print(f"ROC-AUC Baseline (Solo Pagos):    {vs['roc_auc_solo_pagos']}")
    for fold in vs["folds"]:
        print(
            f"  Fold {fold['fecha_corte']}: "
            f"Recall@20%={fold['recall_top20']:.4f}, "
            f"AUC={fold['roc_auc']}, "
            f"pos={fold['positivos_val']}/{fold['n_val']}"
        )


if __name__ == "__main__":
    main()
