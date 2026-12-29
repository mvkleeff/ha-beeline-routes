"""Constants for Beeline Routes."""
DOMAIN = "beeline_routes"
PLATFORMS = ["text", "number", "select", "switch", "button", "sensor", "image"]

CONF_TOMTOM = "tomtom_api_key"
CONF_PREFIX = "route_prefix"

DEFAULT_OPTIONS = {
    "default_curvy": 1,
    "default_variety": 1,
    "default_avoid_motorways": True,
    "default_avoid_tolls": True,
    "default_avoid_unpaved": True,
    "default_avoid_ferries": False,
    "moto_speed_kmh": 55,
    CONF_PREFIX: "",
    CONF_TOMTOM: "",
}

SWITCHES = ["avoid_motorways", "avoid_tolls", "avoid_unpaved", "avoid_ferries", "avoid_rain", "avoid_traffic", "save"]
TEXTS = ["destination", "via", "start", "depart"]
CURVY = ["fastest", "calm", "curvy", "extra_curvy"]
VARIETY = ["off", "normal", "lots"]
STATUS = ["idle", "planning", "done", "error"]

SIGNAL = f"{DOMAIN}_update_{{}}"
EVENT_PLANNED = f"{DOMAIN}_planned"
