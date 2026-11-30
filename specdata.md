# Especificación Técnica y Operativa — Rol 2: Data & ML

**Proyecto:** HACK\[CIS\] UNI 2026 — Track Dorado: IA & Fintech (Millennium)  
**Equipo:** El Dorado y Asociados  
**Rol Propietario:** Rol 2 — Data Engineer / ML Scientist  
**Versión:** 1.1 (Alineada con Arquitectura `v1.2`, Confirmaciones de Ingesta y Sprint de 10 Horas)  
**Fecha:** 29 de noviembre de 2026  
**Destino en el repositorio:** `docs/especificacion_tecnica_data_ml_millennium.md`

---

## 1. Propósito del Rol y Entorno de Ejecución

El Rol 2 (**Data & ML**) es el núcleo analítico del proyecto. Su responsabilidad es transformar el historial de pagos y la telemetría GPS en predicciones calibradas de riesgo de atraso, demostrar cuantitativamente el valor agregado del GPS frente a un modelo tradicional de pagos y exportar los artefactos precomputados que alimentan al backend y a la consola operativa.

### 1.1. Objetivo Predictivo y Métricas de Éxito

* **Target:** Predecir qué contratos registrarán un atraso $\ge 7$ días en las cuotas con vencimiento entre el **2 y el 15 de noviembre de 2026** (semanas ISO 45 y 46; $984$ cuotas de $492$ clientes).
* **Métrica primaria:** $\text{Recall@20\%}$ (proporción de los nuevos atrasos reales capturados dentro del $20\%$ de contratos con mayor probabilidad predicha):
  $$\text{Recall@20\%} = \frac{\text{Atrasos reales } (\ge 7\text{d}) \text{ dentro del Top } 20\%}{\text{Total de atrasos reales } (\ge 7\text{d})}$$
* **Criterio de valor (Uplift):** Superar el $\text{Recall@20\%}$ del modelo **Baseline (Solo Pagos)** mediante el modelo **Pagos + Telemetría GPS** bajo la misma validación temporal.

### 1.2. Entorno Local Obligatorio (Sin Despliegue de ML)

* **Ejecución 100% local en CPU:** El volumen de datos ($498$ contratos; $5,457$ filas en Excel) permite ejecutar todo el pipeline (features, LightGBM y SHAP) en $< 60\text{ segundos}$ en una PC local estándar.
* **Desacoplamiento:** El frontend y FastAPI **no** ejecutan modelos en tiempo real; leen los archivos `.json` que este rol exporta en `data/serving/`.
* **Stack Python (`venv` local):** `pandas`, `numpy`, `openpyxl`, `pyarrow`, `scikit-learn`, `lightgbm`, `shap`, `pydantic`.
* **Privacidad (Ley N.° 29733):** No subir datos reales a Google Colab, GitHub ni servicios de terceros sin autorización. Toda la carpeta `data/` y `outputs/*.csv` debe permanecer en `.gitignore` y borrarse localmente al finalizar la hackathon.

---

## 2. Interfaces y Dependencias con el Equipo

Tu trabajo está diseñado para **arrancar en el minuto 0 sin bloqueos** y sincronizarse con el resto del equipo en puntos claros:

| Contraparte | Qué recibes de ellos | Qué les entregas |
| :--- | :--- | :--- |
| **Rol 1 (Backend & Ingesta — Sebastián)** | • Lote piloto de 50 unidades y luego las 498 completas en `gps_tramos.parquet` y `gps_eventos.parquet`.<br>• `ingesta_log.json` para distinguir errores de API (`404`, `409`, `422`) de unidades sin actividad. | • Carpeta `data/serving/` con `alertas_cobranza.json`, `contratos_protegidos.json` y `resumen_modelo.json` (esquema `v1.2`). |
| **Rol 3 (Frontend)** | • Confirmación de campos visuales necesarios en la ficha de Triage (congelados en `v1.2`). | • Contratos JSON finales servidos vía FastAPI (sin cambios de esquema respecto a `mocks/`). |
| **Rol 4 (Negocio & QA)** | • `config/reglas_cobranza.json` con umbrales, arquetipos y guiones de WhatsApp.<br>• Traducción técnica del **cambio de regla en vivo** anunciado por Millennium. | • `outputs/evaluacion_predicciones.csv` (984 filas) para auditoría QA.<br>• Gráficas y cifras del **Hallazgo Bonus** y del *uplift* para el pitch. |

### 2.1. Acuerdos Técnicos Congelados con Ingesta (Rol 1)

