"""Surveillance panel: clock, weather and EYEz status, one thing per 320x480 screen.

Runs instead of the dashboard when config.toml has a [panel] section. Flat colour from
sunrise to sunset, colour on black from sunset to sunrise. EYEz is the camera recorder at
[panel] eyez_url; when it or a camera goes down, its screen takes over until that is fixed.
Drawing only needs Pillow, so this module also imports (and tests run) off the Pi.
"""
import logging
import os
import queue
import threading
import time
from datetime import datetime, timedelta
from functools import lru_cache
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

W, H, BAR, M = 320, 480, 56, 14
PAGES = ("clock", "weather", "eyez")
FONT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "sofia_sans_extra_condensed.ttf")

POLL_SECONDS = 5
# How long something must be wrong before it counts, so restarts and USB hiccups do not flash red.
EYEZ_GRACE = 90      # EYEz takes about a minute to start on a Pi 3B+
CAMERA_GRACE = 15
RECORDER_GRACE = 60

log = logging.getLogger("panel")


def rgb(s):
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


BLACK, WHITE = (0, 0, 0), (255, 255, 255)
ALERT_INK = rgb("B3121F")


def tone(bg, low, ink, accent=None):
    """bg: field, low: second field / cards / bar track, accent: headline and bar."""
    return SimpleNamespace(bg=bg, low=low, ink=ink, accent=accent or ink)


DAY = {
    "clock": tone(rgb("F6C945"), BLACK, rgb("16130A")),
    "weather": tone(rgb("1D5FD6"), rgb("123A8C"), WHITE),
    "ok": tone(rgb("15804A"), rgb("0A4D2A"), WHITE),
    "off": tone(rgb("C2410C"), rgb("7C2D12"), WHITE),
    "alert": tone(rgb("D8202F"), rgb("8E0F1B"), WHITE),
}
NIGHT = {
    "clock": tone(BLACK, BLACK, rgb("F6C945")),
    "weather": tone(BLACK, rgb("14181F"), rgb("8FBAFF")),
    "ok": tone(BLACK, rgb("1E2420"), WHITE, rgb("3DDC97")),
    "off": tone(BLACK, rgb("2A2018"), WHITE, rgb("FF9A4D")),
    "alert": tone(BLACK, rgb("2A1618"), WHITE, rgb("FF6A55")),
}


# --- Words ---------------------------------------------------------------------

def hm(t):
    return f"{t.hour % 12 or 12}:{t.minute:02d}"


def clock12(t):
    return f"{hm(t)} {'AM' if t.hour < 12 else 'PM'}"


