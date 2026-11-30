# Resultados de Entrenamiento del Modelo y Cumplimiento de Requisitos — Rol 2 (Data & ML)

**Fecha de corte:** `2026-11-01`  
**Modo ejecutado sobre datos reales:** `BASELINE_SOLO_PAGOS` (código `PAGOS_Y_GPS` implementado y verificado con pruebas sintéticas, pendiente de parquets reales de Rol 1)  
**Rama / Commit:** `data/ml` (`ade4d37`)  
**Privacidad (Ley N.° 29733):** Este documento contiene únicamente métricas agregadas; no incluye identificadores de clientes, placas ni datos personales.

---

## 1. Resultados del Entrenamiento (Validación Temporal *Rolling-Origin*)

| Métrica | Baseline (Solo Pagos) | Pagos + GPS |
| :--- | :---: | :---: |
| **Recall@20% (Métrica primaria)** | **0.5904 (59.04%)** | *Pendiente parquets Rol 1* |
| **ROC-AUC** | **0.8737** | *Pendiente parquets Rol 1* |
| **Uplift GPS (p.p.)** | — | *Pendiente parquets Rol 1* |
| **Tiempo total de pipeline (`run_pipeline.py`)** | **9.08 s** (`< 60 s`) | *Probado sintético (`< 12 s`)* |

### Detalle por Fold (*Rolling-Origin* con ventanas maduras al `2026-11-01`)

| Corte de validación | Filas Train | Filas Val | Positivos Val ($\ge 7\text{d}$) | Tasa Positivos | Recall@20% | ROC-AUC |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `2026-09-27` (ISO 39) | 498 | 498 | 141 | 28.31% | **0.5745** | 0.8560 |
| `2026-10-04` (ISO 40) | 996 | 498 | 142 | 28.51% | **0.5845** | 0.8770 |
| `2026-10-11` (ISO 41) | 1,494 | 498 | 147 | 29.52% | **0.6122** | 0.8881 |
| **Promedio** | — | — | — | **28.78%** | **0.5904** | **0.8737** |

### Partición de Salidas Generadas (`schema_version: "1.2"`)

* **Predicciones CSV (`outputs/evaluacion_predicciones.csv`):** `492` filas alineadas exactamente a `plantilla_predicciones.csv`, `0` nulos, `0` duplicados, probabilidades en `[0, 1]`.
* **Alertas activas (`data/serving/alertas_cobranza.json`):** `490` contratos (100% en `ESTRES_FLUJO` en modo Solo Pagos), con Top 3 factores SHAP legibles, guión de WhatsApp y métricas GPS estrictamente en `null` (`SIN_SENAL`).
* **Escudo Anti-Fricción (`data/serving/contratos_protegidos.json`):** `2` contratos `PREPAGADO` con probabilidad forzada a `0.0` (`0` `SILENCIO_GPS_TECNICO` sin telemetría).
* **Auditoría automatizada (`ml/validate_outputs.py`):** `ok: true`.
* **Suite de pruebas (`pytest -q`):** `9 passed`.

### Top 10 Variables Más Importantes (Baseline Solo Pagos)

| # | Feature | Importancia (splits LightGBM) |
| :---: | :--- | :---: |
| 1 | `antiguedad_cuota` | 300 |
| 2 | `atraso_std_hist_dias` | 277 |
| 3 | `atraso_prom_4s_dias` | 195 |
| 4 | `tendencia_atraso_4s` | 181 |
| 5 | `dias_primer_pago_ultima_cuota` | 106 |
| 6 | `atraso_ultima_cuota_dias` | 87 |
| 7 | `atraso_max_4s_dias` | 71 |
| 8 | `ratio_atraso_ge7_hist` | 61 |
| 9 | `cuotas_fraccionadas_30d` | 49 |
| 10 | `num_cuotas_hist` | 37 |

---

## 2. Evaluación de Cumplimiento frente a Requisitos (`specdata.md`)

