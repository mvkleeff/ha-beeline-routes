"""Route planning on top of Beeline's routing: candidates, curviness, rain and traffic."""
import json
import math
import time
import urllib.parse

from beeline import BeelineError, decode_polyline, http

R_EARTH = 6371.0
# max travel time vs. the fastest route (A-to-B) and weight of curviness, per curvy level
MAX_FACTOR = {0: 1.15, 1: 1.35, 2: 1.6, 3: 2.0}
CURVE_WEIGHT = {0: 0.0, 1: 0.35, 2: 0.9, 3: 1.6}
CALM = {"relaxed", "fun", "quiet", "balanced", "leisure"}
UA = {"User-Agent": "ha-beeline-routes/0.1 (Home Assistant add-on)"}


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
def _direct_variants(start, dest, level, rain):
    d = dist_km(start, dest)
    mid = ((start[0] + dest[0]) / 2, (start[1] + dest[1]) / 2)
    brg = bearing(start, dest)
    fr = {0: [], 1: [0.15], 2: [0.15, 0.3], 3: [0.2, 0.35, 0.5]}[level]
    if rain and 0.25 not in fr:
        fr = fr + [0.25]
    out = [[start, dest]]
    for f in fr:
        for side in (90, -90):
            out.append([start, move(mid, brg + side, d * f), dest])
    if level == 3:
        for side in (90, -90):
            a = move(start, brg, d / 3)
            b = move(start, brg, 2 * d / 3)
            out.append([start, move(a, brg + side, d * 0.3), move(b, brg + side, d * 0.3), dest])
    return out


def _loop_points(start, brg, km_straight, level):
    if level >= 3:  # four-sided loop: more variety
        a = km_straight / 3.69
        return [start, move(start, brg - 50, a), move(start, brg, a), move(start, brg + 50, a), start]
    a = km_straight / 3.147
    return [start, move(start, brg - 35, a), move(start, brg + 35, a), start]


class Planner:
    def __init__(self, beeline, opts):
        self.b, self.o = beeline, opts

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
                cands.append({"overlap": overlap(geo, pts[0]), "route": r, "points": pts, "duration": r["duration"], "distance": r["distance"],
                              "category": r.get("category"), "geo": geo, "curv": curviness(geo),
                              "samples": samples(geo), "rain_mm": None, "wet": None, "delay_s": 0})
        return cands

    def plan(self, req):
        o = self.o
        start = req["start"]
        dest = req.get("dest")
        level = int(req.get("curvy", o.get("default_curvy", 1)))
        avoid_rain = req.get("avoid_rain", True)
        avoid_traffic = req.get("avoid_traffic", True) and bool(o.get("tomtom_api_key"))
        depart = req.get("depart") or time.time()
        avoids = [a for a, k in (("motorways", "avoid_motorways"), ("ferries", "avoid_ferries"),
                                 ("tolls", "avoid_tolls"), ("unpaved", "avoid_unpaved"))
                  if req.get(k, o.get("default_" + k, k != "avoid_ferries"))]
        if dest:
            cands = self._route_all(_direct_variants(start, dest, level, avoid_rain), avoids)
            if not cands:
                raise BeelineError("no route found")
            fastest = min(c["duration"] for c in cands)
            cands = [c for c in cands if c["duration"] <= fastest * MAX_FACTOR[level]] or cands
            target = None
        else:
            minutes = int(req.get("loop_minutes") or 90)
            target = minutes * 60
            km = o.get("moto_speed_kmh", 55) * minutes / 60 / (1.25 + 0.1 * level)
            dirs = [0, 45, 90, 135, 180, 225, 270, 315]
            seen = set()
            cands = self._route_all([_loop_points(start, b, km, level) for b in dirs], avoids, seen)
            if not cands:
                raise BeelineError("no round trip found")
            # second pass: rescale the best directions to the wanted riding time
            best = sorted(cands, key=lambda c: abs(c["duration"] - target))[:3]
            again = []
            for c in best:
                f = max(0.5, min(1.8, target / max(c["duration"], 60)))
                pts = c["points"]
                again.append([start] + [move(start, bearing(start, p), dist_km(start, p) * f) for p in pts[1:-1]] + [start])
            cands += self._route_all(again, avoids, seen)
            fastest = min(c["duration"] for c in cands)
        if avoid_rain:
            rain_for(cands, depart)
        if avoid_traffic and abs(depart - time.time()) < 2700:
            top = sorted(cands, key=lambda c: self._score(c, level, target, fastest, avoid_rain, False))[:4]
            traffic_for(top, o["tomtom_api_key"])
        # drop routes with out-and-back spurs when there is a clean alternative
        clean = [c for c in cands if c["overlap"] <= 0.05]
        if clean:
            cands = clean
        for c in cands:
            c["score"] = self._score(c, level, target, fastest, avoid_rain, avoid_traffic)
        cands.sort(key=lambda c: c["score"])
        return cands, avoids, target

    @staticmethod
    def _score(c, level, target, fastest, avoid_rain, avoid_traffic):
        if target:
            s = 3 * abs(c["duration"] - target) / target
        else:
            s = c["duration"] / fastest - 1 if level == 0 else 0.6 * (c["duration"] / fastest - 1)
        s -= CURVE_WEIGHT[level] * c["curv"] / 100
        s += 10 * c.get("overlap", 0)  # out-and-back spurs are no fun
        if level == 1 and c["category"] in CALM:
            s -= 0.1
        if avoid_rain and c.get("rain_mm") is not None:
            s += 1.5 * c["rain_mm"] + 0.02 * (c.get("wet") or 0)
        if avoid_traffic:
            s += 2 * c.get("delay_s", 0) / max(fastest, 60)
        return s


def geocode(text, cache_file="/data/geocode.json"):
    """'lat,lon' or a place name (OpenStreetMap Nominatim)."""
    t = text.strip()
    try:
        la, lo = [float(x) for x in t.split(",")]
        return (la, lo), t
    except ValueError:
        pass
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
