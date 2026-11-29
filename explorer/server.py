"""Servidor local y proxy para Millennium Tracker Integrations API v1 + Excel de cuotas."""

from __future__ import annotations

import hashlib
import json
import math
import mimetypes
import os
import random
import re
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import openpyxl

ROOT_DIR = Path(__file__).resolve().parent
STATIC_DIR = ROOT_DIR / "static"
EXCEL_CANDIDATES = [
    ROOT_DIR / "millennium-cuotas-y-pagos-1nov.xlsx",
    ROOT_DIR.parent / "data" / "millennium-cuotas-y-pagos-1nov.xlsx",
    ROOT_DIR.parent / "millennium-cuotas-y-pagos-1nov.xlsx",
]
EXCEL_PATH = next((p for p in EXCEL_CANDIDATES if p.exists()), EXCEL_CANDIDATES[1])
ENV_CANDIDATES = [ROOT_DIR / ".env", ROOT_DIR.parent / ".env"]
ENV_PATH = next((p for p in ENV_CANDIDATES if p.exists()), ENV_CANDIDATES[0])
MTK_BASE_URL = "https://millenniumtracker.com/api/integrations/v1"
LIMA_TZ = timezone(timedelta(hours=-5))
CODE_RE = re.compile(r"^[A-Za-z]{6}[0-9]{4}$")
CUTOFF_DATE = datetime(2026, 11, 1).date()


def load_dotenv(path: Path) -> dict[str, str]:
    """Lee pares clave=valor de un archivo .env sin sobreescribir el entorno existente."""
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            values[key] = val
    return values


def get_env_api_key() -> str:
    """Obtiene MTK_API_KEY desde variables de entorno o archivo .env."""
    env_key = os.environ.get("MTK_API_KEY", "").strip()
    if env_key:
        return env_key
    return load_dotenv(ENV_PATH).get("MTK_API_KEY", "").strip()


def mask_token(token: str) -> str:
    """Enmascara un token para mostrar solo prefijo y últimos 4 caracteres."""
    if not token:
        return ""
    if len(token) <= 8:
        return "****"
    return f"{token[:4]}...{token[-4:]}"


def parse_excel_date(value: Any) -> str | None:
    """Convierte celdas de fecha de Excel a ISO YYYY-MM-DD o devuelve None si es texto marcador."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    text = str(value).strip()
    if not text or text.startswith("Sin pagos") or text.startswith("No completada") or text == "No aplica":
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def parse_optional_int(value: Any) -> int | None:
    """Convierte valores numéricos de atraso a entero o None."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value).strip()
    if not text or text == "No aplica":
        return None
    try:
        return int(float(text))
    except ValueError:
        return None


def classify_quota_status(num_payments: int, completed_date: str | None, comment: str | None, expected_iso: str) -> str:
    """Determina el estado operativo de una cuota según las reglas de Definiciones."""
    expected_dt = datetime.fromisoformat(expected_iso).date()
    if comment == "Refinanciada":
        return "refinanciada"
    if completed_date:
        if comment and comment.startswith("Fraccionada"):
            return "fraccionada_completada"
        return "completada"
    if expected_dt > CUTOFF_DATE:
        return "futura_adelantada" if num_payments > 0 else "por_vencer"
    if num_payments > 0:
        return "fraccionada_en_curso" if (comment and comment.startswith("Fraccionada")) else "parcial"
    return "sin_pagos"


