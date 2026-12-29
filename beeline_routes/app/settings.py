"""Last-used planning settings, shared by the web panel and the MQTT entities."""
import json
import threading

PATH = "/data/settings.json"
_LOCK = threading.Lock()


def defaults(opts):
    return {
        "start": "", "destination": "", "via": "", "loop_minutes": 90,
        "curvy": int(opts.get("default_curvy", 1)), "variety": int(opts.get("default_variety", 1)),
        "avoid_motorways": bool(opts.get("default_avoid_motorways", True)),
        "avoid_tolls": bool(opts.get("default_avoid_tolls", True)),
        "avoid_unpaved": bool(opts.get("default_avoid_unpaved", True)),
        "avoid_ferries": bool(opts.get("default_avoid_ferries", False)),
        "avoid_rain": True, "avoid_traffic": bool(opts.get("tomtom_api_key")),
        "save": True, "depart": "", "name": "",
    }


def load(opts):
    d = defaults(opts)
    try:
        d.update({k: v for k, v in json.load(open(PATH)).items() if k in d})
    except (OSError, ValueError):
        pass
    return d


def store(opts, changes):
    with _LOCK:
        d = load(opts)
        d.update({k: v for k, v in changes.items() if k in d})
        with open(PATH, "w") as f:
            json.dump(d, f)
        return d


def to_request(s):
    """Settings -> /api/plan body (empty fields left out)."""
    body = {k: s[k] for k in ("curvy", "variety", "avoid_motorways", "avoid_tolls", "avoid_unpaved",
                              "avoid_ferries", "avoid_rain", "avoid_traffic", "save")}
    body["start"] = s.get("start") or "home"
    if s.get("destination"):
        body["destination"] = s["destination"]
    else:
        body["loop_minutes"] = int(s.get("loop_minutes") or 90)
    via = [v.strip() for v in str(s.get("via") or "").replace("\n", ";").split(";") if v.strip()]
    if via:
        body["via"] = via
    if s.get("depart"):
        body["depart"] = s["depart"]
    if s.get("name"):
        body["name"] = s["name"]
    return body
