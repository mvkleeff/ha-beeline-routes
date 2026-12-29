# Beeline Routes for Home Assistant

Home Assistant add-on that plans motorcycle routes and saves them **straight into your Beeline account**, so they show up in the Beeline app (Moto II) without exporting GPX files.

> **Unofficial.** Beeline has no public API. This add-on talks to the same services as Beeline's online route planner (maps.beeline.co). It can break when Beeline changes their planner, and it is not endorsed by Beeline. Use at your own risk.

## What it does

- **Round trips** of a given riding time, or **A-to-B** routes (place name or `lat,lon`).
- **Curvy levels**: 0 fastest, 1 calm, 2 curvy, 3 extra curvy. The add-on asks Beeline for several variants (detours, loop directions), measures how curvy each one is and picks the best within a time budget.
- **Avoid rain**: checks the 15-minute precipitation forecast (Open-Meteo, ICON-D2) at the places you will be riding *at the time you get there*.
- **Avoid traffic** (optional): live traffic flow from TomTom along the candidates (needs a free TomTom API key).
- **Avoid** motorways, tolls, unpaved roads and ferries (Beeline's own options).
- Skips routes with out-and-back spurs.
- Saves a preview map to `/media/beeline_routes/route.png`.

## Install

1. Settings → Add-ons → Add-on store → ⋮ → Repositories → add this repository's URL.
2. Install **Beeline Routes**, fill in your Beeline **email and password** (the ones you use on maps.beeline.co; use "Forgot your password?" there if you only log in with an email link), start it.

## Use from Home Assistant

The API is only reachable inside Home Assistant's internal network. Add a `rest_command` (replace the host name with the one shown on the add-on page):

```yaml
rest_command:
  beeline_plan:
    url: http://<addon-hostname>:8099/api/plan
    method: POST
    content_type: application/json
    timeout: 180
    payload: "{{ data | to_json }}"
```

```yaml
action: rest_command.beeline_plan
data:
  data:
    start: "{{ state_attr('zone.home','latitude') }},{{ state_attr('zone.home','longitude') }}"
    loop_minutes: 90      # leave out and set destination: "Giethoorn" for A-to-B
    curvy: 2
    avoid_rain: true
response_variable: route
```

The response holds `summary`, `distance_km`, `duration_min`, `rain_mm`, `traffic_delay_min`, `image` and more. See [DOCS.md](beeline_routes/DOCS.md).

## Privacy

Your Beeline password stays in the add-on configuration; the login token is kept in the add-on's private `/data`. Coordinates are sent to Beeline (routing), Open-Meteo (rounded to 2 decimals), TomTom (only with traffic enabled) and OpenStreetMap (geocoding place names, map tiles).

## License

MIT
