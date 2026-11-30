"""Carga y validación tipada de `config/reglas_cobranza.json`."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, Field

DEFAULT_RULES_PATH = Path(__file__).resolve().parent.parent / "config" / "reglas_cobranza.json"


class UmbralesCobranza(BaseModel):
    top_riesgo_frac: float = Field(default=0.20, gt=0.0, le=1.0)
    riesgo_alto_prob: float = Field(default=0.65, ge=0.0, le=1.0)
    riesgo_medio_prob: float = Field(default=0.35, ge=0.0, le=1.0)
    km_minimo_operativo_diario: float = Field(default=5.0, ge=0.0)
    caida_km_alerta_pct: float = Field(default=-30.0)
    parada_larga_horas: float = Field(default=48.0, ge=0.0)
    bateria_baja_volt: float = Field(default=11.8, ge=0.0)
    offline_tecnico_horas: float = Field(default=24.0, ge=0.0)
    factor_recuperacion_meta_rescate: float = Field(default=0.85, gt=0.0, le=1.5)
    max_atraso_al_dia_dias: float = Field(default=0.0)


class ReglasCobranza(BaseModel):
    schema_version: str = Field(default="1.2")
    umbrales: UmbralesCobranza = Field(default_factory=UmbralesCobranza)
    guiones_whatsapp: dict[str, str]
    opciones_rescate: list[str]
    plantillas_shap: dict[str, str] = Field(default_factory=dict)


def load_rules(path: str | Path | None = None) -> ReglasCobranza:
    """Lee y valida el archivo de reglas de cobranza (JSON)."""
    rules_path = Path(path) if path is not None else DEFAULT_RULES_PATH
    raw = json.loads(rules_path.read_text(encoding="utf-8"))
    return ReglasCobranza.model_validate(raw)
