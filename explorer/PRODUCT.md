# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Backend ligero en Python (`http.server` / `threading` estándar + `httpx` + `openpyxl`, sin dependencias externas adicionales requeridas) sirviendo una interfaz web HTML/CSS/JS con Leaflet para mapas cartográficos y gráficos en SVG/Canvas nativo. Proxy local en `/api/...` para evitar restricciones CORS de `millenniumtracker.com` y proteger el token `MTK_API_KEY`.

## Users

Analistas de riesgo, operaciones y ciencia de datos evaluando el vínculo entre telemetría GPS vehicular (rutas, sensores, eventos de conducción/seguridad) y comportamiento de pago semanal en contratos de leasing (498 unidades anónimas).

## Product Purpose

Conectar en vivo el endpoint `GET /api/integrations/v1/code/{code}` de Millennium Tracker y cruzarlo con el registro histórico de cuotas (`millennium-cuotas-y-pagos-1nov.xlsx`), permitiendo inspeccionar cualquier unidad por su `code`, visualizar su recorrido sobre mapa (con protección contra saltos/coordenadas inválidas y corredores urbanos reales de Lima en modo Demo), analizar tramos, sensores y eventos (incluyendo variantes `custom`), guiado mediante un walkthrough interactivo por sección y contrastado frente al estado de sus cuotas semanales (31 ago – 15 nov 2026).

## Positioning

Consola unificada de telemetría anónima + cartera de leasing: normaliza automáticamente la asimetría horaria del endpoint (`America/Lima` en posiciones vs. `UTC` en eventos y rango), parsea valores de sensores con unidades embebidas, clasifica eventos `custom` y muestra la ficha de pagos por unidad sin exponer PII ni depender de llamadas directas desde el navegador.

## Operating Context

- Entorno local en Windows (`C:\Users\DIEGO\Documents\hack2`).
- Fuente local: `millennium-cuotas-y-pagos-1nov.xlsx` (hojas `Cuotas y pagos`, `Diccionario`, `Definiciones`; 498 clientes `CLI*` y 498 códigos de unidad `AAAAAA0000`, semanas ISO 36–46, corte 1 nov 2026).
- Fuente remota: `https://millenniumtracker.com/api/integrations/v1/code/{code}` con header `X-API-Key` (`mtk_...`), rate limit 240 req/60s, respuesta solo JSON.
- Autenticación dual: variable `MTK_API_KEY` en `.env` (prioritaria en servidor) o ingreso opcional desde la UI, más modo Demo con datos fieles al esquema cuando no hay token configurado.

## Capabilities and Constraints

- **Confidencialidad (Ley N.° 29733):** Prohibido intentar identificar personas o reconstruir domicilios/rutinas personales; los análisis y vistas deben mantenerse en métricas operativas, agregados de tramos/eventos y estado de cuotas por código anonimizado.
- **Zonas horarias:** El proxy/UI debe respetar que `from`/`to` sin zona se leen como `America/Lima`, `desde`/`hasta` y `eventos.items[].time` llegan en UTC, y `historial.items[].positions[].t` llega en `America/Lima` sin offset explícito.
- **Errores API manejados explícitamente:** `401` (`missing_api_key`, `invalid_api_key`), `403` (`forbidden`), `404` (`code_not_found`), `409` (`code_not_unique`), `422` (`invalid_code`, `date_filter_required`, `invalid_date_filter`, `invalid_range`, `range_too_large`), `429` (`too_many_requests` + `Retry-After`), `500` (`route_history_failed`), `503` (`no_user_context`).
- **Paginación asimétrica:** `limit`/`page`/`offset`/`type` aplican únicamente a `eventos` (máx 2000, default 500).

## Evidence on Hand

- `millennium-cuotas-y-pagos-1nov.xlsx`: 5,457 filas de cuotas semanales para 498 códigos de unidad.
- Esquema real del endpoint verificado desde `https://millenniumtracker.com/ext/integrations-code/6b5e0080a140b05fdece35fb2662b2f92d88a1f11312fb26a47840acb9d43c25` y respuesta `401` verificada vía `curl`.
- Sin token `MTK_API_KEY` presente aún en el entorno: modo Demo sintético etiquetado explícitamente como tal hasta que el usuario ingrese su key.

## Product Principles

- Claridad operativa inmediata: mapa, línea de tiempo y estado de cuotas visibles sin fricción ni jerarquías redundantes.
- Fidelidad temporal y de datos: distinguir claramente horario `America/Lima` vs `UTC`, datos reales vs modo Demo, y semanas históricas (36–44) vs semanas a predecir (45–46).
- Manejo honesto de errores y límites de API: mostrar códigos HTTP/mensajes exactos de Millennium Tracker y respetar el rate limit.
- Privacidad por diseño: tratar siempre `code` y `CLI*` como identificadores operativos anónimos.
