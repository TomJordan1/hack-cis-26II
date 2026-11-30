"""Pruebas de comportamiento end-to-end y reglas anti-leakage del pipeline ML."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from ml.clean_excel import load_and_clean_excel
from ml.features_pagos import build_payment_features
from ml.run_pipeline import run_pipeline


def _make_synthetic_excel(path: Path, n_clients: int = 30) -> tuple[Path, list[str]]:
    """Crea un Excel sintético con el mismo esquema que Millennium (ISO 36–46)."""
    rows = []
    clients = [f"CLI{10000 + i}" for i in range(n_clients)]
    base_monday = pd.Timestamp("2026-08-31")  # ISO 36

    for idx, cli in enumerate(clients):
        unit = f"UNIT{idx:06d}"
        risky = idx % 3 == 0
        for w in range(11):  # ISO 36..46
            due = base_monday + pd.Timedelta(days=7 * w + (idx % 5))
            cuota_num = 10 + w
            if due >= pd.Timestamp("2026-11-02"):
                # Cliente 0 prepaga ambas cuotas futuras
                if idx == 0:
                    pay_date = pd.Timestamp("2026-10-30")
                    rows.append(
                        {
                            "Código de cliente": cli,
                            "Código de unidad (API)": unit,
                            "N° de cuota": cuota_num,
                            "Fecha esperada de pago": due,
                            "N° de pagos": 1,
                            "Fecha del primer pago": pay_date,
                            "Fecha en que se completó": pay_date,
                            "Días hasta el primer pago": (pay_date - due).days,
                            "Días de atraso (hasta completar)": (pay_date - due).days,
                            "Comentario": np.nan,
                        }
                    )
                else:
                    rows.append(
                        {
                            "Código de cliente": cli,
                            "Código de unidad (API)": unit,
                            "N° de cuota": cuota_num,
                            "Fecha esperada de pago": due,
                            "N° de pagos": 0,
                            "Fecha del primer pago": "Sin pagos al 1 nov",
                            "Fecha en que se completó": "No completada al 1 nov",
                            "Días hasta el primer pago": "No aplica",
                            "Días de atraso (hasta completar)": "No aplica",
                            "Comentario": np.nan,
                        }
                    )
            else:
                # Cliente 1 tiene una cuota Refinanciada en ISO 39 que NO debe contar como atraso
                if idx == 1 and w == 3:
                    rows.append(
                        {
                            "Código de cliente": cli,
                            "Código de unidad (API)": unit,
                            "N° de cuota": cuota_num,
                            "Fecha esperada de pago": due,
                            "N° de pagos": 0,
                            "Fecha del primer pago": "Sin pagos al 1 nov",
                            "Fecha en que se completó": "No completada al 1 nov",
                            "Días hasta el primer pago": "No aplica",
                            "Días de atraso (hasta completar)": "No aplica",
                            "Comentario": "Refinanciada",
                        }
                    )
                    continue

                delay = 9 if (risky and w >= 2) else 0
                pay_date = due + pd.Timedelta(days=delay)
                if pay_date > pd.Timestamp("2026-11-01"):
                    rows.append(
                        {
                            "Código de cliente": cli,
                            "Código de unidad (API)": unit,
                            "N° de cuota": cuota_num,
                            "Fecha esperada de pago": due,
                            "N° de pagos": 0,
                            "Fecha del primer pago": "Sin pagos al 1 nov",
                            "Fecha en que se completó": "No completada al 1 nov",
                            "Días hasta el primer pago": "No aplica",
                            "Días de atraso (hasta completar)": "No aplica",
                            "Comentario": np.nan,
                        }
                    )
                else:
                    rows.append(
                        {
                            "Código de cliente": cli,
                            "Código de unidad (API)": unit,
                            "N° de cuota": cuota_num,
                            "Fecha esperada de pago": due,
                            "N° de pagos": 2 if risky else 1,
                            "Fecha del primer pago": pay_date,
                            "Fecha en que se completó": pay_date,
                            "Días hasta el primer pago": delay,
                            "Días de atraso (hasta completar)": delay,
                            "Comentario": np.nan,
                        }
                    )

    df = pd.DataFrame(rows)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Cuotas y pagos", index=False)
    return path, clients


def test_pipeline_end_to_end_contract_and_prepaid_shield(tmp_path: Path) -> None:
    excel_path, clients = _make_synthetic_excel(tmp_path / "cuotas.xlsx")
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

    assert res["n_predictions"] == len(clients)
    pred = pd.read_csv(out_csv)
    assert list(pred.columns) == ["codigo_cliente", "fecha_corte", "probabilidad"]
    assert pred["codigo_cliente"].tolist() == clients
    assert pred["probabilidad"].isna().sum() == 0
    assert ((pred["probabilidad"] >= 0.0) & (pred["probabilidad"] <= 1.0)).all()
    # Cliente 0 prepagó ambas cuotas futuras -> probabilidad forzada a 0.0
    assert float(pred.loc[pred["codigo_cliente"] == "CLI10000", "probabilidad"].iloc[0]) == 0.0

    summary = json.loads((serving_dir / "resumen_modelo.json").read_text(encoding="utf-8"))
    assert summary["schema_version"] == "1.2"
    assert summary["clientes_prepagados_forzados_cero"] == 1


def test_no_future_leakage_and_refinanciada_excluded(tmp_path: Path) -> None:
    excel_path, _ = _make_synthetic_excel(tmp_path / "cuotas.xlsx", n_clients=10)
    df_base = load_and_clean_excel(excel_path)
    cutoff = pd.Timestamp("2026-10-04")

    feats_before = build_payment_features(df_base, cutoff_date=cutoff)

    # Mutar todos los pagos realizados DESPUÉS del cutoff: los features en `cutoff` no deben cambiar
    df_mutated = df_base.copy()
    mask_future_pay = df_mutated["fecha_primer_pago"] > cutoff
    df_mutated.loc[mask_future_pay, "num_pagos"] = 99
    df_mutated.loc[mask_future_pay, "dias_atraso"] = 500
    df_mutated.loc[mask_future_pay, "fecha_completo"] = pd.Timestamp("2026-10-31")

    feats_after = build_payment_features(df_mutated, cutoff_date=cutoff)
    pd.testing.assert_frame_equal(feats_before, feats_after)

    # Cliente CLI10001 tuvo cuota Refinanciada en ISO 39 y 0 atraso en las demás -> 0 impagas abiertas
    row_ref = feats_before[feats_before["codigo_cliente"] == "CLI10001"].iloc[0]
    assert row_ref["cuotas_impagas_abiertas"] == 0
    assert row_ref["cuotas_atraso_ge7_hist"] == 0
