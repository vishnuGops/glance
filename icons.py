"""Weather icons and sparklines, drawn 4x and scaled down for smooth edges."""
import math
from functools import lru_cache

from PIL import Image, ImageDraw

SS = 4

SUN = (255, 193, 7)
MOON = (226, 228, 240)
CLOUD = (206, 210, 220)
CLOUD_BACK = (128, 134, 148)
RAIN = (88, 166, 255)
SNOW = (236, 242, 255)
BOLT = (255, 214, 10)
CLEAR = (0, 0, 0, 0)

# WMO weather codes, as returned by Open-Meteo.
DESCRIPTIONS = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Light showers", 81: "Showers", 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers",
    95: "Thunderstorm", 96: "Thunderstorm, hail", 99: "Thunderstorm, hail",
}


def describe(code):
    return DESCRIPTIONS.get(code, "Unknown")


def kind(code):
    if code == 0:
        return "clear"
    if code in (1, 2):
        return "partly"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 67 or 80 <= code <= 82:
        return "rain"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow"
    if code >= 95:
        return "thunder"
    return "cloudy"


def _sun(d, cx, cy, r):
    width = max(1, int(r * 0.28))
    for k in range(8):
        a = k * math.pi / 4
        d.line([(cx + math.cos(a) * r * 1.4, cy + math.sin(a) * r * 1.4),
                (cx + math.cos(a) * r * 1.8, cy + math.sin(a) * r * 1.8)], fill=SUN, width=width)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=SUN)


def _moon(d, cx, cy, r):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=MOON)
    o = r * 0.55
    d.ellipse([cx - r + o, cy - r - o * 0.4, cx + r + o, cy + r - o * 0.4], fill=CLEAR)


def _cloud(d, x, y, w, color):
    h = w * 0.62
    d.ellipse([x + w * 0.04, y + h * 0.36, x + w * 0.46, y + h], fill=color)
    d.ellipse([x + w * 0.24, y, x + w * 0.76, y + h * 0.84], fill=color)
    d.ellipse([x + w * 0.54, y + h * 0.30, x + w, y + h], fill=color)
    d.rounded_rectangle([x + w * 0.2, y + h * 0.6, x + w * 0.8, y + h], radius=int(h * 0.2), fill=color)


@lru_cache(maxsize=64)
def weather(code, is_day, size):
    s = size * SS
    im = Image.new("RGBA", (s, s), CLEAR)
    d = ImageDraw.Draw(im)
    k = kind(code)
    if k == "clear":
        if is_day:
            _sun(d, s / 2, s / 2, s * 0.22)
        else:
            _moon(d, s / 2, s / 2, s * 0.30)
    elif k == "partly":
        if is_day:
            _sun(d, s * 0.36, s * 0.34, s * 0.15)
        else:
            _moon(d, s * 0.38, s * 0.32, s * 0.19)
        _cloud(d, s * 0.14, s * 0.4, s * 0.8, CLOUD)
    elif k == "fog":
        _cloud(d, s * 0.12, s * 0.1, s * 0.76, CLOUD_BACK)
        for i in range(3):
            yy = s * (0.62 + i * 0.12)
            d.rounded_rectangle([s * 0.1, yy, s * 0.9, yy + s * 0.06], radius=int(s * 0.03), fill=CLOUD)
    elif k == "cloudy":
        _cloud(d, s * 0.3, s * 0.14, s * 0.64, CLOUD_BACK)
        _cloud(d, s * 0.04, s * 0.3, s * 0.8, CLOUD)
    else:
        _cloud(d, s * 0.08, s * 0.06, s * 0.84, CLOUD)
        if k == "rain":
            for xx in (0.32, 0.52, 0.72):
                d.line([(s * xx, s * 0.7), (s * (xx - 0.07), s * 0.9)], fill=RAIN, width=int(s * 0.07))
        elif k == "snow":
            for xx, yy in ((0.3, 0.74), (0.5, 0.88), (0.7, 0.74)):
                r = s * 0.055
                d.ellipse([s * xx - r, s * yy - r, s * xx + r, s * yy + r], fill=SNOW)
        else:
            pts = [(0.54, 0.56), (0.38, 0.8), (0.5, 0.8), (0.44, 0.99), (0.66, 0.72), (0.53, 0.72), (0.6, 0.56)]
            d.polygon([(s * px, s * py) for px, py in pts], fill=BOLT)
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=64)
def sparkline(values, w, h, color, base=None):
    """Intraday price line; prev close is a dashed baseline with a live endpoint dot."""
    S = 3
    im = Image.new("RGBA", (w * S, h * S), CLEAR)
    if not values or len(values) < 2:
        return im.resize((w, h), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    lo = min(values + ((base,) if base else ()))
    hi = max(values + ((base,) if base else ()))
    span = (hi - lo) or 1.0
    pad_x = 4 * S
    pad_y = 4 * S

    def pt(i, v):
        return (pad_x + i * (w * S - 2 * pad_x - 3 * S) / (len(values) - 1),
                pad_y + (hi - v) * (h * S - 2 * pad_y) / span)

    if base:
        y = pt(0, base)[1]
        for x in range(pad_x, w * S - pad_x, 7 * S):
            d.line([(x, y), (min(x + 4 * S, w * S - pad_x), y)], fill=(104, 116, 136, 220), width=S)
    pts = [pt(i, v) for i, v in enumerate(values)]
    d.polygon(pts + [(pts[-1][0], h * S - S), (pts[0][0], h * S - S)], fill=color + (44,))
    d.line(pts, fill=color + (255,), width=2 * S, joint="curve")
    ex, ey = pts[-1]
    r_glow, r_dot = 4.5 * S, 2.5 * S
    d.ellipse([ex - r_glow, ey - r_glow, ex + r_glow, ey + r_glow], fill=color + (95,))
    d.ellipse([ex - r_dot, ey - r_dot, ex + r_dot, ey + r_dot], fill=(255, 255, 255, 255))
    return im.resize((w, h), Image.LANCZOS)
