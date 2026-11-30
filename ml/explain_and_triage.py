"""Explicabilidad SHAP, lógica de 3 Carriles, Escudo Anti-Fricción y Meta de Rescate."""
from __future__ import annotations

import math
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd
import shap

from ml.config_loader import ReglasCobranza
from ml.features_gps import COMMERCIAL_BLOCKS

GPS_METRIC_COLS = [
    "km_diarios_7d",
    "km_diarios_base_30d",
    "variacion_km_pct",
    "horas_activas_7d",
    "ratio_horas_7d_30d",
    "dias_trabajados_7d",
    "max_parada_horas_7d",
    "bateria_ext_min_7d",
    "dias_sin_senal_7d",
    "max_offline_horas_14d",
]


def _clean_number(val: Any, digits: int = 4) -> float | None:
    """Convierte NaN/None a None (JSON null) y redondea valores finitos."""
    if val is None or pd.isna(val):
        return None
    fval = float(val)
    if not math.isfinite(fval):
        return None
    return round(fval, digits)


def _safe_int(val: Any, default: int = 0) -> int:
    """Convierte valores numéricos opcionales a int sin fallar ante NaN/None."""
    if val is None or pd.isna(val):
        return default
    return int(val)


def _compute_shap_matrix(
    model: lgb.LGBMClassifier,
    X: pd.DataFrame,
) -> np.ndarray:
    """Devuelve matriz (n_samples, n_features) de valores SHAP para la clase positiva."""
    explainer = shap.TreeExplainer(model)
    raw = explainer.shap_values(X)
    if isinstance(raw, list):
        arr = np.asarray(raw[1], dtype=float)
    else:
        arr = np.asarray(raw, dtype=float)
        if arr.ndim == 3:
            arr = arr[:, :, 1]
    return arr


def _extract_top_shap_factors(
    shap_row: np.ndarray,
    feature_row: pd.Series,
    feature_cols: list[str],
    plantillas: dict[str, str],
    top_n: int = 3,
) -> list[dict[str, Any]]:
    """Extrae los Top `top_n` factores ordenados por impacto absoluto SHAP."""
    order = np.argsort(-np.abs(shap_row), kind="mergesort")[:top_n]
    factors: list[dict[str, Any]] = []
    for idx in order:
        col = feature_cols[int(idx)]
        impact = float(shap_row[int(idx)])
        factors.append(
            {
                "factor": col,
                "descripcion": plantillas.get(col, col.replace("_", " ").capitalize()),
                "valor": _clean_number(feature_row.get(col), digits=3),
                "impacto_shap": round(impact, 4),
                "direccion": "aumenta_riesgo" if impact >= 0 else "reduce_riesgo",
            }
        )
    return factors


def _is_al_dia_en_pagos(row: pd.Series, max_atraso_al_dia: float) -> bool:
    """Determina si el contrato llega al corte sin atrasos ni cuotas abiertas."""
    impagas = _safe_int(row.get("cuotas_impagas_abiertas"))
    atraso_ult = row.get("atraso_ultima_cuota_dias")
    atraso_ok = pd.isna(atraso_ult) or float(atraso_ult) <= max_atraso_al_dia
    return impagas == 0 and atraso_ok


def _is_silencio_gps_tecnico(row: pd.Series, rules: ReglasCobranza) -> bool:
    """Contrato al día con falla técnica/offline sostenido sin señales de manipulación."""
    if not _is_al_dia_en_pagos(row, rules.umbrales.max_atraso_al_dia_dias):
        return False
    manip = _safe_int(row.get("conteo_manipulacion_14d"))
    if manip > 0:
        return False
    falla_tec = _safe_int(row.get("conteo_falla_tecnica_gps_14d"))
    max_offline = row.get("max_offline_horas_14d")
    offline_alto = (
        pd.notna(max_offline)
        and float(max_offline) >= rules.umbrales.offline_tecnico_horas
    )
    return falla_tec > 0 or offline_alto


def _assign_carril(row: pd.Series, rules: ReglasCobranza) -> str:
    """Prioridad de carriles: TELEMETRIA_RIESGO > SALUD_ACTIVO > ESTRES_FLUJO."""
    u = rules.umbrales
    manip = _safe_int(row.get("conteo_manipulacion_14d"))
    max_offline = row.get("max_offline_horas_14d")
    offline_riesgo = pd.notna(max_offline) and float(max_offline) >= u.offline_tecnico_horas
    if manip > 0 or offline_riesgo:
        return "TELEMETRIA_RIESGO"

    estado_gps = str(row.get("estado_gps", "SIN_SENAL"))
    if estado_gps != "SIN_SENAL":
        max_parada = row.get("max_parada_horas_7d")
        bat_min = row.get("bateria_ext_min_7d")
        var_km = row.get("variacion_km_pct")
        eventos_salud = _safe_int(row.get("conteo_eventos_salud_14d"))
        bloqueo = _safe_int(row.get("flag_bloqueo_activo_7d"))

        parada_larga = pd.notna(max_parada) and float(max_parada) >= u.parada_larga_horas
        bat_baja = pd.notna(bat_min) and float(bat_min) <= u.bateria_baja_volt
        caida_subita = pd.notna(var_km) and float(var_km) <= u.caida_km_alerta_pct
        if parada_larga or bat_baja or caida_subita or eventos_salud > 0 or bloqueo == 1:
            return "SALUD_ACTIVO"

    return "ESTRES_FLUJO"


