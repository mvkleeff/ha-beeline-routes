"""Unofficial client for Beeline's online route planner (maps.beeline.co).

Does what the web planner does: log in with Firebase (email + password), ask
Beeline's routing server for motorcycle routes and save a route to the user's
account, so it shows up in the Beeline app.

The public keys are read from the web planner itself at runtime; none are
stored in this repository.
"""
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

WEB = "https://maps.beeline.co"
RTDB = "https://beeline-e46ed.firebaseio.com"
ROUTING = "https://routing.beeline.co/v2/routes"
HEADERS = {"User-Agent": "Mozilla/5.0 (ha-beeline-routes)", "Origin": WEB, "Referer": WEB + "/"}
AVOIDS = {"ferries": "avoidFerries", "tolls": "avoidTolls", "motorways": "avoidHighways",
          "unpaved": "avoidUnpaved", "stepsAndBarriers": "avoidStepsAndBarriers"}


class BeelineError(Exception):
    pass


def http(url, data=None, headers=None, form=False, timeout=40):
    h = dict(HEADERS)
    h.update(headers or {})
    body = None
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            h["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read().decode(), e.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def decode_polyline(s, precision=5):
    coords, i, lat, lon, f = [], 0, 0, 0, 10 ** precision
    while i < len(s):
        for which in (0, 1):
            shift = result = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                result |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(result >> 1) if result & 1 else result >> 1
            if which == 0:
                lat += d
            else:
                lon += d
        coords.append((lat / f, lon / f))
    return coords


class Beeline:
    def __init__(self, email, password, data_dir="/data"):
        self.email, self.password, self.dir = email, password, data_dir
        self.token_file = os.path.join(data_dir, "token.json")
        self.keys_file = os.path.join(data_dir, "keys.json")
        self._tok = None

    # ---- keys from the web planner -------------------------------------------------
    def keys(self, force=False):
        if not force and os.path.exists(self.keys_file) and time.time() - os.path.getmtime(self.keys_file) < 86400:
            return json.load(open(self.keys_file))
        _, html = http(WEB + "/")
        m = re.search(r'src="(/assets/index-[^"]+\.js)"', html if isinstance(html, str) else "")
        if not m:
            raise BeelineError("web planner layout changed (no main script)")
        _, code = http(WEB + m.group(1), timeout=60)
        api = re.search(r"apiKey:`([^`]+)`", code)
        rout = re.search(r"`X-API-KEY`,`([^`]+)`", code)
        if not api or not rout:
            raise BeelineError("web planner layout changed (keys not found)")
        k = {"api": api.group(1), "routing": rout.group(1)}
        with open(self.keys_file, "w") as f:
            json.dump(k, f)
        return k

    # ---- login ---------------------------------------------------------------------
    def _save_tok(self, t):
        self._tok = t
        with open(self.token_file, "w") as f:
            json.dump(t, f)
        os.chmod(self.token_file, 0o600)

    def login(self):
        if not self.email or not self.password:
            raise BeelineError("email and password are not set in the add-on configuration")
        k = self.keys()
        s, d = http(f"https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword?key={k['api']}",
                    {"email": self.email, "password": self.password, "returnSecureToken": True,
                     "clientType": "CLIENT_TYPE_WEB"})
        if s != 200:
            msg = d.get("error", {}).get("message", "") if isinstance(d, dict) else ""
            raise BeelineError(f"login failed ({msg or s})")
        self._save_tok({"uid": d["localId"], "refresh": d["refreshToken"], "id": d["idToken"],
                        "exp": time.time() + int(d["expiresIn"]) - 120, "email": self.email})
        return self._tok

    def token(self):
        t = self._tok
        if t is None and os.path.exists(self.token_file):
            t = json.load(open(self.token_file))
        if t is None or t.get("email") != self.email:
            return self.login()
        if time.time() > t["exp"]:
            k = self.keys()
            s, d = http(f"https://securetoken.googleapis.com/v1/token?key={k['api']}",
                        {"grant_type": "refresh_token", "refresh_token": t["refresh"]}, form=True)
            if s != 200:
                return self.login()
            t.update(id=d["id_token"], refresh=d["refresh_token"], exp=time.time() + int(d["expires_in"]) - 120)
            self._save_tok(t)
        self._tok = t
        return t

    def _db(self, path, data=None):
        t = self.token()
        s, d = http(f"{RTDB}/{path}.json?auth={t['id']}", data)
        if s == 401:
            t = self.login()
            s, d = http(f"{RTDB}/{path}.json?auth={t['id']}", data)
        return s, d

    def status(self):
        t = self.token()
        s, backend = self._db(f"userRoutesBackend/{t['uid']}")
        if s != 200:
            raise BeelineError(f"could not read account ({s})")
        return {"logged_in": True, "backend": backend or "realtime-database",
                "supported": backend in (None, "", "REALTIME_DATABASE", "RTDB")}

    # ---- routing -------------------------------------------------------------------
    def routes(self, points, avoids=("motorways",)):
        """points: [(lat, lon), ...] start, waypoints..., end. Returns Beeline route dicts."""
        k = self.keys()
        (slat, slon), (elat, elon) = points[0], points[-1]
        q = urllib.parse.urlencode({"vehicle": "motorbike", "start_lat": slat, "start_lon": slon,
                                    "end_lat": elat, "end_lon": elon, "client_type": "online-route-planner"})
        q += "".join(f"&waypoint={la},{lo}" for la, lo in points[1:-1])
        q += "".join(f"&avoid={a}" for a in avoids)
        s, d = http(ROUTING + "?" + q, headers={"X-API-KEY": k["routing"]}, timeout=60)
        if s == 401 or s == 403:
            k = self.keys(force=True)
            s, d = http(ROUTING + "?" + q, headers={"X-API-KEY": k["routing"]}, timeout=60)
        if s != 200 or not isinstance(d, dict):
            typ = d.get("type") if isinstance(d, dict) else s
            raise BeelineError(f"routing failed ({typ})")
        return d.get("routes") or []

    # ---- saving --------------------------------------------------------------------
    @staticmethod
    def _clean(d):
        return {k: v for k, v in d.items() if v is not None}

    @classmethod
    def _point(cls, e):
        def seg(lst, field):
            if lst is None:
                return None
            return [{"startIndex": x["startGeometryIndex"], "endIndex": x["endGeometryIndex"],
                     "type": x[field].upper(), "distance": x["distance"]} for x in lst]
        sl, sc, tu, du = e.get("speedLimits"), e.get("speedCameras"), e.get("tunnels"), e.get("durations")
        return cls._clean({
            "latitude": e.get("latitude"), "longitude": e.get("longitude"), "track": e.get("track"),
            "maneuver": e.get("maneuver"), "osrmNodeId": e.get("osrmNodeId"), "roadName": e.get("roadName"),
            "roadReference": e.get("roadReference"), "intersections": e.get("intersections"),
            "surfaceTypes": seg(e.get("surfaces"), "surface"), "roadTypes": seg(e.get("roadTypes"), "roadType"),
            "speedLimits": None if sl is None else [{"valueKph": x["speedLimit"], "index": x["geometryIndex"]}
                                                    for x in sl if x.get("speedLimit") is not None],
            "speedCameras": None if sc is None else [{"type": x["type"], "startGeometryIndex": x["startGeometryIndex"],
                                                      "isPermittedForNavigation": x["isPermittedForNavigation"]} for x in sc],
            "tunnels": None if tu is None else [{"startIndex": x["startGeometryIndex"], "endIndex": x["endGeometryIndex"]} for x in tu],
            "elevations": e.get("elevations"),
            "durations": None if du is None else [round(x * 1000) for x in du],
            "ferry": e.get("ferry") or None, "toll": e.get("toll") or None,
            "dismount": e.get("dismount") or None, "failedToMatch": e.get("failedToMatch") or None})

    def save(self, route, points, name, avoids=("motorways",), loop=False):
        """Save a route from routes() under the user's account, like the web planner does."""
        st = self.status()
        if not st["supported"]:
            raise BeelineError(f"this account uses a storage backend that is not supported yet ({st['backend']})")
        now = int(time.time() * 1000)
        el = route.get("elevations")
        locs = [{"latitude": la, "longitude": lo} for la, lo in points]
        restr = {AVOIDS[a]: True for a in avoids}
        doc = self._clean({
            "createdAt": now, "lastUsed": now, "start": locs[0], "waypoints": locs[1:],
            "legs": [[self._point(p) for p in leg] for leg in route["legs"]], "isFavourite": True,
            "activityType": "motorcycle", "source": "routing-api", "mode": "route",
            "courseProvider": route["provider"], "courseProviderType": "waypoints", "category": route["category"],
            "isFallback": route.get("isFallback") or None, "distance": route["distance"],
            "duration": round(route["duration"] * 1000), "version": route["version"],
            "totalElevationGain": route.get("totalElevationGain"), "totalElevationLoss": route.get("totalElevationLoss"),
            "elevations": None if not el else {
                "distances": el["distances"], "smoothed": el.get("smoothed") or [], "segments": el.get("segments") or [],
                "climbs": [{"startIndex": c["startIndex"], "endIndex": c["endIndex"], "category": c["category"]}
                           for c in (el.get("climbs") or [])]},
            "restrictions": restr or None, "generate": "loop" if loop else "direct",
            "platform": "online-route-planner", "name": name.strip()[:80]})
        if len(doc["legs"]) != len(doc["waypoints"]):
            raise BeelineError("route legs do not match the waypoints")
        t = self.token()
        s, d = self._db(f"routes/{t['uid']}", doc)
        if s != 200 or not isinstance(d, dict) or "name" not in d:
            raise BeelineError(f"saving failed ({s})")
        return d["name"]
