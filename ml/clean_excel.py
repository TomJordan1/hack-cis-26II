"""Limpieza y normalización del Excel de cuotas y pagos con control estricto anti-leakage."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd


COLUMN_MAP = {
    "Código de cliente": "codigo_cliente",
    "Código de unidad (API)": "codigo_unidad",
    "N° de cuota": "num_cuota",
    "Fecha esperada de pago": "fecha_esperada",
    "N° de pagos": "num_pagos",
    "Fecha del primer pago": "fecha_primer_pago",
    "Fecha en que se completó": "fecha_completo",
    "Días hasta el primer pago": "dias_primer_pago",
    "Días de atraso (hasta completar)": "dias_atraso",
    "Comentario": "comentario",
}


def load_and_clean_excel(excel_path: str | Path) -> pd.DataFrame:
    """Carga la hoja 'Cuotas y pagos' y normaliza tipos, fechas y flags de negocio."""
    df = pd.read_excel(excel_path, sheet_name="Cuotas y pagos")
    df = df.rename(columns=COLUMN_MAP).copy()

    df["codigo_cliente"] = df["codigo_cliente"].astype(str).str.strip()
    df["codigo_unidad"] = df["codigo_unidad"].astype(str).str.strip()
    df["num_cuota"] = pd.to_numeric(df["num_cuota"], errors="raise").astype(int)
    df["num_pagos"] = pd.to_numeric(df["num_pagos"], errors="raise").astype(int)

    df["fecha_esperada"] = pd.to_datetime(df["fecha_esperada"], errors="raise")
    df["fecha_primer_pago"] = pd.to_datetime(df["fecha_primer_pago"], errors="coerce")
    df["fecha_completo"] = pd.to_datetime(df["fecha_completo"], errors="coerce")

    df["dias_primer_pago"] = pd.to_numeric(df["dias_primer_pago"], errors="coerce")
    df["dias_atraso"] = pd.to_numeric(df["dias_atraso"], errors="coerce")

    comentario = df["comentario"].fillna("").astype(str).str.strip()
    df["comentario"] = comentario
    df["is_refinanciada"] = comentario == "Refinanciada"
    df["is_fraccionada_completada"] = comentario == "Fraccionada (acuerdo de pago), completada"
    df["is_fraccionada_en_curso"] = comentario == "Fraccionada (acuerdo de pago), en curso al 1 nov"
    df["is_fraccionada"] = df["is_fraccionada_completada"] | df["is_fraccionada_en_curso"]

    df = df.sort_values(["codigo_cliente", "fecha_esperada", "num_cuota"]).reset_index(drop=True)
    return df


def snapshot_as_of(df: pd.DataFrame, cutoff_date: pd.Timestamp) -> pd.DataFrame:
    """Reconstruye el estado exacto de cada cuota visible en `cutoff_date` (cero leakage).

    Todo pago cuya fecha sea posterior a `cutoff_date` se oculta por completo.
    """
    cutoff = pd.Timestamp(cutoff_date).normalize()
    snap = df.copy()

    # ¿El primer pago ocurrió <= cutoff?
    has_first_pay = snap["fecha_primer_pago"].notna() & (snap["fecha_primer_pago"] <= cutoff)
    # ¿Se completó la cuota <= cutoff?
    is_completed = snap["fecha_completo"].notna() & (snap["fecha_completo"] <= cutoff)

    snap["pagada_al_corte"] = is_completed
    snap["tiene_pago_al_corte"] = has_first_pay
    snap["num_pagos_al_corte"] = np.where(
        is_completed,
        snap["num_pagos"],
        np.where(has_first_pay, 1, 0),
    )

    # Días de atraso observables en `cutoff`:
    # - Si se completó <= cutoff: (fecha_completo - fecha_esperada).days
    # - Si venció <= cutoff y no se completó (y no es Refinanciada): (cutoff - fecha_esperada).days
    # - Si aún no vence o es Refinanciada: NaN
    atraso_comp = (snap["fecha_completo"] - snap["fecha_esperada"]).dt.days
    atraso_abierto = (cutoff - snap["fecha_esperada"]).dt.days

    snap["dias_atraso_al_corte"] = np.where(
        snap["is_refinanciada"],
        np.nan,
        np.where(
            is_completed,
            atraso_comp,
            np.where(snap["fecha_esperada"] <= cutoff, atraso_abierto, np.nan),
        ),
    )

    snap["dias_primer_pago_al_corte"] = np.where(
        has_first_pay,
        (snap["fecha_primer_pago"] - snap["fecha_esperada"]).dt.days,
        np.nan,
    )

    # Acuerdo fraccionado activo visible en `cutoff`:
    # Si la cuota es fraccionada, tiene pago parcial <= cutoff y aún no se completa al cutoff.
    snap["fraccionada_activa_al_corte"] = (
        snap["is_fraccionada"] & has_first_pay & (~is_completed)
    )
    snap["fraccionada_al_corte"] = snap["is_fraccionada"] & has_first_pay

    return snap