def _risk_level(prob: float, rules: ReglasCobranza) -> str:
    if prob >= rules.umbrales.riesgo_alto_prob:
        return "alto"
    if prob >= rules.umbrales.riesgo_medio_prob:
        return "medio"
    return "bajo"


def _build_gps_metrics_payload(row: pd.Series, estado_gps: str) -> dict[str, float | None]:
    """Serializa métricas GPS respetando null estricto cuando estado_gps == SIN_SENAL."""
    if estado_gps == "SIN_SENAL":
        return {col: None for col in GPS_METRIC_COLS}
    return {col: _clean_number(row.get(col), digits=3) for col in GPS_METRIC_COLS}


def _build_meta_rescate(row: pd.Series, estado_gps: str, rules: ReglasCobranza) -> dict[str, Any]:
    """Calcula km_objetivo_diario hacia la línea base de 30d y adjunta opciones de rescate."""
    km_objetivo: float | None = None
    if estado_gps != "SIN_SENAL":
        base_30d = row.get("km_diarios_base_30d")
        if pd.notna(base_30d) and float(base_30d) > 0:
            km_objetivo = round(
                float(base_30d) * rules.umbrales.factor_recuperacion_meta_rescate,
                2,
            )
    return {
        "km_objetivo_diario": km_objetivo,
        "opciones_rescate": list(rules.opciones_rescate),
    }


def _build_contacto_optimo(
    row: pd.Series,
    estado_gps: str,
    rules: ReglasCobranza,
) -> dict[str, Any]:
    """Construye la Ventana de Baja Operación Vehicular (Seguridad Vial) + Día Habitual de Pago."""
    dia_habitual = str(row.get("dia_habitual_pago") or "Miércoles")
    if estado_gps == "SIN_SENAL":
        return {
            "franja_horaria": "SIN_VENTANA_CONFIABLE",
            "canal_sugerido": "WHATSAPP_CORTO_1_DIGITO",
            "pct_tiempo_en_movimiento_franja": None,
            "dia_habitual_pago": dia_habitual,
            "confianza_ventana": "SIN_GPS",
        }

    u = rules.umbrales
    candidates: list[tuple[float, int, str, int]] = []
    for order_idx, (key, label, _, _) in enumerate(COMMERCIAL_BLOCKS):
        cov_days = _safe_int(row.get(f"dias_cov_bloque_{key}"), default=0)
        pct_mov = row.get(f"pct_mov_bloque_{key}")
        if cov_days >= u.min_dias_cobertura_ventana and pd.notna(pct_mov):
            candidates.append((float(pct_mov), order_idx, label, cov_days))

    if not candidates:
        return {
            "franja_horaria": "SIN_VENTANA_CONFIABLE",
            "canal_sugerido": "WHATSAPP_CORTO_1_DIGITO",
            "pct_tiempo_en_movimiento_franja": None,
            "dia_habitual_pago": dia_habitual,
            "confianza_ventana": "BAJA",
        }

    best_pct, _, best_label, best_cov = min(candidates, key=lambda x: (x[0], x[1]))
    canal = (
        "LLAMADA_PREVENTIVA"
        if best_pct < u.umbral_movimiento_llamada_pct
        else "WHATSAPP_CORTO_1_DIGITO"
    )
    confianza = "ALTA" if best_cov >= u.dias_cobertura_alta_ventana else "MEDIA"
    return {
        "franja_horaria": best_label,
        "canal_sugerido": canal,
        "pct_tiempo_en_movimiento_franja": round(best_pct, 2),
        "dia_habitual_pago": dia_habitual,
        "confianza_ventana": confianza,
    }


def _build_resiliencia(row: pd.Series, rules: ReglasCobranza) -> dict[str, Any]:
    """Clasifica el contrato según patrimonio invertido y cumplimiento de acuerdos previos."""
    antiguedad = row.get("antiguedad_cuota")
    if pd.isna(antiguedad) or float(antiguedad) <= 12:
        segmento = "NUEVO_1_12"
    elif float(antiguedad) <= 52:
        segmento = "CONSOLIDADO_13_52"
    else:
        segmento = "VETERANO_53_PLUS"

    oferta = rules.ofertas_resiliencia.get(
        segmento,
        "Reprogramación preventiva + Meta de Rescate",
    )
    return {
        "segmento_antiguedad": segmento,
        "cuotas_pagadas": _safe_int(row.get("cuotas_pagadas"), default=0),
        "acuerdos_completados": _safe_int(row.get("acuerdos_completados"), default=0),
        "oferta_sugerida": oferta,
    }


