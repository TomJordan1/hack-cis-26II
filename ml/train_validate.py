"""Validación temporal rolling-origin y entrenamiento de Baseline (Pagos) y Modelo Completo (Pagos + GPS)."""
from __future__ import annotations

import math
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

from ml.features_gps import GPS_FEATURE_COLS, build_gps_features
from ml.features_pagos import build_payment_features, compute_target


# Cortes dominicales cuya ventana futura (t+1, t+2) está 100% madura al 2026-11-01
# (ISO 43 termina el 2026-10-25; 2026-10-25 + 7 días = 2026-11-01).
MATURE_CUTOFFS = [
    pd.Timestamp("2026-09-20"),  # ISO 38 -> evalúa ISO 39 + 40
    pd.Timestamp("2026-09-27"),  # ISO 39 -> evalúa ISO 40 + 41
    pd.Timestamp("2026-10-04"),  # ISO 40 -> evalúa ISO 41 + 42
    pd.Timestamp("2026-10-11"),  # ISO 41 -> evalúa ISO 42 + 43
]

FINAL_CUTOFF = pd.Timestamp("2026-11-01")

BASELINE_FEATURES = [
    "antiguedad_cuota",
    "tramo_antiguedad_code",
    "num_cuotas_hist",
    "ratio_pagos_fragmentados_30d",
    "pagos_parciales_ultima_cuota",
    "cuotas_fraccionadas_30d",
    "flag_fraccionada_en_curso",
    "atraso_ultima_cuota_dias",
    "atraso_prom_4s_dias",
    "atraso_max_4s_dias",
    "atraso_std_hist_dias",
    "tendencia_atraso_4s",
    "racha_puntual_semanas",
    "cuotas_impagas_abiertas",
    "cuotas_atraso_ge7_hist",
    "ratio_atraso_ge7_hist",
    "dias_primer_pago_ultima_cuota",
    "cuotas_futuras_prepagadas",
    "cuotas_futuras_con_pago",
    "flag_cuota_prepagada",
]

FULL_FEATURES = BASELINE_FEATURES + GPS_FEATURE_COLS


def recall_at_top_k(y_true: np.ndarray, y_prob: np.ndarray, top_frac: float = 0.20) -> float:
    """Proporción de atrasos reales (>=7d) capturados dentro del Top `top_frac` de mayor probabilidad."""
    y_true = np.asarray(y_true, dtype=int)
    y_prob = np.asarray(y_prob, dtype=float)
    total_positives = int(y_true.sum())
    if total_positives == 0:
        return 0.0
    k = max(1, math.ceil(len(y_true) * top_frac))
    order = np.argsort(-y_prob, kind="mergesort")
    captured = int(y_true[order[:k]].sum())
    return float(captured / total_positives)


def make_lgbm_model(random_state: int = 42) -> lgb.LGBMClassifier:
    """LightGBM con regularización conservadora y manejo nativo de NaN."""
    return lgb.LGBMClassifier(
        objective="binary",
        n_estimators=150,
        learning_rate=0.04,
        num_leaves=15,
        max_depth=4,
        min_child_samples=25,
        subsample=0.8,
        subsample_freq=1,
        colsample_bytree=0.8,
        reg_alpha=1.0,
        reg_lambda=2.0,
        random_state=random_state,
        verbose=-1,
        n_jobs=1,
    )


def _merge_gps_for_cutoff(
    pay_feats: pd.DataFrame,
    tramos_df: pd.DataFrame | None,
    eventos_df: pd.DataFrame | None,
    ingesta_log: dict[str, Any] | None,
    cutoff: pd.Timestamp,
    km_minimo_operativo: float = 5.0,
) -> pd.DataFrame:
    """Une los features GPS del corte `cutoff` usando `codigo_unidad` como llave."""
    if tramos_df is None:
        return pay_feats
    gps_feats = build_gps_features(
        tramos_df=tramos_df,
        eventos_df=eventos_df,
        ingesta_log=ingesta_log,
        cutoff_date=cutoff,
        unit_codes=pay_feats["codigo_unidad"].astype(str).tolist(),
        km_minimo_operativo=km_minimo_operativo,
    )
    gps_cols = [c for c in gps_feats.columns if c != "fecha_corte"]
    return pay_feats.merge(gps_feats[gps_cols], on="codigo_unidad", how="left")


