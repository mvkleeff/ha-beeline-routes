# Beeline Routes

## Options

| Option | Meaning |
|---|---|
| `email`, `password` | Your Beeline login (maps.beeline.co). |
| `tomtom_api_key` | Optional, enables `avoid_traffic` (free key at developer.tomtom.com). |
| `language` | `nl` or `en` for the summary text. |
| `default_avoid_motorways` / `_tolls` / `_unpaved` / `_ferries` | Defaults when a request does not say. |
| `default_curvy` | 0 fastest, 1 calm, 2 curvy, 3 extra curvy. |
| `moto_speed_kmh` | Average speed used to size round trips (default 55). |

## API

`GET http://<host>:8099/api/status` – login check.

`POST http://<host>:8099/api/plan` with JSON:

| Field | Default | |
|---|---|---|
| `start` | – | `"lat,lon"` (required) |
| `destination` | – | place name or `"lat,lon"`; leave out for a round trip |
| `loop_minutes` | 90 | riding time of a round trip |
| `curvy` | option | 0–3 |
| `avoid_motorways`, `avoid_tolls`, `avoid_unpaved`, `avoid_ferries` | options | true/false |
| `avoid_rain` | true | uses the forecast at the time you pass each point (up to ~47 h ahead) |
| `avoid_traffic` | true if a TomTom key is set | only used when departing within 45 minutes |
| `depart` | now | unix time or ISO time |
| `name` | generated | route name in Beeline |
| `save` | true | `false` = plan only |

Time budget per curvy level for A-to-B routes, compared with the fastest variant: 0 = +15 %, 1 = +35 %, 2 = +60 %, 3 = +100 %.

## Notes

- Works for accounts whose saved routes live in Beeline's Realtime Database (most accounts in 2026). Other accounts get a clear error instead of a broken route.
- Planning takes 5–60 seconds (up to ~16 routing requests).
