"""Ingeniería de características GPS: Bloques B (Pulso), C (Salud) y D (Integridad).

Reglas críticas:
- Todos los timestamps se normalizan a `America/Lima` (UTC-5) antes del corte temporal `<= t`.
- Se excluyen tramos contaminados por eventos `gps_spike` antes de agregar distancias.
- Prohibido usar `.fillna(0)` global: unidades sin señal mantienen `NaN` (`null` en JSON).
- Se cruza contra `ingesta_log` para no confundir errores HTTP (404/409/422) con silencio vehicular.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

LIMA_TZ = "America/Lima"

# 4 bloques comerciales amplios (08:00-19:00 Lima) para Ventana de Baja Operación Vehicular (Seguridad Vial)
COMMERCIAL_BLOCKS: list[tuple[str, str, int, int]] = [
    ("08_11", "08:00-11:00", 8, 11),
    ("11_14", "11:00-14:00", 11, 14),
    ("14_17", "14:00-17:00", 14, 17),
    ("17_19", "17:00-19:00", 17, 19),
]

MANIPULATION_EVENTS = {
    "unplugged",
    "energía externa desconectada",
    "energia externa desconectada",
    "posible manipulacion",
    "posible manipulación",
}
HEALTH_EVENTS = {"bateria baja", "batería baja", "crash detection"}
RISKY_DRIVING_EVENTS = {"overspeed", "frenado brusco"}
TECH_FAIL_EVENTS = {"error de satelite", "error de satélite"}

GPS_FEATURE_COLS = [
    # Bloque B: Pulso Operativo
    "km_diarios_7d",
    "km_diarios_base_30d",
    "variacion_km_pct",
    "horas_activas_7d",
    "ratio_horas_7d_30d",
    "dias_trabajados_7d",
    "ratio_detenido_vs_mov_7d",
    "conteo_night_driving_14d",
    "variacion_franja_horaria_7d",
    # Bloque C: Salud del Activo
    "max_parada_horas_7d",
    "bateria_ext_min_7d",
    "delta_bateria_ext",
    "conteo_eventos_salud_14d",
    "conteo_conduccion_riesgosa_14d",
    "flag_bloqueo_activo_7d",
    # Bloque D: Integridad de Telemetría
    "dias_sin_senal_7d",
    "dias_sin_senal_30d",
    "max_offline_horas_14d",
    "conteo_manipulacion_14d",
    "conteo_falla_tecnica_gps_14d",
]


def _to_lima_series(series: pd.Series) -> pd.Series:
    """Convierte una serie de timestamps a `America/Lima`."""
    dt = pd.to_datetime(series, errors="coerce")
    if dt.dt.tz is None:
        return dt.dt.tz_localize(LIMA_TZ)
    return dt.dt.tz_convert(LIMA_TZ)


def _cutoff_lima_end(cutoff_date: pd.Timestamp) -> pd.Timestamp:
    """Devuelve `YYYY-MM-DD 23:59:59-05:00` en America/Lima."""
    base = pd.Timestamp(cutoff_date)
    if base.tzinfo is not None:
        base = base.tz_convert(LIMA_TZ)
    else:
        base = base.tz_localize(LIMA_TZ)
    return base.normalize() + pd.Timedelta(hours=23, minutes=59, seconds=59)


def _extract_api_error_units(ingesta_log: dict[str, Any] | None) -> set[str]:
    """Identifica unidades que fallaron por HTTP (404, 409, 422, 5xx) en ingesta."""
    error_units: set[str] = set()
    if not ingesta_log:
        return error_units

    unidades = ingesta_log.get("unidades")
    if isinstance(unidades, dict):
        for unit, info in unidades.items():
            if not isinstance(info, dict):
                continue
            status = info.get("status_code")
            if status is not None and int(status) != 200:
                error_units.add(str(unit).strip())
            elif info.get("error"):
                error_units.add(str(unit).strip())
    elif isinstance(unidades, list):
        for info in unidades:
            if not isinstance(info, dict):
                continue
            unit = str(info.get("codigo_unidad", "")).strip()
            status = info.get("status_code")
            if unit and ((status is not None and int(status) != 200) or info.get("error")):
                error_units.add(unit)
    return error_units


def _to_epoch_seconds(series: pd.Series) -> np.ndarray:
    """Convierte una serie tz-aware a segundos epoch (float64), independiente de resolución ns/us."""
    epoch = pd.Timestamp("1970-01-01", tz="UTC")
    return (series.dt.tz_convert("UTC") - epoch).dt.total_seconds().to_numpy(dtype=float)


def _filter_gps_spikes(tramos: pd.DataFrame, eventos: pd.DataFrame) -> pd.DataFrame:
    """Excluye tramos que coincidan con un evento `gps_spike` (misma unidad y ±5 min)."""
    if tramos.empty or eventos.empty:
        return tramos
    spikes = eventos[eventos["_tipo_norm"] == "gps_spike"]
    if spikes.empty:
        return tramos

    keep_mask = np.ones(len(tramos), dtype=bool)
    spikes_by_unit = {
        u: _to_epoch_seconds(g["_ts_lima"])
        for u, g in spikes.groupby("codigo_unidad", sort=False)
    }
    tramos_sec = _to_epoch_seconds(tramos["_ts_lima"])
    tolerance_sec = 300.0

    for pos, (unit, ts_sec) in enumerate(
        zip(tramos["codigo_unidad"].tolist(), tramos_sec)
    ):
        spike_times = spikes_by_unit.get(unit)
        if spike_times is not None and np.any(np.abs(spike_times - ts_sec) <= tolerance_sec):
            keep_mask[pos] = False

    return tramos.iloc[keep_mask].copy()


def _empty_commercial_blocks() -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, _, _, _ in COMMERCIAL_BLOCKS:
        out[f"pct_mov_bloque_{key}"] = np.nan
        out[f"dias_cov_bloque_{key}"] = 0
    return out


def _compute_commercial_blocks(tr_30d: pd.DataFrame) -> dict[str, Any]:
    """Calcula % de movimiento y días de cobertura válida por bloque comercial (08:00-19:00 Lima)."""
    out = _empty_commercial_blocks()
    if tr_30d.empty:
        return out

    mov = tr_30d["duracion_mov_seg"].fillna(0.0)
    det = tr_30d["duracion_detenido_seg"].fillna(0.0)
    total_obs = mov + det
    valid_mask = total_obs > 0

    for key, _, start_h, end_h in COMMERCIAL_BLOCKS:
        blk_mask = valid_mask & (tr_30d["_hora"] >= start_h) & (tr_30d["_hora"] < end_h)
        if not blk_mask.any():
            continue
        sub = tr_30d.loc[blk_mask]
        sub_mov = float(mov.loc[blk_mask].sum())
        sub_tot = float(total_obs.loc[blk_mask].sum())
        out[f"dias_cov_bloque_{key}"] = int(sub["_fecha_dia"].nunique())
        out[f"pct_mov_bloque_{key}"] = round((sub_mov / sub_tot) * 100.0, 2) if sub_tot > 0 else np.nan
    return out


def _empty_gps_row(
    unit: str,
    cutoff_str: str,
    has_api_error: bool,
) -> dict[str, Any]:
    """Fila base sin señal GPS: métricas en NaN (nunca 0 km)."""
    return {
        "codigo_unidad": unit,
        "fecha_corte": cutoff_str,
        "estado_gps": "SIN_SENAL",
        "km_diarios_7d": np.nan,
        "km_diarios_base_30d": np.nan,
        "variacion_km_pct": np.nan,
        "horas_activas_7d": np.nan,
        "ratio_horas_7d_30d": np.nan,
        "dias_trabajados_7d": np.nan,
        "ratio_detenido_vs_mov_7d": np.nan,
        "conteo_night_driving_14d": 0 if not has_api_error else np.nan,
        "variacion_franja_horaria_7d": np.nan,
        "max_parada_horas_7d": np.nan,
        "bateria_ext_min_7d": np.nan,
        "delta_bateria_ext": np.nan,
        "conteo_eventos_salud_14d": 0 if not has_api_error else np.nan,
        "conteo_conduccion_riesgosa_14d": 0 if not has_api_error else np.nan,
        "flag_bloqueo_activo_7d": 0 if not has_api_error else np.nan,
        "dias_sin_senal_7d": np.nan if has_api_error else 7.0,
        "dias_sin_senal_30d": np.nan if has_api_error else 30.0,
        "max_offline_horas_14d": np.nan,
        "conteo_manipulacion_14d": 0 if not has_api_error else np.nan,
        "conteo_falla_tecnica_gps_14d": 0 if not has_api_error else np.nan,
        **_empty_commercial_blocks(),
    }


def build_gps_features(
    tramos_df: pd.DataFrame | None,
    eventos_df: pd.DataFrame | None,
    ingesta_log: dict[str, Any] | None,
    cutoff_date: pd.Timestamp,
    unit_codes: list[str],
    km_minimo_operativo: float = 5.0,
) -> pd.DataFrame:
    """Construye los Bloques B, C y D de telemetría GPS estrictamente hasta `cutoff_date`."""
    cutoff_end = _cutoff_lima_end(cutoff_date)
    cutoff_str = cutoff_end.strftime("%Y-%m-%d")
    win_7d_start = cutoff_end - pd.Timedelta(days=7)
    win_14d_start = cutoff_end - pd.Timedelta(days=14)
    win_30d_start = cutoff_end - pd.Timedelta(days=30)

    error_units = _extract_api_error_units(ingesta_log)

    # Preparar eventos <= cutoff_end
    if eventos_df is not None and not eventos_df.empty:
        ev = eventos_df.copy()
        ev["codigo_unidad"] = ev["codigo_unidad"].astype(str).str.strip()
        ts_col = "timestamp_lima" if "timestamp_lima" in ev.columns else "timestamp_inicio_lima"
        ev["_ts_lima"] = _to_lima_series(ev[ts_col])
        ev = ev[ev["_ts_lima"].notna() & (ev["_ts_lima"] <= cutoff_end)].copy()
        ev["_tipo_norm"] = ev["tipo_evento"].fillna("").astype(str).str.strip().str.lower()
        ev["duration_seconds"] = pd.to_numeric(
            ev.get("duration_seconds", pd.Series(dtype=float)), errors="coerce"
        )
    else:
        ev = pd.DataFrame(columns=["codigo_unidad", "_ts_lima", "_tipo_norm", "duration_seconds"])

    # Preparar tramos <= cutoff_end, deduplicar y filtrar gps_spike
    if tramos_df is not None and not tramos_df.empty:
        tr = tramos_df.copy()
        tr["codigo_unidad"] = tr["codigo_unidad"].astype(str).str.strip()
        tr["_ts_lima"] = _to_lima_series(tr["timestamp_inicio_lima"])
        tr = tr[tr["_ts_lima"].notna() & (tr["_ts_lima"] <= cutoff_end)].copy()
        tr = tr.drop_duplicates(subset=["codigo_unidad", "_ts_lima"]).copy()
        tr = _filter_gps_spikes(tr, ev)
        tr["_fecha_dia"] = tr["_ts_lima"].dt.strftime("%Y-%m-%d")
        tr["_hora"] = tr["_ts_lima"].dt.hour.astype(float)
        tr["distancia_km"] = pd.to_numeric(tr["distancia_km"], errors="coerce")
        tr["duracion_mov_seg"] = pd.to_numeric(tr["duracion_mov_seg"], errors="coerce")
        tr["duracion_detenido_seg"] = pd.to_numeric(tr["duracion_detenido_seg"], errors="coerce")
        if "bateria_ext_min_v" in tr.columns:
            tr["bateria_ext_min_v"] = pd.to_numeric(tr["bateria_ext_min_v"], errors="coerce")
        else:
            tr["bateria_ext_min_v"] = np.nan
        if "potencia_senal_prom_pct" in tr.columns:
            tr["potencia_senal_prom_pct"] = pd.to_numeric(
                tr["potencia_senal_prom_pct"], errors="coerce"
            )
        else:
            tr["potencia_senal_prom_pct"] = np.nan
        if "bloqueo_activo" in tr.columns:
            tr["bloqueo_activo"] = tr["bloqueo_activo"].fillna(False).astype(bool)
        else:
            tr["bloqueo_activo"] = False
        if "status_tramo" in tr.columns:
            status_norm = tr["status_tramo"].fillna("").astype(str).str.strip().str.lower()
            tr["_is_drive"] = (status_norm == "drive") | (tr["duracion_mov_seg"].fillna(0) > 0)
        else:
            tr["_is_drive"] = tr["duracion_mov_seg"].fillna(0) > 0
    else:
        tr = pd.DataFrame(columns=["codigo_unidad", "_ts_lima"])

    tr_by_unit = {u: g for u, g in tr.groupby("codigo_unidad", sort=False)} if not tr.empty else {}
    ev_by_unit = {u: g for u, g in ev.groupby("codigo_unidad", sort=False)} if not ev.empty else {}

    rows: list[dict[str, Any]] = []
    for raw_unit in unit_codes:
        unit = str(raw_unit).strip()
        has_api_error = unit in error_units
        g_tr = tr_by_unit.get(unit)
        g_ev = ev_by_unit.get(unit)

        if g_tr is None or g_tr.empty:
            row = _empty_gps_row(unit, cutoff_str, has_api_error=has_api_error)
            if g_ev is not None and not g_ev.empty:
                ev_14d = g_ev[g_ev["_ts_lima"] > win_14d_start]
                ev_7d = g_ev[g_ev["_ts_lima"] > win_7d_start]
                row["conteo_manipulacion_14d"] = int(
                    ev_14d["_tipo_norm"].isin(MANIPULATION_EVENTS).sum()
                )
                row["conteo_falla_tecnica_gps_14d"] = int(
                    ev_14d["_tipo_norm"].isin(TECH_FAIL_EVENTS).sum()
                )
                row["conteo_eventos_salud_14d"] = int(
                    ev_14d["_tipo_norm"].isin(HEALTH_EVENTS).sum()
                )
                row["conteo_conduccion_riesgosa_14d"] = int(
                    ev_14d["_tipo_norm"].isin(RISKY_DRIVING_EVENTS).sum()
                )
                row["conteo_night_driving_14d"] = int(
                    (ev_14d["_tipo_norm"] == "night_driving").sum()
                )
                off_14d = ev_14d[ev_14d["_tipo_norm"] == "offline_duration"]["duration_seconds"]
                if off_14d.notna().any():
                    row["max_offline_horas_14d"] = float(off_14d.max() / 3600.0)
                stops_7d = ev_7d[ev_7d["_tipo_norm"] == "stop_duration"]["duration_seconds"]
                if stops_7d.notna().any():
                    row["max_parada_horas_7d"] = float(stops_7d.max() / 3600.0)
            rows.append(row)
            continue

        tr_7d = g_tr[g_tr["_ts_lima"] > win_7d_start]
        tr_30d = g_tr[g_tr["_ts_lima"] > win_30d_start]

        dias_activos_7d = int(tr_7d["_fecha_dia"].nunique())
        dias_activos_30d = int(tr_30d["_fecha_dia"].nunique())

        if dias_activos_7d == 0:
            estado_gps = "SIN_SENAL"
        elif dias_activos_7d <= 3:
            estado_gps = "SILENCIO_PARCIAL"
        else:
            estado_gps = "ACTIVO"

        # Bloque B: Pulso Operativo (solo movimiento real / status_tramo == drive)
        drive_7d = tr_7d[tr_7d["_is_drive"]]
        drive_30d = tr_30d[tr_30d["_is_drive"]]

        if not drive_7d.empty:
            daily_km_7d = drive_7d.groupby("_fecha_dia")["distancia_km"].sum(min_count=1)
            km_diarios_7d = float(daily_km_7d.mean()) if daily_km_7d.notna().any() else np.nan
            dias_trabajados_7d = float((daily_km_7d >= km_minimo_operativo).sum())
            mov_seg_7d = float(drive_7d["duracion_mov_seg"].sum(min_count=1))
            horas_activas_7d = mov_seg_7d / 3600.0 if not np.isnan(mov_seg_7d) else np.nan
            det_seg_7d = float(tr_7d["duracion_detenido_seg"].fillna(0.0).sum())
            ratio_det_mov_7d = (
                det_seg_7d / (mov_seg_7d + 1.0) if not np.isnan(mov_seg_7d) else np.nan
            )
            hora_prom_7d = float(drive_7d["_hora"].mean())
        else:
            km_diarios_7d = np.nan
            dias_trabajados_7d = np.nan
            horas_activas_7d = np.nan
            ratio_det_mov_7d = np.nan
            hora_prom_7d = np.nan

        if not drive_30d.empty:
            daily_km_30d = drive_30d.groupby("_fecha_dia")["distancia_km"].sum(min_count=1)
            km_diarios_30d = float(daily_km_30d.mean()) if daily_km_30d.notna().any() else np.nan
            mov_seg_30d = float(drive_30d["duracion_mov_seg"].sum(min_count=1))
            horas_prom_diarias_30d = (
                (mov_seg_30d / 3600.0) / max(1, int(daily_km_30d.count()))
                if not np.isnan(mov_seg_30d)
                else np.nan
            )
            hora_prom_30d = float(drive_30d["_hora"].mean())
        else:
            km_diarios_30d = np.nan
            horas_prom_diarias_30d = np.nan
            hora_prom_30d = np.nan

        if (
            not np.isnan(km_diarios_7d)
            and not np.isnan(km_diarios_30d)
            and km_diarios_30d > 0
        ):
            variacion_km_pct = float(((km_diarios_7d - km_diarios_30d) / km_diarios_30d) * 100.0)
        else:
            variacion_km_pct = np.nan

        if (
            not np.isnan(horas_activas_7d)
            and not np.isnan(horas_prom_diarias_30d)
            and horas_prom_diarias_30d > 0
            and dias_activos_7d > 0
        ):
            ratio_horas_7d_30d = float(
                (horas_activas_7d / dias_activos_7d) / horas_prom_diarias_30d
            )
        else:
            ratio_horas_7d_30d = np.nan

        variacion_franja = (
            float(hora_prom_7d - hora_prom_30d)
            if (not np.isnan(hora_prom_7d) and not np.isnan(hora_prom_30d))
            else np.nan
        )

        # Bloque C: Salud del Activo
        bat_7d = tr_7d["bateria_ext_min_v"]
        bat_30d = tr_30d["bateria_ext_min_v"]
        bateria_ext_min_7d = float(bat_7d.min()) if bat_7d.notna().any() else np.nan
        bat_mean_30d = float(bat_30d.mean()) if bat_30d.notna().any() else np.nan
        delta_bateria_ext = (
            float(bateria_ext_min_7d - bat_mean_30d)
            if (not np.isnan(bateria_ext_min_7d) and not np.isnan(bat_mean_30d))
            else np.nan
        )
        flag_bloqueo_activo_7d: float = (
            float(int(tr_7d["bloqueo_activo"].any())) if not tr_7d.empty else np.nan
        )

        # Eventos en ventanas de 7d y 14d
        if g_ev is not None and not g_ev.empty:
            ev_7d = g_ev[g_ev["_ts_lima"] > win_7d_start]
            ev_14d = g_ev[g_ev["_ts_lima"] > win_14d_start]
            stops_7d = ev_7d[ev_7d["_tipo_norm"] == "stop_duration"]["duration_seconds"]
            max_parada_horas_7d = float(stops_7d.max() / 3600.0) if stops_7d.notna().any() else np.nan
            off_14d = ev_14d[ev_14d["_tipo_norm"] == "offline_duration"]["duration_seconds"]
            max_offline_horas_14d = float(off_14d.max() / 3600.0) if off_14d.notna().any() else np.nan
            conteo_night_14d = int((ev_14d["_tipo_norm"] == "night_driving").sum())
            conteo_salud_14d = int(ev_14d["_tipo_norm"].isin(HEALTH_EVENTS).sum())
            conteo_riesgosa_14d = int(ev_14d["_tipo_norm"].isin(RISKY_DRIVING_EVENTS).sum())
            conteo_manip_14d = int(ev_14d["_tipo_norm"].isin(MANIPULATION_EVENTS).sum())
            conteo_falla_ev_14d = int(ev_14d["_tipo_norm"].isin(TECH_FAIL_EVENTS).sum())
        else:
            max_parada_horas_7d = np.nan
            max_offline_horas_14d = np.nan
            conteo_night_14d = 0
            conteo_salud_14d = 0
            conteo_riesgosa_14d = 0
            conteo_manip_14d = 0
            conteo_falla_ev_14d = 0

        # Caída sostenida de potencia de señal (< 20%) suma como señal técnica si ocurre
        tr_14d = g_tr[g_tr["_ts_lima"] > win_14d_start]
        low_signal_days = int(
            tr_14d.loc[tr_14d["potencia_senal_prom_pct"] < 20.0, "_fecha_dia"].nunique()
        )
        conteo_falla_tecnica_14d = conteo_falla_ev_14d + (1 if low_signal_days >= 3 else 0)

        dias_sin_senal_7d = np.nan if has_api_error else float(max(0, 7 - dias_activos_7d))
        dias_sin_senal_30d = np.nan if has_api_error else float(max(0, 30 - dias_activos_30d))

        rows.append(
            {
                "codigo_unidad": unit,
                "fecha_corte": cutoff_str,
                "estado_gps": estado_gps,
                "km_diarios_7d": km_diarios_7d,
                "km_diarios_base_30d": km_diarios_30d,
                "variacion_km_pct": variacion_km_pct,
                "horas_activas_7d": horas_activas_7d,
                "ratio_horas_7d_30d": ratio_horas_7d_30d,
                "dias_trabajados_7d": dias_trabajados_7d,
                "ratio_detenido_vs_mov_7d": ratio_det_mov_7d,
                "conteo_night_driving_14d": conteo_night_14d,
                "variacion_franja_horaria_7d": variacion_franja,
                "max_parada_horas_7d": max_parada_horas_7d,
                "bateria_ext_min_7d": bateria_ext_min_7d,
                "delta_bateria_ext": delta_bateria_ext,
                "conteo_eventos_salud_14d": conteo_salud_14d,
                "conteo_conduccion_riesgosa_14d": conteo_riesgosa_14d,
                "flag_bloqueo_activo_7d": flag_bloqueo_activo_7d,
                "dias_sin_senal_7d": dias_sin_senal_7d,
                "dias_sin_senal_30d": dias_sin_senal_30d,
                "max_offline_horas_14d": max_offline_horas_14d,
                "conteo_manipulacion_14d": conteo_manip_14d,
                "conteo_falla_tecnica_gps_14d": conteo_falla_tecnica_14d,
                **_compute_commercial_blocks(tr_30d),
            }
        )

    return pd.DataFrame(rows)