def build_panel_dataset(
    df_clean: pd.DataFrame,
    cutoffs: list[pd.Timestamp] = MATURE_CUTOFFS,
    data_horizon_date: pd.Timestamp = FINAL_CUTOFF,
    tramos_df: pd.DataFrame | None = None,
    eventos_df: pd.DataFrame | None = None,
    ingesta_log: dict[str, Any] | None = None,
    km_minimo_operativo: float = 5.0,
) -> pd.DataFrame:
    """Construye el panel de entrenamiento/validación a través de cortes temporales maduros."""
    frames: list[pd.DataFrame] = []
    for cutoff in cutoffs:
        feats = build_payment_features(df_clean, cutoff)
        feats = _merge_gps_for_cutoff(
            feats,
            tramos_df=tramos_df,
            eventos_df=eventos_df,
            ingesta_log=ingesta_log,
            cutoff=cutoff,
            km_minimo_operativo=km_minimo_operativo,
        )
        y = compute_target(df_clean, cutoff, data_horizon_date=data_horizon_date)
        feats["target"] = feats["codigo_cliente"].map(y)
        feats = feats[feats["target"].notna()].copy()
        feats["target"] = feats["target"].astype(int)
        feats["cutoff_ts"] = cutoff
        frames.append(feats)
    return pd.concat(frames, ignore_index=True)


def _evaluate_rolling_origin(
    panel: pd.DataFrame,
    feature_cols: list[str],
    cutoffs: list[pd.Timestamp],
    top_frac: float = 0.20,
) -> tuple[list[dict[str, Any]], float, float | None]:
    """Evalúa un conjunto de features bajo validación temporal rolling-origin."""
    fold_results: list[dict[str, Any]] = []
    for val_cutoff in cutoffs[1:]:
        train_df = panel[panel["cutoff_ts"] < val_cutoff]
        val_df = panel[panel["cutoff_ts"] == val_cutoff]
        if train_df.empty or val_df.empty:
            continue

        model = make_lgbm_model()
        model.fit(train_df[feature_cols], train_df["target"])
        probs = model.predict_proba(val_df[feature_cols])[:, 1]
        probs = np.where(val_df["flag_todas_prepagadas"].to_numpy() == 1, 0.0, probs)

        y_val = val_df["target"].to_numpy()
        rec20 = recall_at_top_k(y_val, probs, top_frac=top_frac)
        auc = float(roc_auc_score(y_val, probs)) if len(np.unique(y_val)) > 1 else np.nan

        fold_results.append(
            {
                "fecha_corte": val_cutoff.strftime("%Y-%m-%d"),
                "n_train": int(len(train_df)),
                "n_val": int(len(val_df)),
                "positivos_val": int(y_val.sum()),
                "tasa_positivos_val": round(float(y_val.mean()), 4),
                "recall_top20": round(rec20, 4),
                "roc_auc": round(auc, 4) if not np.isnan(auc) else None,
            }
        )

    mean_recall = float(np.mean([f["recall_top20"] for f in fold_results])) if fold_results else 0.0
    valid_aucs = [f["roc_auc"] for f in fold_results if f["roc_auc"] is not None]
    mean_auc = float(np.mean(valid_aucs)) if valid_aucs else None
    return fold_results, round(mean_recall, 4), (round(mean_auc, 4) if mean_auc is not None else None)


def _top_importances(model: lgb.LGBMClassifier, feature_cols: list[str], top_n: int = 10) -> list[dict[str, Any]]:
    importances = sorted(
        zip(feature_cols, model.feature_importances_.tolist()),
        key=lambda x: x[1],
        reverse=True,
    )
    return [{"feature": name, "importance": int(imp)} for name, imp in importances[:top_n]]


