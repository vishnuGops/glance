#!/usr/bin/env python3
"""Glance: a glanceable dashboard for a 3.5in SPI LCD on a Raspberry Pi.

Draws straight to the LCD's framebuffer (no X). Pages rotate every few
seconds; tap the screen to skip ahead, hold for a second to pause. When your
computer's heartbeat goes stale it shows the away screen instead
(falling-pixel photo frame, or a clock); a tap wakes it. With a [panel] section in
the config it shows the surveillance panel (panel.py) instead of all that.

    dashboard.py              run on the LCD
    dashboard.py --preview D  fetch once and save every page as PNGs in D
    dashboard.py --config F   use F instead of config.toml
"""
import argparse
import logging
import math
import os
import queue
import sys
import threading
import time
import tomllib
from datetime import datetime

import numpy as np
from PIL import Image

import panel
import photoframe
import render
import sources

HERE = os.path.dirname(os.path.abspath(__file__))
FPS = 15
HOLD_SECONDS = 0.8

log = logging.getLogger("dashboard")


def load_config(path=None):
    path = path or os.path.join(HERE, "config.toml")
    if not os.path.exists(path):
        sys.exit(f"{path} not found: copy config.example.toml to config.toml and edit it")
    with open(path, "rb") as f:
        return tomllib.load(f)


def build_pages(cfg, snap):
    pages = ["upcoming"]
    pages += [f"results:{i}" for i in range(math.ceil(len(render.result_rows(cfg)) / render.ROWS))]
    pages += ["weather"]
    pages += [f"markets:{i}" for i in range(math.ceil(len(cfg["markets"]["symbols"]) / render.ROWS))]
    pages += [f"news:{i}" for i in range(len(cfg["news"]))]
    if render.live_events(snap):
        # Show live games first and again after every two other pages.
        pages = [p for i, page in enumerate(pages) for p in (["live", page] if i % 2 == 0 else [page])]
    return pages


def touch_events(out, name):
    """Feed "tap" / "hold" into out. Any spot on the screen works, so no calibration is needed."""
    import evdev
    from evdev import ecodes
    while True:
        dev = None
        try:
            for path in evdev.list_devices():
                d = evdev.InputDevice(path)
                if d.name == name:
                    dev = d
                    break
                d.close()
            if dev is None:
                time.sleep(10)
                continue
            down, last = None, 0.0
            for ev in dev.read_loop():
                if ev.type != ecodes.EV_KEY or ev.code != ecodes.BTN_TOUCH:
                    continue
                t = ev.timestamp()
                if ev.value == 1:
                    down = t
                elif ev.value == 0 and down is not None:
                    held, down = t - down, None
                    if t - last > 0.35:  # the resistive panel bounces
                        last = t
                        out.put("hold" if held >= HOLD_SECONDS else "tap")
        except OSError as e:
            log.warning("touch: %s", e)
            time.sleep(5)