| Requisito (`specdata.md`) | Estado | Evidencia / Observación |
| :--- | :---: | :--- |
| Ejecución 100% local en CPU `< 60 s` | **Cumple** | `9.08 s` end-to-end incluyendo SHAP y auditoría. |
| Privacidad Ley 29733 (`.gitignore` en `data/`, `outputs/`, Excel) | **Cumple** | Verificado en `git status` y `/code-review` (0 violaciones). |
| Limpieza Excel (`Refinanciada` excluida, `Fraccionada`, prepagados = `0.0`) | **Cumple** | Validado con pruebas unitarias y `2` prepagados forzados a `0.0`. |
| Validación *rolling-origin* sin fuga temporal | **Cumple** | Fuga en conteo de pagos parciales corregida; cortes ISO 38–41 maduros al 1 nov. |
| Ingeniería GPS (Bloques B, C, D), `America/Lima`, filtro `gps_spike`, `NaN` vs `0` | **Listo (en espera de datos)** | Implementado en `ml/features_gps.py` y verificado con parquets sintéticos; falta ejecutar con los parquets reales de Rol 1. |
| Modelo Completo (Pagos + GPS) y Uplift en `Recall@20%` | **Listo (en espera de datos)** | Implementado en `ml/train_validate.py`; pendiente corrida real con GPS para medir `uplift_puntos_porcentuales > 0`. |
| SHAP Top 3, 3 Carriles, Escudo Anti-Fricción, Meta de Rescate | **Cumple** | Implementado en `ml/explain_and_triage.py` y probado en modo Baseline y modo GPS. |
| 3 JSON `v1.2` en `data/serving/` + CSV oficial en 1 comando | **Cumple** | `python ml/run_pipeline.py` genera y valida los 4 archivos determinísticamente. |
| Cambio de regla en vivo desde `config/reglas_cobranza.json` | **Cumple** | Validado por test dedicado (`test_live_rule_change_updates_serving_outputs_in_one_run`). |
| Integración local con FastAPI (`200 OK`) | **Pendiente** | `api/datos.py` (Rol 1) aún usa datos mock y `fastapi` no está instalado en este entorno local. |
| Notebook `notebooks/eda_y_bonus.ipynb` + `hallazgo_bonus` | **Pendiente** | Requiere los parquets reales de GPS para cuantificar el hallazgo y las gráficas del pitch. |

> **Nota sobre granularidad del CSV:** `specdata.md` menciona `984 filas`, pero `plantilla_predicciones.csv` oficial del reto tiene **`492` filas (1 por cliente)**. El pipeline respeta estrictamente la plantilla oficial (`492` filas).

---

## 3. Checklist Rápido de lo que Falta Hacer

### Crítico (desbloqueado apenas lleguen insumos de Rol 1 y Rol 4)
- [ ] Recibir `gps_tramos.parquet`, `gps_eventos.parquet` e `ingesta_log.json` de Rol 1 en `data/raw/`.
- [ ] Ejecutar `python ml/run_pipeline.py` para entrenar **Pagos + GPS** y confirmar `uplift_puntos_porcentuales > 0` sobre el `59.04%` del baseline.
- [ ] Sincronizar umbrales y guiones finales de Rol 4 en `config/reglas_cobranza.json` (y re-ejecutar en 1 comando ante el cambio de regla en vivo).
- [ ] Crear `notebooks/eda_y_bonus.ipynb` con las gráficas de uplift y el **Hallazgo Bonus**, y poblar `hallazgo_bonus` en `resumen_modelo.json`.
- [ ] Coordinar con Rol 1 para conectar `api/datos.py` a `data/serving/` y pasar *smoke tests* (`200 OK`).

### Mejoras menores opcionales (del `/code-review`)
- [ ] Usar fin de día (`23:59:59`) en `ml/clean_excel.py` por si el Excel recibiera timestamps con hora.
- [ ] Permitir `alerta_invisible_gps = True` en contratos al día en modo `PAGOS_Y_GPS` incluso si `estado_gps == "SIN_SENAL"` por manipulación (`TELEMETRIA_RIESGO`).
- [ ] Cambiar `duracion_detenido_seg` en `ml/features_gps.py` de `.fillna(0.0).sum()` a `.sum(min_count=1)` para consistencia estricta con `NaN`.
- [ ] Alinear con Rol 4 en la documentación que el CSV oficial tiene `492` filas (según `plantilla_predicciones.csv`).
