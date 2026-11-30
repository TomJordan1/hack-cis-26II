# Design System — Millennium Explorer

## Visual Direction
Tablero de monitoreo de centro de control (`operate` mode): superficie oscura de baja fatiga visual (`#0e1217` / `#151a22` / `#1b222c`) con divisores hairline de 1px (`#27313f`) y tipografía técnica de alta legibilidad.

## Tokens
- **Canvas / Superficies:** `--bg-canvas: #0e1217`, `--bg-surface: #151a22`, `--bg-elevated: #1b222c`, `--bg-hover: #212a36`
- **Bordes:** `--border-hairline: #27313f`, `--border-strong: #374659`
- **Texto:** `--text-primary: #eef2f6`, `--text-secondary: #a4b1c2`, `--text-muted: #768497`
- **Acento primario:** `--accent: #0ea5e9`, `--accent-strong: #38bdf8`
- **Semántica de estado:** `--ok: #22c55e`, `--warn: #f59e0b`, `--danger: #ef4444`, `--info: #818cf8`
- **Tipografía:** `Archivo` para UI y etiquetas; `JetBrains Mono` (`tabular-nums`) estrictamente para códigos (`LRMFIB2429`, `CLI10027`), coordenadas, marcas de tiempo y JSON crudo.

## Layout & Components
- **Topbar:** Controles de consulta (`code`, `from`/`to` en `America/Lima`, rangos rápidos, `X-API-Key`, toggle `Modo Demo`, `Consultar`, `Exportar JSON`).
- **Riel izquierdo (`300px`):** Resumen de cartera (498 unidades), búsqueda y chips de riesgo (`al_dia`, `atraso_leve`, `atraso_alto`, `refinanced`, `unpaid`).
- **Escenario principal:** Franja de identidad y 6 métricas clave, deck visual (`Leaflet` oscuro con filtro CSS sobre OpenStreetMap + reproductor cronológico sincronizado con gráfico Canvas de velocidad y sensor seleccionable), y pestañas inferiores (`Cuotas y Pagos`, `Eventos`, `Tramos y Sensores`, `JSON Crudo`).
