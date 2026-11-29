# Millennium Explorer (Telemetría + Cuotas)

Visor web operativo conectado al endpoint `GET /api/integrations/v1/code/{code}` de Millennium Tracker mediante proxy local Python, cruzado con el registro semanal de cuotas (`millennium-cuotas-y-pagos-1nov.xlsx`).

## Características
- **Proxy local sin CORS (`server.py`):** reenvía `X-API-Key` (leído desde `.env` o ingresado en la interfaz) y maneja los códigos HTTP (`401`, `403`, `404`, `409`, `422`, `429` + `Retry-After`, `500`, `503`).
- **Mapa Leaflet (OpenStreetMap oscuro):** muestra tramos `drive` / `stop`, pines de eventos, reproductor punto a punto y segmentación automática ante saltos GPS > 2.5 km. Incluye corredores reales de Lima para **Modo Demo**.
- **Perfil temporal sincronizado:** grafica velocidad (`km/h`) frente a sensores (`Batería Ext`, `Batería Int`, `Potencia Señal`, `Satélites`) y normaliza eventos `UTC` a horario `America/Lima (-05:00)`.
- **Cruce de cartera (Excel):** buscador y filtros de riesgo (`Al día`, `Atraso leve`, `Atraso alto`, `Refinanciada`, `Impagas`), historial semanal de cuotas y consulta directa de telemetría por semana.
- **Guía interactiva (`Walkthrough`):** tutorial paso a paso y botones `?` en cada sección explicando cómo leer cada métrica.

## Cómo ejecutar en local
1. Instala dependencias:
   ```bash
   pip install -r explorer/requirements.txt
   ```
2. (Opcional) Configura `.env` (en la raíz del repo o dentro de `explorer/`):
   ```env
   MTK_API_KEY=mtk_tu_token
   PORT=8787
   ```
3. (Opcional) Coloca `millennium-cuotas-y-pagos-1nov.xlsx` dentro de `data/` (ignorado por Git por confidencialidad / Ley N.° 29733).
4. Inicia el servidor:
   ```bash
   python explorer/server.py
   ```
5. Abre `http://127.0.0.1:8787` en tu navegador.