class PortfolioStore:
    """Cache en memoria de las 498 unidades y sus cuotas desde el Excel."""

    def __init__(self, excel_path: Path) -> None:
        self.excel_path = excel_path
        self._lock = threading.Lock()
        self.loaded = False
        self.error: str | None = None
        self.units_by_code: dict[str, dict[str, Any]] = {}
        self.unit_summaries: list[dict[str, Any]] = []
        self.portfolio_stats: dict[str, Any] = {}
        self.dictionary: list[dict[str, str]] = []
        self.definitions: list[dict[str, str]] = []
        self._load()

    def _load(self) -> None:
        if not self.excel_path.exists():
            self.error = f"No se encontró el archivo {self.excel_path.name}"
            return
        try:
            wb = openpyxl.load_workbook(self.excel_path, read_only=True, data_only=True)
            if "Diccionario" in wb.sheetnames:
                ws_dict = wb["Diccionario"]
                for i, row in enumerate(ws_dict.iter_rows(values_only=True)):
                    if i == 0 or not any(row):
                        continue
                    self.dictionary.append({
                        "column": str(row[0] or ""),
                        "description": str(row[1] or ""),
                        "format": str(row[2] or ""),
                        "example": str(row[3] or ""),
                    })

            if "Definiciones" in wb.sheetnames:
                ws_def = wb["Definiciones"]
                for row in ws_def.iter_rows(values_only=True):
                    if not any(row):
                        continue
                    self.definitions.append({
                        "term": str(row[0] or ""),
                        "detail": str(row[1] or ""),
                    })

            ws = wb["Cuotas y pagos"]
            grouped: dict[str, dict[str, Any]] = {}
            for i, row in enumerate(ws.iter_rows(values_only=True)):
                if i == 0:
                    continue
                client = str(row[0] or "").strip()
                code = str(row[1] or "").strip().upper()
                if not client or not code:
                    continue

                quota_num = parse_optional_int(row[2]) or 0
                expected_iso = parse_excel_date(row[3]) or ""
                expected_dt = datetime.fromisoformat(expected_iso).date() if expected_iso else None
                iso_week = expected_dt.isocalendar().week if expected_dt else None
                period = "predecir" if (expected_dt and expected_dt > CUTOFF_DATE) else "historia"

                num_payments = parse_optional_int(row[4]) or 0
                first_pay_iso = parse_excel_date(row[5])
                completed_iso = parse_excel_date(row[6])
                days_to_first = parse_optional_int(row[7])
                delay_days = parse_optional_int(row[8])
                comment = str(row[9]).strip() if row[9] is not None else None
                status = classify_quota_status(num_payments, completed_iso, comment, expected_iso)

                entry = grouped.setdefault(code, {
                    "code": code,
                    "client": client,
                    "quotas": [],
                })
                entry["quotas"].append({
                    "quotaNumber": quota_num,
                    "expectedDate": expected_iso,
                    "isoWeek": iso_week,
                    "period": period,
                    "numPayments": num_payments,
                    "firstPaymentDate": first_pay_iso,
                    "completedDate": completed_iso,
                    "daysToFirstPayment": days_to_first,
                    "delayDays": delay_days,
                    "comment": comment,
                    "status": status,
                })

            summaries: list[dict[str, Any]] = []
            bucket_counts = {"al_dia": 0, "atraso_leve": 0, "atraso_alto": 0}
            total_hist_quotas = 0
            total_hist_completed = 0

            for code, data in sorted(grouped.items()):
                quotas = sorted(data["quotas"], key=lambda q: (q["expectedDate"], q["quotaNumber"]))
                data["quotas"] = quotas
                hist = [q for q in quotas if q["period"] == "historia"]
                pred = [q for q in quotas if q["period"] == "predecir"]

                completed = [q for q in hist if q["status"] in ("completada", "fraccionada_completada")]
                refinanced = [q for q in hist if q["status"] == "refinanciada"]
                unpaid = [q for q in hist if q["status"] == "sin_pagos"]
                partial = [q for q in hist if q["status"] in ("parcial", "fraccionada_en_curso")]
                delays = [q["delayDays"] for q in hist if q["delayDays"] is not None]

                avg_delay = round(sum(delays) / len(delays), 2) if delays else None
                max_delay = max(delays) if delays else None
                last_delay = delays[-1] if delays else None
                on_time_count = sum(1 for d in delays if d <= 0)
                on_time_rate = round((on_time_count / len(hist)) * 100, 1) if hist else 0.0

                if unpaid or partial or (avg_delay is not None and avg_delay > 3) or (max_delay is not None and max_delay >= 7):
                    risk_bucket = "atraso_alto"
                elif (avg_delay is not None and avg_delay > 0) or (max_delay is not None and max_delay > 0):
                    risk_bucket = "atraso_leve"
                else:
                    risk_bucket = "al_dia"

                bucket_counts[risk_bucket] += 1
                total_hist_quotas += len(hist)
                total_hist_completed += len(completed)

                summary = {
                    "code": code,
                    "client": data["client"],
                    "historyCount": len(hist),
                    "predictCount": len(pred),
                    "completedCount": len(completed),
                    "partialCount": len(partial),
                    "unpaidCount": len(unpaid),
                    "refinancedCount": len(refinanced),
                    "avgDelayDays": avg_delay,
                    "maxDelayDays": max_delay,
                    "lastDelayDays": last_delay,
                    "onTimeRate": on_time_rate,
                    "riskBucket": risk_bucket,
                    "firstExpectedDate": hist[0]["expectedDate"] if hist else None,
                    "lastHistoryDate": hist[-1]["expectedDate"] if hist else None,
                }
                data["summary"] = summary
                summaries.append(summary)

            self.units_by_code = grouped
            self.unit_summaries = summaries
            self.portfolio_stats = {
                "totalUnits": len(summaries),
                "totalHistoryQuotas": total_hist_quotas,
                "totalHistoryCompleted": total_hist_completed,
                "completionRate": round((total_hist_completed / total_hist_quotas) * 100, 1) if total_hist_quotas else 0.0,
                "riskBuckets": bucket_counts,
                "cutoffDate": CUTOFF_DATE.isoformat(),
            }
            self.loaded = True
        except Exception as exc:
            self.error = str(exc)

    def query_units(self, q: str = "", risk: str = "all", limit: int = 100, offset: int = 0) -> dict[str, Any]:
        """Filtra y pagina las unidades cargadas del Excel."""
        q_norm = q.strip().upper()
        filtered = self.unit_summaries
        if q_norm:
            filtered = [u for u in filtered if q_norm in u["code"] or q_norm in u["client"]]
        if risk != "all":
            if risk == "refinanced":
                filtered = [u for u in filtered if u["refinancedCount"] > 0]
            elif risk == "unpaid":
                filtered = [u for u in filtered if u["unpaidCount"] > 0 or u["partialCount"] > 0]
            else:
                filtered = [u for u in filtered if u["riskBucket"] == risk]

        total = len(filtered)
        page_items = filtered[offset: offset + limit]
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "items": page_items,
            "portfolio": self.portfolio_stats,
        }

    def get_unit(self, code: str) -> dict[str, Any] | None:
        """Devuelve ficha completa de cuotas para un código de unidad."""
        return self.units_by_code.get(code.strip().upper())


