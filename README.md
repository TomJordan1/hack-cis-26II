# Alertas de Cobranzas — Del Volante a la Cuota

Plataforma predictiva y consola operativa para anticipar contratos de leasing vehicular (Millennium) con riesgo de superar **7+ días de atraso**, combinando historial de cuotas con telemetría GPS, explicabilidad SHAP y triage accionable para cobranzas.

> [!CAUTION]
> **Confidencialidad y Ley N.° 29733 (Protección de Datos Personales):** No subas datos reales, archivos Excel, predicciones ni claves de API al repositorio. `data/`, `outputs/`, `*.xlsx`, `plantilla_predicciones.csv` y `.env` están excluidos en `.gitignore`. Antes de usar datos reales en Render u otros servicios en la nube, confirma por escrito con los organizadores qué servicios están autorizados.

## Características principales

- **Pipeline Data & ML (`ml/`):** Entrenamiento local en CPU (`< 60 s`) con LightGBM, validación temporal *rolling-origin* sin fuga de datos, soporte automático para modo `BASELINE_SOLO_PAGOS` y `PAGOS_Y_GPS`, explicabilidad SHAP (Top 3 factores legibles) y exportación determinista de artefactos `v1.2`.
- **Triage en 3 carriles y Escudo Anti-Fricción:** Clasificación en `TELEMETRIA_RIESGO`, `SALUD_ACTIVO` y `ESTRES_FLUJO`, exclusión de contratos `PREPAGADO` o con `SILENCIO_GPS_TECNICO`, metas de rescate y guiones de WhatsApp configurables en vivo desde `config/reglas_cobranza.json`.
- **API de Cobranzas (`api/`) y Frontend (`web/`):** Servicio FastAPI con endpoints de alertas, detalle de contrato y gestión de estados, acompañado de una interfaz web estática.
- **Millennium Explorer (`explorer/`):** Visor operativo local con mapa Leaflet, perfil temporal de sensores/velocidad y cruce con el Excel semanal de cuotas (sin CORS vía proxy Python).
- **Ingesta controlada (`scripts/descargar.py`):** Cliente con control de tasa (`~100 req/min` frente al límite compartido de `240 req/min`) y reintentos con *backoff* exponencial.

## Arquitectura

```mermaid
flowchart LR
    Excel["Cuotas y Pagos (.xlsx)"] --> ML["Pipeline ML (ml/run_pipeline.py)"]
    GPS["Telemetría GPS (data/raw/*.parquet)"] -. opcional .-> ML
    Rules["Reglas de negocio (config/reglas_cobranza.json)"] --> ML
    ML --> CSV["outputs/evaluacion_predicciones.csv"]
    ML --> Serving["data/serving/*.json (v1.2)"]
    Serving -. integración .-> API["FastAPI (api/)"]
    API --> Web["Frontend Estático (web/)"]
    Excel --> Explorer["Millennium Explorer (explorer/)"]
    APIExt["API Millennium Tracker"] --> Explorer
```

### Estructura del repositorio

| Ruta | Descripción |
| :--- | :--- |
| `ml/` | Limpieza de cuotas, ingeniería de features (pagos y GPS), entrenamiento LightGBM, SHAP, triage y auditoría (`validate_outputs.py`). |
| `config/` | `reglas_cobranza.json`: umbrales de riesgo, opciones de rescate, plantillas SHAP y guiones de WhatsApp editables en vivo. |
| `api/` | Backend FastAPI (`main.py`, `datos.py`) con soporte CORS y endpoints de cobranza. |
| `web/` | Frontend estático (HTML/CSS/JS) para listar y gestionar alertas. |
| `explorer/` | Visor web local de telemetría GPS + cuotas (`server.py` + `static/`). Ver [`explorer/README.md`](explorer/README.md). |
| `scripts/` | `descargar.py` para descargar datos desde la API del reto respetando el *rate limit*. |
| `tests/` | Suite `pytest` de pruebas unitarias e integración del pipeline, GPS, triage y validación de salidas. |
| `docs/` | Reportes técnicos y resultados de entrenamiento (`resultados_entrenamiento_modelo.md`). |
| `data/` | Datos locales y artefactos `data/serving/` (ignorados por Git). |
| `outputs/` | Predicciones CSV y gráficos de diagnóstico locales (ignorados por Git). |
| `render.yaml` | Blueprint de despliegue para Render (`cobranzas-api` y `cobranzas-web`). |

## Requisitos previos

- **Python 3.12+** (verificado con Python 3.12.3).
- Entorno virtual recomendado:

```bash
python -m venv .venv
# Linux / macOS
source .venv/bin/activate
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

## Inicio rápido

### 1. Ejecutar el pipeline de Data & ML

Instala las dependencias científicas en tu entorno virtual:

```bash
pip install pandas numpy openpyxl pyarrow scikit-learn lightgbm shap pydantic pytest
```

Ejecuta el pipeline completo en un solo comando (limpieza, validación *rolling-origin*, entrenamiento, SHAP, triage, exportación y auditoría):

```bash
python ml/run_pipeline.py
```

- Si existen `data/raw/gps_tramos.parquet` y `data/raw/gps_eventos.parquet` (junto con `ingesta_log.json`), el pipeline corre automáticamente en modo **`PAGOS_Y_GPS`**.
- En ausencia de los parquets GPS, ejecuta **`BASELINE_SOLO_PAGOS`** usando el Excel de cuotas.
- Para ajustar umbrales o guiones en vivo, edita `config/reglas_cobranza.json` y vuelve a correr `python ml/run_pipeline.py`.

**Salidas generadas y validadas (`schema_version: "1.2"`):**
- `outputs/evaluacion_predicciones.csv` (492 filas alineadas a `plantilla_predicciones.csv`)
- `data/serving/alertas_cobranza.json`
- `data/serving/contratos_protegidos.json`
- `data/serving/resumen_modelo.json`

#### Resultados actuales (Baseline Solo Pagos — corte `2026-11-01`)

| Métrica (Rolling-Origin, ISO 39–41) | Valor |
| :--- | :---: |
| **Recall@20%** (métrica primaria) | **59.04%** (`0.5904`) |
| **ROC-AUC** | **0.8737** |
| **Tiempo end-to-end (CPU)** | **~9.1 s** |

Consulta el desglose completo por *fold* e importancia de variables en [`docs/resultados_entrenamiento_modelo.md`](docs/resultados_entrenamiento_modelo.md).

### 2. Levantar la API y el frontend web

> [!NOTE]
> Actualmente `api/datos.py` sirve datos de ejemplo en memoria mientras se conecta a los artefactos de `data/serving/`.

```bash
pip install -r api/requirements.txt
cd api && uvicorn main:app --reload
```

La documentación interactiva estará disponible en `http://localhost:8000/docs`.

En una segunda terminal, sirve el frontend estático (`web/config.js` apunta a `http://localhost:8000` por defecto):

```bash
cd web && python -m http.server 5500
```

Abre `http://localhost:5500` en tu navegador.

#### Endpoints disponibles

| Método | Ruta | Descripción |
| :--- | :--- | :--- |
| `GET` | `/salud` | Verificación de estado (`{"ok": true}`). |
| `GET` | `/alertas` | Lista paginada ordenada por probabilidad. Filtros: `producto`, `riesgo` (`alto\|medio\|bajo`), `estado` (`pendiente\|contactado\|resuelto`), `pagina`, `por_pagina`. |
| `GET` | `/contrato/{id}` | Detalle de un contrato con señales de riesgo y recorrido de cuotas. |
| `POST` | `/estado` | Actualiza el estado de gestión en memoria: `{"id": "C1000", "estado": "contactado"}`. |

### 3. Ejecutar Millennium Explorer (Telemetría + Cuotas)

```bash
pip install -r explorer/requirements.txt
python explorer/server.py
```

Abre `http://127.0.0.1:8787`. Opcionalmente define `MTK_API_KEY` y `PORT` en `.env` (ver `explorer/.env.example`). Más detalles en [`explorer/README.md`](explorer/README.md).

## Descarga de datos del reto

Configura tus variables de entorno (ver `.env.example`) y descarga endpoints hacia `data/`:

```bash
# Linux / macOS
export X_API_KEY="tu_clave"
export API_URL_BASE="https://URL-DE-LA-API-DEL-RETO"

# Windows (PowerShell)
$env:X_API_KEY="tu_clave"
$env:API_URL_BASE="https://URL-DE-LA-API-DEL-RETO"

python scripts/descargar.py /RUTA salida.json
```

> [!TIP]
> El límite compartido del reto es de **240 peticiones/min**. `scripts/descargar.py` aplica una pausa por defecto de `0.6 s` (`PAUSA_SEG`, ~100 req/min) y reintenta automáticamente ante códigos `429` y `5xx`.

## Pruebas

Ejecuta toda la suite de verificación del pipeline, características GPS, triage y auditoría de esquemas:

```bash
pytest -q
```

Para auditar de forma independiente los artefactos generados:

```bash
python ml/validate_outputs.py
```

## Despliegue

### Render (`render.yaml`)

1. Verifica con `git status` que no existan archivos sensibles (`data/`, `outputs/`, `.env`, `*.xlsx`).
2. En Render selecciona **New → Blueprint** y conecta este repositorio. Se crearán automáticamente:
   - `cobranzas-api` (Web Service Python en `api/`, health check en `/salud`)
   - `cobranzas-web` (Static Site en `web/`)
3. Configura `X_API_KEY` en el panel de Render si aplica (nunca en el repositorio).
4. Actualiza `web/config.js` con la URL pública de `cobranzas-api` y restringe `ALLOWED_ORIGINS` en el servicio de la API a la URL del sitio estático.

> [!IMPORTANT]
> El plan gratuito de Render entra en suspensión por inactividad. Abre `/salud` unos minutos antes de cualquier demostración. Para cargas con datos reales autorizados, considera desplegar `api/` en **Azure App Service** (`uvicorn main:app --host 0.0.0.0 --port 8000`).
