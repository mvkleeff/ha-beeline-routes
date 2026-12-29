"""One planning run: places -> candidates -> best route -> (save) -> preview map. Blocking; run in an executor."""
import os
import re
import time
import traceback
from datetime import datetime, timedelta

from . import kaart
from .beeline import BeelineError
from .planner import Planner, geocode

TEXT = {
    "nl": {"loop": "rondrit", "to": "naar", "via": "via", "min": "min", "dry": "droog verwacht", "rain": "kans op regen",
           "unknown": "regen onbekend (te ver vooruit)", "traffic": "vertraging door verkeer", "new": "nieuwe route",
           "curvy": ["snelst", "rustig", "bochtig", "extra bochtig"], "saved": "Staat in je Beeline-app"},
    "en": {"loop": "round trip", "to": "to", "via": "via", "min": "min", "dry": "expected dry", "rain": "chance of rain",
           "unknown": "rain unknown (too far ahead)", "traffic": "traffic delay", "new": "new route",
           "curvy": ["fastest", "calm", "curvy", "extra curvy"], "saved": "Saved in your Beeline app"},
}
AVOID_KEYS = ("avoid_motorways", "avoid_ferries", "avoid_tolls", "avoid_unpaved", "avoid_rain", "avoid_traffic")


def to_bool(v, default=None):
    if v is None or v == "":
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ("1", "true", "yes", "ja", "on", "aan")


def to_time(v):
    if v in (None, "", "now", "nu"):
        return time.time()
    if isinstance(v, datetime):
        return v.timestamp()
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


def split_via(v):
    if not v:
        return []
    if isinstance(v, str):
        v = re.split(r"[;\n]", v)
    return [str(x).strip() for x in v if str(x).strip()][:8]


def plan(client, history, opts, body, *, zones, lang, data_dir, image_path):
    """Returns the result dict (always; ok False with error on failure)."""
    T = TEXT.get(lang, TEXT["en"])
    prefix = (opts.get("route_prefix") or "").strip()

    def named(text):
        return f"{prefix} {text}" if prefix else text[:1].upper() + text[1:]

    try:
        geo_cache = os.path.join(data_dir, "geocode.json")
        start, _ = geocode(str(body.get("start") or "home"), cache_file=geo_cache, zones=zones)
        dest, label = (None, None)
        if body.get("destination"):
            dest, label = geocode(str(body["destination"]), cache_file=geo_cache, zones=zones)
        via, via_labels = [], []
        for v in split_via(body.get("via")):
            p, lab = geocode(v, cache_file=geo_cache, zones=zones)
            via.append(p)
            via_labels.append(lab)
        req = {"start": start, "dest": dest, "via": via, "loop_minutes": body.get("loop_minutes"),
               "curvy": max(0, min(3, int(body.get("curvy", opts.get("default_curvy", 1))))),
               "variety": max(0, min(2, int(body.get("variety", opts.get("default_variety", 1))))),
               "depart": to_time(body.get("depart"))}
        for k in AVOID_KEYS:
            v = to_bool(body.get(k))
            if v is not None:
                req[k] = v
        cands, avoids, target, key = Planner(client, opts, history).plan(req)
        best, level = cands[0], req["curvy"]
        if dest:
            name = body.get("name") or named(f"{T['to']} {label}")
        elif via:
            name = body.get("name") or named(f"{T['loop']} {T['via']} {', '.join(via_labels)[:40]}")
        else:
            name = body.get("name") or named(f"{T['loop']} {int(target / 60)} {T['min']}")
        name = f"{name} ({T['curvy'][level]})"
        saved_id = None
        if to_bool(body.get("save"), True):
            saved_id = client.save(best["route"], best["points"], name, avoids, loop=dest is None)
            history.add(key, best["cells"], name)
        image = None
        try:
            os.makedirs(os.path.dirname(image_path), exist_ok=True)
            image = kaart.draw(best["geo"], start, image_path, cache=os.path.join(data_dir, "tiles"))
        except Exception:  # noqa: BLE001 - preview is a nice-to-have
            traceback.print_exc()
    except BeelineError as e:
        return {"ok": False, "error": str(e)}
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
    mins, km = round(best["duration"] / 60), round(best["distance"] / 1000, 1)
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