def parse_iso_to_utc(dt_str: str) -> datetime:
    """Interpreta ISO-8601; si no trae zona horaria se asume America/Lima (-05:00)."""
    cleaned = dt_str.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=LIMA_TZ)
    return dt.astimezone(timezone.utc)


LIMA_CORRIDORS: list[list[tuple[float, float]]] = [
    # 1. Eje Av. Javier Prado / La Marina (tierra adentro)
    [
        (-12.0785, -77.0928),
        (-12.0835, -77.0672),
        (-12.0894, -77.0497),
        (-12.0912, -77.0278),
        (-12.0886, -77.0046),
        (-12.0853, -76.9765),
    ],
    # 2. Eje Vía Expresa / Paseo de la República
    [
        (-12.0589, -77.0365),
        (-12.0736, -77.0322),
        (-12.0918, -77.0246),
        (-12.1045, -77.0218),
        (-12.1182, -77.0221),
        (-12.1318, -77.0195),
    ],
    # 3. Eje Panamericana Norte (Caquetá -> Naranjal, incluye zona del ejemplo oficial)
    [
        (-12.0361, -77.0445),
        (-12.0175, -77.0558),
        (-11.9994, -77.0612),
        (-11.9818, -77.0638),
        (-11.9575, -77.0691),
    ],
    # 4. Eje Av. Argentina (Centro -> Faucett, tierra adentro)
    [
        (-12.0448, -77.0468),
        (-12.0462, -77.0645),
        (-12.0479, -77.0821),
        (-12.0504, -77.1012),
        (-12.0531, -77.1165),
    ],
    # 5. Eje Carretera Central (Centro -> Santa Anita -> Ate)
    [
        (-12.0568, -77.0185),
        (-12.0615, -76.9964),
        (-12.0542, -76.9708),
        (-12.0432, -76.9425),
    ],
]


