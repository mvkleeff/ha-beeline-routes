# Beeline Routes

## Options

| Option | Meaning |
|---|---|
| `email`, `password` | Your Beeline login (maps.beeline.co). |
| `tomtom_api_key` | Optional, enables `avoid_traffic` (free key at developer.tomtom.com). |
| `language` | `nl` or `en` for the summary text. |
| `route_prefix` | Optional word in front of generated route names, e.g. `HA` gives "HA round trip 90 min (curvy)". |
| `default_avoid_motorways` / `_tolls` / `_unpaved` / `_ferries` | Defaults when a request does not say. |
| `default_curvy` | 0 fastest, 1 calm, 2 curvy, 3 extra curvy. |
| `default_variety` | 0 off, 1 normal, 2 lots: prefer routes not ridden lately for the same trip. |
| `moto_speed_kmh` | Average speed used to size round trips (default 55). |

## API

`GET http://<host>:8099/api/status` – login check. `GET/POST /api/settings` – the shared settings of panel and entities.

`POST http://<host>:8099/api/plan` with JSON:

| Field | Default | |
|---|---|---|
| `start` | home | `home`, a zone name, place name or `"lat,lon"` |
| `destination` | – | same forms; leave out for a round trip |
| `via` | – | list of waypoints (same forms), in order, max 8 |
| `loop_minutes` | 90 | riding time of a round trip |
| `curvy` | option | 0–3 |
| `variety` | option | 0–2 |
| `avoid_motorways`, `avoid_tolls`, `avoid_unpaved`, `avoid_ferries` | options | true/false |
| `avoid_rain` | true | uses the forecast at the time you pass each point (up to ~47 h ahead) |
| `avoid_traffic` | true if a TomTom key is set | only used when departing within 45 minutes |
| `depart` | now | unix time, ISO time or `HH:MM` (next time it comes) |
| `name` | generated | route name in Beeline |
| `save` | true | `false` = plan only |

Time budget per curvy level for A-to-B routes, compared with the fastest variant: 0 = +15 %, 1 = +35 %, 2 = +60 %, 3 = +100 %.

## Notes

- Variety: each saved route is stored as a coarse grid (~300 m cells) per trip (start→end rounded to ~1 km, or round trip from start). New candidates that overlap a recent one get a penalty, and the detours/loop directions get some randomness. Plan-only requests (`save: false`) are not remembered.
- Zones: names of Home Assistant zones (`zone.work`, `work`, its friendly name) work as places; `home`/`thuis` is `zone.home`.

- Works for accounts whose saved routes live in Beeline's Realtime Database (most accounts in 2026). Other accounts get a clear error instead of a broken route.
- Planning takes 5–60 seconds (up to ~16 routing requests).
