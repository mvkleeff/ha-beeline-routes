"""Home Assistant entities via MQTT discovery, so anyone can build dashboard tiles.

Needs the MQTT integration (e.g. the Mosquitto add-on). Credentials come from the
Supervisor services API; nothing to configure.
"""
import json
import os
import threading
import time
import traceback

import settings

try:
    import paho.mqtt.client as mqtt
except ImportError:  # pragma: no cover
    mqtt = None

BASE = "beeline_routes"
DISC = "homeassistant"

TXT = {
    "nl": {"destination": "Bestemming (leeg = rondrit)", "via": "Tussenpunten (; gescheiden)", "start": "Start (leeg = thuis)",
           "depart": "Vertrek (UU:MM, leeg = nu)", "loop_minutes": "Rondrit rijtijd", "curvy": "Bochtig", "variety": "Variatie",
           "avoid_motorways": "Snelwegen vermijden", "avoid_tolls": "Tol vermijden", "avoid_unpaved": "Onverhard vermijden",
           "avoid_ferries": "Veerpont vermijden", "avoid_rain": "Regen ontwijken", "avoid_traffic": "Verkeer ontwijken",
           "save": "Opslaan in Beeline", "plan": "Plan route", "status": "Status", "last": "Laatste route", "map": "Routekaart",
           "curvy_opts": ["Snelst", "Rustig", "Bochtig", "Extra bochtig"], "variety_opts": ["Uit", "Normaal", "Veel"],
           "idle": "klaar voor gebruik", "busy": "bezig met plannen", "done": "klaar", "error": "fout"},
    "en": {"destination": "Destination (empty = round trip)", "via": "Waypoints (; separated)", "start": "Start (empty = home)",
           "depart": "Depart (HH:MM, empty = now)", "loop_minutes": "Round trip riding time", "curvy": "Curvy", "variety": "Variety",
           "avoid_motorways": "Avoid motorways", "avoid_tolls": "Avoid tolls", "avoid_unpaved": "Avoid unpaved",
           "avoid_ferries": "Avoid ferries", "avoid_rain": "Avoid rain", "avoid_traffic": "Avoid traffic",
           "save": "Save to Beeline", "plan": "Plan route", "status": "Status", "last": "Last route", "map": "Route map",
           "curvy_opts": ["Fastest", "Calm", "Curvy", "Extra curvy"], "variety_opts": ["Off", "Normal", "Lots"],
           "idle": "ready", "busy": "planning", "done": "done", "error": "error"},
}

SWITCHES = ["avoid_motorways", "avoid_tolls", "avoid_unpaved", "avoid_ferries", "avoid_rain", "avoid_traffic", "save"]
TEXTS = ["destination", "via", "start", "depart"]
ICONS = {"destination": "mdi:map-marker", "via": "mdi:map-marker-path", "start": "mdi:home-map-marker",
         "depart": "mdi:clock-start", "loop_minutes": "mdi:timer-outline", "curvy": "mdi:sine-wave",
         "variety": "mdi:shuffle-variant", "avoid_motorways": "mdi:highway", "avoid_tolls": "mdi:cash-remove",
         "avoid_unpaved": "mdi:road-variant", "avoid_ferries": "mdi:ferry", "avoid_rain": "mdi:weather-pouring",
         "avoid_traffic": "mdi:car-multiple", "save": "mdi:content-save", "plan": "mdi:motorbike",
         "status": "mdi:information-outline", "last": "mdi:map-check", "map": "mdi:map"}