Para garantizar la integridad del *feature engineering* sin re-descargar la API:
1. **Granularidad en `gps_tramos.parquet`:** Guardar **1 fila por tramo** incluyendo `timestamp_inicio_lima` (UTC-5) además de `fecha_lima`, para deduplicar bloques de 14 días y calcular franjas horarias de operación.
2. **Cero imputaciones en ingesta:** No rellenar días sin reporte con `0`. El parquet solo contiene tramos reales devueltos por la API; Rol 2 cruza contra el calendario para distinguir `SIN_SENAL` de inactividad real.
3. **Trazabilidad de errores:** Entregar `ingesta_log.json` junto a los parquets para no confundir fallos HTTP con desconexiones del vehículo.

---

## 3. Plan de Ejecución del Rol (Sprint de 10 Horas)

| Bloque | Horario | Dependencia | Entregables del Rol 2 |
| :--- | :--- | :--- | :--- |
| **Fase 1: Baseline Solo Pagos** | Hora 0 a 3 | **Ninguna** (usa solo el Excel) | Limpieza de cuotas (`clean_excel.py`), validación *rolling-origin*, primer LightGBM solo pagos y registro del $\text{Recall@20\%}$ base. Esqueleto de `features_gps.py` probado con datos sintéticos. |
| **Fase 2: Integración GPS y Uplift** | Hora 3 a 7 | Parquets + `ingesta_log.json` de Rol 1 | Cruce temporal estricto con `gps_tramos` y `gps_eventos`, ingeniería de Bloques B, C y D, reentrenamiento y verificación de *uplift* positivo en $\text{Recall@20\%}$. |
| **Fase 3: SHAP, Triage y Exportación** | Hora 7 a 9 | `config/reglas_cobranza.json` de Rol 4 | Cálculo de valores SHAP (Top 3 factores por contrato), lógica de 3 Carriles + Escudo Anti-Fricción + Meta de Rescate, exportación de los 3 JSON y del CSV candidato. |
| **Fase 4: Cambio de Regla y QA** | Hora 9 a 10 | Regla en vivo + revisión de Rol 4 | Ajuste de parámetros en `config/reglas_cobranza.json`, re-ejecución en 1 comando (`python ml/run_pipeline.py`), auditoría final del CSV y entrega de `data/serving/` real. |

---

## 4. Entradas de Datos y Reglas de Limpieza

### 4.1. Excel de Cuotas y Pagos (`data/raw/millennium-cuotas-y-pagos-1nov.xlsx`)

* **Estructura:** $5,457$ filas de $498$ contratos ($1$ cliente $=$ $1$ contrato $=$ $1$ unidad). Historia: 31 ago al 1 nov 2026 (ISO 36–44). Evaluación: 2 al 15 nov 2026 (ISO 45–46).
* **Cuotas `Refinanciada` (24 filas):** Excluir de todos los conteos de impago, rachas de atraso y cálculo de target.
* **Cuotas `Fraccionada` (123 completadas y 123 en curso al 1 nov):** Medir atraso hasta el último pago del acuerdo; crear variable binaria explícita para acuerdos `"en curso al 1 nov"`.
* **Pagos adelantados:** Cuotas del 2–15 nov con pagos registrados antes de `2026-11-01 23:59:59-05:00` son información válida previa al corte $\rightarrow$ forzar probabilidad a $0.0$ y enviar al **Escudo Anti-Fricción**.

### 4.2. Tablas de Telemetría GPS (`data/raw/gps_*.parquet`)

* **Zonas horarias:** Todos los timestamps deben estar en `America/Lima` (UTC-5) antes de cruzar con la fecha de corte.
* **Privacidad:** Sin `lat`, `lng` ni `address`.
* **Ruido GPS:** Excluir tramos que coincidan con eventos `gps_spike` antes de agregar distancias.
* **Regla de `NaN` vs. `0`:** Si un contrato no registra puntos válidos en una ventana, sus métricas de kilometraje/horas quedan en `NaN` (`null` en JSON). **Nunca** imputar a `0 km`.

---

## 5. Arquitectura de Módulos del Rol (`ml/`)

