"""Pruebas TDD de los Pilares Diferenciadores v1.2: contacto_optimo, resiliencia y delta_cambio_regla."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ml.clean_excel import load_and_clean_excel
from ml.config_loader import DEFAULT_RULES_PATH
from ml.features_gps import build_gps_features
from ml.features_pagos import build_payment_features
from ml.run_pipeline import run_pipeline
from ml.validate_outputs import validate_all_outputs
from tests.test_pipeline import _make_synthetic_excel

VALID_DIAS_SEMANA = {
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
}


def test_baseline_emits_resiliencia_dia_habitual_pago_and_graceful_degradation(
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

    alertas = json.loads((serving_dir / "alertas_cobranza.json").read_text(encoding="utf-8"))
    resumen = json.loads((serving_dir / "resumen_modelo.json").read_text(encoding="utf-8"))

    assert resumen["delta_cambio_regla"] is None

    first = alertas["alertas"][0]
    co = first["contacto_optimo"]
    res_blk = first["resiliencia"]

    assert co["franja_horaria"] == "SIN_VENTANA_CONFIABLE"
    assert co["canal_sugerido"] == "WHATSAPP_CORTO_1_DIGITO"
    assert co["pct_tiempo_en_movimiento_franja"] is None
    assert co["confianza_ventana"] == "SIN_GPS"
    assert co["dia_habitual_pago"] in VALID_DIAS_SEMANA

    assert res_blk["segmento_antiguedad"] in {
        "NUEVO_1_12",
        "CONSOLIDADO_13_52",
        "VETERANO_53_PLUS",
    }
    assert isinstance(res_blk["cuotas_pagadas"], int)
    assert isinstance(res_blk["acuerdos_completados"], int)
    assert res_blk["oferta_sugerida"]

    # Anti-leakage: mutar pagos posteriores al corte no cambia dia_habitual_pago ni cuotas_pagadas
    df_base = load_and_clean_excel(excel_path)
    cutoff = pd.Timestamp("2026-10-04")
    f_before = build_payment_features(df_base, cutoff_date=cutoff)

    df_mut = df_base.copy()
    mask_future = df_mut["fecha_completo"] > cutoff
    df_mut.loc[mask_future, "fecha_completo"] = pd.Timestamp("2026-10-31")
    df_mut.loc[mask_future, "is_fraccionada_completada"] = True
    f_after = build_payment_features(df_mut, cutoff_date=cutoff)
    pd.testing.assert_frame_equal(f_before, f_after)


def _make_commercial_window_gps(n_clients: int = 30) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    """Genera tramos GPS específicos para probar las 4 franjas comerciales, cobertura y canales.

    - UNIT000001 (CLI10001): baja operación (~10% drive) en 14:00-17:00 durante 10 días +
      alta operación (~80% drive) en las demás franjas + manejo nocturno a las 02:00 (ignorable).
      -> Debe elegir 14:00-17:00, LLAMADA_PREVENTIVA, confianza ALTA.
    - UNIT000002 (CLI10002): alta operación (~75% drive) en las 4 franjas comerciales durante 10 días.
      -> Debe elegir WHATSAPP_CORTO_1_DIGITO.
    - UNIT000003 (CLI10003): solo 1 día de cobertura comercial (bajo el mínimo de 3 días).
      -> Debe devolver SIN_VENTANA_CONFIABLE, confianza BAJA, pct null.
    - UNIT000004 (CLI10004): sin señal GPS -> SIN_VENTANA_CONFIABLE, confianza SIN_GPS, pct null.
    """
    tramos_rows: list[dict[str, Any]] = []
    eventos_rows: list[dict[str, Any]] = []
    ingesta_log: dict[str, Any] = {"unidades": {}}

    days = pd.date_range("2026-10-15", "2026-11-01", freq="D")
    block_hours = [9, 12, 15, 17]  # 08-11, 11-14, 14-17, 17-19

    for idx in range(n_clients):
        unit = f"UNIT{idx:06d}"
        ingesta_log["unidades"][unit] = {"status_code": 200, "error": None}
        if idx == 4:
            continue

        unit_days = days[-1:] if idx == 3 else days
        for day in unit_days:
            for hour in block_hours:
                block_tot = 7200 if hour == 17 else 10800  # 2h en 17:00-19:00 vs 3h en los demás
                if idx == 1 and hour == 15:
                    mov_seg, det_seg, status = int(block_tot * 0.10), int(block_tot * 0.90), "stop"
                elif idx == 1:
                    mov_seg, det_seg, status = int(block_tot * 0.80), int(block_tot * 0.20), "drive"
                elif idx == 2:
                    mov_seg, det_seg, status = int(block_tot * 0.75), int(block_tot * 0.25), "drive"
                else:
                    mov_seg, det_seg, status = int(block_tot * 0.30), int(block_tot * 0.70), "drive"

                tramos_rows.append(
                    {
                        "codigo_unidad": unit,
                        "fecha_lima": day.strftime("%Y-%m-%d"),
                        "timestamp_inicio_lima": pd.Timestamp(
                            f"{day.strftime('%Y-%m-%d')} {hour:02d}:30:00", tz="America/Lima"
                        ),
                        "status_tramo": status,
                        "distancia_km": 40.0 if mov_seg > 1000 else 3.0,
                        "duracion_mov_seg": mov_seg,
                        "duracion_detenido_seg": det_seg,
                        "bateria_ext_min_v": 12.5,
                        "potencia_senal_prom_pct": 90.0,
                        "bloqueo_activo": False,
                    }
                )
            # Ruido nocturno a las 02:00 para UNIT000001 (NO debe entrar a bloques comerciales)
            if idx == 1:
                tramos_rows.append(
                    {
                        "codigo_unidad": unit,
                        "fecha_lima": day.strftime("%Y-%m-%d"),
                        "timestamp_inicio_lima": pd.Timestamp(
                            f"{day.strftime('%Y-%m-%d')} 02:00:00", tz="America/Lima"
                        ),
                        "status_tramo": "stop",
                        "distancia_km": 0.0,
                        "duracion_mov_seg": 0,
                        "duracion_detenido_seg": 7200,
                        "bateria_ext_min_v": 12.5,
                        "potencia_senal_prom_pct": 90.0,
                        "bloqueo_activo": False,
                    }
                )

        if idx == 9:
            eventos_rows.append(
                {
                    "codigo_unidad": unit,
                    "timestamp_lima": pd.Timestamp("2026-10-29 10:00:00", tz="America/Lima"),
                    "tipo_evento": "stop_duration",
                    "duration_seconds": 36 * 3600,
                }
            )

    return pd.DataFrame(tramos_rows), pd.DataFrame(eventos_rows), ingesta_log


def test_gps_contacto_optimo_blocks_channel_lock_and_live_delta_and_audit(
    tmp_path: Path,
) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=30)
    tpl_path = tmp_path / "plantilla.csv"
    pd.DataFrame(
        {"codigo_cliente": clients, "fecha_corte": "2026-11-01", "probabilidad": np.nan}
    ).to_csv(tpl_path, index=False)

    tramos, eventos, ingesta_log = _make_commercial_window_gps(n_clients=30)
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

    # Corrida 1 (reglas default: parada_larga_horas = 48.0 -> CLI10009 con 36h NO entra a SALUD_ACTIVO)
    run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
        gps_tramos_path=tramos_path,
        gps_eventos_path=eventos_path,
        ingesta_log_path=log_path,
    )

    alertas = json.loads((serving_dir / "alertas_cobranza.json").read_text(encoding="utf-8"))
    by_cli = {a["codigo_cliente"]: a for a in alertas["alertas"]}

    # CLI10001: 14:00-17:00 con 10% mov -> LLAMADA_PREVENTIVA, ALTA
    c1 = by_cli["CLI10001"]["contacto_optimo"]
    assert c1["franja_horaria"] == "14:00-17:00"
    assert c1["canal_sugerido"] == "LLAMADA_PREVENTIVA"
    assert c1["confianza_ventana"] == "ALTA"
    assert 9.0 <= c1["pct_tiempo_en_movimiento_franja"] <= 11.0

    # CLI10002: 75% mov en todas las franjas -> WHATSAPP_CORTO_1_DIGITO
    c2 = by_cli["CLI10002"]["contacto_optimo"]
    assert c2["canal_sugerido"] == "WHATSAPP_CORTO_1_DIGITO"
    assert "1:" in by_cli["CLI10002"]["guion_whatsapp"]

    # CLI10003: solo 1 día de cobertura -> candado SIN_VENTANA_CONFIABLE, BAJA, pct null
    c3 = by_cli["CLI10003"]["contacto_optimo"]
    assert c3["franja_horaria"] == "SIN_VENTANA_CONFIABLE"
    assert c3["pct_tiempo_en_movimiento_franja"] is None
    assert c3["confianza_ventana"] == "BAJA"
    assert c3["canal_sugerido"] == "WHATSAPP_CORTO_1_DIGITO"

    # CLI10004: SIN_SENAL -> SIN_VENTANA_CONFIABLE, SIN_GPS, pct null
    c4 = by_cli["CLI10004"]["contacto_optimo"]
    assert c4["franja_horaria"] == "SIN_VENTANA_CONFIABLE"
    assert c4["pct_tiempo_en_movimiento_franja"] is None
    assert c4["confianza_ventana"] == "SIN_GPS"

    # Anti-leakage GPS en bloques comerciales
    cutoff_mid = pd.Timestamp("2026-10-25")
    g_before = build_gps_features(tramos, eventos, ingesta_log, cutoff_mid, ["UNIT000001"])
    tramos_mut = tramos.copy()
    mask_fut = tramos_mut["timestamp_inicio_lima"] > pd.Timestamp(
        "2026-10-25 23:59:59", tz="America/Lima"
    )
    tramos_mut.loc[mask_fut, "duracion_mov_seg"] = 99999
    g_after = build_gps_features(tramos_mut, eventos, ingesta_log, cutoff_mid, ["UNIT000001"])
    pd.testing.assert_frame_equal(g_before, g_after)

    # Corrida 2: cambio de regla en vivo (parada_larga_horas: 48 -> 24) -> CLI10009 pasa a SALUD_ACTIVO
    custom_rules = json.loads(DEFAULT_RULES_PATH.read_text(encoding="utf-8"))
    custom_rules["umbrales"]["parada_larga_horas"] = 24.0
    custom_rules_path = tmp_path / "reglas_live.json"
    custom_rules_path.write_text(json.dumps(custom_rules), encoding="utf-8")

    run_pipeline(
        excel_path=excel_path,
        template_path=tpl_path,
        output_csv_path=out_csv,
        serving_dir=serving_dir,
        rules_path=custom_rules_path,
        gps_tramos_path=tramos_path,
        gps_eventos_path=eventos_path,
        ingesta_log_path=log_path,
    )

    resumen2 = json.loads((serving_dir / "resumen_modelo.json").read_text(encoding="utf-8"))
    delta = resumen2["delta_cambio_regla"]
    assert delta is not None
    assert delta["delta_total_alertas"] == 0
    assert delta["delta_por_carril"]["SALUD_ACTIVO"] == 1
    assert delta["delta_por_carril"]["ESTRES_FLUJO"] == -1

    # Auditoría QA rechaza franja fuera de horario comercial (Ley 29733) y pct no-null en SIN_VENTANA_CONFIABLE
    alertas_path = serving_dir / "alertas_cobranza.json"
    orig_alertas = json.loads(alertas_path.read_text(encoding="utf-8"))

    bad = json.loads(json.dumps(orig_alertas))
    bad["alertas"][0]["contacto_optimo"]["franja_horaria"] = "02:00-05:00"
    alertas_path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="franja_horaria"):
        validate_all_outputs(out_csv, tpl_path, serving_dir)

    bad2 = json.loads(json.dumps(orig_alertas))
    bad2["alertas"][0]["contacto_optimo"]["franja_horaria"] = "SIN_VENTANA_CONFIABLE"
    bad2["alertas"][0]["contacto_optimo"]["pct_tiempo_en_movimiento_franja"] = 12.0
    alertas_path.write_text(json.dumps(bad2), encoding="utf-8")
    with pytest.raises(ValueError, match="SIN_VENTANA_CONFIABLE"):
        validate_all_outputs(out_csv, tpl_path, serving_dir)