def duration(seconds):
    m = int(seconds // 60)
    if m < 1:
        return "now"
    if m < 60:
        return f"{m} min"
    return f"{m // 60} h" if m < 48 * 60 else f"{m // 1440} days"


def when(t, now):
    """A past moment, as short as it can be without being ambiguous."""
    days = (now.date() - t.date()).days
    if days <= 0:
        return clock12(t)
    return f"{t:%a} {clock12(t)}" if days < 7 else f"{t:%b} {t.day}"


def deg(x):
    return f"{round(x)}°"


def sky(code):
    """(icon, label) for a WMO weather code, as Open-Meteo reports it."""
    if code == 0:
        return "clear", "Clear"
    if code in (1, 2):
        return "partly", "Partly cloudy"
    if code == 3:
        return "cloudy", "Cloudy"
    if code in (45, 48):
        return "fog", "Fog"
    if 71 <= code <= 77 or code in (85, 86):
        return "snow", "Snow"
    if code >= 95:
        return "storm", "Storms"
    return "rain", "Rain"


# --- Weather -------------------------------------------------------------------

def local(now, tz):
    return now.astimezone(ZoneInfo(tz)) if tz else now


def is_daytime(wx, now):
    """Between today's sunrise and sunset. wx may be missing or days old; now is in the city's zone."""
    days = [d for d in (wx or {}).get("days", []) if d.get("sunrise") and d.get("sunset")]
    if not days:
        return 7 <= now.hour < 18
    today = next((d for d in days if d["date"] == now.date().isoformat()), days[-1])
    rise, sets = (datetime.fromisoformat(today[k]).time() for k in ("sunrise", "sunset"))
    return rise <= now.time().replace(tzinfo=None) < sets


# --- EYEz ----------------------------------------------------------------------

class EyezWatch:
    """Turns EYEz's /api/cameras answers into what the screen says.

    Durations use the monotonic clock: the Pi has no RTC, so the wall clock jumps after boot.
    """

    def __init__(self, mono):
        self.lock = threading.Lock()
        self.data = None
        self.started = mono
        self.bad = {}  # problem key -> (first seen, was it seen healthy before)
        self.healthy = set()

    def _track(self, key, wrong, mono):
        if wrong:
            self.bad.setdefault(key, (mono, key in self.healthy))
        else:
            self.bad.pop(key, None)
            self.healthy.add(key)

    def observe(self, data, mono):
        """data: the parsed /api/cameras answer, or None when EYEz did not answer."""
        with self.lock:
            self._track("eyez", data is None, mono)
            if data is None:
                return
            self.data = data
            seen = {"eyez"}
            for c in data["cameras"]:
                if not c["enabled"]:
                    continue
                cam, rec = ("camera", c["id"]), ("recorder", c["id"])
                r = c["recording"]
                wrong = r["mode"] != "off" and bool(r.get("error") or not (r["active"] or r["standby"]))
                self._track(cam, not c["online"], mono)
                self._track(rec, wrong and c["online"], mono)
                seen |= {cam, rec}
            for key in set(self.bad) - seen:  # removed or disabled cameras
                del self.bad[key]

    def _lasting(self, key, grace, mono):
        since = self.bad.get(key)
        return since if since and mono - since[0] >= grace else None

    def view(self, now, mono, temp=None):
        """Everything the EYEz screen shows, as plain strings. Equal views draw the same pixels."""
        with self.lock:
            data = self.data
            cams = [c for c in data["cameras"] if c["enabled"]] if data else []
            v = {"state": "ok", "title": "", "name": "", "label": "", "big": "",
                 "storage": "", "used": 0.0, "clips": "–", "kept": "–", "temp": deg(temp) if temp is not None else "–"}
            if data:
                st = data["storage"]
                gb, cap = st["recordings_bytes"] / 1024 ** 3, st["max_storage_gb"]
                v.update(storage=f"{gb:.0f} of {cap:.0f} GB", used=round(min(1.0, gb / cap), 2) if cap else 0.0,
                         clips=str(st["motion_clips_count"]), kept=f"{st['max_retention_days']} d")
            v["name"] = cams[0]["name"] if len(cams) == 1 else f"{len(cams)} cameras" if cams else ""

            def alert(title, since, what, name=None):
                first, seen_healthy = since
                start = now - timedelta(seconds=mono - first)
                lasted = duration(mono - first)
                v.update(state="alert", title=title, name=v["name"] if name is None else name,
                         label=f"Since {when(start, now)}" if seen_healthy else f"Since before {when(start, now)}",
                         big=f"{what} {lasted}" if seen_healthy and lasted != "now" else what)
                return v

            down = self._lasting("eyez", EYEZ_GRACE, mono)
            if down:
                return alert("EYEz down", down, "No answer", "")
            if not data:
                v.update(title="Starting", label="EYEz", big="Waiting")
                return v
            for kind, grace, title, what in (("camera", CAMERA_GRACE, "Camera down", "Offline"),
                                             ("recorder", RECORDER_GRACE, "Not saving", "Failing")):
                for c in cams:
                    since = self._lasting((kind, c["id"]), grace, mono)
                    if since:
                        return alert(title, since, what, c["name"])

            modes = [c["recording"]["mode"] for c in cams]
            if not cams:
                v.update(state="off", title="No camera", label="Cameras in use", big="None")
            elif all(m == "off" for m in modes):
                v.update(state="off", title="Not recording", label="Recording is", big="Switched off")
            else:
                active = any(c["recording"]["active"] for c in cams)
                last = max((c["motion"]["last_motion_at"] for c in cams if c["motion"].get("last_motion_at")), default=None)
                v.update(title="Recording" if active else "Watching", label="Last motion",
                         big=when(datetime.fromisoformat(last), now) if last else "None yet")
            return v


def soc_temp():
    try:
        with open("/sys/class/thermal/thermal_zone0/temp") as f:
            return int(f.read()) / 1000
    except (OSError, ValueError):
        return None


# --- Drawing -------------------------------------------------------------------

@lru_cache(maxsize=None)
def font(size, weight=900):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_axes([weight])
    return f


def fit(text, size, width, weight=900):
    """The largest font up to size at which text fits width."""
    while size > 12 and font(size, weight).getlength(text) > width:
        size -= 2
    return font(size, weight)


def top(d, x, y, text, f, fill, side="l"):
    """Draw with the top of the ink at y."""
    d.text((x, y - d.textbbox((0, 0), text, font=f, anchor="ls")[1]), text, font=f, fill=fill, anchor=side + "s")


def canvas(bg):
    im = Image.new("RGB", (W, H), bg)
    return im, ImageDraw.Draw(im)


@lru_cache(maxsize=64)
def icon(kind, size, day=True):
    """Weather icon, drawn 4x and scaled down for smooth edges."""
    s = size * 4
    u = s / 100
    im = Image.new("RGBA", (s, s))
    d = ImageDraw.Draw(im)

    def disc(x, y, r, fill):
        d.ellipse([(x - r) * u, (y - r) * u, (x + r) * u, (y + r) * u], fill=fill)

    def body(x, y, r):
        disc(x, y, r, rgb("FFD23C") if day else rgb("F4F0DC"))
        if not day:
            disc(x + r * 0.5, y - r * 0.3, r * 0.8, (0, 0, 0, 0))

    def cloud(dy, fill):
        disc(25, 63 + dy, 17, fill)
        disc(46, 52 + dy, 24, fill)
        disc(70, 62 + dy, 18, fill)
        d.rectangle([25 * u, (58 + dy) * u, 70 * u, (80 + dy) * u], fill=fill)

    pale, drop = rgb("F4FAFD"), rgb("7CC4FF")
    if kind == "clear":
        body(50, 50, 34)
    elif kind == "partly":
        body(66, 34, 22)
        cloud(0, pale)
    elif kind == "cloudy":
        cloud(-6, pale)
    else:
        cloud(-14, pale)
        for i, x in enumerate((28, 48, 68)):
            if kind == "rain":
                d.line([(x * u, 73 * u), ((x - 6) * u, 91 * u)], fill=drop, width=int(7 * u))
            elif kind == "snow":
                disc(x, 90 if i == 1 else 79, 5.5, WHITE)
            elif kind == "fog":
                d.line([(12 * u, (73 + i * 10) * u), (84 * u, (73 + i * 10) * u)], fill=pale, width=int(5 * u))
        if kind == "storm":
            d.polygon([(x * u, y * u) for x, y in ((54, 58), (36, 80), (48, 80), (42, 99), (64, 74), (52, 74))],
                      fill=rgb("FFB400"))
    return im.resize((size, size), Image.LANCZOS)


def draw_clock(t, now):
    im, d = canvas(t.bg)
    f = font(252)  # two digits leave room for AM/PM
    top(d, M - 4, 18, str(now.hour % 12 or 12), f, t.ink)
    top(d, M - 4, 218, f"{now.minute:02d}", f, t.ink)
    top(d, W - M, 18, "AM" if now.hour < 12 else "PM", font(52), t.ink, "r")
    date = f"{now:%A}, {now:%B} {now.day}"
    d.text((M, H - 32), date, font=fit(date, 52, W - 2 * M, 800), fill=t.ink, anchor="lm")
    return im


def draw_weather(t, city, wx, updated, now, day):
    im, d = canvas(t.bg)
    age = time.time() - updated if updated else 0
    note = "" if not wx else "Today" if age < 5400 else f"{duration(age)} ago"
    room = W - 2 * M - 12 - font(44, 800).getlength(note)
    d.text((M, 32), city, font=fit(city, 44, room, 800), fill=t.ink, anchor="lm")
    d.text((W - M, 32), note, font=font(44, 800), fill=t.ink, anchor="rm")
    if not wx:
        d.text((M, 150), "No weather yet", font=font(56), fill=t.ink, anchor="lm")
        return im
    d.rectangle([0, 286, W, H], fill=t.low)
    kind, label = sky(wx["code"])
    temp = deg(wx["temp"])
    top(d, M - 4, 66, temp, fit(temp, 234, 274), t.ink)
    ic = icon(kind, 96, day)
    im.paste(ic, (W - M - 81, 146), ic)
    today = now.date().isoformat()
    range_ = next((f"{deg(x['hi'])}/{deg(x['lo'])}" for x in wx["days"] if x["date"] == today), "")
    fr = font(48)
    d.text((W - M, 254), range_, font=fr, fill=t.ink, anchor="rm")
    d.text((M, 254), label, font=fit(label, 48, W - 2 * M - 12 - fr.getlength(range_), 800), fill=t.ink, anchor="lm")
    col = (W - 2 * M) / 3
    faded = tuple(int(a * 0.75 + b * 0.25) for a, b in zip(t.ink, t.low))
    for i, x in enumerate([x for x in wx["days"] if x["date"] > today][:3]):
        left = M + i * col
        d.text((left, 308), f"{datetime.fromisoformat(x['date']):%a}", font=font(40, 800), fill=t.ink, anchor="lm")
        ic = icon(sky(x["code"])[0], 46)
        im.paste(ic, (int(left - 5), 321), ic)
        hi = deg(x["hi"])
        top(d, left - 1, 370, hi, fit(hi, 76, col - 6), t.ink)
        d.text((left, 455), deg(x["lo"]), font=font(40, 800), fill=faded, anchor="lm")
    return im


def draw_eyez(t, v, wx, now, day):
    im, d = canvas(t.bg)
    d.rectangle([0, 0, W, BAR - 1], fill=BLACK)
    y, big = BAR // 2, font(44)
    d.text((M, y), hm(now), font=big, fill=WHITE, anchor="lm")
    left, right = M + big.getlength(hm(now)), W - M
    if wx:
        temp = deg(wx["temp"])
        d.text((right, y), temp, font=big, fill=WHITE, anchor="rm")
        right -= big.getlength(temp) + 36
        ic = icon(sky(wx["code"])[0], 32, day)
        im.paste(ic, (int(right), y - 16), ic)
    date = f"{now:%a}, {now:%b} {now.day}"
    d.text(((left + right) / 2, y), date, font=fit(date, 29, right - left - 8, 800), fill=WHITE, anchor="mm")

    d.text((M, 82), "EYEz", font=font(38, 800), fill=t.ink, anchor="lm")
    d.text((W - M, 82), v["name"], font=fit(v["name"], 38, 200, 800), fill=t.ink, anchor="rm")
    top(d, M - 1, 108, v["title"], fit(v["title"], 86, W - 2 * M), t.accent)

    alert = v["state"] == "alert"
    ink = ALERT_INK if alert else t.ink
    d.rounded_rectangle([M, 192, W - M, 304], 12, fill=WHITE if alert else t.low)
    inner = W - 2 * M - 28
    d.text((M + 14, 216), v["label"], font=fit(v["label"], 34, inner, 800), fill=ink, anchor="lm")
    top(d, M + 13, 240, v["big"], fit(v["big"], 76, inner), ink)

    d.text((M, 332), "Storage", font=font(34, 800), fill=t.ink, anchor="lm")
    d.text((W - M, 332), v["storage"], font=font(34), fill=t.ink, anchor="rm")
    d.rounded_rectangle([M, 354, W - M, 370], 8, fill=t.low)
    if v["used"]:
        d.rounded_rectangle([M, 354, M + max(16, (W - 2 * M) * v["used"]), 370], 8, fill=t.accent)
    col = (W - 2 * M) / 3
    for i, (text, label) in enumerate(((v["clips"], "Motion"), (v["kept"], "Kept"), (v["temp"], "Pi temp °C"))):
        d.text((M + i * col, 433), text, font=fit(text, 62, col - 16), fill=t.ink, anchor="ls")
        d.text((M + i * col, 456), label, font=font(26, 800), fill=t.ink, anchor="lm")
    return im


def toast(im, text):
    d = ImageDraw.Draw(im)
    f = font(32, 800)
    half = f.getlength(text) / 2 + 18
    d.rounded_rectangle([W / 2 - half, H - 66, W / 2 + half, H - 18], 24, fill=BLACK, outline=WHITE, width=2)
    d.text((W / 2, H - 42), text, font=f, fill=WHITE, anchor="mm")
    return im


def draw(page, city, wx, updated, view, now, day):
    tones = DAY if day else NIGHT
    if page == "clock":
        return draw_clock(tones["clock"], now)
    if page == "weather":
        return draw_weather(tones["weather"], city, wx, updated, now, day)
    return draw_eyez(tones[view["state"]], view, wx, now, day)


# --- Page turning --------------------------------------------------------------

class Pager:
    """Which page is up. An alert holds the EYEz page; a tap still shows another for one turn."""

    def __init__(self, seconds, mono):
        self.seconds, self.started = seconds, mono
        self.page, self.paused, self.alert = PAGES[0], False, False

    def go(self, page, mono):
        self.page, self.started = page, mono

    def step(self, events, alert, mono):
        if alert and not self.alert:
            self.paused = False
            self.go("eyez", mono)
        self.alert = alert
        following = PAGES[(PAGES.index(self.page) + 1) % len(PAGES)]
        for ev in events:
            if ev == "tap":
                self.paused = False
                self.go(following, mono)
                return
            self.paused, self.started = not self.paused, mono
        if not self.paused and mono - self.started >= self.seconds:
            self.go("eyez" if alert else following, mono)


# --- Running -------------------------------------------------------------------

def start_sources(cfg, store, watch):
    import sources
    city = cfg["weather"][0]
    sources.every("weather", lambda: 900, lambda: store.set("weather", city["name"], sources.fetch_weather(city)))
    url = cfg["panel"].get("eyez_url", "http://127.0.0.1:8000").rstrip("/") + "/api/cameras"

    def poll():
        answering = None
        while True:
            try:
                r = sources.requests.get(url, timeout=5)
                r.raise_for_status()
                watch.observe(r.json(), time.monotonic())
                ok = True
            except Exception as e:  # not running, still starting, or an answer we cannot read
                watch.observe(None, time.monotonic())
                ok = False
                if answering is not False:
                    log.warning("eyez: %s", e)
            if ok and not answering:
                log.info("eyez: answering")
            answering = ok
            time.sleep(POLL_SECONDS)
    threading.Thread(target=poll, name="eyez", daemon=True).start()


def run(cfg, fb, store, taps):
    watch = EyezWatch(time.monotonic())
    start_sources(cfg, store, watch)
    city = cfg["weather"][0]
    pager = Pager(cfg["display"].get("page_seconds", 10), time.monotonic())
    shown, state, note, note_until, temp, temp_at = None, None, "", 0.0, None, -1e9
    while True:
        events = []
        try:
            events.append(taps.get(timeout=0.2))
            while True:
                events.append(taps.get_nowait())
        except queue.Empty:
            pass
        mono, now = time.monotonic(), datetime.now().astimezone()
        if mono - temp_at >= 30:
            temp, temp_at = soc_temp(), mono
        snap, updated, _ = store.snapshot()
        wx = snap["weather"].get(city["name"])
        here = local(now, city.get("tz"))
        day = is_daytime(wx, here)
        view = watch.view(now.replace(tzinfo=None), mono, temp)
        if view["title"] != state:
            state = view["title"]
            log.info("status: %s %s", state, view["name"])

        was = pager.paused
        pager.step(events, view["state"] == "alert", mono)
        if pager.paused != was:
            note, note_until = "Paused" if pager.paused else "Resumed", mono + 2
        text = note if mono < note_until else ""

        # Redraw only when something on this page changed.
        minute = now.strftime("%Y-%m-%d %H:%M")
        stamp = updated.get("weather")
        key = (pager.page, day, text, minute, stamp, tuple(view.values()) if pager.page == "eyez" else None)
        if key == shown:
            continue
        im = draw(pager.page, city["name"], wx, stamp, view, here if pager.page == "weather" else now, day)
        fb.write(0, toast(im, text) if text else im)
        shown = key


def preview(cfg, out):
    """Save every screen, day and night: live data first, then the EYEz states it is not in."""
    import sources
    os.makedirs(out, exist_ok=True)
    store, watch = sources.Store(), EyezWatch(time.monotonic())
    start_sources(cfg, store, watch)
    city = cfg["weather"][0]
    deadline = time.time() + 30
    while time.time() < deadline and not (store.data["weather"] and watch.data):
        time.sleep(0.5)
    snap, updated, _ = store.snapshot()
    wx, now = snap["weather"].get(city["name"]), datetime.now()
    view = watch.view(now, time.monotonic(), soc_temp())
    samples = {
        "live": view,
        "recording": dict(view, state="ok", title="Recording", label="Last motion", big="10:12 AM"),
        "watching": dict(view, state="ok", title="Watching", label="Last motion", big="Wed 10:12 AM"),
        "off": dict(view, state="off", title="Not recording", label="Recording is", big="Switched off"),
        "camera-down": dict(view, state="alert", title="Camera down", label="Since 10:30 AM", big="Offline 4 min"),
        "eyez-down": dict(view, state="alert", title="EYEz down", name="", label="Since 10:30 AM", big="No answer 4 min"),
    }
    here = local(datetime.now().astimezone(), city.get("tz"))
    for day in (True, False):
        for page, name, v in [("clock", "clock", view), ("weather", "weather", view)] + [
                ("eyez", f"eyez-{k}", v) for k, v in samples.items()]:
            t0 = time.perf_counter()
            im = draw(page, city["name"], wx, updated.get("weather"), v, here, day)
            ms = (time.perf_counter() - t0) * 1000
            path = f"{'day' if day else 'night'}-{name}.png"
            im.save(os.path.join(out, path))
            print(f"{path}  rendered in {ms:.0f} ms")