```text
millennium-hackcis/
├── config/
│   └── reglas_cobranza.json          # Parámetros de negocio, umbrales y guiones (Rol 4)
├── data/
│   ├── raw/                          # Excel + gps_tramos.parquet + gps_eventos.parquet + ingesta_log.json
│   ├── processed/                    # Datasets de features por corte semanal
│   └── serving/                      # JSONs finales consumidos por FastAPI
├── ml/
│   ├── config_loader.py              # Carga y valida reglas_cobranza.json
│   ├── clean_excel.py                # Limpieza de Excel, refinanciadas, fraccionadas y prepagados
│   ├── features_pagos.py             # Bloque A (Baseline)
│   ├── features_gps.py               # Bloques B, C y D (Pulso, Salud y Telemetría)
│   ├── train_validate.py             # Rolling-origin, Baseline vs. GPS y métricas Recall@20%
│   ├── explain_and_triage.py         # SHAP, 3 Carriles, Escudo Anti-Fricción y Meta de Rescate
│   ├── export_artifacts.py           # Genera CSV obligatorio y los 3 JSON v1.2
│   ├── validate_outputs.py           # Auditoría automatizada de esquemas y reglas anti-leakage
│   └── run_pipeline.py               # Orquestador único (1 comando regenera todos los entregables)
├── notebooks/
│   └── eda_y_bonus.ipynb             # Exploración rápida local y análisis del Hallazgo Bonus
└── outputs/
    └── evaluacion_predicciones.csv   # Entregable obligatorio de evaluación (984 filas)
```

---

## 6. Estrategia Anti-Leakage y Validación *Rolling-Origin*

Toda característica calculada para una fecha de corte $t$ debe cumplir estrictamente:
$$\text{timestamp\_registro} \le t$$

* **Ventanas de entrenamiento/validación:** Cortes dominicales $t \in \{\text{ISO 39, ISO 40, ISO 41, ISO 42}\}$ (garantizando al menos 4 semanas previas de historia para ratios de 30 días).
* **Definición del target $y_{i,t}$:** Para el contrato $i$ parado en el corte $t$, $y_{i,t} = 1$ si alguna cuota con vencimiento en $t+1$ o $t+2$ alcanza un atraso $\ge 7$ días; $y_{i,t} = 0$ en caso contrario.
* **Inferencia final:** Corte fijo en $t_{\text{final}} = \text{2026-11-01 23:59:59-05:00}$ para puntuar las $984$ cuotas del 2 al 15 de noviembre (ISO 45 y 46).

---

## 7. Especificación de Ingeniería de Características

Llave de cruce única: `codigo_unidad` (`Código de unidad (API)`).

### Bloque A: Pagos y Flujo de Caja (Baseline — Carril `ESTRES_FLUJO`)
* `antiguedad_cuota` y `tramo_antiguedad` (`1-12`, `13-52`, `53+`).
* `ratio_pagos_fragmentados_30d`: proporción de cuotas en últimas 4 semanas con `N° de pagos > 1`.
* `pagos_parciales_ultima_cuota` y `cuotas_fraccionadas_30d`.
* `flag_fraccionada_en_curso`: $1$ si existe acuerdo de pago activo al corte.
* `atraso_ultima_cuota_dias` y `tendencia_atraso_4s` (pendiente en últimas 4 cuotas).
* `racha_puntual_semanas`: semanas consecutivas con atraso $\le 0$ (excluyendo `Refinanciada`).
* `flag_cuota_prepagada`: $1$ si la cuota futura ya registra pago antes de $t$.

### Bloque B: Pulso Operativo GPS (Motor del Uplift)
*Usar `status_tramo == "drive"` o movimiento real (`s > 0`). Prohibido usar `Encendido`/`ignition` o `totaldistance`.*
* `km_diarios_7d` y `km_diarios_base_30d`: promedio diario de `distancia_km` calculado **solo sobre días con GPS activo**.
* `variacion_km_pct`:
  $$\text{variacion\_km\_pct} = \frac{\text{km\_diarios\_7d} - \text{km\_diarios\_base\_30d}}{\text{km\_diarios\_base\_30d}} \times 100$$
* `horas_activas_7d` y `ratio_horas_7d_30d` (desde `duracion_mov_seg / 3600`).
* `dias_trabajados_7d`: días en los últimos 7 con `distancia_km` superior al mínimo operativo configurado ($5\text{ km}$).
* `ratio_detenido_vs_mov_7d`: `duracion_detenido_seg / (duracion_mov_seg + 1)`.
* `conteo_night_driving_14d` y variación de franja horaria activa (derivada de `timestamp_inicio_lima`).

### Bloque C: Salud del Activo (Carril `SALUD_ACTIVO`)
* `max_parada_horas_7d`: máximo de `duration_seconds / 3600` en eventos `stop_duration`.
* `bateria_ext_min_7d` y `delta_bateria_ext` (caída de voltaje frente a los 30 días previos).
* `conteo_eventos_salud_14d`: conteo de `"Bateria Baja"` y `"Crash Detection"`.
* `conteo_conduccion_riesgosa_14d`: suma de `overspeed` y `"Frenado brusco"`.
* `flag_bloqueo_activo_7d`: si `bloqueo_activo == True` en los últimos 7 días.

