/* global L */
(() => {
  "use strict";

  const ERROR_MESSAGES = {
    missing_api_key: "Falta el token X-API-Key. Configura MTK_API_KEY en .env, ingrésalo arriba o activa Demo.",
    invalid_api_key: "La API Key fue rechazada o no está activa. Verifica el token mtk_... ingresado.",
    forbidden: "La API Key no cuenta con el permiso requerido ('code').",
    code_not_found: "No existe una unidad con ese código en Millennium Tracker.",
    code_not_unique: "Conflicto (409): hay más de un dispositivo con el mismo código en devices.comment.",
    invalid_code: "El código debe tener exactamente 6 letras y 4 números (ej. LRMFIB2429).",
    date_filter_required: "Los parámetros 'from' y 'to' son obligatorios en formato ISO-8601.",
    invalid_date_filter: "Formato de fecha inválido en 'from' o 'to'.",
    invalid_range: "El rango es inválido ('from' debe ser anterior a 'to').",
    range_too_large: "El rango solicitado es demasiado grande para una sola consulta. Reduce los días (ej. 1 semana o 24h).",
    too_many_requests: "Límite de peticiones excedido (240 req / 60s). Espera antes de reintentar.",
    route_history_failed: "Error interno del servidor al armar el historial de ruta (500).",
    no_user_context: "El servidor no pudo resolver el contexto de usuario para la key (503).",
  };

  const RISK_LABELS = {
    al_dia: "Al día",
    atraso_leve: "Atraso leve",
    atraso_alto: "Atraso alto",
  };

  const QUOTA_STATUS_LABELS = {
    completada: { text: "Completada", cls: "status-ok" },
    fraccionada_completada: { text: "Fraccionada OK", cls: "status-ok" },
    refinanciada: { text: "Refinanciada", cls: "status-info" },
    fraccionada_en_curso: { text: "Fracc. en curso", cls: "status-warn" },
    parcial: { text: "Pago parcial", cls: "status-warn" },
    sin_pagos: { text: "Sin pagos", cls: "status-danger" },
    futura_adelantada: { text: "Adelantada", cls: "status-info" },
    por_vencer: { text: "Por vencer", cls: "status-neutral" },
  };

  const KEY_SNAPSHOT_SENSORS = [
    "Encendido",
    "Movimiento",
    "Batería Ext",
    "Batería Int",
    "Potencia Señal",
    "Odómetro Total",
  ];

  const TOUR_STEPS = [
    {
      target: "#tour_topbar",
      title: "1. Conexión a la API y rango horario",
      body: `
        <p>Consulta el endpoint <code>GET /api/integrations/v1/code/{code}</code> usando el código de <strong>6 letras + 4 números</strong>.</p>
        <ul>
          <li><strong>Desde / Hasta:</strong> se ingresan en hora <code>America/Lima (-05:00)</code>; el servidor consulta en UTC y recorta fechas futuras.</li>
          <li><strong>X-API-Key:</strong> usa tu token <code>mtk_...</code> (o <code>.env</code>). Si aún no tienes token, activa <strong>Demo</strong> para explorar datos simulados sobre vías reales de Lima.</li>
          <li><strong>time_window:</strong> recuerda que tu key puede limitar qué tan atrás llega <code>from</code> (<code>24h</code>, <code>7d</code> o <code>all</code>).</li>
        </ul>
      `,
    },
    {
      target: "#tour_sidebar",
      title: "2. Cartera de 498 unidades (Excel)",
      body: `
        <p>Lista las unidades del archivo <code>millennium-cuotas-y-pagos-1nov.xlsx</code> cruzando <code>code</code> con el contrato anonimizado <code>CLI*</code>.</p>
        <ul>
          <li><strong>Al día:</strong> sin atrasos en cuotas históricas.</li>
          <li><strong>Atraso leve / alto:</strong> promedio mayor a 0 o más de 3 días / cuotas impagas.</li>
          <li><strong>Refinanc. / Impagas:</strong> filtra contratos con cuotas refinanciadas o saldo pendiente al corte (1 nov).</li>
        </ul>
      `,
    },
    {
      target: "#tour_summary",
      title: "3. Resumen operativo y zonas horarias",
      body: `
        <p>Resume el tramo consultado sin exponer datos personales (solo <code>code</code>).</p>
        <ul>
          <li><strong>Rango UTC:</strong> <code>desde</code> y <code>hasta</code> responden en UTC (<code>+00:00</code>).</li>
          <li><strong>Movimiento / Parada:</strong> calculado con la lógica <code>DeviceHistory</code> del panel (una parada cuenta desde <strong>180 s</strong>).</li>
          <li><strong>Cumplimiento Excel:</strong> porcentaje de cuotas históricas (semanas 36–44) cubiertas a tiempo.</li>
        </ul>
      `,
    },
    {
      target: "#tour_map",
      title: "4. Mapa de recorrido y reproductor",
      body: `
        <p>Muestra la trayectoria GPS filtrando coordenadas inválidas (<code>0,0</code> o fuera de rango).</p>
        <ul>
          <li><strong>Línea azul:</strong> tramo <code>drive</code> (en movimiento). <strong>Ámbar:</strong> tramo <code>stop</code> (detenido).</li>
          <li><strong>Puntos rojos:</strong> eventos ocurridos en ese lugar (haz clic para ver detalle y velocidad).</li>
          <li><strong>Reproductor:</strong> usa <code>Reproducir</code> o arrastra el deslizador para seguir punto por punto el vehículo.</li>
        </ul>
      `,
    },
    {
      target: "#tour_chart",
      title: "5. Perfil temporal: velocidad y sensores",
      body: `
        <p>Sincroniza en <strong>hora de Lima</strong> tres señales clave:</p>
        <ul>
          <li><strong>Línea celeste:</strong> velocidad en <code>km/h</code> (<code>positions[].s</code>).</li>
          <li><strong>Línea violeta:</strong> sensor elegido arriba. Ej.: <code>Batería Ext</code> suele marcar ~<code>14v</code> con motor encendido y ~<code>12.6v</code> apagado.</li>
          <li><strong>Líneas verticales rojas:</strong> eventos normalizados de UTC a Lima para alinearlos con la ruta.</li>
        </ul>
      `,
    },
    {
      target: "#tour_details",
      title: "6. Cuotas, eventos custom y JSON crudo",
      body: `
        <p>Explora el detalle completo debajo del mapa:</p>
        <ul>
          <li><strong>Cuotas y Pagos:</strong> haz clic en <code>Consultar semana</code> en cualquier semana histórica (S36–S44) para inspeccionar la actividad GPS de esa cuota.</li>
          <li><strong>Eventos:</strong> frenados, aceleraciones, choques o corte de energía llegan con <code>type: "custom"</code> y su nombre real en <code>message</code>.</li>
          <li><strong>Tramos / JSON Crudo:</strong> inspecciona los 15 sensores o descarga el JSON literal del endpoint.</li>
        </ul>
      `,
    },
  ];

  const state = {
    config: null,
    units: [],
    selectedCode: null,
    unitDetail: null,
    trackerData: null,
    flatPoints: [],
    allEvents: [],
    activePointIndex: 0,
    playTimer: null,
    playSpeed: 1,
    riskFilter: "all",
    searchTerm: "",
    map: null,
    layers: {
      routes: null,
      events: null,
      cursor: null,
    },
    chartHitBoxes: [],
    tourIndex: -1,
    tourHighlightEl: null,
  };

  const el = {
    connectionBadge: document.getElementById("connection_badge"),
    queryForm: document.getElementById("query_form"),
    inputCode: document.getElementById("input_code"),
    inputFrom: document.getElementById("input_from"),
    inputTo: document.getElementById("input_to"),
    inputApiKey: document.getElementById("input_api_key"),
    toggleKeyVis: document.getElementById("toggle_key_vis"),
    envKeyHint: document.getElementById("env_key_hint"),
    toggleDemo: document.getElementById("toggle_demo"),
    btnFetch: document.getElementById("btn_fetch"),
    btnStartTour: document.getElementById("btn_start_tour"),
    btnExport: document.getElementById("btn_export"),
    portfolioCountBadge: document.getElementById("portfolio_count_badge"),
    portfolioSummary: document.getElementById("portfolio_summary"),
    unitSearch: document.getElementById("unit_search"),
    unitList: document.getElementById("unit_list"),
    alertBanner: document.getElementById("api_alert_banner"),
    activeCodeDisplay: document.getElementById("active_code_display"),
    activeClientDisplay: document.getElementById("active_client_display"),
    activeRiskBadge: document.getElementById("active_risk_badge"),
    activeSourceBadge: document.getElementById("active_source_badge"),
    activeRangeDisplay: document.getElementById("active_range_display"),
    kpiDistance: document.getElementById("kpi_distance"),
    kpiDurations: document.getElementById("kpi_durations"),
    kpiTopSpeed: document.getElementById("kpi_top_speed"),
    kpiPointsEvents: document.getElementById("kpi_points_events"),
    kpiOntime: document.getElementById("kpi_ontime"),
    mapEmptyState: document.getElementById("map_empty_state"),
    btnFitBounds: document.getElementById("btn_fit_bounds"),
    btnPlay: document.getElementById("btn_play"),
    btnSpeed: document.getElementById("btn_speed"),
    playbackSlider: document.getElementById("playback_slider"),
    playbackReadout: document.getElementById("playback_readout"),
    telemetryCanvas: document.getElementById("telemetry_canvas"),
    chartTooltip: document.getElementById("chart_tooltip"),
    sensorSeriesSelect: document.getElementById("sensor_series_select"),
    sensorSnapshot: document.getElementById("sensor_snapshot"),
    tabEventsCount: document.getElementById("tab_events_count"),
    quotasTbody: document.getElementById("quotas_tbody"),
    eventsTbody: document.getElementById("events_tbody"),
    eventsSearch: document.getElementById("events_search"),
    eventsTypeFilter: document.getElementById("events_type_filter"),
    btnLoadMoreEvents: document.getElementById("btn_load_more_events"),
    eventsPaginationInfo: document.getElementById("events_pagination_info"),
    segmentsTbody: document.getElementById("segments_tbody"),
    sensorsDetailGrid: document.getElementById("sensors_detail_grid"),
    rawJsonViewer: document.getElementById("raw_json_viewer"),
    btnCopyRaw: document.getElementById("btn_copy_raw"),
    tourBackdrop: document.getElementById("tour_backdrop"),
    tourPopover: document.getElementById("tour_popover"),
    tourStepCounter: document.getElementById("tour_step_counter"),
    tourTitle: document.getElementById("tour_title"),
    tourBody: document.getElementById("tour_body"),
    tourDots: document.getElementById("tour_dots"),
    tourPrev: document.getElementById("tour_prev"),
    tourNext: document.getElementById("tour_next"),
    tourClose: document.getElementById("tour_close"),
  };

  function escapeHtml(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function extractStatsMap(rawStats) {
    const out = {};
    if (Array.isArray(rawStats)) {
      rawStats.forEach((item) => {
        if (item && item.key) out[item.key] = item.value;
      });
    } else if (rawStats && typeof rawStats === "object") {
      Object.assign(out, rawStats);
    }
    return out;
  }

  function formatStatsSummary(rawStats) {
    if (!rawStats) return "-";
    if (Array.isArray(rawStats)) {
      return rawStats.map((s) => `${s.title || s.key}: ${s.value}`).join(" · ") || "-";
    }
    return Object.entries(rawStats).map(([k, v]) => `${k}: ${v}`).join(" · ") || "-";
  }

  function extractTramoTime(node) {
    if (!node) return null;
    if (node.time && typeof node.time === "object") {
      return node.time.formatted || null;
    }
    return typeof node.time === "string" ? node.time : null;
  }

  function haversineKm(lat1, lng1, lat2, lng2) {
    const toRad = (deg) => (deg * Math.PI) / 180;
    const dLat = toRad(lat2 - lat1);
    const dLng = toRad(lng2 - lng1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) ** 2;
    return 6371 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
  }

  function isValidCoordinate(latVal, lngVal) {
    const lat = Number(latVal);
    const lng = Number(lngVal);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return false;
    if (Math.abs(lat) < 0.001 && Math.abs(lng) < 0.001) return false;
    return lat >= -90 && lat <= 90 && lng >= -180 && lng <= 180;
  }

  function formatLocalInput(dateObj) {
    const limaMs = dateObj.getTime() - 5 * 3600 * 1000;
    const d = new Date(limaMs);
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())}T${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
  }

  function toLimaIso(localInputValue) {
    if (!localInputValue) return "";
    return localInputValue.length === 16 ? `${localInputValue}:00-05:00` : `${localInputValue}-05:00`;
  }

  function parseLimaPointToEpoch(tStr) {
    if (!tStr) return NaN;
    const iso = tStr.replace(" ", "T") + "-05:00";
    return Date.parse(iso);
  }

  function parseUtcEventToEpoch(timeStr) {
    if (!timeStr) return NaN;
    const iso = timeStr.includes("T") ? timeStr : timeStr.replace(" ", "T") + "Z";
    return Date.parse(iso);
  }

  function formatEpochInLima(ms) {
    if (!Number.isFinite(ms)) return "-";
    const d = new Date(ms - 5 * 3600 * 1000);
    const pad = (n) => String(n).padStart(2, "0");
    return `${d.getUTCFullYear()}-${pad(d.getUTCMonth() + 1)}-${pad(d.getUTCDate())} ${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}:${pad(d.getUTCSeconds())}`;
  }

  function parseNumericSensor(rawValue) {
    if (rawValue === undefined || rawValue === null) return null;
    const m = String(rawValue).match(/-?\d+(?:\.\d+)?/);
    return m ? parseFloat(m[0]) : null;
  }

  function showAlert(message, tone = "error") {
    if (!message) {
      el.alertBanner.hidden = true;
      el.alertBanner.textContent = "";
      el.alertBanner.className = "alert-banner";
      return;
    }
    el.alertBanner.hidden = false;
    el.alertBanner.className = `alert-banner ${tone === "warn" ? "is-warn" : "is-error"}`;
    el.alertBanner.innerHTML = `<span>${escapeHtml(message)}</span>`;
  }

  function updateConnectionBadge() {
    const isDemo = el.toggleDemo.checked;
    const hasCustomKey = el.inputApiKey.value.trim().length > 0;
    const hasEnv = Boolean(state.config && state.config.hasEnvKey);

    if (isDemo) {
      el.connectionBadge.textContent = "Modo Demo";
      el.connectionBadge.className = "status-pill status-neutral";
    } else if (hasCustomKey || hasEnv) {
      el.connectionBadge.textContent = "API En Vivo";
      el.connectionBadge.className = "status-pill status-ok";
    } else {
      el.connectionBadge.textContent = "Sin API Key";
      el.connectionBadge.className = "status-pill status-warn";
    }
  }

  function applyPreset(presetName) {
    const nowMs = state.config && state.config.serverTimeUtc ? Date.parse(state.config.serverTimeUtc) : Date.now();
    const now = new Date(nowMs);
    if (presetName === "24h") {
      el.inputFrom.value = formatLocalInput(new Date(nowMs - 24 * 3600 * 1000));
      el.inputTo.value = formatLocalInput(now);
    } else if (presetName === "7d") {
      el.inputFrom.value = formatLocalInput(new Date(nowMs - 7 * 24 * 3600 * 1000));
      el.inputTo.value = formatLocalInput(now);
    } else if (presetName === "w44") {
      el.inputFrom.value = "2026-10-31T00:00";
      el.inputTo.value = "2026-11-01T23:59";
    }
  }

  function initMap() {
    if (typeof L === "undefined") {
      el.mapEmptyState.hidden = false;
      el.mapEmptyState.innerHTML = "<p>Mapa Leaflet no disponible (sin acceso a CDN).</p>";
      return;
    }
    state.map = L.map("map_container", { zoomControl: true }).setView([-12.065, -77.04], 12);
    const osmTiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    });
    osmTiles.addTo(state.map);

    state.layers.routes = L.layerGroup().addTo(state.map);
    state.layers.events = L.layerGroup().addTo(state.map);
    state.layers.cursor = L.layerGroup().addTo(state.map);
  }

  async function loadConfig() {
    const res = await fetch("/api/config");
    const cfg = await res.json();
    state.config = cfg;

    if (cfg.hasEnvKey) {
      el.envKeyHint.textContent = `(.env: ${cfg.maskedEnvKey})`;
      el.toggleDemo.checked = false;
    } else {
      el.envKeyHint.textContent = "(sin .env)";
      el.toggleDemo.checked = true;
    }
    updateConnectionBadge();

    if (cfg.portfolio && cfg.portfolio.totalUnits) {
      const p = cfg.portfolio;
      el.portfolioCountBadge.textContent = `${p.totalUnits} uds`;
      el.portfolioSummary.innerHTML = `
        <div class="mini-stat">
          <span class="mini-stat-label">Cumplim.</span>
          <span class="mini-stat-value">${escapeHtml(p.completionRate)}%</span>
        </div>
        <div class="mini-stat">
          <span class="mini-stat-label">Al día</span>
          <span class="mini-stat-value">${escapeHtml(p.riskBuckets.al_dia)}</span>
        </div>
        <div class="mini-stat">
          <span class="mini-stat-label">Atraso alto</span>
          <span class="mini-stat-value">${escapeHtml(p.riskBuckets.atraso_alto)}</span>
        </div>
      `;
    }

    applyPreset("w44");
  }

  async function loadUnits() {
    const params = new URLSearchParams({
      q: state.searchTerm,
      risk: state.riskFilter,
      limit: "500",
      offset: "0",
    });
    const res = await fetch(`/api/units?${params.toString()}`);
    const data = await res.json();
    state.units = data.items || [];
    renderUnitList();

    if (!state.selectedCode && state.units.length > 0) {
      const preferred = state.units.find((u) => u.code === "LRMFIB2429") || state.units[0];
      await selectUnit(preferred.code);
    }
  }

  function renderUnitList() {
    if (!state.units.length) {
      el.unitList.innerHTML = `<div class="muted-hint" style="padding:12px;">Ninguna unidad coincide con el filtro.</div>`;
      return;
    }

    el.unitList.innerHTML = state.units
      .map((u) => {
        const selected = u.code === state.selectedCode ? "is-selected" : "";
        const delayTxt = u.avgDelayDays === null ? "sin datos" : `${u.avgDelayDays}d prom`;
        return `
          <button type="button" class="unit-row ${selected}" data-code="${escapeHtml(u.code)}" role="option" aria-selected="${u.code === state.selectedCode}">
            <div class="unit-row-top">
              <span class="unit-code">${escapeHtml(u.code)}</span>
              <span class="risk-pill risk-${escapeHtml(u.riskBucket)}">${escapeHtml(RISK_LABELS[u.riskBucket] || u.riskBucket)}</span>
            </div>
            <div class="unit-row-meta">
              <span class="mono-text">${escapeHtml(u.client)}</span>
              <span class="mono-text">${escapeHtml(u.onTimeRate)}% · ${escapeHtml(delayTxt)}</span>
            </div>
          </button>
        `;
      })
      .join("");
  }

  async function selectUnit(code) {
    state.selectedCode = code.toUpperCase();
    el.inputCode.value = state.selectedCode;
    renderUnitList();
    await loadUnitQuotas(state.selectedCode);
    await fetchTelemetry(1, false);
  }

  async function loadUnitQuotas(code) {
    try {
      const res = await fetch(`/api/units/${encodeURIComponent(code)}/quotas`);
      if (!res.ok) {
        state.unitDetail = null;
        renderUnitIdentity();
        el.quotasTbody.innerHTML = `<tr><td colspan="9" class="muted-hint">La unidad ${escapeHtml(code)} no figura en el archivo Excel de cuotas.</td></tr>`;
        return;
      }
      const data = await res.json();
      state.unitDetail = data;
      renderUnitIdentity();
      renderQuotasTable();
    } catch {
      state.unitDetail = null;
      renderUnitIdentity();
    }
  }

  function renderUnitIdentity() {
    const code = state.selectedCode || el.inputCode.value.trim().toUpperCase() || "-";
    el.activeCodeDisplay.textContent = code;
    if (state.unitDetail && state.unitDetail.summary) {
      const s = state.unitDetail.summary;
      el.activeClientDisplay.textContent = s.client;
      el.activeRiskBadge.textContent = RISK_LABELS[s.riskBucket] || s.riskBucket;
      el.activeRiskBadge.className = `risk-pill risk-${s.riskBucket}`;
      el.kpiOntime.textContent = `${s.onTimeRate}% (${s.completedCount}/${s.historyCount})`;
    } else {
      el.activeClientDisplay.textContent = "Sin ficha Excel";
      el.activeRiskBadge.textContent = "Externa";
      el.activeRiskBadge.className = "risk-pill status-neutral";
      el.kpiOntime.textContent = "-";
    }
  }

  function renderQuotasTable() {
    if (!state.unitDetail || !state.unitDetail.quotas) {
      el.quotasTbody.innerHTML = "";
      return;
    }

    el.quotasTbody.innerHTML = state.unitDetail.quotas
      .map((q) => {
        const st = QUOTA_STATUS_LABELS[q.status] || { text: q.status, cls: "status-neutral" };
        const blockBadge =
          q.period === "historia"
            ? `<span class="status-pill status-neutral">Historia</span>`
            : `<span class="status-pill status-info">Predecir</span>`;
        const delayTxt = q.delayDays === null ? "-" : `${q.delayDays > 0 ? "+" : ""}${q.delayDays} d`;
        const canQueryWeek = q.expectedDate && q.period === "historia";
        const completedText = q.completedDate || (q.firstPaymentDate ? `1er pago: ${q.firstPaymentDate}` : "Sin pagos");
        return `
          <tr>
            <td class="mono-text">#${escapeHtml(q.quotaNumber)}</td>
            <td class="mono-text">S${escapeHtml(q.isoWeek ?? "-")}</td>
            <td>${blockBadge}</td>
            <td class="mono-text">${escapeHtml(q.expectedDate)}</td>
            <td class="mono-text">${escapeHtml(q.numPayments)}</td>
            <td class="mono-text">${escapeHtml(completedText)}</td>
            <td class="mono-text">${escapeHtml(delayTxt)}</td>
            <td>
              <span class="status-pill ${st.cls}">${escapeHtml(st.text)}</span>
              ${q.comment ? `<div class="muted-hint" style="margin-top:2px;">${escapeHtml(q.comment)}</div>` : ""}
            </td>
            <td>
              ${
                canQueryWeek
                  ? `<button type="button" class="btn btn-ghost btn-xs js-query-week" data-expected="${escapeHtml(q.expectedDate)}">Consultar semana</button>`
                  : `<span class="muted-hint">Post-corte</span>`
              }
            </td>
          </tr>
        `;
      })
      .join("");
  }

  async function fetchTelemetry(page = 1, appendEvents = false) {
    stopPlayback();
    const code = el.inputCode.value.trim().toUpperCase();
    if (!code) return;
    state.selectedCode = code;
    renderUnitIdentity();

    const fromIso = toLimaIso(el.inputFrom.value);
    const toIso = toLimaIso(el.inputTo.value);
    const isDemo = el.toggleDemo.checked;

    const params = new URLSearchParams({
      from: fromIso,
      to: toIso,
      limit: "500",
      page: String(page),
    });
    if (isDemo) params.set("demo", "1");
    const typeFilter = el.eventsTypeFilter.value;
    if (typeFilter && !isDemo) {
      params.set("type", typeFilter);
    }

    const headers = {};
    const key = el.inputApiKey.value.trim();
    if (key && !isDemo) headers["X-API-Key"] = key;

    el.btnFetch.disabled = true;
    showAlert("");

    try {
      const res = await fetch(`/api/tracker/code/${encodeURIComponent(code)}?${params.toString()}`, { headers });
      const data = await res.json();

      if (!res.ok || data.ok === false) {
        const errCode = data.error || `http_${res.status}`;
        const retryAfter = res.headers.get("Retry-After");
        let msg = ERROR_MESSAGES[errCode] || `Error HTTP ${res.status}: ${errCode}`;
        if (retryAfter) msg += ` Retry-After: ${retryAfter}s.`;
        if (data.detail) msg += ` (${data.detail})`;
        showAlert(`[HTTP ${res.status} · ${errCode}] ${msg}`, res.status === 401 ? "warn" : "error");
        if (!appendEvents) {
          el.rawJsonViewer.textContent = JSON.stringify(data, null, 2);
          el.btnExport.disabled = false;
        }
        return;
      }

      if (appendEvents && state.trackerData) {
        const incoming = (data.eventos && data.eventos.items) || [];
        state.allEvents = state.allEvents.concat(incoming);
        state.trackerData.eventos = {
          ...data.eventos,
          items: state.allEvents,
          count: state.allEvents.length,
        };
      } else {
        state.trackerData = data;
        state.allEvents = ((data.eventos && data.eventos.items) || []).slice();
      }

      renderTelemetryResult();
    } catch (err) {
      showAlert(`Error de red conectando con el proxy local: ${err.message}`, "error");
    } finally {
      el.btnFetch.disabled = false;
    }
  }

  function renderTelemetryResult() {
    const data = state.trackerData;
    if (!data) return;

    const isDemo = data._source === "demo";
    el.activeSourceBadge.hidden = false;
    el.activeSourceBadge.textContent = isDemo ? "DEMO (VÍAS LIMA)" : "EN VIVO";
    el.activeSourceBadge.className = `source-pill ${isDemo ? "source-demo" : "source-live"}`;

    el.activeRangeDisplay.textContent = `Rango UTC: ${data.desde || "-"} → ${data.hasta || "-"}`;

    const tramos = (data.historial && data.historial.items) || [];
    const flatPoints = [];
    tramos.forEach((tramo, segIdx) => {
      const pts = tramo.positions || [];
      pts.forEach((p) => {
        const epoch = parseLimaPointToEpoch(p.t);
        const speedNum = parseNumericSensor(p.s) ?? 0;
        const sens = p.sensores || {};
        flatPoints.push({
          ...p,
          segIdx,
          segStatus: tramo.status || "drive",
          segTitle: tramo.title || "",
          epoch,
          speedNum,
          hasValidCoords: isValidCoordinate(p.lat, p.lng),
          extV: parseNumericSensor(sens["Batería Ext"]),
          intV: parseNumericSensor(sens["Batería Int"]),
          signalPct: parseNumericSensor(sens["Potencia Señal"]),
          satsNum: parseNumericSensor(sens["Satelites"]),
        });
      });
    });

    state.flatPoints = flatPoints;
    state.activePointIndex = flatPoints.length ? 0 : -1;

    const stats = extractStatsMap(data.historial && data.historial.stats);
    const speeds = flatPoints.map((p) => p.speedNum);
    const maxSpeed = stats.speed_max || stats.top_speed || (speeds.length ? `${Math.max(...speeds)} km/h` : "-");

    el.kpiDistance.textContent = stats.distance || "-";
    el.kpiDurations.textContent =
      stats.drive_duration || stats.move_duration || stats.stop_duration
        ? `${stats.drive_duration || stats.move_duration || "-"} / ${stats.stop_duration || "-"}`
        : "-";
    el.kpiTopSpeed.textContent = String(maxSpeed);
    el.kpiPointsEvents.textContent = `${flatPoints.length} pts / ${state.allEvents.length} ev`;
    el.tabEventsCount.textContent = String(state.allEvents.length);

    el.btnExport.disabled = false;
    el.rawJsonViewer.textContent = JSON.stringify(data, null, 2);

    renderMap(tramos);
    updatePlaybackControls();
    renderChart();
    setActivePoint(0);
    renderEventsTable();
    renderSegmentsTable(tramos);
  }

  function renderMap(tramos) {
    if (!state.map) return;
    state.layers.routes.clearLayers();
    state.layers.events.clearLayers();
    state.layers.cursor.clearLayers();

    const allLatLngs = [];

    tramos.forEach((tramo) => {
      const pts = tramo.positions || [];
      if (!pts.length) return;
      const validPts = pts
        .filter((p) => isValidCoordinate(p.lat, p.lng))
        .map((p) => [Number(p.lat), Number(p.lng)]);
      if (!validPts.length) return;

      allLatLngs.push(...validPts);
      const isStop = tramo.status === "stop";
      const isEvent = tramo.status === "event";
      const color = isStop ? "#f59e0b" : isEvent ? "#ef4444" : "#0ea5e9";

      // Divide polilíneas si hay un salto > 2.5 km entre reportes consecutivos (evita líneas rectas sobre el mar)
      const chunks = [];
      let currentChunk = [validPts[0]];
      for (let i = 1; i < validPts.length; i++) {
        const prev = validPts[i - 1];
        const curr = validPts[i];
        if (haversineKm(prev[0], prev[1], curr[0], curr[1]) > 2.5) {
          chunks.push(currentChunk);
          currentChunk = [curr];
        } else {
          currentChunk.push(curr);
        }
      }
      chunks.push(currentChunk);

      chunks.forEach((latlngs) => {
        if (latlngs.length >= 2) {
          L.polyline(latlngs, {
            color,
            weight: isStop ? 4 : 3.5,
            opacity: 0.92,
            dashArray: isStop ? "5, 6" : null,
          }).addTo(state.layers.routes);
        }
      });

      if (isStop) {
        const stopTime = extractTramoTime(tramo.start) || (pts[0] && pts[0].t) || "";
        L.circleMarker(validPts[0], {
          radius: 5.5,
          color: "#fef3c7",
          weight: 1.5,
          fillColor: "#f59e0b",
          fillOpacity: 1,
        })
          .bindPopup(`<strong>Parada</strong><br>${escapeHtml(stopTime)}`)
          .addTo(state.layers.routes);
      }
    });

    if (allLatLngs.length) {
      L.circleMarker(allLatLngs[0], {
        radius: 6,
        color: "#22c55e",
        weight: 2,
        fillColor: "#151a22",
        fillOpacity: 1,
      })
        .bindPopup("Inicio del rango")
        .addTo(state.layers.routes);

      L.circleMarker(allLatLngs[allLatLngs.length - 1], {
        radius: 6,
        color: "#38bdf8",
        weight: 2,
        fillColor: "#0ea5e9",
        fillOpacity: 1,
      })
        .bindPopup("Fin del rango")
        .addTo(state.layers.routes);
    }

    state.allEvents.forEach((ev) => {
      if (!isValidCoordinate(ev.latitude, ev.longitude)) return;
      const lat = Number(ev.latitude);
      const lng = Number(ev.longitude);
      const evUtcMs = parseUtcEventToEpoch(ev.time);
      const evLima = formatEpochInLima(evUtcMs);

      const marker = L.circleMarker([lat, lng], {
        radius: 5.5,
        color: "#fecaca",
        weight: 1.5,
        fillColor: "#ef4444",
        fillOpacity: 0.95,
      });
      marker.bindPopup(
        `<div style="font-size:12px;line-height:1.45;">
          <strong>${escapeHtml(ev.type_title || ev.type)}</strong><br>
          <span>${escapeHtml(ev.message || "")}</span><br>
          <span style="color:#94a3b8;">Lima: ${escapeHtml(evLima)} · Vel: ${escapeHtml(ev.speed ?? "-")} km/h</span>
        </div>`
      );
      marker.addTo(state.layers.events);
    });

    el.mapEmptyState.hidden = allLatLngs.length > 0;
    if (allLatLngs.length) {
      state.map.fitBounds(L.latLngBounds(allLatLngs), { padding: [26, 26], maxZoom: 14 });
    }
  }

  function updatePlaybackControls() {
    const count = state.flatPoints.length;
    const hasPts = count > 0;
    el.btnPlay.disabled = !hasPts;
    el.btnSpeed.disabled = !hasPts;
    el.playbackSlider.disabled = !hasPts;
    el.playbackSlider.min = "0";
    el.playbackSlider.max = hasPts ? String(count - 1) : "0";
    el.playbackSlider.value = "0";
    el.playbackReadout.textContent = hasPts ? `Punto 1 / ${count}` : "Punto - / -";
  }

  function setActivePoint(index) {
    const pts = state.flatPoints;
    if (!pts.length || index < 0 || index >= pts.length) {
      el.sensorSnapshot.innerHTML = `<span class="muted-hint">Sin puntos GPS disponibles para este rango.</span>`;
      el.sensorsDetailGrid.innerHTML = `<span class="muted-hint">Sin sensores disponibles.</span>`;
      return;
    }

    state.activePointIndex = index;
    const pt = pts[index];
    el.playbackSlider.value = String(index);
    el.playbackReadout.textContent = `Punto ${index + 1} / ${pts.length} · ${pt.t} · ${pt.speedNum} km/h`;

    if (state.map && state.layers.cursor) {
      state.layers.cursor.clearLayers();
      if (pt.hasValidCoords) {
        L.circleMarker([Number(pt.lat), Number(pt.lng)], {
          radius: 7,
          color: "#ffffff",
          weight: 2,
          fillColor: "#38bdf8",
          fillOpacity: 1,
        }).addTo(state.layers.cursor);
      }
    }

    const sens = pt.sensores || {};
    const snapshotPairs = [
      ["Hora Lima", pt.t],
      ["Velocidad", `${pt.speedNum} km/h`],
    ];
    KEY_SNAPSHOT_SENSORS.forEach((k) => {
      if (sens[k] !== undefined) snapshotPairs.push([k, sens[k]]);
    });

    el.sensorSnapshot.innerHTML = snapshotPairs
      .map(
        ([k, v]) => `
        <span class="snap-kv">
          <span class="snap-k">${escapeHtml(k)}:</span>
          <span class="snap-v">${escapeHtml(v)}</span>
        </span>`
      )
      .join("");

    const sensEntries = Object.entries(sens);
    el.sensorsDetailGrid.innerHTML = sensEntries.length
      ? sensEntries
          .map(
            ([k, v]) => `
            <div class="sensor-card">
              <span class="sensor-card-name">${escapeHtml(k)}</span>
              <span class="sensor-card-val">${escapeHtml(v)}</span>
            </div>`
          )
          .join("")
      : `<span class="muted-hint">Este punto no reportó sensores.</span>`;

    renderChart();
  }

  function stopPlayback() {
    if (state.playTimer) {
      clearInterval(state.playTimer);
      state.playTimer = null;
    }
    el.btnPlay.textContent = "Reproducir";
  }

  function togglePlayback() {
    if (!state.flatPoints.length) return;
    if (state.playTimer) {
      stopPlayback();
      return;
    }
    el.btnPlay.textContent = "Pausar";
    const intervalMs = Math.max(80, Math.round(360 / state.playSpeed));
    state.playTimer = setInterval(() => {
      const next = state.activePointIndex + 1;
      if (next >= state.flatPoints.length) {
        stopPlayback();
        return;
      }
      setActivePoint(next);
    }, intervalMs);
  }

  function renderChart() {
    const canvas = el.telemetryCanvas;
    const rect = canvas.parentElement.getBoundingClientRect();
    const width = Math.max(280, Math.floor(rect.width - 20));
    const height = Math.max(180, Math.floor(rect.height - 16));
    const dpr = window.devicePixelRatio || 1;
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;

    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const pts = state.flatPoints;
    if (pts.length < 2) {
      ctx.fillStyle = "#768497";
      ctx.font = "12px Archivo, sans-serif";
      ctx.fillText("Sin suficientes puntos GPS para trazar la serie temporal.", 16, height / 2);
      state.chartHitBoxes = [];
      return;
    }

    const pad = { top: 20, right: 16, bottom: 26, left: 36 };
    const plotW = width - pad.left - pad.right;
    const plotH = height - pad.top - pad.bottom;

    const epochs = pts.map((p, i) => (Number.isFinite(p.epoch) ? p.epoch : i));
    const minT = Math.min(...epochs);
    const maxT = Math.max(...epochs) || minT + 1;
    const spanT = Math.max(1, maxT - minT);

    const maxSpeed = Math.max(60, ...pts.map((p) => p.speedNum));
    const sensorKey = el.sensorSeriesSelect.value;
    const sensorMap = {
      ext_v: { prop: "extV", label: "Bat Ext (V)" },
      int_v: { prop: "intV", label: "Bat Int (V)" },
      signal: { prop: "signalPct", label: "Señal (%)" },
      sats: { prop: "satsNum", label: "Satélites" },
    };
    const secMeta = sensorMap[sensorKey] || sensorMap.ext_v;
    const secVals = pts.map((p) => p[secMeta.prop]).filter((v) => v !== null && Number.isFinite(v));
    const minSec = secVals.length ? Math.min(...secVals) * 0.95 : 0;
    const maxSec = secVals.length ? Math.max(...secVals) * 1.05 : 100;
    const spanSec = Math.max(0.1, maxSec - minSec);

    ctx.strokeStyle = "#222b37";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#768497";
    ctx.font = "10.5px JetBrains Mono, monospace";

    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (plotH * i) / 4;
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + plotW, y);
      ctx.stroke();
      const spdVal = Math.round(maxSpeed * (1 - i / 4));
      ctx.fillText(String(spdVal), 6, y + 3.5);
    }

    state.allEvents.forEach((ev) => {
      const evMs = parseUtcEventToEpoch(ev.time);
      if (!Number.isFinite(evMs) || evMs < minT || evMs > maxT) return;
      const x = pad.left + ((evMs - minT) / spanT) * plotW;
      ctx.strokeStyle = "rgba(239, 68, 68, 0.42)";
      ctx.beginPath();
      ctx.moveTo(x, pad.top);
      ctx.lineTo(x, pad.top + plotH);
      ctx.stroke();
    });

    const hitBoxes = [];
    ctx.beginPath();
    pts.forEach((p, idx) => {
      const x = pad.left + ((epochs[idx] - minT) / spanT) * plotW;
      const y = pad.top + plotH - (p.speedNum / maxSpeed) * plotH;
      hitBoxes.push({ idx, x, y, pt: p });
      if (idx === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = "#38bdf8";
    ctx.fillText("Vel (km/h)", pad.left, 12);

    if (secVals.length >= 2) {
      ctx.beginPath();
      let started = false;
      pts.forEach((p, idx) => {
        const val = p[secMeta.prop];
        if (val === null || !Number.isFinite(val)) return;
        const x = pad.left + ((epochs[idx] - minT) / spanT) * plotW;
        const y = pad.top + plotH - ((val - minSec) / spanSec) * plotH;
        if (!started) {
          ctx.moveTo(x, y);
          started = true;
        } else {
          ctx.lineTo(x, y);
        }
      });
      ctx.strokeStyle = "#a78bfa";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      ctx.fillStyle = "#a78bfa";
      const labelW = ctx.measureText(secMeta.label).width;
      ctx.fillText(secMeta.label, pad.left + plotW - labelW, 12);
    }

    const active = hitBoxes[state.activePointIndex];
    if (active) {
      ctx.strokeStyle = "rgba(255, 255, 255, 0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(active.x, pad.top);
      ctx.lineTo(active.x, pad.top + plotH);
      ctx.stroke();

      ctx.fillStyle = "#eef2f6";
      ctx.beginPath();
      ctx.arc(active.x, active.y, 4, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.fillStyle = "#768497";
    ctx.fillText((pts[0].t || "").slice(11, 16), pad.left, height - 7);
    const endLabel = (pts[pts.length - 1].t || "").slice(11, 16);
    ctx.fillText(endLabel, pad.left + plotW - 34, height - 7);

    state.chartHitBoxes = hitBoxes;
  }

  function renderEventsTable() {
    const q = el.eventsSearch.value.trim().toLowerCase();
    const typeF = el.eventsTypeFilter.value;
    const filtered = state.allEvents.filter((ev) => {
      if (typeF && ev.type !== typeF) return false;
      if (!q) return true;
      const hay = `${ev.type || ""} ${ev.type_title || ""} ${ev.message || ""}`.toLowerCase();
      return hay.includes(q);
    });

    const evMeta = (state.trackerData && state.trackerData.eventos) || {};
    el.eventsPaginationInfo.textContent = `Mostrando ${filtered.length} de ${state.allEvents.length} cargados · hasMore: ${Boolean(evMeta.hasMore)}`;
    el.btnLoadMoreEvents.hidden = !evMeta.hasMore;

    if (!filtered.length) {
      el.eventsTbody.innerHTML = `<tr><td colspan="8" class="muted-hint">Sin eventos en este rango o filtro.</td></tr>`;
      return;
    }

    el.eventsTbody.innerHTML = filtered
      .map((ev) => {
        const limaStr = formatEpochInLima(parseUtcEventToEpoch(ev.time));
        const addStr = ev.additional && Object.keys(ev.additional).length ? JSON.stringify(ev.additional) : "-";
        const durStr = ev.duration_seconds !== null && ev.duration_seconds !== undefined ? `${ev.duration_seconds}s` : "-";
        const hasCoords = isValidCoordinate(ev.latitude, ev.longitude);
        return `
          <tr>
            <td class="mono-text">${escapeHtml(limaStr)}</td>
            <td class="mono-text muted-hint">${escapeHtml(ev.time || "-")}</td>
            <td><span class="mono-tag">${escapeHtml(ev.type || "-")}</span></td>
            <td>
              <strong>${escapeHtml(ev.type_title || "-")}</strong>
              <div class="muted-hint">${escapeHtml(ev.message || "")}</div>
            </td>
            <td class="mono-text">${escapeHtml(ev.speed ?? "-")} km/h</td>
            <td class="mono-text">${escapeHtml(durStr)}</td>
            <td class="mono-text">${escapeHtml(addStr)}</td>
            <td>
              ${
                hasCoords
                  ? `<button type="button" class="btn btn-ghost btn-xs js-focus-event" data-lat="${escapeHtml(ev.latitude)}" data-lng="${escapeHtml(ev.longitude)}">Ver mapa</button>`
                  : "-"
              }
            </td>
          </tr>
        `;
      })
      .join("");
  }

  function renderSegmentsTable(tramos) {
    if (!tramos.length) {
      el.segmentsTbody.innerHTML = `<tr><td colspan="6" class="muted-hint">Sin tramos registrados.</td></tr>`;
      return;
    }

    el.segmentsTbody.innerHTML = tramos
      .map((t) => {
        const startT = extractTramoTime(t.start) || (t.positions && t.positions[0] && t.positions[0].t) || "-";
        const endT =
          extractTramoTime(t.end) ||
          (t.positions && t.positions.length ? t.positions[t.positions.length - 1].t : "-");
        const ptsCount = (t.positions || []).length;
        const statsTxt = formatStatsSummary(t.stats);
        const pillCls = t.status === "stop" ? "status-warn" : t.status === "event" ? "status-danger" : "status-info";
        return `
          <tr>
            <td><span class="status-pill ${pillCls}">${escapeHtml(t.status || "-")}</span></td>
            <td>${escapeHtml(t.title || "-")}</td>
            <td class="mono-text">${escapeHtml(startT)}</td>
            <td class="mono-text">${escapeHtml(endT)}</td>
            <td class="mono-text">${escapeHtml(ptsCount)}</td>
            <td>${escapeHtml(statsTxt)}</td>
          </tr>
        `;
      })
      .join("");
  }

  /* Walkthrough / Guía interactiva */
  function clearTourHighlight() {
    if (state.tourHighlightEl) {
      state.tourHighlightEl.classList.remove("tour-highlight");
      state.tourHighlightEl = null;
    }
  }

  function positionTourPopover(targetEl) {
    const pop = el.tourPopover;
    const vw = window.innerWidth;
    const vh = window.innerHeight;
    const popRect = pop.getBoundingClientRect();
    const popW = popRect.width || 370;
    const popH = popRect.height || 230;

    if (!targetEl || vw <= 820) {
      pop.style.left = `${Math.max(12, Math.round((vw - popW) / 2))}px`;
      pop.style.top = `${Math.max(12, vh - popH - 14)}px`;
      return;
    }

    const r = targetEl.getBoundingClientRect();
    const margin = 12;
    let left = r.left + 12;
    let top = r.bottom + margin;

    // Si no cabe debajo, intenta arriba; si es un panel lateral, a la derecha
    if (r.width < 360 && r.right + popW + margin < vw) {
      left = r.right + margin;
      top = Math.max(margin, Math.min(r.top + 12, vh - popH - margin));
    } else if (top + popH > vh - margin) {
      const aboveTop = r.top - popH - margin;
      if (aboveTop >= margin) {
        top = aboveTop;
      } else {
        top = Math.max(margin, vh - popH - margin);
      }
    }

    left = Math.max(margin, Math.min(left, vw - popW - margin));
    top = Math.max(margin, Math.min(top, vh - popH - margin));

    pop.style.left = `${Math.round(left)}px`;
    pop.style.top = `${Math.round(top)}px`;
  }

  function openTourStep(index) {
    if (index < 0 || index >= TOUR_STEPS.length) {
      closeTour();
      return;
    }
    state.tourIndex = index;
    const step = TOUR_STEPS[index];

    clearTourHighlight();
    const targetEl = document.querySelector(step.target);
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
      targetEl.classList.add("tour-highlight");
      state.tourHighlightEl = targetEl;
    }

    el.tourBackdrop.hidden = false;
    el.tourPopover.hidden = false;
    el.tourStepCounter.textContent = `Paso ${index + 1} / ${TOUR_STEPS.length}`;
    el.tourTitle.textContent = step.title;
    el.tourBody.innerHTML = step.body;

    el.tourPrev.disabled = index === 0;
    el.tourNext.textContent = index === TOUR_STEPS.length - 1 ? "Finalizar" : "Siguiente";
    el.tourDots.innerHTML = TOUR_STEPS.map((_, i) => `<span class="tour-dot ${i === index ? "is-active" : ""}"></span>`).join("");

    requestAnimationFrame(() => positionTourPopover(targetEl));
  }

  function closeTour() {
    clearTourHighlight();
    state.tourIndex = -1;
    el.tourBackdrop.hidden = true;
    el.tourPopover.hidden = true;
    try {
      localStorage.setItem("mtk_tour_seen", "1");
    } catch {
      // ignore storage errors
    }
  }

  function bindEvents() {
    el.queryForm.addEventListener("submit", (e) => {
      e.preventDefault();
      fetchTelemetry(1, false);
    });

    el.toggleKeyVis.addEventListener("click", () => {
      const show = el.inputApiKey.type === "password";
      el.inputApiKey.type = show ? "text" : "password";
      el.toggleKeyVis.textContent = show ? "Ocultar" : "Ver";
    });

    el.inputApiKey.addEventListener("input", () => {
      if (el.inputApiKey.value.trim().length > 0 && el.toggleDemo.checked) {
        el.toggleDemo.checked = false;
      }
      updateConnectionBadge();
    });

    el.toggleDemo.addEventListener("change", () => {
      updateConnectionBadge();
      fetchTelemetry(1, false);
    });

    document.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        applyPreset(btn.getAttribute("data-preset"));
        fetchTelemetry(1, false);
      });
    });

    let searchTimer = null;
    el.unitSearch.addEventListener("input", () => {
      state.searchTerm = el.unitSearch.value;
      clearTimeout(searchTimer);
      searchTimer = setTimeout(loadUnits, 180);
    });

    document.querySelectorAll(".filter-chip[data-risk]").forEach((chip) => {
      chip.addEventListener("click", () => {
        document.querySelectorAll(".filter-chip[data-risk]").forEach((c) => c.classList.remove("is-active"));
        chip.classList.add("is-active");
        state.riskFilter = chip.getAttribute("data-risk");
        loadUnits();
      });
    });

    el.unitList.addEventListener("click", (e) => {
      const row = e.target.closest(".unit-row[data-code]");
      if (!row) return;
      selectUnit(row.getAttribute("data-code"));
    });

    el.quotasTbody.addEventListener("click", (e) => {
      const btn = e.target.closest(".js-query-week");
      if (!btn) return;
      const expected = btn.getAttribute("data-expected");
      if (!expected) return;
      const endDate = new Date(`${expected}T00:00:00-05:00`);
      const startDate = new Date(endDate.getTime() - 6 * 24 * 3600 * 1000);
      el.inputFrom.value = formatLocalInput(startDate);
      el.inputTo.value = `${expected}T23:59`;
      fetchTelemetry(1, false);
    });

    el.eventsTbody.addEventListener("click", (e) => {
      const btn = e.target.closest(".js-focus-event");
      if (!btn || !state.map) return;
      const lat = Number(btn.getAttribute("data-lat"));
      const lng = Number(btn.getAttribute("data-lng"));
      if (isValidCoordinate(lat, lng)) {
        state.map.setView([lat, lng], 16, { animate: true });
      }
    });

    el.btnFitBounds.addEventListener("click", () => {
      if (!state.map || !state.flatPoints.length) return;
      const coords = state.flatPoints
        .filter((p) => p.hasValidCoords)
        .map((p) => [Number(p.lat), Number(p.lng)]);
      if (coords.length) {
        state.map.fitBounds(L.latLngBounds(coords), { padding: [26, 26], maxZoom: 14 });
      }
    });

    el.btnPlay.addEventListener("click", togglePlayback);
    el.btnSpeed.addEventListener("click", () => {
      state.playSpeed = state.playSpeed === 1 ? 4 : state.playSpeed === 4 ? 8 : 1;
      el.btnSpeed.textContent = `${state.playSpeed}x`;
      if (state.playTimer) {
        stopPlayback();
        togglePlayback();
      }
    });

    el.playbackSlider.addEventListener("input", () => {
      stopPlayback();
      setActivePoint(Number(el.playbackSlider.value));
    });

    el.sensorSeriesSelect.addEventListener("change", renderChart);

    el.telemetryCanvas.addEventListener("mousemove", (e) => {
      if (!state.chartHitBoxes.length) return;
      const rect = el.telemetryCanvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      let nearest = state.chartHitBoxes[0];
      let bestDist = Math.abs(nearest.x - x);
      for (const box of state.chartHitBoxes) {
        const d = Math.abs(box.x - x);
        if (d < bestDist) {
          bestDist = d;
          nearest = box;
        }
      }
      el.chartTooltip.hidden = false;
      el.chartTooltip.textContent = `${nearest.pt.t} · ${nearest.pt.speedNum} km/h`;
    });

    el.telemetryCanvas.addEventListener("mouseleave", () => {
      el.chartTooltip.hidden = true;
    });

    el.telemetryCanvas.addEventListener("click", (e) => {
      if (!state.chartHitBoxes.length) return;
      const rect = el.telemetryCanvas.getBoundingClientRect();
      const x = e.clientX - rect.left;
      let nearest = state.chartHitBoxes[0];
      let bestDist = Math.abs(nearest.x - x);
      for (const box of state.chartHitBoxes) {
        const d = Math.abs(box.x - x);
        if (d < bestDist) {
          bestDist = d;
          nearest = box;
        }
      }
      stopPlayback();
      setActivePoint(nearest.idx);
    });

    document.querySelectorAll(".tab-btn[data-tab]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-tab");
        document.querySelectorAll(".tab-btn").forEach((b) => {
          const active = b === btn;
          b.classList.toggle("is-active", active);
          b.setAttribute("aria-selected", String(active));
        });
        document.querySelectorAll(".tab-panel").forEach((p) => {
          const show = p.id === `panel_${target}`;
          p.hidden = !show;
          p.classList.toggle("is-active", show);
        });
      });
    });

    el.eventsSearch.addEventListener("input", renderEventsTable);
    el.eventsTypeFilter.addEventListener("change", () => {
      if (el.toggleDemo.checked) renderEventsTable();
      else fetchTelemetry(1, false);
    });

    el.btnLoadMoreEvents.addEventListener("click", () => {
      const nextPage = ((state.trackerData && state.trackerData.eventos && state.trackerData.eventos.page) || 1) + 1;
      fetchTelemetry(nextPage, true);
    });

    el.btnExport.addEventListener("click", () => {
      if (!state.trackerData) return;
      const blob = new Blob([JSON.stringify(state.trackerData, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `millennium_${state.selectedCode || "unidad"}.json`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
    });

    el.btnCopyRaw.addEventListener("click", async () => {
      if (!el.rawJsonViewer.textContent) return;
      try {
        await navigator.clipboard.writeText(el.rawJsonViewer.textContent);
        el.btnCopyRaw.textContent = "Copiado";
        setTimeout(() => {
          el.btnCopyRaw.textContent = "Copiar JSON";
        }, 1400);
      } catch {
        // fallback silencioso
      }
    });

    /* Eventos del tutorial y botones contextuales (?) */
    el.btnStartTour.addEventListener("click", () => openTourStep(0));
    document.querySelectorAll("[data-tour-step]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const idx = Number(btn.getAttribute("data-tour-step"));
        openTourStep(Number.isFinite(idx) ? idx : 0);
      });
    });
    el.tourPrev.addEventListener("click", () => openTourStep(state.tourIndex - 1));
    el.tourNext.addEventListener("click", () => {
      if (state.tourIndex >= TOUR_STEPS.length - 1) closeTour();
      else openTourStep(state.tourIndex + 1);
    });
    el.tourClose.addEventListener("click", closeTour);
    el.tourBackdrop.addEventListener("click", closeTour);

    document.addEventListener("keydown", (e) => {
      if (state.tourIndex === -1) return;
      if (e.key === "Escape") closeTour();
      else if (e.key === "ArrowRight") openTourStep(state.tourIndex + 1);
      else if (e.key === "ArrowLeft" && state.tourIndex > 0) openTourStep(state.tourIndex - 1);
    });

    window.addEventListener("resize", () => {
      renderChart();
      if (state.tourIndex >= 0 && state.tourHighlightEl) {
        positionTourPopover(state.tourHighlightEl);
      }
    });
  }

  async function boot() {
    initMap();
    bindEvents();
    await loadConfig();
    await loadUnits();

    let tourSeen = false;
    try {
      tourSeen = localStorage.getItem("mtk_tour_seen") === "1";
    } catch {
      tourSeen = false;
    }
    if (!tourSeen) {
      openTourStep(0);
    }
  }

  boot();
})();
