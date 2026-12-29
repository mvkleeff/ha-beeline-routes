"""Small preview map (OpenStreetMap tiles) with the route, for Telegram/dashboards."""
import io
import math
import os
import urllib.request

from PIL import Image, ImageDraw

UA = {"User-Agent": "ha-beeline-routes/0.1 (Home Assistant integration)"}
W, H = 640, 480


def _px(lat, lon, z):
    n = 2 ** z * 256
    return (lon + 180) / 360 * n, (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n


def _tile(z, x, y, cache):
    p = os.path.join(cache, f"{z}_{x}_{y}.png")
    if not os.path.exists(p):
        req = urllib.request.Request(f"https://tile.openstreetmap.org/{z}/{x}/{y}.png", headers=UA)
        with urllib.request.urlopen(req, timeout=20) as r, open(p, "wb") as f:
            f.write(r.read())
    return Image.open(p).convert("RGB")


def draw(geo, start, out_path, cache="/data/tiles"):
    os.makedirs(cache, exist_ok=True)
    lats = [g[0] for g in geo] + [start[0]]
    lons = [g[1] for g in geo] + [start[1]]
    for z in range(13, 5, -1):
        x1, y1 = _px(max(lats), min(lons), z)
        x2, y2 = _px(min(lats), max(lons), z)
        if x2 - x1 < W - 60 and y2 - y1 < H - 60:
            break
    cx, cy = (x1 + x2) / 2, (y1 + y2) / 2
    x0, y0 = int(cx - W / 2), int(cy - H / 2)
    img = Image.new("RGB", (W, H), "white")
    for tx in range(x0 // 256, (x0 + W) // 256 + 1):
        for ty in range(y0 // 256, (y0 + H) // 256 + 1):
            try:
                img.paste(_tile(z, tx, ty, cache), (tx * 256 - x0, ty * 256 - y0))
            except OSError:
                pass
    img = Image.blend(img, Image.new("RGB", (W, H), "white"), 0.25)
    d = ImageDraw.Draw(img)
    line = [(_px(la, lo, z)[0] - x0, _px(la, lo, z)[1] - y0) for la, lo, _ in geo[::2]]
    d.line(line, fill=(255, 255, 255), width=9, joint="curve")
    d.line(line, fill=(150, 0, 255), width=5, joint="curve")
    sx, sy = _px(start[0], start[1], z)
    sx, sy = sx - x0, sy - y0
    d.ellipse([sx - 9, sy - 9, sx + 9, sy + 9], fill="white")
    d.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], fill=(220, 30, 60))
    if geo and (abs(geo[-1][0] - start[0]) > 1e-3 or abs(geo[-1][1] - start[1]) > 1e-3):
        ex, ey = _px(geo[-1][0], geo[-1][1], z)
        ex, ey = ex - x0, ey - y0
        d.rectangle([ex - 7, ey - 7, ex + 7, ey + 7], fill="white")
        d.rectangle([ex - 5, ey - 5, ex + 5, ey + 5], fill=(30, 30, 30))
    txt = "© OpenStreetMap"
    d.rectangle([W - 8 - d.textlength(txt), H - 16, W, H], fill=(255, 255, 255))
    d.text((W - 4 - d.textlength(txt), H - 14), txt, fill=(60, 60, 60))
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    img.save(out_path)
    return out_path
