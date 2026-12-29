# Beeline Routes for Home Assistant

Home Assistant add-on that plans motorcycle routes and saves them **straight into your Beeline account**, so they show up in the Beeline app (Moto II) without exporting GPX files.

> **Unofficial.** Beeline has no public API. This add-on talks to the same services as Beeline's online route planner (maps.beeline.co). It can break when Beeline changes their planner, and it is not endorsed by Beeline. Use at your own risk.

## Two ways to install

| | Integration (recommended) | Add-on |
|---|---|---|
| Works on | every Home Assistant install | Home Assistant OS / Supervised |
| Install | Marketplace (HACS) → custom repository | Add-on store → repository |
| Entities | built in | via MQTT |
| Extra | action `beeline_routes.plan` with response | sidebar panel, HTTP API |

Use one of the two, not both.

### Integration

1. Open the Marketplace (HACS) → ⋮ → **Custom repositories** → add `https://github.com/mvkleeff/ha-beeline-routes`, type **Integration**. Download **Beeline Routes** and restart Home Assistant.
   (Manual: copy `custom_components/beeline_routes` into your `config/custom_components` and restart.)
2. Settings → Devices & services → **Add integration** → *Beeline Routes*, log in with the email and password of maps.beeline.co. Optionally add a TomTom key for traffic.
3. You get a device *Beeline Routes* with text, number, select and switch entities for all options, a **Plan route** button, status and last-route sensors and a route map image. Defaults (curvy level, variety, avoid options, name prefix) are in the integration's **Configure** dialog.

```yaml
action: beeline_routes.plan
data:
  destination: work            # zone, place or "lat,lon"; leave out for a round trip
  via: "Elburg; Hattem"
  curvy: 2                     # 0 fastest, 1 calm, 2 curvy, 3 extra curvy
  variety: 1                   # 0 off, 1 normal, 2 lots
  avoid_motorways: true
  avoid_tolls: true
  avoid_unpaved: true
  avoid_ferries: false
  avoid_rain: true
response_variable: route       # route.summary, route.distance_km, route.duration_min, route.image, ...
```

The map is saved to `/media/beeline_routes/route.png` (e.g. for a Telegram photo). Every plan fires the event `beeline_routes_planned`.

## What it does

- **Round trips** of a given riding time, or **A-to-B** routes (place name, Home Assistant zone such as `work`, or `lat,lon`).
- **Waypoints**: ride via one or more places, in order (A-to-B or a round trip via those places).
- **Variety**: remembers the routes it saved and prefers routes you have not ridden lately for the same trip, so your commute or Sunday loop is not the same every time (off / normal / lots).
- **Curvy levels**: 0 fastest, 1 calm, 2 curvy, 3 extra curvy. The add-on asks Beeline for several variants (detours, loop directions), measures how curvy each one is and picks the best within a time budget.
- **Avoid rain**: checks the 15-minute precipitation forecast (Open-Meteo, ICON-D2) at the places you will be riding *at the time you get there*.
- **Avoid traffic** (optional): live traffic flow from TomTom along the candidates (needs a free TomTom API key).
- **Avoid** motorways, tolls, unpaved roads and ferries, each on its own (Beeline's own options).
- Skips routes with out-and-back spurs.
- Saves a preview map to `/media/beeline_routes/route.png`.

## Add-on install

[![Add repository to your Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fmvkleeff%2Fha-beeline-routes)

1. Click the button above, or: Settings → Add-ons → Add-on store → ⋮ → Repositories → add `https://github.com/mvkleeff/ha-beeline-routes`.
2. Install **Beeline Routes**, fill in your Beeline **email and password** (the ones you use on maps.beeline.co; use "Forgot your password?" there if you only log in with an email link), start it. Turn on **Show in sidebar** on the add-on page for the panel.

## Using the add-on

No YAML needed. After starting the add-on you get three ways:

1. **Sidebar panel "Beeline Routes"**: a form with all options (destination, waypoints, round trip time, curvy level, variety, the avoid switches, departure time) and the resulting map.
2. **Entities for dashboards** (needs MQTT, e.g. the Mosquitto broker add-on; found automatically): device *Beeline Routes* with
   - `text`: destination, waypoints (`;` separated), start, departure (`HH:MM`)
   - `number`: round trip riding time
   - `select`: curvy level, variety
   - `switch`: avoid motorways / tolls / unpaved / ferries / rain / traffic, save to Beeline
   - `button`: **Plan route**
   - `sensor`: status and last route (with all details as attributes), `image`: route map

   Put them on a dashboard as tiles, e.g. an *Entities* card with the settings and a *Tile* card for the button. The panel and the entities share the same settings.
3. **API / automations** (`rest_command`, see below), e.g. to plan from a voice assistant or a chat bot.

### Example dashboard card

```yaml
type: vertical-stack
cards:
  - type: entities
    title: Motorcycle route
    entities:
      - text.beeline_routes_destination
      - text.beeline_routes_via
      - number.beeline_routes_loop_minutes
      - select.beeline_routes_curvy
      - select.beeline_routes_variety
      - switch.beeline_routes_avoid_motorways
      - switch.beeline_routes_avoid_tolls
      - switch.beeline_routes_avoid_unpaved
      - switch.beeline_routes_avoid_ferries
      - switch.beeline_routes_avoid_rain
      - switch.beeline_routes_avoid_traffic
  - type: tile
    entity: button.beeline_routes_plan
  - type: tile
    entity: sensor.beeline_routes_last
  - type: picture-entity
    entity: image.beeline_routes_map
    show_state: false
```

### rest_command

The API is only reachable inside Home Assistant's internal network (replace the host name with the one shown on the add-on page):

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
    start: home             # zone name, place or "lat,lon"
    destination: work       # leave out for a round trip (loop_minutes: 90)
    via: ["Elburg"]
    curvy: 2
    variety: 1
    avoid_rain: true
response_variable: route
```

The response holds `summary`, `distance_km`, `duration_min`, `rain_mm`, `traffic_delay_min`, `image` and more. See [DOCS.md](beeline_routes/DOCS.md).

## Privacy

Your Beeline password stays in the add-on configuration; the login token is kept in the add-on's private `/data`. Coordinates are sent to Beeline (routing), Open-Meteo (rounded to 2 decimals), TomTom (only with traffic enabled) and OpenStreetMap (geocoding place names, map tiles). The route history used for variety is a coarse grid of the routes, kept 120 days in `/data`.

## License

MIT