def run_rolling_origin_baseline(
    df_clean: pd.DataFrame,
    feature_cols: list[str] = BASELINE_FEATURES,
    cutoffs: list[pd.Timestamp] = MATURE_CUTOFFS,
    top_frac: float = 0.20,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Evalúa el modelo Baseline (Solo Pagos) mediante validación temporal rolling-origin."""
    panel = build_panel_dataset(df_clean, cutoffs=cutoffs)
    folds, mean_recall, mean_auc = _evaluate_rolling_origin(
        panel, feature_cols=feature_cols, cutoffs=cutoffs, top_frac=top_frac
    )
    summary = {
        "modo_modelo": "BASELINE_SOLO_PAGOS",
        "fecha_corte": FINAL_CUTOFF.strftime("%Y-%m-%d"),
        "folds": folds,
        "recall_top20_solo_pagos": mean_recall,
        "roc_auc_solo_pagos": mean_auc,
        "n_cortes_entrenamiento": len(cutoffs),
        "n_filas_panel": int(len(panel)),
    }
    return panel, summary


def train_and_score_final_baseline(
    df_clean: pd.DataFrame,
    template_clients: list[str],
    feature_cols: list[str] = BASELINE_FEATURES,
    cutoffs: list[pd.Timestamp] = MATURE_CUTOFFS,
    final_cutoff: pd.Timestamp = FINAL_CUTOFF,
    top_frac: float = 0.20,
) -> tuple[pd.DataFrame, lgb.LGBMClassifier, dict[str, Any]]:
    """Valida en rolling-origin, entrena modelo final Baseline y puntúa los clientes."""
    panel, val_summary = run_rolling_origin_baseline(
        df_clean, feature_cols=feature_cols, cutoffs=cutoffs, top_frac=top_frac
    )

    final_model = make_lgbm_model()
    final_model.fit(panel[feature_cols], panel["target"])

    score_df = build_payment_features(
        df_clean, cutoff_date=final_cutoff, target_clients=template_clients
    )
    probs = final_model.predict_proba(score_df[feature_cols])[:, 1]
    probs = np.where(score_df["flag_todas_prepagadas"].to_numpy() == 1, 0.0, probs)
    score_df["probabilidad"] = np.round(np.clip(probs, 0.0, 1.0), 6)

    val_summary["top_features_solo_pagos"] = _top_importances(final_model, feature_cols)
    val_summary["clientes_evaluados"] = int(len(score_df))
    val_summary["clientes_prepagados_forzados_cero"] = int(
        (score_df["flag_todas_prepagadas"] == 1).sum()
    )
    return score_df, final_model, val_summary


def train_and_score_full_pipeline(
    df_clean: pd.DataFrame,
    template_clients: list[str],
    tramos_df: pd.DataFrame | None = None,
    eventos_df: pd.DataFrame | None = None,
    ingesta_log: dict[str, Any] | None = None,
    cutoffs: list[pd.Timestamp] = MATURE_CUTOFFS,
    final_cutoff: pd.Timestamp = FINAL_CUTOFF,
    top_frac: float = 0.20,
    km_minimo_operativo: float = 5.0,
) -> tuple[pd.DataFrame, lgb.LGBMClassifier, list[str], dict[str, Any]]:
    """Entrena Baseline Solo Pagos y, si hay GPS, entrena Pagos + GPS y calcula el uplift."""
    if tramos_df is None:
        score_df, model, summary = train_and_score_final_baseline(
            df_clean=df_clean,
            template_clients=template_clients,
            cutoffs=cutoffs,
            final_cutoff=final_cutoff,
            top_frac=top_frac,
        )
        return score_df, model, list(BASELINE_FEATURES), summary

    panel = build_panel_dataset(
        df_clean=df_clean,
        cutoffs=cutoffs,
        tramos_df=tramos_df,
        eventos_df=eventos_df,
        ingesta_log=ingesta_log,
        km_minimo_operativo=km_minimo_operativo,
    )

    base_folds, base_recall, base_auc = _evaluate_rolling_origin(
        panel, feature_cols=BASELINE_FEATURES, cutoffs=cutoffs, top_frac=top_frac
    )
    gps_folds, gps_recall, gps_auc = _evaluate_rolling_origin(
        panel, feature_cols=FULL_FEATURES, cutoffs=cutoffs, top_frac=top_frac
    )

    merged_folds: list[dict[str, Any]] = []
    for bf, gf in zip(base_folds, gps_folds):
        merged_folds.append(
            {
                **bf,
                "recall_top20_solo_pagos": bf["recall_top20"],
                "recall_top20_pagos_y_gps": gf["recall_top20"],
                "roc_auc_pagos_y_gps": gf["roc_auc"],
            }
        )

    base_model = make_lgbm_model()
    base_model.fit(panel[BASELINE_FEATURES], panel["target"])

    full_model = make_lgbm_model()
    full_model.fit(panel[FULL_FEATURES], panel["target"])

    score_pay = build_payment_features(
        df_clean, cutoff_date=final_cutoff, target_clients=template_clients
    )
    score_df = _merge_gps_for_cutoff(
        score_pay,
        tramos_df=tramos_df,
        eventos_df=eventos_df,
        ingesta_log=ingesta_log,
        cutoff=final_cutoff,
        km_minimo_operativo=km_minimo_operativo,
    )

    probs = full_model.predict_proba(score_df[FULL_FEATURES])[:, 1]
    probs = np.where(score_df["flag_todas_prepagadas"].to_numpy() == 1, 0.0, probs)
    score_df["probabilidad"] = np.round(np.clip(probs, 0.0, 1.0), 6)

    uplift_pp = round((gps_recall - base_recall) * 100.0, 2)
    summary = {
        "modo_modelo": "PAGOS_Y_GPS",
        "fecha_corte": final_cutoff.strftime("%Y-%m-%d"),
        "folds": merged_folds,
        "recall_top20_solo_pagos": base_recall,
        "roc_auc_solo_pagos": base_auc,
        "recall_top20_pagos_y_gps": gps_recall,
        "roc_auc_pagos_y_gps": gps_auc,
        "uplift_puntos_porcentuales": uplift_pp,
        "n_cortes_entrenamiento": len(cutoffs),
        "n_filas_panel": int(len(panel)),
        "top_features_solo_pagos": _top_importances(base_model, BASELINE_FEATURES),
        "top_features_pagos_y_gps": _top_importances(full_model, FULL_FEATURES),
        "clientes_evaluados": int(len(score_df)),
        "clientes_prepagados_forzados_cero": int(
            (score_df["flag_todas_prepagadas"] == 1).sum()
        ),
    }
    return score_df, full_model, list(FULL_FEATURES), summary
