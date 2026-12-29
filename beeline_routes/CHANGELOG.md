# Changelog

## 0.2.2
- Option `route_prefix` for generated route names (default none).

## 0.2.1
- Keep the Supervisor token in the environment (MQTT entities and zones work).

## 0.2.0
- Web panel in the sidebar (ingress) with all options.
- Dashboard entities via MQTT discovery (text, number, select, switch, button, sensor, image).
- Waypoints (`via`), Home Assistant zones as places, `HH:MM` departure.
- Variety: route history per trip, prefers routes not ridden lately.
- Avoid options fully independent of each other.

## 0.1.0
- First version: round trips and A-to-B, curvy levels 0–3, avoid rain (Open-Meteo), traffic (TomTom, optional), motorways, tolls, unpaved, ferries; saves to Beeline; preview map.
