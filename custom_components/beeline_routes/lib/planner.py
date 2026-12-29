"""Route planning on top of Beeline's routing: candidates, curviness, rain and traffic."""
import json
import os
import math
import time
import urllib.parse

from .beeline import BeelineError, decode_polyline, http

R_EARTH = 6371.0
# max travel time vs. the fastest route (A-to-B) and weight of curviness, per curvy level
MAX_FACTOR = {0: 1.15, 1: 1.35, 2: 1.6, 3: 2.0}
CURVE_WEIGHT = {0: 0.0, 1: 0.35, 2: 0.9, 3: 1.6}
CALM = {"relaxed", "fun", "quiet", "balanced", "leisure"}
UA = {"User-Agent": "ha-beeline-routes/0.2 (Home Assistant integration)"}


# ---------------------------------------------------------------- geometry helpers
def dist_km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * R_EARTH * math.asin(math.sqrt(h))


def bearing(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    y = math.sin(lo2 - lo1) * math.cos(la2)
    x = math.cos(la1) * math.sin(la2) - math.sin(la1) * math.cos(la2) * math.cos(lo2 - lo1)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def move(p, brg, km):
    la1, lo1, b, d = math.radians(p[0]), math.radians(p[1]), math.radians(brg), km / R_EARTH
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return (round(math.degrees(la2), 5), round(math.degrees(lo2), 5))


def geometry(route):
    """[(lat, lon, seconds_from_start)] for the whole route."""
    out, t = [], 0.0
    for leg in route["legs"]:
        for p in leg:
            tr = p.get("track")
            if not tr:
                continue
            pts = decode_polyline(tr, 5)
            if pts and abs(pts[0][0] - p["latitude"]) > 0.5:
                pts = decode_polyline(tr, 6)
            durs = p.get("durations") or []
            for i, c in enumerate(pts):
                if i > 0:
                    t += durs[i - 1] if i - 1 < len(durs) else 0
                if not out or (out[-1][0], out[-1][1]) != c:
                    out.append((c[0], c[1], t))
    total = route.get("duration") or 0
    if out and out[-1][2] <= 0 and total:  # no per-segment durations: spread by distance
        cum = [0.0]
        for a, b in zip(out, out[1:]):
            cum.append(cum[-1] + dist_km(a, b))
        out = [(a[0], a[1], total * c / (cum[-1] or 1)) for a, c in zip(out, cum)]
    return out


def curviness(geo):
    """Degrees of heading change per km, ignoring junction turns. Straight ~20, curvy roads 100+."""
    pts, last = [], None
    for la, lo, _ in geo:
        if last is None or dist_km(last, (la, lo)) >= 0.03:
            pts.append((la, lo))
            last = (la, lo)
    if len(pts) < 3:
        return 0.0
    tot_turn, tot_km = 0.0, 0.0
    prev = bearing(pts[0], pts[1])
    for a, b in zip(pts[1:], pts[2:]):
        brg = bearing(a, b)
        d = abs((brg - prev + 180) % 360 - 180)
        if 4 <= d <= 100:
            tot_turn += d
        tot_km += dist_km(a, b)
        prev = brg
    return round(tot_turn / tot_km, 1) if tot_km else 0.0


def overlap(geo, start, cell_km=0.12, skip_km=1.5):
    """Share (0..1) of the route that rides a stretch already ridden (out-and-back spurs)."""
    seen, dup, tot, last = {}, 0, 0, None
    k = cell_km / 111.0
    for i, (la, lo, _) in enumerate(geo):
        if last is not None and dist_km(last, (la, lo)) < cell_km / 2:
            continue
        last = (la, lo)
        if dist_km(start, (la, lo)) < skip_km:
            continue
        cell = (round(la / k), round(lo / (k / math.cos(math.radians(la)))))
        tot += 1
        if cell in seen and i - seen[cell] > 8:
            dup += 1
        seen.setdefault(cell, i)
    return round(dup / tot, 3) if tot else 0.0


def samples(geo, every_s=360, max_n=40):
    if not geo:
        return []
    total = geo[-1][2]
    step = max(every_s, total / max_n) if total else every_s
    out, nxt = [], 0.0
    for la, lo, t in geo:
        if t >= nxt:
            out.append((la, lo, t))
            nxt = t + step
    return out


# ---------------------------------------------------------------- rain and traffic
def rain_for(cands, depart):
    """Fill c['rain_mm'] / c['wet'] using Open-Meteo ICON-D2 precipitation per 15 minutes."""
    pts = []
    for ci, c in enumerate(cands):
        for la, lo, t in c["samples"]:
            pts.append((ci, round(la, 2), round(lo, 2), depart + t))
    if not pts:
        return
    horizon = max(p[3] for p in pts) - time.time()
    if horizon > 47 * 3600:
        for c in cands:
            c["rain_mm"] = None
        return
    n = min(192, int(horizon // 900) + 3)
    uniq = sorted({(p[1], p[2]) for p in pts})
    data = {}
    for i in range(0, len(uniq), 80):
        part = uniq[i:i + 80]
        q = urllib.parse.urlencode({"latitude": ",".join(str(a) for a, _ in part),
                                    "longitude": ",".join(str(b) for _, b in part),
                                    "minutely_15": "precipitation", "models": "icon_d2",
                                    "forecast_minutely_15": n, "timeformat": "unixtime"})
        s, d = http("https://api.open-meteo.com/v1/forecast?" + q, headers=UA, timeout=40)
        if s != 200:
            raise BeelineError(f"weather forecast failed ({s})")
        if isinstance(d, dict):
            d = [d]
        for (a, b), item in zip(part, d):
            m = item["minutely_15"]
            data[(a, b)] = list(zip(m["time"], m["precipitation"]))
    for c in cands:
        c["rain_mm"], wet, tot = 0.0, 0, 0
    per = {}
    for ci, a, b, ts in pts:
        series = data.get((a, b)) or []
        mm = 0.0
        for t0, v in series:
            if t0 <= ts < t0 + 900:
                mm = v or 0.0
                break
        per.setdefault(ci, []).append(mm)
    for ci, vals in per.items():
        c = cands[ci]
        c["rain_mm"] = round(sum(vals) * (c["duration"] / 900) / max(len(vals), 1), 1)  # mm while riding
        c["wet"] = round(100 * sum(1 for v in vals if v >= 0.1) / len(vals))


def traffic_for(cands, key, max_points=8):
    """Fill c['delay_s'] using TomTom traffic flow on points along the route."""
    for c in cands:
        pts = c["samples"][:: max(1, len(c["samples"]) // max_points)][:max_points]
        ratios = []
        for la, lo, _ in pts:
            s, d = http(f"https://api.tomtom.com/traffic/services/4/flowSegmentData/absolute/10/json?"
                        f"point={la:.5f},{lo:.5f}&unit=KMPH&key={key}", headers=UA, timeout=20)
            f = d.get("flowSegmentData") if s == 200 and isinstance(d, dict) else None
            if f and f.get("currentSpeed") and f.get("freeFlowSpeed"):
                ratios.append(max(1.0, f["freeFlowSpeed"] / max(f["currentSpeed"], 1)))
        c["delay_s"] = round(c["duration"] * (sum(ratios) / len(ratios) - 1)) if ratios else 0


# ---------------------------------------------------------------- candidates
def _leg_variants(points, level, rain, rnd, variety):
    """Variants of a fixed point list (start, via..., end): detours on one leg at a time."""
    fr = {0: [], 1: [0.15], 2: [0.15, 0.3], 3: [0.2, 0.35, 0.5]}[level]
    if rain and 0.25 not in fr:
        fr = fr + [0.25]
    if variety:  # a few random detours so the same trip is not always ridden the same way
        fr = fr + [round(rnd.uniform(0.12, 0.45), 2) for _ in range(1 + variety)]
    out = [list(points)]
    legs = sorted(range(len(points) - 1), key=lambda i: -dist_km(points[i], points[i + 1]))[:3]
    for i in legs:
        a, b = points[i], points[i + 1]
        d = dist_km(a, b)
        if d < 3:
            continue
        brg = bearing(a, b)
        for f in fr:
            t = rnd.uniform(0.35, 0.65) if variety else 0.5
            mid = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
            for side in (90, -90):
                out.append(points[:i + 1] + [move(mid, brg + side, d * f)] + points[i + 1:])
        if level == 3 and len(points) == 2:
            for side in (90, -90):
                p1, p2 = move(a, brg, d / 3), move(a, brg, 2 * d / 3)
                out.append([a, move(p1, brg + side, d * 0.3), move(p2, brg + side, d * 0.3), b])
    # keep the request count sane: base first, then a spread of the others
    if len(out) > 12:
        rest = out[1:]
        rnd.shuffle(rest)
        out = [out[0]] + rest[:11]
    return out


def _loop_points(start, brg, km_straight, level):
    if level >= 3:  # four-sided loop: more variety
        a = km_straight / 3.69
        return [start, move(start, brg - 50, a), move(start, brg, a), move(start, brg + 50, a), start]
    a = km_straight / 3.147
    return [start, move(start, brg - 35, a), move(start, brg + 35, a), start]


# ---------------------------------------------------------------- history (variety)
def cells(geo, km=0.3):
    k = km / 111.0
    return {f"{round(la / k)}:{round(lo / (k / math.cos(math.radians(la))))}" for la, lo, _ in geo[::3]}


def trip_key(points, loop):
    r = lambda p: f"{p[0]:.2f},{p[1]:.2f}"
    return ("loop:" + r(points[0])) if loop else (r(points[0]) + ">" + r(points[-1]))


class History:
    def __init__(self, path="/data/history.json", keep_days=120, per_key=15):
        self.path, self.keep, self.per_key = path, keep_days * 86400, per_key
        try:
            self.items = json.load(open(path))
        except (OSError, ValueError):
            self.items = []

    def similarity(self, key, cs):
        best = 0.0
        now = time.time()
        for it in self.items:
            if it["key"] == key and now - it["ts"] < self.keep and cs:
                other = set(it["cells"])
                best = max(best, len(cs & other) / max(len(cs | other), 1))
        return round(best, 3)

    def add(self, key, cs, name):
        now = time.time()
        self.items = [i for i in self.items if now - i["ts"] < self.keep]
        self.items.append({"ts": now, "key": key, "cells": sorted(cs), "name": name})
        same = [i for i in self.items if i["key"] == key]
        if len(same) > self.per_key:
            drop = same[0]
            self.items.remove(drop)
        with open(self.path, "w") as f:
            json.dump(self.items, f)


# ---------------------------------------------------------------- planner
VARIETY_WEIGHT = {0: 0.0, 1: 1.5, 2: 4.0}


class Planner:
    def __init__(self, beeline, opts, history=None):
        self.b, self.o = beeline, opts
        self.h = history or History()

    def _route_all(self, pointsets, avoids, seen=None):
        cands, seen = [], (set() if seen is None else seen)
        for pts in pointsets:
            try:
                rs = self.b.routes(pts, avoids)
            except BeelineError:
                continue
            for r in rs:
                geo = geometry(r)
                sig = (round(r["distance"] / 200), round(r["duration"] / 60))
                if sig in seen:
                    continue
                seen.add(sig)
                cands.append({"overlap": overlap(geo, pts[0]), "route": r, "points": pts, "duration": r["duration"],
                              "distance": r["distance"], "category": r.get("category"), "geo": geo,
                              "curv": curviness(geo), "cells": cells(geo), "samples": samples(geo),
                              "rain_mm": None, "wet": None, "delay_s": 0, "similar": 0.0})
        return cands

    def plan(self, req):
        import random
        o = self.o
        start, dest, via = req["start"], req.get("dest"), list(req.get("via") or [])
        level = int(req.get("curvy", o.get("default_curvy", 1)))
        variety = int(req.get("variety", o.get("default_variety", 1)))
        avoid_rain = req.get("avoid_rain", True)
        avoid_traffic = req.get("avoid_traffic", True) and bool(o.get("tomtom_api_key"))
        depart = req.get("depart") or time.time()
        defaults = {"avoid_motorways": True, "avoid_tolls": True, "avoid_unpaved": True, "avoid_ferries": False}
        avoids = [a for a, k in (("motorways", "avoid_motorways"), ("ferries", "avoid_ferries"),
                                 ("tolls", "avoid_tolls"), ("unpaved", "avoid_unpaved"))
                  if req.get(k, o.get("default_" + k, defaults[k]))]
        rnd = random.Random(time.time_ns()) if variety else random.Random(1)
        loop = dest is None
        target = None
        if not loop or via:
            end = dest if dest else start
            base = [start] + via + [end]
            cands = self._route_all(_leg_variants(base, level, avoid_rain, rnd, variety), avoids)
            if not cands:
                raise BeelineError("no route found")
            fastest = min(c["duration"] for c in cands)
            cands = [c for c in cands if c["duration"] <= fastest * MAX_FACTOR[level] * (1.15 if variety == 2 else 1)] or cands
        else:
            minutes = int(req.get("loop_minutes") or 90)
            target = minutes * 60
            km = o.get("moto_speed_kmh", 55) * minutes / 60 / (1.25 + 0.1 * level)
            turn = rnd.uniform(0, 45) if variety else 0
            dirs = [(b + turn) % 360 for b in (0, 45, 90, 135, 180, 225, 270, 315)]
            seen = set()
            cands = self._route_all([_loop_points(start, b, km * (rnd.uniform(0.9, 1.1) if variety else 1), level)
                                     for b in dirs], avoids, seen)
            if not cands:
                raise BeelineError("no round trip found")
            best = sorted(cands, key=lambda c: abs(c["duration"] - target))[:3 + variety]
            again = []
            for c in best:
                f = max(0.5, min(1.8, target / max(c["duration"], 60)))
                again.append([start] + [move(start, bearing(start, p), dist_km(start, p) * f) for p in c["points"][1:-1]] + [start])
            cands += self._route_all(again, avoids, seen)
            fastest = min(c["duration"] for c in cands)
        key = trip_key([start] + ([dest] if dest else [start]), loop and not via)
        for c in cands:
            c["similar"] = self.h.similarity(key, c["cells"])
        if avoid_rain:
            rain_for(cands, depart)
        if avoid_traffic and abs(depart - time.time()) < 2700:
            top = sorted(cands, key=lambda c: self._score(c, level, target, fastest, avoid_rain, False, variety))[:4]
            traffic_for(top, o["tomtom_api_key"])
        clean = [c for c in cands if c["overlap"] <= 0.05]
        if clean:
            cands = clean
        for c in cands:
            c["score"] = self._score(c, level, target, fastest, avoid_rain, avoid_traffic, variety)
        cands.sort(key=lambda c: c["score"])
        return cands, avoids, target, key

    @staticmethod
    def _score(c, level, target, fastest, avoid_rain, avoid_traffic, variety=0):
        if target:
            s = 3 * abs(c["duration"] - target) / target
        else:
            s = c["duration"] / fastest - 1 if level == 0 else 0.6 * (c["duration"] / fastest - 1)
        s -= CURVE_WEIGHT[level] * c["curv"] / 100
        s += 10 * c.get("overlap", 0)  # out-and-back spurs are no fun
        s += VARIETY_WEIGHT.get(variety, 0) * max(0.0, c.get("similar", 0) - 0.2)  # ridden this before
        if level == 1 and c["category"] in CALM:
            s -= 0.1
        if avoid_rain and c.get("rain_mm") is not None:
            s += 1.5 * c["rain_mm"] + 0.02 * (c.get("wet") or 0)
        if avoid_traffic:
            s += 2 * c.get("delay_s", 0) / max(fastest, 60)
        return s


# ---------------------------------------------------------------- places
def _ha_zones():
    """Zones from Home Assistant (needs homeassistant_api), e.g. 'thuis', 'werk'."""
    tok = os.environ.get("SUPERVISOR_TOKEN")
    if not tok:
        return {}
    s, d = http("http://supervisor/core/api/states", headers={"Authorization": f"Bearer {tok}"}, timeout=10)
    out = {}
    if s == 200 and isinstance(d, list):
        for e in d:
            if e["entity_id"].startswith("zone.") and "latitude" in e["attributes"]:
                p = (e["attributes"]["latitude"], e["attributes"]["longitude"])
                name = e["attributes"].get("friendly_name", "")
                for k in {e["entity_id"], e["entity_id"][5:], name.lower()}:
                    out[k.lower()] = (p, name)
                if e["entity_id"] == "zone.home":
                    for k in ("home", "thuis", "huis"):
                        out[k] = (p, name or "Home")
    return out


def geocode(text, cache_file="/data/geocode.json", zones=None):
    """'lat,lon', a Home Assistant zone name or a place name (OpenStreetMap Nominatim)."""
    t = str(text).strip()
    try:
        la, lo = [float(x) for x in t.split(",")]
        return (la, lo), t
    except ValueError:
        pass
    z = (_ha_zones() if zones is None else zones).get(t.lower())
    if z:
        return z
    try:
        cache = json.load(open(cache_file))
    except (OSError, ValueError):
        cache = {}
    if t.lower() in cache:
        c = cache[t.lower()]
        return (c[0], c[1]), c[2]
    q = urllib.parse.urlencode({"q": t, "format": "jsonv2", "limit": 1, "countrycodes": "nl,be,de,lu,fr"})
    s, d = http("https://nominatim.openstreetmap.org/search?" + q, headers=UA, timeout=20)
    if s != 200 or not d:
        raise BeelineError(f"place not found: {t}")
    la, lo = float(d[0]["lat"]), float(d[0]["lon"])
    label = d[0].get("name") or d[0]["display_name"].split(",")[0]
    cache[t.lower()] = [la, lo, label]
    with open(cache_file, "w") as f:
        json.dump(cache, f)
    return (la, lo), label
