"""HTTP API of the add-on (internal Home Assistant network only, port 8099).

GET  /api/status            -> login check
POST /api/plan  (JSON)      -> plan a route and (unless "save": false) save it to Beeline

Plan request fields (all optional except start):
  start            "lat,lon"
  destination      place name or "lat,lon"   (leave out for a round trip)
  loop_minutes     riding time of a round trip (default 90)
  curvy            0 fastest, 1 calm, 2 curvy, 3 extra curvy
  avoid_motorways, avoid_ferries, avoid_tolls, avoid_unpaved, avoid_rain, avoid_traffic   true/false
  depart           unix time or ISO time (default now)
  name             route name in Beeline
  save             default true
"""
import json
import os
import threading
import time
import traceback
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from beeline import Beeline, BeelineError
from planner import Planner, geocode
import kaart

OPTS = json.load(open("/data/options.json")) if os.path.exists("/data/options.json") else {}
LANG = OPTS.get("language", "nl")
IMG = "/media/beeline_routes/route.png"
LOCK = threading.Lock()
B = Beeline(OPTS.get("email", ""), OPTS.get("password", ""))

T = {
    "nl": {"loop": "Rondrit", "to": "naar", "min": "min", "dry": "droog verwacht", "rain": "kans op regen",
           "unknown": "regen onbekend (te ver vooruit)", "traffic": "vertraging door verkeer",
           "curvy": ["snelst", "rustig", "bochtig", "extra bochtig"], "saved": "Staat in je Beeline-app"},
    "en": {"loop": "Round trip", "to": "to", "min": "min", "dry": "expected dry", "rain": "chance of rain",
           "unknown": "rain unknown (too far ahead)", "traffic": "traffic delay",
           "curvy": ["fastest", "calm", "curvy", "extra curvy"], "saved": "Saved in your Beeline app"},
}[LANG if LANG in ("nl", "en") else "en"]


def _bool(v, default=None):
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "ja", "on", "aan")


def _time(v):
    if v in (None, "", "now", "nu"):
        return time.time()
    if isinstance(v, (int, float)):
        return float(v)
    return datetime.fromisoformat(str(v)).timestamp()


def plan(body):
    start = geocode(str(body["start"]))[0]
    dest, label = (None, None)
    if body.get("destination"):
        dest, label = geocode(str(body["destination"]))
    req = {"start": start, "dest": dest, "loop_minutes": body.get("loop_minutes"),
           "curvy": int(body.get("curvy", OPTS.get("default_curvy", 1))), "depart": _time(body.get("depart"))}
    for k in ("avoid_motorways", "avoid_ferries", "avoid_tolls", "avoid_unpaved", "avoid_rain", "avoid_traffic"):
        v = _bool(body.get(k))
        if v is not None:
            req[k] = v
    with LOCK:
        cands, avoids, target = Planner(B, OPTS).plan(req)
        best = cands[0]
        level = req["curvy"]
        if dest:
            name = body.get("name") or f"Homie {T['to']} {label}"
        else:
            name = body.get("name") or f"Homie {T['loop'].lower()} {int(target / 60)} {T['min']}"
        name = f"{name} ({T['curvy'][level]})"
        saved_id = None
        if _bool(body.get("save"), True):
            saved_id = B.save(best["route"], best["points"], name, avoids, loop=dest is None)
        image = None
        try:
            image = kaart.draw(best["geo"], start, IMG)
        except Exception:  # preview is a nice-to-have
            traceback.print_exc()
    mins = round(best["duration"] / 60)
    km = round(best["distance"] / 1000, 1)
    parts = [f"{km} km, {mins} {T['min']}", T["curvy"][level]]
    if req.get("avoid_rain", True):
        if best["rain_mm"] is None:
            parts.append(T["unknown"])
        elif best["rain_mm"] < 0.2:
            parts.append(T["dry"])
        else:
            parts.append(f"{T['rain']} ({best['rain_mm']} mm)")
    if best.get("delay_s", 0) >= 120:
        parts.append(f"{T['traffic']} ~{round(best['delay_s'] / 60)} {T['min']}")
    return {
        "ok": True, "id": saved_id, "saved": saved_id is not None, "name": name,
        "destination": label, "loop": dest is None, "distance_km": km, "duration_min": mins,
        "curvy": level, "curviness": best["curv"], "category": best["category"],
        "rain_mm": best["rain_mm"], "wet_percent": best["wet"], "traffic_delay_min": round(best.get("delay_s", 0) / 60),
        "avoids": avoids, "image": image, "considered": len(cands),
        "summary": f"{name}: " + ", ".join(parts) + (f". {T['saved']}." if saved_id else "."),
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        b = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/api/status"):
            try:
                self._send(200, {"ok": True, **B.status()})
            except BeelineError as e:
                self._send(200, {"ok": False, "error": str(e)})
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        if not self.path.startswith("/api/plan"):
            return self._send(404, {"ok": False, "error": "not found"})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if not body.get("start"):
                return self._send(400, {"ok": False, "error": "start is required"})
            self._send(200, plan(body))
        except BeelineError as e:
            self._send(200, {"ok": False, "error": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._send(200, {"ok": False, "error": f"{type(e).__name__}: {e}"})

    def log_message(self, fmt, *args):
        print("api:", fmt % args)


if __name__ == "__main__":
    print("Beeline Routes add-on listening on :8099")
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
