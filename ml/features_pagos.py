"""Ingeniería de características del Bloque A (Pagos y Flujo de Caja — Baseline)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from ml.clean_excel import snapshot_as_of


DIAS_SEMANA_ES = [
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
]


def _modal_weekday_es(dates: pd.Series) -> str | None:
    """Devuelve el nombre en español del día de la semana más frecuente (desempate determinista)."""
    valid = pd.to_datetime(dates, errors="coerce").dropna()
    if valid.empty:
        return None
    counts = valid.dt.dayofweek.value_counts()
    max_cnt = int(counts.max())
    winner_idx = min(int(dow) for dow, cnt in counts.items() if int(cnt) == max_cnt)
    return DIAS_SEMANA_ES[winner_idx]


def _linear_slope(values: np.ndarray) -> float:
    """Pendiente lineal simple sobre una serie ordenada de valores no nulos."""
    valid = values[~np.isnan(values)]
    n = len(valid)
    if n < 2:
        return np.nan
    x = np.arange(n, dtype=float)
    x_mean = x.mean()
    denom = np.sum((x - x_mean) ** 2)
    if denom == 0:
        return 0.0
    return float(np.sum((x - x_mean) * (valid - valid.mean())) / denom)


def _puntual_streak(delays: np.ndarray) -> int:
    """Semanas consecutivas más recientes con atraso <= 0."""
    streak = 0
    for val in delays[::-1]:
        if np.isnan(val) or val > 0:
            break
        streak += 1
    return streak


def build_payment_features(
    df_clean: pd.DataFrame,
    cutoff_date: pd.Timestamp,
    target_clients: list[str] | None = None,
) -> pd.DataFrame:
    """Calcula las características del Bloque A por cliente paradas estrictamente en `cutoff_date`."""
    cutoff = pd.Timestamp(cutoff_date).normalize()
    snap = snapshot_as_of(df_clean, cutoff)

    # Cuotas pasadas/vencidas hasta `cutoff`
    hist_all = snap[snap["fecha_esperada"] <= cutoff]
    hist_valid = hist_all[~hist_all["is_refinanciada"]]
    # Ventana futura de 14 días (t+1 y t+2)
    future_14d = snap[
        (snap["fecha_esperada"] > cutoff)
        & (snap["fecha_esperada"] <= cutoff + pd.Timedelta(days=14))
    ]

    if target_clients is None:
        clients = sorted(future_14d["codigo_cliente"].unique().tolist())
    else:
        clients = list(target_clients)

    # Mapa cliente -> unidad
    unit_map = (
        df_clean.drop_duplicates("codigo_cliente")
        .set_index("codigo_cliente")["codigo_unidad"]
        .to_dict()
    )

    hist_valid_by_cli = {k: g for k, g in hist_valid.groupby("codigo_cliente", sort=False)}
    future_by_cli = {k: g for k, g in future_14d.groupby("codigo_cliente", sort=False)}

    rows: list[dict] = []
    win_30d_start = cutoff - pd.Timedelta(days=28)

    for cli in clients:
        g = hist_valid_by_cli.get(cli)
        gf = future_by_cli.get(cli)

        if g is None or g.empty:
            antiguedad = np.nan
            ratio_frag_30d = np.nan
            pagos_parciales_ultima = np.nan
            cuotas_fracc_30d = 0
            flag_fracc_curso = 0
            atraso_ultima = np.nan
            atraso_prom_4s = np.nan
            atraso_max_4s = np.nan
            atraso_std_hist = np.nan
            tendencia_atraso_4s = np.nan
            racha_puntual = 0
            cuotas_impagas_abiertas = 0
            cuotas_atraso_ge7_hist = 0
            ratio_atraso_ge7_hist = np.nan
            dias_primer_pago_ult = np.nan
            num_cuotas_hist = 0
            cuotas_pagadas = 0
            acuerdos_completados = 0
            dia_habitual_pago = _modal_weekday_es(gf["fecha_esperada"]) if (gf is not None and not gf.empty) else "Miércoles"
        else:
            g = g.sort_values("fecha_esperada")
            num_cuotas_hist = len(g)
            antiguedad = float(g["num_cuota"].iloc[-1])
            cuotas_pagadas = int(g["pagada_al_corte"].sum())
            acuerdos_completados = int((g["is_fraccionada_completada"] & g["pagada_al_corte"]).sum())

            completed_dates = g.loc[g["pagada_al_corte"], "fecha_completo"]
            if len(completed_dates.dropna()) >= 2:
                dia_habitual_pago = _modal_weekday_es(completed_dates) or "Miércoles"
            else:
                dia_habitual_pago = (
                    _modal_weekday_es(g["fecha_esperada"])
                    or (_modal_weekday_es(gf["fecha_esperada"]) if (gf is not None and not gf.empty) else None)
                    or "Miércoles"
                )

            g_30d = g[g["fecha_esperada"] > win_30d_start]
            if len(g_30d) > 0:
                ratio_frag_30d = float((g_30d["num_pagos_al_corte"] > 1).mean())
                cuotas_fracc_30d = int(g_30d["fraccionada_al_corte"].sum())
            else:
                ratio_frag_30d = np.nan
                cuotas_fracc_30d = 0

            pagos_parciales_ultima = float(g["num_pagos_al_corte"].iloc[-1])
            flag_fracc_curso = int(g["fraccionada_activa_al_corte"].any())

            delays = g["dias_atraso_al_corte"].to_numpy(dtype=float)
            delays_4s = delays[-4:]
            atraso_ultima = float(delays[-1]) if not np.isnan(delays[-1]) else np.nan
            atraso_prom_4s = float(np.nanmean(delays_4s)) if np.any(~np.isnan(delays_4s)) else np.nan
            atraso_max_4s = float(np.nanmax(delays_4s)) if np.any(~np.isnan(delays_4s)) else np.nan
            atraso_std_hist = float(np.nanstd(delays)) if np.sum(~np.isnan(delays)) >= 2 else np.nan
            tendencia_atraso_4s = _linear_slope(delays_4s)
            racha_puntual = _puntual_streak(delays)

            cuotas_impagas_abiertas = int((~g["pagada_al_corte"]).sum())
            cuotas_atraso_ge7_hist = int((delays >= 7).sum())
            ratio_atraso_ge7_hist = float(np.mean(delays >= 7))
            dpp = g["dias_primer_pago_al_corte"].iloc[-1]
            dias_primer_pago_ult = float(dpp) if pd.notna(dpp) else np.nan

        # Tramo de antigüedad (ordinal: 0 = 1-12, 1 = 13-52, 2 = 53+)
        if np.isnan(antiguedad):
            tramo_antiguedad_code = -1
        elif antiguedad <= 12:
            tramo_antiguedad_code = 0
        elif antiguedad <= 52:
            tramo_antiguedad_code = 1
        else:
            tramo_antiguedad_code = 2

        # Cuotas futuras (t+1, t+2) prepagadas antes de `cutoff`
        if gf is None or gf.empty:
            cuotas_futuras_total = 0
            cuotas_futuras_prepagadas = 0
            cuotas_futuras_con_pago = 0
            flag_todas_prepagadas = 0
            flag_alguna_prepagada = 0
        else:
            cuotas_futuras_total = len(gf)
            cuotas_futuras_prepagadas = int(gf["pagada_al_corte"].sum())
            cuotas_futuras_con_pago = int(gf["tiene_pago_al_corte"].sum())
            flag_todas_prepagadas = int(
                cuotas_futuras_total > 0 and cuotas_futuras_prepagadas == cuotas_futuras_total
            )
            flag_alguna_prepagada = int(cuotas_futuras_prepagadas > 0)

        rows.append(
            {
                "codigo_cliente": cli,
                "codigo_unidad": unit_map.get(cli, ""),
                "fecha_corte": cutoff.strftime("%Y-%m-%d"),
                "antiguedad_cuota": antiguedad,
                "tramo_antiguedad_code": tramo_antiguedad_code,
                "num_cuotas_hist": num_cuotas_hist,
                "ratio_pagos_fragmentados_30d": ratio_frag_30d,
                "pagos_parciales_ultima_cuota": pagos_parciales_ultima,
                "cuotas_fraccionadas_30d": cuotas_fracc_30d,
                "flag_fraccionada_en_curso": flag_fracc_curso,
                "atraso_ultima_cuota_dias": atraso_ultima,
                "atraso_prom_4s_dias": atraso_prom_4s,
                "atraso_max_4s_dias": atraso_max_4s,
                "atraso_std_hist_dias": atraso_std_hist,
                "tendencia_atraso_4s": tendencia_atraso_4s,
                "racha_puntual_semanas": racha_puntual,
                "cuotas_impagas_abiertas": cuotas_impagas_abiertas,
                "cuotas_atraso_ge7_hist": cuotas_atraso_ge7_hist,
                "ratio_atraso_ge7_hist": ratio_atraso_ge7_hist,
                "dias_primer_pago_ultima_cuota": dias_primer_pago_ult,
                "cuotas_futuras_prepagadas": cuotas_futuras_prepagadas,
                "cuotas_futuras_con_pago": cuotas_futuras_con_pago,
                "flag_cuota_prepagada": flag_alguna_prepagada,
                "flag_todas_prepagadas": flag_todas_prepagadas,
                "cuotas_pagadas": cuotas_pagadas,
                "acuerdos_completados": acuerdos_completados,
                "dia_habitual_pago": dia_habitual_pago,
            }
        )

    return pd.DataFrame(rows)


def compute_target(
    df_clean: pd.DataFrame,
    cutoff_date: pd.Timestamp,
    data_horizon_date: pd.Timestamp = pd.Timestamp("2026-11-01"),
) -> pd.Series:
    """Calcula y_{i,t} = 1 si alguna cuota no refinanciada en (t, t+14d] alcanza atraso >= 7 días.

    Incluye cuotas completadas con dias_atraso >= 7 y cuotas no completadas cuya fecha esperada + 7d
    ya superó `data_horizon_date`.
    """
    cutoff = pd.Timestamp(cutoff_date).normalize()
    horizon = pd.Timestamp(data_horizon_date).normalize()

    win = df_clean[
        (df_clean["fecha_esperada"] > cutoff)
        & (df_clean["fecha_esperada"] <= cutoff + pd.Timedelta(days=14))
        & (~df_clean["is_refinanciada"])
    ].copy()

    completed_ge7 = win["dias_atraso"].notna() & (win["dias_atraso"] >= 7)
    uncompleted_ge7 = win["dias_atraso"].isna() & (
        win["fecha_esperada"] + pd.Timedelta(days=7) <= horizon
    )
    win["hit_ge7"] = (completed_ge7 | uncompleted_ge7).astype(int)

    return win.groupby("codigo_cliente")["hit_ge7"].max()
