"""HTTP API + web panel (Home Assistant ingress) of the add-on, port 8099.

GET  /                      web panel (sidebar "Beeline Routes")
GET  /api/status            login check
GET  /api/settings          last-used settings (shared with the MQTT entities)
GET  /api/image             preview map of the last route (PNG)
POST /api/plan  (JSON)      plan a route and (unless "save": false) save it to Beeline

Plan request fields (all optional except start):
  start            "home", a zone name, place name or "lat,lon"
  destination      place/zone name or "lat,lon"   (leave out for a round trip)
  via              list of waypoints (names or "lat,lon"), in order
  loop_minutes     riding time of a round trip (default 90)
  curvy            0 fastest, 1 calm, 2 curvy, 3 extra curvy
  variety          0 off, 1 normal, 2 lots: avoid routes you got recently for the same trip
  avoid_motorways, avoid_tolls, avoid_unpaved, avoid_ferries, avoid_rain, avoid_traffic   true/false
  depart           unix time, ISO time or "HH:MM" (next occurrence); default now
  name             route name in Beeline
  save             default true
"""
import json
import os
import re
import threading
import time
import traceback
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import kaart
import settings
from beeline import Beeline, BeelineError
from mqtt_bridge import Bridge
from planner import History, Planner, geocode

VERSION = "0.2.2"
OPTS = json.load(open("/data/options.json")) if os.path.exists("/data/options.json") else {}
LANG = OPTS.get("language", "nl") if OPTS.get("language") in ("nl", "en") else "en"
IMG = "/media/beeline_routes/route.png"
LOCK = threading.Lock()
B = Beeline(OPTS.get("email", ""), OPTS.get("password", ""))
HIST = History()
BRIDGE = None
PREFIX = (OPTS.get("route_prefix") or "").strip()

T = {
    "nl": {"loop": "rondrit", "to": "naar", "via": "via", "min": "min", "dry": "droog verwacht", "rain": "kans op regen",
           "unknown": "regen onbekend (te ver vooruit)", "traffic": "vertraging door verkeer", "new": "nieuwe route",
           "curvy": ["snelst", "rustig", "bochtig", "extra bochtig"], "saved": "Staat in je Beeline-app"},
    "en": {"loop": "round trip", "to": "to", "via": "via", "min": "min", "dry": "expected dry", "rain": "chance of rain",
           "unknown": "rain unknown (too far ahead)", "traffic": "traffic delay", "new": "new route",
           "curvy": ["fastest", "calm", "curvy", "extra curvy"], "saved": "Saved in your Beeline app"},
}[LANG]


def _named(text):
    """Route name with the optional prefix; otherwise just capitalised."""
    return f"{PREFIX} {text}" if PREFIX else text[:1].upper() + text[1:]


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
    v = str(v).strip()
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", v)
    if m:
        now = datetime.now()
        t = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if t < now - timedelta(minutes=5):
            t += timedelta(days=1)
        return t.timestamp()
    return datetime.fromisoformat(v.replace(" ", "T")).timestamp()


def plan(body):
    start, start_label = geocode(str(body.get("start") or "home"))
    dest, label = (None, None)
    if body.get("destination"):
        dest, label = geocode(str(body["destination"]))
    via_raw = body.get("via") or []
    if isinstance(via_raw, str):
        via_raw = [v for v in re.split(r"[;\n]", via_raw) if v.strip()]
    via, via_labels = [], []
    for v in via_raw[:8]:
        p, lab = geocode(str(v))
        via.append(p)
        via_labels.append(lab)
    req = {"start": start, "dest": dest, "via": via, "loop_minutes": body.get("loop_minutes"),
           "curvy": max(0, min(3, int(body.get("curvy", OPTS.get("default_curvy", 1))))),
           "variety": max(0, min(2, int(body.get("variety", OPTS.get("default_variety", 1))))),
           "depart": _time(body.get("depart"))}
    for k in ("avoid_motorways", "avoid_ferries", "avoid_tolls", "avoid_unpaved", "avoid_rain", "avoid_traffic"):
        v = _bool(body.get(k))
        if v is not None:
            req[k] = v
    with LOCK:
        cands, avoids, target, key = Planner(B, OPTS, HIST).plan(req)
        best = cands[0]
        level = req["curvy"]
        if dest:
            name = body.get("name") or _named(f"{T['to']} {label}")
        elif via:
            name = body.get("name") or _named(f"{T['loop']} {T['via']} {', '.join(via_labels)[:40]}")
        else:
            name = body.get("name") or _named(f"{T['loop']} {int(target / 60)} {T['min']}")
        name = f"{name} ({T['curvy'][level]})"
        saved_id = None
        if _bool(body.get("save"), True):
            saved_id = B.save(best["route"], best["points"], name, avoids, loop=dest is None)
            HIST.add(key, best["cells"], name)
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
    if req["variety"] and best.get("similar", 0) < 0.5:
        parts.append(T["new"])
    return {
        "ok": True, "id": saved_id, "saved": saved_id is not None, "name": name,
        "destination": label, "via": via_labels, "loop": dest is None, "distance_km": km, "duration_min": mins,
        "curvy": level, "curviness": best["curv"], "category": best["category"],
        "rain_mm": best["rain_mm"], "wet_percent": best["wet"], "traffic_delay_min": round(best.get("delay_s", 0) / 60),
        "similar_to_recent": best.get("similar", 0), "avoids": avoids, "image": image, "considered": len(cands),
        "summary": f"{name}: " + ", ".join(parts) + (f". {T['saved']}." if saved_id else "."),
    }


def plan_and_publish(body):
    """Plan from any source; MQTT entities show the result too."""
    if BRIDGE:
        BRIDGE.status(BRIDGE.t["busy"])
    try:
        res = plan(body)
    except BeelineError as e:
        res = {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        res = {"ok": False, "error": f"{type(e).__name__}: {e}"}
    if BRIDGE:
        BRIDGE.result(res)
    return res


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, obj, ctype="application/json; charset=utf-8"):
        b = obj if isinstance(obj, bytes) else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/index.html"):
            html = open(os.path.join(os.path.dirname(__file__), "panel.html"), encoding="utf-8").read()
            return self._send(200, html.replace("{{LANG}}", LANG).encode(), "text/html; charset=utf-8")
        if p == "/api/status":
            try:
                return self._send(200, {"ok": True, "version": VERSION, **B.status()})
            except BeelineError as e:
                return self._send(200, {"ok": False, "error": str(e)})
        if p == "/api/settings":
            return self._send(200, settings.load(OPTS))
        if p == "/api/image":
            try:
                return self._send(200, open(IMG, "rb").read(), "image/png")
            except OSError:
                return self._send(404, {"ok": False, "error": "no route yet"})
        self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        p = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"ok": False, "error": "invalid JSON"})
        if p == "/api/settings":
            s = settings.store(OPTS, body)
            if BRIDGE:
                BRIDGE.publish_state()
            return self._send(200, s)
        if p == "/api/plan":
            return self._send(200, plan_and_publish(body))
        self._send(404, {"ok": False, "error": "not found"})

    def log_message(self, fmt, *args):
        if "/api/plan" in (args[0] if args else ""):
            print("api:", fmt % args)


if __name__ == "__main__":
    print(f"Beeline Routes {VERSION} listening on :8099")
    try:
        BRIDGE = Bridge(OPTS, plan_and_publish, VERSION, IMG)
        BRIDGE.start()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        BRIDGE = None
    ThreadingHTTPServer(("0.0.0.0", 8099), Handler).serve_forever()
