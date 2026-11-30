"""Pruebas TDD de ingeniería GPS (Bloques B, C, D), anti-leakage, NaN vs 0 y modelo Pagos+GPS."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ml.clean_excel import load_and_clean_excel
from ml.features_gps import GPS_FEATURE_COLS, build_gps_features
from ml.train_validate import train_and_score_full_pipeline
from tests.test_pipeline import _make_synthetic_excel


def _make_synthetic_gps_data(
    n_clients: int = 30,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Genera tramos, eventos y log de ingesta sintéticos para unidades UNIT000000..UNIT000029.

    - Unidades con idx % 3 == 0 (riesgosas): caen fuertemente en km los últimos 7 días y
      presentan paradas largas / alertas de batería o manipulación.
    - Unidad 2: tiene un tramo contaminado con evento `gps_spike` de 999 km que debe excluirse.
    - Unidad 4: sin registros GPS y sin error HTTP -> `SIN_SENAL` con métricas en NaN (nunca 0).
    - Unidad 5: error HTTP 404 en `ingesta_log` -> `SIN_SENAL` pero `dias_sin_senal_7d` en NaN.
    - Unidad 7: al día en pagos pero con `"Error de Satelite"` -> candidata a `SILENCIO_GPS_TECNICO`.
    """
    tramos_rows: list[dict[str, Any]] = []
    eventos_rows: list[dict[str, Any]] = []
    ingesta_log: dict[str, Any] = {"unidades": {}}

    start_date = pd.Timestamp("2026-09-01")
    end_date = pd.Timestamp("2026-11-01")
    all_days = pd.date_range(start_date, end_date, freq="D")

    for idx in range(n_clients):
        unit = f"UNIT{idx:06d}"
        if idx == 4:
            ingesta_log["unidades"][unit] = {"status_code": 200, "error": None}
            continue
        if idx == 5:
            ingesta_log["unidades"][unit] = {"status_code": 404, "error": "not_found"}
            continue
        ingesta_log["unidades"][unit] = {"status_code": 200, "error": None}

        risky = idx % 3 == 0
        for day in all_days:
            # En los últimos 7 días antes de cada corte de octubre/noviembre, los riesgosos caen
            is_recent = day >= pd.Timestamp("2026-10-26")
            if risky and is_recent:
                dist = 18.0
                mov_seg = 2400
                det_seg = 7200
                bat = 11.4
                hour = 22
            else:
                dist = 120.0
                mov_seg = 14400
                det_seg = 1800
                bat = 12.6
                hour = 10

            ts_inicio = pd.Timestamp(
                f"{day.strftime('%Y-%m-%d')} {hour:02d}:00:00", tz="America/Lima"
            )
            tramos_rows.append(
                {
                    "codigo_unidad": unit,
                    "fecha_lima": day.strftime("%Y-%m-%d"),
                    "timestamp_inicio_lima": ts_inicio,
                    "status_tramo": "drive",
                    "distancia_km": dist,
                    "duracion_mov_seg": mov_seg,
                    "duracion_detenido_seg": det_seg,
                    "bateria_ext_min_v": bat,
                    "potencia_senal_prom_pct": 85.0 if idx != 7 else 15.0,
                    "bloqueo_activo": bool(idx == 3 and is_recent),
                }
            )

        # Unidad 2: añadir un tramo con spike GPS que coincide con evento gps_spike
        if idx == 2:
            spike_ts = pd.Timestamp("2026-10-30 14:00:00", tz="America/Lima")
            tramos_rows.append(
                {
                    "codigo_unidad": unit,
                    "fecha_lima": "2026-10-30",
                    "timestamp_inicio_lima": spike_ts,
                    "status_tramo": "drive",
                    "distancia_km": 999.0,
                    "duracion_mov_seg": 60,
                    "duracion_detenido_seg": 0,
                    "bateria_ext_min_v": 12.6,
                    "potencia_senal_prom_pct": 85.0,
                    "bloqueo_activo": False,
                }
            )
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": spike_ts,
                    "tipo_evento": "gps_spike",
                    "duration_seconds": 0,
                }
            )

        if idx == 6:
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-29 12:00:00", tz="America/Lima"),
                    "tipo_evento": "unplugged",
                    "duration_seconds": 1800,
                }
            )
        if idx == 9:
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-28 08:00:00", tz="America/Lima"),
                    "tipo_evento": "stop_duration",
                    "duration_seconds": 60 * 3600,
                }
            )
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-29 08:00:00", tz="America/Lima"),
                    "tipo_evento": "Bateria Baja",
                    "duration_seconds": 0,
                }
            )
        if idx == 7:
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-30 09:00:00", tz="America/Lima"),
                    "tipo_evento": "Error de Satelite",
                    "duration_seconds": 0,
                }
            )
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-30 10:00:00", tz="America/Lima"),
                    "tipo_evento": "offline_duration",
                    "duration_seconds": 36 * 3600,
                }
            )

    return pd.DataFrame(tramos_rows), pd.DataFrame(eventos_rows), ingesta_log