def interpolate_corridor_points(waypoints: list[tuple[float, float]], count: int, reverse: bool, rng: random.Random) -> list[tuple[float, float]]:
    """Interpola coordenadas siguiendo una vía urbana real de Lima sin salir hacia el mar."""
    pts = list(reversed(waypoints)) if reverse else list(waypoints)
    if count <= 1:
        return [pts[0]]
    seg_lengths = [
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    ]
    total_len = sum(seg_lengths) or 1.0
    result: list[tuple[float, float]] = []
    for k in range(count):
        target_d = (k / max(1, count - 1)) * total_len
        acc = 0.0
        lat, lng = pts[-1]
        for idx, seg_len in enumerate(seg_lengths):
            if acc + seg_len >= target_d or idx == len(seg_lengths) - 1:
                t = (target_d - acc) / (seg_len or 1.0)
                t = max(0.0, min(1.0, t))
                lat = pts[idx][0] + (pts[idx + 1][0] - pts[idx][0]) * t
                lng = pts[idx][1] + (pts[idx + 1][1] - pts[idx][1]) * t
                break
            acc += seg_len
        lat += rng.uniform(-0.00012, 0.00012)
        lng += rng.uniform(-0.00012, 0.00012)
        result.append((lat, lng))
    return result


def build_demo_response(code: str, from_str: str, to_str: str, event_type_filter: str = "", limit: int = 500, offset: int = 0, page: int = 1) -> dict[str, Any]:
    """Genera una respuesta sintética fiel al esquema de GET /api/integrations/v1/code/{code}."""
    seed = int(hashlib.sha256(f"{code}:{from_str}:{to_str}".encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)

    now_utc = datetime.now(timezone.utc)
    try:
        from_utc = parse_iso_to_utc(from_str)
    except Exception:
        from_utc = now_utc - timedelta(hours=6)
    try:
        to_utc = min(parse_iso_to_utc(to_str), now_utc)
    except Exception:
        to_utc = now_utc
    if to_utc <= from_utc:
        to_utc = from_utc + timedelta(hours=4)

    span_seconds = min(int((to_utc - from_utc).total_seconds()), 8 * 3600)
    sample_start_utc = to_utc - timedelta(seconds=span_seconds)
    step_sec = max(60, span_seconds // 72)

    odometer = rng.randint(1200, 48000)
    engine_hours = rng.randint(120, 2400)
    operator = rng.choice(["Claro", "Movistar", "Entel"])

    drive_positions_1: list[dict[str, Any]] = []
    stop_positions: list[dict[str, Any]] = []
    drive_positions_2: list[dict[str, Any]] = []

    total_points = max(18, span_seconds // step_sec)
    stop_start_idx = total_points // 3
    stop_end_idx = stop_start_idx + max(4, total_points // 6)
    moving_count = total_points - (stop_end_idx - stop_start_idx)

    corridor = LIMA_CORRIDORS[seed % len(LIMA_CORRIDORS)]
    reverse_dir = bool((seed >> 4) % 2)
    moving_coords = interpolate_corridor_points(corridor, max(2, moving_count), reverse_dir, rng)
    move_cursor = 0
    stop_anchor: tuple[float, float] | None = None

    for idx in range(total_points):
        pt_utc = sample_start_utc + timedelta(seconds=idx * step_sec)
        pt_lima = pt_utc.astimezone(LIMA_TZ)
        is_stopped = stop_start_idx <= idx < stop_end_idx

        if is_stopped:
            speed = 0
            if stop_anchor is None:
                prev_coord = moving_coords[max(0, move_cursor - 1)]
                stop_anchor = prev_coord
            lat = stop_anchor[0] + rng.uniform(-0.00002, 0.00002)
            lng = stop_anchor[1] + rng.uniform(-0.00002, 0.00002)
        else:
            lat, lng = moving_coords[min(move_cursor, len(moving_coords) - 1)]
            move_cursor += 1
            speed = rng.randint(16, 68)
            odometer += max(1, round(speed * (step_sec / 3600)))

        ext_v = round(12.6 + (1.45 if not is_stopped else 0.0) + rng.uniform(-0.15, 0.15), 2)
        int_v = round(4.02 + rng.uniform(-0.08, 0.12), 2)
        sats = rng.randint(11, 21)
        sig = rng.randint(75, 100)

        sensores: dict[str, str] = {
            "Encendido": "OFF" if (is_stopped and idx % 2 == 0) else "ON",
            "Movimiento": "OFF" if is_stopped else "ON",
            "Satelites": str(sats),
            "Batería Ext": f"{ext_v:.2f} v",
            "Batería Int": f"{int_v:.2f} v",
            "Potencia Señal": f"{sig} %",
            "Operador": operator,
            "Horas de motor": f"{engine_hours + idx // 12} hrs",
            "Odómetro Total": f"{odometer} km",
            "GPS / CPU": "Activo",
            "GNSS / GPS": "Con ubicación",
            "Bloqueo": "OFF",
        }
        if not is_stopped and idx == 5:
            sensores["Frenado brusco"] = "1"
        if not is_stopped and idx == total_points - 4:
            sensores["Aceleracion Brusca"] = "1"

        point = {
            "id": 900000 + idx,
            "t": pt_lima.strftime("%Y-%m-%d %H:%M:%S"),
            "s": str(speed),
            "c": "#f59e0b" if is_stopped else "#0ea5e9",
            "lat": round(lat, 6),
            "lng": round(lng, 6),
            "sensores": sensores,
        }
        if idx < stop_start_idx:
            drive_positions_1.append(point)
        elif idx < stop_end_idx:
            stop_positions.append(point)
        else:
            drive_positions_2.append(point)

    items_tramos: list[dict[str, Any]] = []
    for status, title, pts in [
        ("drive", "Conducir", drive_positions_1),
        ("stop", "Detenerse", stop_positions),
        ("drive", "Conducir", drive_positions_2),
    ]:
        if not pts:
            continue
        speeds = [int(p["s"]) for p in pts]
        items_tramos.append({
            "status": status,
            "title": title,
            "start": {
                "time": {"formatted": pts[0]["t"]},
                "coordinates": {"lat": pts[0]["lat"], "lng": pts[0]["lng"]},
            },
            "end": {
                "time": {"formatted": pts[-1]["t"]},
                "coordinates": {"lat": pts[-1]["lat"], "lng": pts[-1]["lng"]},
            },
            "stats": [
                {"key": "speed_max", "title": "Velocidad máxima", "value": f"{max(speeds)} kph"},
                {"key": "duration", "title": "Duración", "value": f"{len(pts) * step_sec // 60} min"},
            ],
            "positions": pts,
        })

    all_pts = drive_positions_1 + stop_positions + drive_positions_2
    event_catalog = [
        ("ignition_on", "Encendido", "Encendido activado", 0, None, {}),
        ("overspeed", "Exceso de velocidad", "Velocidad superó el límite (66 km/h)", 66, None, {"overspeed_speed": 66}),
        ("custom", "Evento personalizado", "Frenado brusco", 38, None, {"io253": 2}),
        ("stop_duration", "Duración de estacionado", "Tiempo detenido mayor a (15 minutos)", 0, 920, {"stop_duration": 15}),
        ("custom", "Evento personalizado", "Aceleracion brusca", 44, None, {"io253": 1}),
        ("zone_in", "Entrar a zona", "Ingreso a zona operativa", 28, None, {"geofence": "Zona Centro"}),
        ("ignition_off", "Apagado", "Encendido apagado", 0, None, {}),
    ]

    demo_events: list[dict[str, Any]] = []
    for idx, (ev_type, ev_title, ev_msg, ev_speed, dur_sec, add_data) in enumerate(event_catalog):
        if event_type_filter and ev_type != event_type_filter:
            continue
        ref_pt = all_pts[min(len(all_pts) - 1, max(0, int((idx + 0.5) * len(all_pts) / len(event_catalog))))]
        ev_lima = datetime.strptime(ref_pt["t"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=LIMA_TZ)
        ev_utc = ev_lima.astimezone(timezone.utc)
        demo_events.append({
            "id": 700100 + idx,
            "type": ev_type,
            "type_title": ev_title,
            "message": ev_msg,
            "time": ev_utc.strftime("%Y-%m-%d %H:%M:%S"),
            "alert_id": 100 + idx,
            "latitude": ref_pt["lat"],
            "longitude": ref_pt["lng"],
            "speed": ev_speed,
            "address": None,
            "duration_seconds": dur_sec,
            "additional": add_data,
        })

    sliced_events = demo_events[offset: offset + limit]
    top_spd = max([int(p["s"]) for p in all_pts] or [0])
    return {
        "ok": True,
        "code": code,
        "desde": from_utc.isoformat(),
        "hasta": to_utc.isoformat(),
        "historial": {
            "stats": [
                {"key": "distance", "title": "Longitud de ruta", "value": f"{round(rng.uniform(18.4, 64.2), 1)} Km"},
                {"key": "drive_duration", "title": "Duración en movimiento", "value": f"{(len(drive_positions_1) + len(drive_positions_2)) * step_sec // 60} min"},
                {"key": "stop_duration", "title": "Duración de estacionado", "value": f"{len(stop_positions) * step_sec // 60} min"},
                {"key": "speed_max", "title": "Velocidad máxima", "value": f"{top_spd} kph"},
            ],
            "items": items_tramos,
        },
        "eventos": {
            "page": page,
            "offset": offset,
            "limit": limit,
            "hasMore": (offset + limit) < len(demo_events),
            "count": len(sliced_events),
            "items": sliced_events,
        },
    }


PORTFOLIO = PortfolioStore(EXCEL_PATH)
HTTP_CLIENT = httpx.Client(timeout=60.0, follow_redirects=True)


class AppHandler(BaseHTTPRequestHandler):
    """Manejador HTTP para la UI estática, catálogo Excel y proxy de Millennium Tracker."""

    server_version = "MillenniumExplorer/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_json(self, status: int, payload: Any, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json(404, {"ok": False, "error": "not_found"})
            return
        mime, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        qs = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return

        if path == "/api/health":
            self._send_json(200, {"ok": True, "excelLoaded": PORTFOLIO.loaded})
            return

        if path == "/api/config":
            env_key = get_env_api_key()
            now_utc = datetime.now(timezone.utc)
            self._send_json(200, {
                "ok": True,
                "hasEnvKey": bool(env_key),
                "maskedEnvKey": mask_token(env_key),
                "excelLoaded": PORTFOLIO.loaded,
                "excelError": PORTFOLIO.error,
                "portfolio": PORTFOLIO.portfolio_stats,
                "dictionary": PORTFOLIO.dictionary,
                "definitions": PORTFOLIO.definitions,
                "apiBaseUrl": MTK_BASE_URL,
                "serverTimeUtc": now_utc.isoformat(),
                "serverTimeLima": now_utc.astimezone(LIMA_TZ).isoformat(),
            })
            return

        if path == "/api/units":
            q = qs.get("q", [""])[0]
            risk = qs.get("risk", ["all"])[0]
            try:
                limit = max(1, min(500, int(qs.get("limit", ["120"])[0])))
                offset = max(0, int(qs.get("offset", ["0"])[0]))
            except ValueError:
                self._send_json(400, {"ok": False, "error": "invalid_pagination"})
                return
            self._send_json(200, PORTFOLIO.query_units(q=q, risk=risk, limit=limit, offset=offset))
            return

        if path.startswith("/api/units/") and path.endswith("/quotas"):
            parts = path.strip("/").split("/")
            if len(parts) != 4:
                self._send_json(404, {"ok": False, "error": "not_found"})
                return
            code = parts[2].upper()
            unit = PORTFOLIO.get_unit(code)
            if not unit:
                self._send_json(404, {"ok": False, "error": "unit_not_in_excel", "code": code})
                return
            self._send_json(200, {"ok": True, **unit})
            return

        if path.startswith("/api/tracker/code/"):
            code = path[len("/api/tracker/code/"):].strip("/").upper()
            from_val = qs.get("from", [""])[0]
            to_val = qs.get("to", [""])[0]
            limit_val = qs.get("limit", ["500"])[0]
            page_val = qs.get("page", ["1"])[0]
            offset_val = qs.get("offset", [""])[0]
            type_val = qs.get("type", [""])[0]
            demo_mode = qs.get("demo", ["0"])[0] == "1"

            if demo_mode:
                if not CODE_RE.match(code):
                    self._send_json(422, {"ok": False, "error": "invalid_code", "_source": "demo"})
                    return
                if not from_val or not to_val:
                    self._send_json(422, {"ok": False, "error": "date_filter_required", "_source": "demo"})
                    return
                payload = build_demo_response(
                    code=code,
                    from_str=from_val,
                    to_str=to_val,
                    event_type_filter=type_val,
                    limit=int(limit_val) if limit_val.isdigit() else 500,
                    offset=int(offset_val) if offset_val.isdigit() else 0,
                    page=int(page_val) if page_val.isdigit() else 1,
                )
                payload["_source"] = "demo"
                self._send_json(200, payload)
                return

            header_key = (self.headers.get("X-API-Key") or "").strip()
            api_key = header_key or get_env_api_key()
            if not api_key:
                self._send_json(401, {
                    "ok": False,
                    "error": "missing_api_key",
                    "detail": "Configura MTK_API_KEY en .env o ingresa tu token en la interfaz (o activa Modo Demo).",
                })
                return

            upstream_params: dict[str, str] = {}
            if from_val:
                upstream_params["from"] = from_val
            if to_val:
                upstream_params["to"] = to_val
            if limit_val:
                upstream_params["limit"] = limit_val
            if page_val:
                upstream_params["page"] = page_val
            if offset_val:
                upstream_params["offset"] = offset_val
            if type_val:
                upstream_params["type"] = type_val

            url = f"{MTK_BASE_URL}/code/{code}"
            try:
                resp = HTTP_CLIENT.get(url, params=upstream_params, headers={"X-API-Key": api_key, "Accept": "application/json"})
                pass_headers: dict[str, str] = {}
                for h in ("Retry-After", "X-RateLimit-Limit", "X-RateLimit-Remaining"):
                    if h in resp.headers:
                        pass_headers[h] = resp.headers[h]
                try:
                    data = resp.json()
                    if isinstance(data, dict):
                        data["_source"] = "live"
                        data["_httpStatus"] = resp.status_code
                except ValueError:
                    data = {
                        "ok": False,
                        "error": "invalid_upstream_json",
                        "rawText": resp.text[:1000],
                        "_source": "live",
                        "_httpStatus": resp.status_code,
                    }
                self._send_json(resp.status_code, data, extra_headers=pass_headers)
            except httpx.TimeoutException:
                self._send_json(504, {"ok": False, "error": "upstream_timeout"})
            except httpx.RequestError as exc:
                self._send_json(502, {"ok": False, "error": "upstream_connection_error", "detail": str(exc)})
            return

        self._send_json(404, {"ok": False, "error": "not_found"})


def main() -> None:
    """Inicia el servidor local HTTP multi-hilo."""
    env_vars = load_dotenv(ENV_PATH)
    port = int(os.environ.get("PORT", env_vars.get("PORT", "8787")))
    server = ThreadingHTTPServer(("127.0.0.1", port), AppHandler)
    print(f"Millennium Explorer corriendo en http://127.0.0.1:{port}", flush=True)
    print(f"Excel cargado: {PORTFOLIO.loaded} ({PORTFOLIO.portfolio_stats.get('totalUnits', 0)} unidades)", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
