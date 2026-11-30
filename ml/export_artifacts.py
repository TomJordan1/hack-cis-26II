"""Exportación y validación determinista de artefactos de salida del Rol 2."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd


def export_predictions_csv(
    score_df: pd.DataFrame,
    template_path: str | Path,
    output_csv_path: str | Path,
) -> pd.DataFrame:
    """Genera el CSV oficial respetando exactamente el orden y columnas de la plantilla."""
    template = pd.read_csv(template_path)
    expected_cols = ["codigo_cliente", "fecha_corte", "probabilidad"]
    if list(template.columns) != expected_cols:
        raise ValueError(
            f"Columnas inesperadas en plantilla: {list(template.columns)} != {expected_cols}"
        )

    prob_map = score_df.set_index("codigo_cliente")["probabilidad"].to_dict()
    out = template[["codigo_cliente", "fecha_corte"]].copy()
    out["probabilidad"] = out["codigo_cliente"].map(prob_map)

    if len(out) != len(template):
        raise ValueError(f"Conteo de filas inválido: {len(out)} != {len(template)}")
    if out["probabilidad"].isna().any():
        missing = out[out["probabilidad"].isna()]["codigo_cliente"].tolist()[:5]
        raise ValueError(f"Hay clientes sin probabilidad predicha: {missing}")
    if ((out["probabilidad"] < 0.0) | (out["probabilidad"] > 1.0)).any():
        raise ValueError("Existen probabilidades fuera del rango [0, 1].")
    if out["codigo_cliente"].duplicated().any():
        raise ValueError("Existen códigos de cliente duplicados en el CSV de salida.")

    output_path = Path(output_csv_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(output_path, index=False)
    return out


def _write_json(path: Path, payload: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    return path


def _compute_delta_cambio_regla(
    serving_dir: Path,
    total_alertas: int,
    total_protegidos: int,
    distribucion_carriles: dict[str, int],
) -> dict[str, Any] | None:
    """Compara la corrida actual contra `resumen_modelo.json` previo si existe (cambio de regla en vivo)."""
    prev_path = serving_dir / "resumen_modelo.json"
    if not prev_path.exists():
        return None
    try:
        prev = json.loads(prev_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if prev.get("schema_version") != "1.2" or "distribucion_carriles" not in prev:
        return None

    prev_carriles = prev.get("distribucion_carriles", {})
    prev_alertas = prev.get("total_alertas")
    if prev_alertas is None:
        prev_alertas = sum(int(v) for v in prev_carriles.values())
    prev_protegidos = prev.get("total_protegidos")
    if prev_protegidos is None:
        prev_protegidos = int(prev.get("clientes_prepagados_forzados_cero", 0))

    delta_por_carril = {
        k: int(distribucion_carriles.get(k, 0)) - int(prev_carriles.get(k, 0))
        for k in ("TELEMETRIA_RIESGO", "SALUD_ACTIVO", "ESTRES_FLUJO")
    }
    return {
        "delta_total_alertas": int(total_alertas) - int(prev_alertas),
        "delta_total_protegidos": int(total_protegidos) - int(prev_protegidos),
        "delta_por_carril": delta_por_carril,
    }


def export_model_summary_json(
    val_summary: dict[str, Any],
    serving_dir: str | Path,
    distribucion_carriles: dict[str, int] | None = None,
    hallazgo_bonus: dict[str, Any] | None = None,
    total_alertas: int | None = None,
    total_protegidos: int | None = None,
    delta_cambio_regla: dict[str, Any] | None = None,
) -> Path:
    """Exporta `resumen_modelo.json` bajo esquema v1.2 (modo Baseline o Completo)."""
    serving = Path(serving_dir)
    modo = val_summary.get("modo_modelo", "BASELINE_SOLO_PAGOS")
    carriles = distribucion_carriles or {
        "TELEMETRIA_RIESGO": 0,
        "SALUD_ACTIVO": 0,
        "ESTRES_FLUJO": 0,
    }

    payload = {
        "schema_version": "1.2",
        "modo_modelo": modo,
        "fecha_corte": val_summary.get("fecha_corte", "2026-11-01"),
        "metricas": {
            "recall_top20_solo_pagos": val_summary["recall_top20_solo_pagos"],
            "roc_auc_solo_pagos": val_summary["roc_auc_solo_pagos"],
            "recall_top20_pagos_y_gps": val_summary.get("recall_top20_pagos_y_gps"),
            "roc_auc_pagos_y_gps": val_summary.get("roc_auc_pagos_y_gps"),
            "uplift_puntos_porcentuales": val_summary.get("uplift_puntos_porcentuales"),
        },
        "validacion_rolling_origin": val_summary["folds"],
        "clientes_evaluados": val_summary["clientes_evaluados"],
        "clientes_prepagados_forzados_cero": val_summary["clientes_prepagados_forzados_cero"],
        "total_alertas": total_alertas if total_alertas is not None else sum(carriles.values()),
        "total_protegidos": (
            total_protegidos
            if total_protegidos is not None
            else int(val_summary["clientes_prepagados_forzados_cero"])
        ),
        "distribucion_carriles": carriles,
        "delta_cambio_regla": delta_cambio_regla,
        "top_features_solo_pagos": val_summary["top_features_solo_pagos"],
        "top_features_pagos_y_gps": val_summary.get("top_features_pagos_y_gps"),
        "hallazgo_bonus": hallazgo_bonus,
    }

    return _write_json(serving / "resumen_modelo.json", payload)


def export_serving_bundle(
    alertas: list[dict[str, Any]],
    protegidos: list[dict[str, Any]],
    distribucion_carriles: dict[str, int],
    val_summary: dict[str, Any],
    serving_dir: str | Path,
    hallazgo_bonus: dict[str, Any] | None = None,
) -> dict[str, Path]:
    """Exporta los 3 contratos JSON v1.2 en `serving_dir`."""
    serving = Path(serving_dir)
    fecha_corte = val_summary.get("fecha_corte", "2026-11-01")
    delta_cambio_regla = _compute_delta_cambio_regla(
        serving_dir=serving,
        total_alertas=len(alertas),
        total_protegidos=len(protegidos),
        distribucion_carriles=distribucion_carriles,
    )

    alertas_payload = {
        "schema_version": "1.2",
        "fecha_corte": fecha_corte,
        "total_alertas": len(alertas),
        "total_alertas_invisibles_gps": sum(
            1 for a in alertas if a.get("alerta_invisible_gps")
        ),
        "distribucion_carriles": distribucion_carriles,
        "alertas": alertas,
    }
    alertas_path = _write_json(serving / "alertas_cobranza.json", alertas_payload)

    resumen_prot = {
        "PREPAGADO": sum(1 for c in protegidos if c["motivo_proteccion"] == "PREPAGADO"),
        "SILENCIO_GPS_TECNICO": sum(
            1 for c in protegidos if c["motivo_proteccion"] == "SILENCIO_GPS_TECNICO"
        ),
    }
    protegidos_payload = {
        "schema_version": "1.2",
        "fecha_corte": fecha_corte,
        "total_protegidos": len(protegidos),
        "resumen": resumen_prot,
        "contratos": protegidos,
    }
    protegidos_path = _write_json(serving / "contratos_protegidos.json", protegidos_payload)

    resumen_path = export_model_summary_json(
        val_summary=val_summary,
        serving_dir=serving,
        distribucion_carriles=distribucion_carriles,
        hallazgo_bonus=hallazgo_bonus,
        total_alertas=len(alertas),
        total_protegidos=len(protegidos),
        delta_cambio_regla=delta_cambio_regla,
    )
    return {
        "alertas_cobranza": alertas_path,
        "contratos_protegidos": protegidos_path,
        "resumen_modelo": resumen_path,
    }