### Bloque D: Integridad de Telemetría (Carril `TELEMETRIA_RIESGO` vs. Silencio Técnico)
* `dias_sin_senal_7d` y `dias_sin_senal_30d`: días calendario sin registros en `gps_tramos.parquet` (validando contra `ingesta_log.json`).
* `max_offline_horas_14d`: máximo de `duration_seconds / 3600` en eventos `offline_duration`.
* `conteo_manipulacion_14d`: conteo de `unplugged`, `"Energía Externa Desconectada"` o `"Posible Manipulacion"`.
* `conteo_falla_tecnica_gps_14d`: conteo de `"Error de Satelite"` o caídas sostenidas de `potencia_senal_prom_pct`.
* `estado_gps`: `"ACTIVO"`, `"SILENCIO_PARCIAL"` o `"SIN_SENAL"`.

---

## 8. Modelado, Explicabilidad y Lógica de Triage

1. **Modelos:** `LightGBMClassifier` para Baseline (Bloque A) y Modelo Completo (Bloques A–D), con regularización conservadora (`max_depth`, `min_child_samples`, $L_1/L_2$) y manejo nativo de `NaN` para silencios GPS.
2. **SHAP y Alertas Invisibles:** Calcular `TreeExplainer` sobre los $492$ contratos evaluados, extraer los **Top 3 factores** de riesgo y mapearlos a plantillas legibles en `config/reglas_cobranza.json`. Marcar `alerta_invisible_gps = True` si el contrato entra al Top 20% estando al día en pagos.
3. **Escudo Anti-Fricción (`contratos_protegidos.json`):**
   * `PREPAGADO`: probabilidad $0.0$, excluido de la cola de cobranza.
   * `SILENCIO_GPS_TECNICO`: contrato al día en pagos con `"Error de Satelite"` u `offline_duration` sin señales de manipulación $\rightarrow$ derivado a soporte técnico.
4. **Asignación de Carriles (`alertas_cobranza.json`):** Priorizar `TELEMETRIA_RIESGO` (manipulación/desconexión), luego `SALUD_ACTIVO` (parada larga/batería/caída súbita con GPS activo) y finalmente `ESTRES_FLUJO` (pagos fragmentados/atraso).
5. **Meta de Rescate:** Calcular `km_objetivo_diario` (recuperación parcial hacia `km_diarios_base_30d`) y adjuntar `opciones_rescate` y guiones de 1 clic desde `config/reglas_cobranza.json`.

---

## 9. Contratos de Salida (Outputs del Rol)

Al ejecutar `python ml/run_pipeline.py`, el módulo debe generar de forma determinista:

| Archivo | Destino | Requisitos Obligatorios |
| :--- | :--- | :--- |
| `evaluacion_predicciones.csv` | `outputs/` | Exactamente **984 filas** (cuotas del 2–15 nov), cero `NaN`, probabilidades en $[0, 1]$, formato oficial del reto. |
| `alertas_cobranza.json` | `data/serving/` | `schema_version: "1.2"`, ordenado descendentemente por `probabilidad_atraso`, con `null` en métricas GPS cuando `estado_gps == "SIN_SENAL"`. |
| `contratos_protegidos.json` | `data/serving/` | `schema_version: "1.2"`, listado y resumen de `PREPAGADO` y `SILENCIO_GPS_TECNICO`. |
| `resumen_modelo.json` | `data/serving/` | `schema_version: "1.2"`, comparativa `recall_top20_solo_pagos` vs. `recall_top20_pagos_y_gps`, `uplift_puntos_porcentuales`, distribución por carriles y `hallazgo_bonus`. |

---

## 10. Checklist de Auditoría Manual (Especialmente al Usar IA)

Antes de pasar archivos a Backend/Frontend o subir el CSV final, el Rol 2 debe verificar manualmente:

* [ ] **Sin `.fillna(0)` globales:** Verificar línea por línea que el código generado no convierta días sin GPS en `0 km`. En JSON debe salir `null`.
* [ ] **Cero fuga de datos:** Confirmar que en cada corte $t$ del *rolling-origin* no se lean pagos ni eventos posteriores a $t$.
* [ ] **Reglas del Excel respetadas:** Las 24 filas `Refinanciada` no suman atraso; las cuotas prepagadas del 2–15 nov tienen probabilidad `0.0`.
* [ ] **Integridad del CSV:** Exactamente 984 filas, sin duplicados ni nulos, probabilidades en $[0, 1]$.
* [ ] **Compatibilidad v1.2:** Levantar FastAPI localmente con `MILLENNIUM_DATA_DIR=data/serving` y verificar que los *smoke tests* respondan `200 OK`.
* [ ] **Re-ejecución en 1 clic:** Confirmar que modificar un umbral en `config/reglas_cobranza.json` y correr `python ml/run_pipeline.py` actualiza el CSV y los 3 JSON en menos de 1 minuto.