class Bridge:
    def __init__(self, opts, plan_fn, version, image_path):
        self.o, self.plan_fn, self.version, self.img = opts, plan_fn, version, image_path
        self.t = TXT.get(opts.get("language", "nl"), TXT["en"])
        self.c = None

    # ------------------------------------------------------------------ connect
    def start(self):
        if mqtt is None:
            print("mqtt: paho not available, entities disabled")
            return
        tok = os.environ.get("SUPERVISOR_TOKEN")
        if not tok:
            print("mqtt: no Supervisor token, entities disabled")
            return
        from beeline import http
        s, d = http("http://supervisor/services/mqtt", headers={"Authorization": f"Bearer {tok}"}, timeout=10)
        if s != 200 or not isinstance(d, dict) or not d.get("data"):
            print("mqtt: no MQTT service found, entities disabled")
            return
        cfg = d["data"]
        try:
            self.c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="beeline_routes")
        except AttributeError:
            self.c = mqtt.Client(client_id="beeline_routes")
        if cfg.get("username"):
            self.c.username_pw_set(cfg["username"], cfg.get("password"))
        self.c.will_set(f"{BASE}/available", "offline", retain=True)
        self.c.on_connect = self._on_connect
        self.c.on_message = self._on_message
        self.c.connect_async(cfg["host"], int(cfg.get("port", 1883)))
        self.c.loop_start()
        print(f"mqtt: connecting to {cfg['host']}")

    def _on_connect(self, client, userdata, flags, rc, props=None):
        print("mqtt: connected")
        client.subscribe(f"{BASE}/set/#")
        client.subscribe(f"{DISC}/status")
        self.discovery()
        self.publish_state()
        client.publish(f"{BASE}/available", "online", retain=True)
        self.status(self.t["idle"])

    # ------------------------------------------------------------------ discovery
    def _dev(self):
        return {"identifiers": ["beeline_routes"], "name": "Beeline Routes", "manufacturer": "ha-beeline-routes",
                "model": "Route planner", "sw_version": self.version}

    def _cfg(self, comp, key, extra):
        base = {"name": self.t[key], "unique_id": f"beeline_routes_{key}", "default_entity_id": f"{comp}.beeline_routes_{key}",
                "device": self._dev(), "availability_topic": f"{BASE}/available", "icon": ICONS.get(key)}
        base.update(extra)
        self.c.publish(f"{DISC}/{comp}/beeline_routes/{key}/config", json.dumps(base), retain=True)

    def discovery(self):
        for k in TEXTS:
            self._cfg("text", k, {"state_topic": f"{BASE}/state/{k}", "command_topic": f"{BASE}/set/{k}",
                                  "max": 255, "mode": "text"})
        self._cfg("number", "loop_minutes", {"state_topic": f"{BASE}/state/loop_minutes", "command_topic": f"{BASE}/set/loop_minutes",
                                              "min": 20, "max": 480, "step": 10, "mode": "box", "unit_of_measurement": "min"})
        self._cfg("select", "curvy", {"state_topic": f"{BASE}/state/curvy", "command_topic": f"{BASE}/set/curvy",
                                      "options": self.t["curvy_opts"]})
        self._cfg("select", "variety", {"state_topic": f"{BASE}/state/variety", "command_topic": f"{BASE}/set/variety",
                                        "options": self.t["variety_opts"]})
        for k in SWITCHES:
            self._cfg("switch", k, {"state_topic": f"{BASE}/state/{k}", "command_topic": f"{BASE}/set/{k}",
                                    "payload_on": "ON", "payload_off": "OFF"})
        self._cfg("button", "plan", {"command_topic": f"{BASE}/set/plan", "payload_press": "PLAN"})
        self._cfg("sensor", "status", {"state_topic": f"{BASE}/status"})
        self._cfg("sensor", "last", {"state_topic": f"{BASE}/last", "json_attributes_topic": f"{BASE}/last_attr"})
        self._cfg("image", "map", {"image_topic": f"{BASE}/image", "content_type": "image/png"})

    # ------------------------------------------------------------------ state
    def publish_state(self):
        if not self.c:
            return
        s = settings.load(self.o)
        for k in TEXTS:
            self.c.publish(f"{BASE}/state/{k}", str(s.get(k) or ""), retain=True)
        self.c.publish(f"{BASE}/state/loop_minutes", str(s["loop_minutes"]), retain=True)
        self.c.publish(f"{BASE}/state/curvy", self.t["curvy_opts"][int(s["curvy"])], retain=True)
        self.c.publish(f"{BASE}/state/variety", self.t["variety_opts"][int(s["variety"])], retain=True)
        for k in SWITCHES:
            self.c.publish(f"{BASE}/state/{k}", "ON" if s.get(k) else "OFF", retain=True)

    def status(self, text):
        if self.c:
            self.c.publish(f"{BASE}/status", text, retain=True)

    def result(self, res):
        if not self.c:
            return
        if res.get("ok"):
            self.c.publish(f"{BASE}/last", res["summary"][:250], retain=True)
            attrs = {k: v for k, v in res.items() if k not in ("summary",)}
            self.c.publish(f"{BASE}/last_attr", json.dumps(attrs, ensure_ascii=False), retain=True)
            try:
                with open(self.img, "rb") as f:
                    self.c.publish(f"{BASE}/image", f.read(), retain=True)
            except OSError:
                pass
            self.status(self.t["done"])
        else:
            self.status(f"{self.t['error']}: {res.get('error', '')}"[:250])

    # ------------------------------------------------------------------ commands
    def _on_message(self, client, userdata, msg):
        try:
            if msg.topic == f"{DISC}/status" and msg.payload == b"online":
                self.discovery()
                self.publish_state()
                return
            key = msg.topic.rsplit("/", 1)[-1]
            val = msg.payload.decode()
            if key == "plan":
                threading.Thread(target=self._run_plan, daemon=True).start()
                return
            change = {}
            if key in TEXTS:
                change[key] = val.strip()
            elif key == "loop_minutes":
                change[key] = int(float(val))
            elif key == "curvy" and val in self.t["curvy_opts"]:
                change[key] = self.t["curvy_opts"].index(val)
            elif key == "variety" and val in self.t["variety_opts"]:
                change[key] = self.t["variety_opts"].index(val)
            elif key in SWITCHES:
                change[key] = val == "ON"
            if change:
                settings.store(self.o, change)
                self.publish_state()
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _run_plan(self):
        self.status(self.t["busy"])
        try:
            res = self.plan_fn(settings.to_request(settings.load(self.o)))
        except Exception as e:  # noqa: BLE001
            res = {"ok": False, "error": str(e)}
        self.result(res)