def build_triage_and_explanations(
    score_df: pd.DataFrame,
    model: lgb.LGBMClassifier,
    feature_cols: list[str],
    rules: ReglasCobranza,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, int]]:
    """Genera alertas priorizadas, contratos protegidos (Escudo) y conteo por carriles."""
    df = score_df.reset_index(drop=True).copy()
    shap_matrix = _compute_shap_matrix(model, df[feature_cols])

    # Umbral de Top X% sobre la cartera evaluada para detectar alertas invisibles GPS
    n_total = len(df)
    top_k = max(1, math.ceil(n_total * rules.umbrales.top_riesgo_frac))
    sorted_idx = np.argsort(-df["probabilidad"].to_numpy(dtype=float), kind="mergesort")
    top_risk_indices = set(int(i) for i in sorted_idx[:top_k])

    alertas: list[dict[str, Any]] = []
    protegidos: list[dict[str, Any]] = []
    distribucion_carriles: dict[str, int] = {
        "TELEMETRIA_RIESGO": 0,
        "SALUD_ACTIVO": 0,
        "ESTRES_FLUJO": 0,
    }

    for idx, row in df.iterrows():
        i = int(idx)
        cli = str(row["codigo_cliente"])
        unidad = str(row.get("codigo_unidad", ""))
        prob = round(float(row["probabilidad"]), 6)
        estado_gps = str(row.get("estado_gps", "SIN_SENAL"))
        prepagado = _safe_int(row.get("flag_todas_prepagadas")) == 1

        if prepagado:
            protegidos.append(
                {
                    "codigo_cliente": cli,
                    "codigo_unidad": unidad,
                    "motivo_proteccion": "PREPAGADO",
                    "probabilidad_atraso": 0.0,
                    "estado_gps": estado_gps,
                    "accion_recomendada": "No contactar por cobranza: cuotas futuras ya prepagadas.",
                }
            )
            continue

        if _is_silencio_gps_tecnico(row, rules):
            protegidos.append(
                {
                    "codigo_cliente": cli,
                    "codigo_unidad": unidad,
                    "motivo_proteccion": "SILENCIO_GPS_TECNICO",
                    "probabilidad_atraso": prob,
                    "estado_gps": estado_gps,
                    "accion_recomendada": "Derivar a soporte técnico GPS; no gestionar como mora.",
                }
            )
            continue

        carril = _assign_carril(row, rules)
        distribucion_carriles[carril] = distribucion_carriles.get(carril, 0) + 1
        top_shap = _extract_top_shap_factors(
            shap_row=shap_matrix[i],
            feature_row=row,
            feature_cols=feature_cols,
            plantillas=rules.plantillas_shap,
            top_n=3,
        )
        al_dia = _is_al_dia_en_pagos(row, rules.umbrales.max_atraso_al_dia_dias)
        alerta_invisible = (i in top_risk_indices) and al_dia and (estado_gps != "SIN_SENAL")
        contacto_optimo = _build_contacto_optimo(row, estado_gps, rules)
        resiliencia = _build_resiliencia(row, rules)
        if contacto_optimo["canal_sugerido"] == "WHATSAPP_CORTO_1_DIGITO":
            guion_tpl = rules.guion_whatsapp_corto_1_digito
        else:
            guion_tpl = rules.guiones_whatsapp.get(carril, rules.guiones_whatsapp["ESTRES_FLUJO"])
        guion = guion_tpl.format(codigo_unidad=unidad or cli, codigo_cliente=cli)

        alertas.append(
            {
                "codigo_cliente": cli,
                "codigo_unidad": unidad,
                "probabilidad_atraso": prob,
                "nivel_riesgo": _risk_level(prob, rules),
                "carril": carril,
                "estado_gps": estado_gps,
                "alerta_invisible_gps": bool(alerta_invisible),
                "top_factores_shap": top_shap,
                "metricas_gps": _build_gps_metrics_payload(row, estado_gps),
                "meta_rescate": _build_meta_rescate(row, estado_gps, rules),
                "contacto_optimo": contacto_optimo,
                "resiliencia": resiliencia,
                "guion_whatsapp": guion,
            }
        )

    alertas.sort(key=lambda item: (-item["probabilidad_atraso"], item["codigo_cliente"]))
    protegidos.sort(key=lambda item: (item["motivo_proteccion"], item["codigo_cliente"]))
    return alertas, protegidos, distribucion_carriles