def run(cfg):
    import fb as fbmod
    disp = cfg["display"]
    fb = fbmod.Framebuffer(disp.get("framebuffer", "fb_ili9486"))
    if (fb.width, fb.height) != (render.W, render.H):
        sys.exit(f"LCD is {fb.width}x{fb.height}, expected {render.W}x{render.H} (portrait): "
                 "set dtoverlay=tft35a:rotate=0 (or rotate=180) in /boot/firmware/config.txt")
    store = sources.Store()
    taps = queue.Queue()
    threading.Thread(target=touch_events, args=(taps, disp.get("touch", "ADS7846 Touchscreen")),
                     name="touch", daemon=True).start()
    fb.clear()
    if "panel" in cfg:
        panel.run(cfg, fb, store, taps)
    sources.start(store, cfg)
    r = render.Renderer(cfg)

    page_secs = disp.get("page_seconds", 10)
    speed = disp.get("ticker_speed", 36)
    page, started, paused = None, time.monotonic(), False
    body_key = header_key = ticker_key = away_key = object()  # matches nothing, so the first frame draws everything
    strip, offset = None, 0.0

    # Presence: your computer touches the heartbeat file over ssh every minute while it is in use
    # (heartbeat/desk-heartbeat.ps1 on Windows). A stale or missing file means away. No [presence] = always here.
    pres = cfg.get("presence")
    here, away, checked, wake_until = True, False, -1e9, 0.0
    photos = photoframe.PhotoFrame(cfg, HERE, FPS) if cfg.get("away", {}).get("mode") == "photos" else None
    show_photos = False

    while True:
        t0 = time.monotonic()
        snap, updated, version = store.snapshot()
        now = datetime.now().astimezone()
        minute = now.strftime("%H:%M")

        if pres and t0 - checked >= 5:
            checked = t0
            try:
                here = time.time() - os.stat(pres["heartbeat_file"]).st_mtime < pres.get("stale_seconds", 150)
            except FileNotFoundError:
                here = False
        events = []
        while not taps.empty():
            events.append(taps.get_nowait())
        if away and events:  # a tap on the away screen only wakes it
            wake_until, events = t0 + pres.get("tap_wake_minutes", 15) * 60, []
        if not here and t0 >= wake_until:
            if not away:
                log.info("away: no heartbeat")
                away, away_key = True, object()
                show_photos = bool(photos and photos.photos())  # no photos: fall back to the clock
                if show_photos:
                    photos.phase = None  # build a fresh photo from black
            if show_photos:
                try:
                    arr, delay = photos.frame(t0)
                except Exception:  # unreadable photo etc.: keep the away screen alive with the clock
                    log.exception("photo frame")
                    show_photos = False
                    continue
                fb.write565(0, arr)
                time.sleep(max(0.0, delay - (time.monotonic() - t0)))
                continue
            key = (minute, updated.get("weather"))
            if key != away_key:
                fb.write(0, r.away(snap, now))
                away_key = key
            time.sleep(0.5)
            continue
        if away:
            log.info("back: %s", "heartbeat" if here else "tap")
            away, page, paused = False, None, False
            body_key = header_key = ticker_key = object()

        pages = build_pages(cfg, snap)
        if page not in pages:
            page, started = pages[0], t0

        advance = False
        for ev in events:
            if ev == "tap":
                advance, paused = True, False
            else:
                paused, started = not paused, t0
        if advance or (not paused and t0 - started >= page_secs):
            page, started = pages[(pages.index(page) + 1) % len(pages)], t0
        index = pages.index(page)

        key = (page, version, minute, paused, index, len(pages))
        if key != body_key:
            fb.write(render.BODY_Y, r.body(page, snap, updated, now, index, len(pages), paused))
            body_key = key
        key = (minute, updated.get("weather"))
        if key != header_key:
            fb.write(0, r.header(snap, now))
            header_key = key

        key = updated.get("quotes")
        if key != ticker_key:
            arr = fbmod.to565(r.ticker(snap))
            strip = np.hstack([arr, arr]) if arr.shape[1] > render.W and speed else arr[:, :render.W]
            ticker_key, offset = key, 0.0
        if strip.shape[1] > render.W:
            o = int(offset) % (strip.shape[1] // 2)
            fb.write565(render.TICKER_Y, strip[:, o:o + render.W])
            offset += speed / FPS
        else:
            fb.write565(render.TICKER_Y, strip)

        time.sleep(max(0.0, 1 / FPS - (time.monotonic() - t0)))


def preview(cfg, out):
    """Fetch everything once, then save each page as it would appear on the LCD."""
    os.makedirs(out, exist_ok=True)
    store = sources.Store()
    sources.start(store, cfg)
    want = {"weather": len(cfg["weather"]), "quotes": len(cfg["markets"]["symbols"]),
            "teams": len(cfg["teams"]), "news": len(cfg["news"])}
    deadline = time.time() + 90
    while time.time() < deadline:
        snap, _, _ = store.snapshot()
        if all(len(snap[k]) >= n for k, n in want.items()) and (snap["ipl"] or "ipl" not in cfg):
            break
        time.sleep(1)
    snap, updated, _ = store.snapshot()
    missing = {k: n - len(snap[k]) for k, n in want.items() if len(snap[k]) < n}
    if missing:
        log.warning("still missing after 90 s: %s", missing)
    now = datetime.now().astimezone()
    r = render.Renderer(cfg)
    pages = build_pages(cfg, snap)
    if "live" not in pages:
        pages.insert(0, "live")
    header, ticker = r.header(snap, now), r.ticker(snap)
    for i, page in enumerate(pages):
        t0 = time.perf_counter()
        body = r.body(page, snap, updated, now, i, len(pages), False)
        ms = (time.perf_counter() - t0) * 1000
        im = Image.new("RGB", (render.W, render.H))
        im.paste(header, (0, 0))
        im.paste(body, (0, render.BODY_Y))
        im.paste(ticker.crop((0, 0, render.W, render.TICKER_H)), (0, render.TICKER_Y))
        name = f"{i:02d}-{page.replace(':', '-')}.png"
        im.save(os.path.join(out, name))
        print(f"{name}  rendered in {ms:.0f} ms")
    r.away(snap, now).save(os.path.join(out, f"{len(pages):02d}-away.png"))


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--preview", metavar="DIR", help="save every page as PNGs instead of drawing on the LCD")
    p.add_argument("--config", metavar="FILE", help="config file (default: config.toml next to this script)")
    p.add_argument("--theme", choices=("bento", "precision"), help="override [display] theme")
    args = p.parse_args()
    cfg = load_config(args.config)
    if args.theme:
        cfg.setdefault("display", {})["theme"] = args.theme
    if args.preview:
        (panel.preview if "panel" in cfg else preview)(cfg, args.preview)
    else:
        run(cfg)


if __name__ == "__main__":
    main()