def test_gps_features_respect_nan_vs_zero_spike_exclusion_and_no_leakage() -> None:
    tramos, eventos, ingesta_log = _make_synthetic_gps_data(n_clients=12)
    units = [f"UNIT{i:06d}" for i in range(12)]
    cutoff = pd.Timestamp("2026-10-31")

    feats = build_gps_features(
        tramos_df=tramos,
        eventos_df=eventos,
        ingesta_log=ingesta_log,
        cutoff_date=cutoff,
        unit_codes=units,
    )

    # Todas las columnas GPS esperadas existen
    for col in GPS_FEATURE_COLS:
        assert col in feats.columns

    # Unidad 4 (sin señal, HTTP 200): SIN_SENAL y km/horas en NaN (NUNCA 0)
    u4 = feats[feats["codigo_unidad"] == "UNIT000004"].iloc[0]
    assert u4["estado_gps"] == "SIN_SENAL"
    assert pd.isna(u4["km_diarios_7d"])
    assert pd.isna(u4["km_diarios_base_30d"])
    assert pd.isna(u4["variacion_km_pct"])
    assert pd.isna(u4["horas_activas_7d"])
    assert u4["dias_sin_senal_7d"] == 7

    # Unidad 5 (error HTTP 404 en ingesta_log): no confundir error API con días sin señal
    u5 = feats[feats["codigo_unidad"] == "UNIT000005"].iloc[0]
    assert u5["estado_gps"] == "SIN_SENAL"
    assert pd.isna(u5["dias_sin_senal_7d"])

    # Unidad 2: el tramo con gps_spike (999 km) fue excluido -> promedio ~120 km/día
    u2 = feats[feats["codigo_unidad"] == "UNIT000002"].iloc[0]
    assert u2["estado_gps"] == "ACTIVO"
    assert 115.0 <= float(u2["km_diarios_7d"]) <= 125.0

    # Anti-leakage: mutar registros posteriores al corte (2026-11-01) no altera features al 2026-10-31
    tramos_mut = tramos.copy()
    mask_future = tramos_mut["timestamp_inicio_lima"] > pd.Timestamp(
        "2026-10-31 23:59:59", tz="America/Lima"
    )
    tramos_mut.loc[mask_future, "distancia_km"] = 50000.0
    feats_after = build_gps_features(
        tramos_df=tramos_mut,
        eventos_df=eventos,
        ingesta_log=ingesta_log,
        cutoff_date=cutoff,
        unit_codes=units,
    )
    pd.testing.assert_frame_equal(feats, feats_after)


def test_full_model_pagos_y_gps_computes_uplift_and_scores_all_clients(tmp_path: Path) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    df_clean = load_and_clean_excel(excel_path)
    tramos, eventos, ingesta_log = _make_synthetic_gps_data(n_clients=30)

    score_df, model, feature_cols, summary = train_and_score_full_pipeline(
        df_clean=df_clean,
        template_clients=clients,
        tramos_df=tramos,
        eventos_df=eventos,
        ingesta_log=ingesta_log,
    )

    assert summary["modo_modelo"] == "PAGOS_Y_GPS"
    assert summary["recall_top20_solo_pagos"] is not None
    assert summary["recall_top20_pagos_y_gps"] is not None
    assert summary["uplift_puntos_porcentuales"] is not None
    assert len(score_df) == 30
    assert set(GPS_FEATURE_COLS).issubset(set(feature_cols))
    assert float(score_df.loc[score_df["codigo_cliente"] == "CLI10000", "probabilidad"].iloc[0]) == 0.0
