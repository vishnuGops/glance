"""Draws the 320x480 portrait dashboard: header, paged body and stock ticker.

Body text is kept large (14 px minimum) and bright: on this panel at arm's
length, small or gray text is unreadable. Gray is only for lines and dots.
"""
import logging
import os
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFont

import icons
from sources import market_open

W, H = 320, 480
HEADER_H, TICKER_H = 64, 28
BODY_Y = HEADER_H
BODY_H = H - HEADER_H - TICKER_H
TICKER_Y = H - TICKER_H
TOP, BOTTOM = 40, 362          # content band inside the body
DOTS_Y = 374
ROWS = 5                       # rows per page on Results and Markets

log = logging.getLogger("render")

BG = (0, 0, 0)
CARD = (20, 20, 24)
LINE = (44, 44, 50)
DIM = (70, 70, 78)
TEXT = (255, 255, 255)
TEXT2 = (226, 226, 232)        # secondary text: still bright, just not pure white
ACCENT = (64, 156, 255)
GREEN = (52, 211, 92)
RED = (255, 84, 74)
AMBER = (255, 172, 40)

# The header keeps its original sizes, but is as bright as the body.
HDR_TEXT = TEXT
HDR_MUTED = TEXT2

FONTS = {
    "inter": "/usr/share/fonts/opentype/inter/Inter-{}.otf",      # apt fonts-inter
    "iosevka": "/usr/local/share/fonts/iosevka/Iosevka-{}.ttf",   # GitHub release v34.9.0
}
font_path = FONTS["inter"]


@lru_cache(maxsize=None)
def font(size, weight="Regular"):
    return ImageFont.truetype(font_path.format(weight), size)


# --- Text and shape helpers ---------------------------------------------------

def ellipsize(text, f, width):
    if f.getlength(text) <= width:
        return text
    while text and f.getlength(text + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def wrap(text, f, width, max_lines):
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}" if cur else word
        if cur and f.getlength(trial) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    lines = [ellipsize(ln, f, width) for ln in lines]
    if len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [ellipsize(f"{lines[max_lines - 1]} {lines[max_lines]}", f, width)]
    return lines


def spaced(d, x, y, text, f, fill, spacing=1.2):
    for ch in text:
        d.text((x, y), ch, font=f, fill=fill, anchor="ls")
        x += f.getlength(ch) + spacing
    return x


def triangle(d, x, cy, size, up, fill):
    h = size * 0.75
    if up:
        pts = [(x, cy + h / 2), (x + size, cy + h / 2), (x + size / 2, cy - h / 2)]
    else:
        pts = [(x, cy - h / 2), (x + size, cy - h / 2), (x + size / 2, cy + h / 2)]
    d.polygon(pts, fill=fill)


def tint(color, k):
    return tuple(int(c * k) for c in color)


@lru_cache(maxsize=256)
def _logo(path, size):
    try:
        im = Image.open(path).convert("RGBA")
    except OSError:
        return None
    im.thumbnail((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(im, ((size - im.width) // 2, (size - im.height) // 2))
    return out


def paste_logo(im, team, x, y, size):
    lg = _logo(team["logo"], size) if team.get("logo") else None
    if lg:
        im.paste(lg, (x, y), lg)
        return
    d = ImageDraw.Draw(im)
    d.ellipse([x, y, x + size - 1, y + size - 1], fill=(48, 48, 56))
    d.text((x + size / 2, y + size / 2), (team.get("abbr") or "?")[:3],
           font=font(max(9, size // 3), "Bold"), fill=TEXT, anchor="mm")


COMP_SHORT = [
    ("champions league", "UCL"), ("europa league", "UEL"), ("conference league", "UECL"),
    ("premier league", "EPL"), ("laliga", "LALIGA"), ("copa del rey", "COPA"),
    ("supercopa", "SUPERCOPA"), ("fa cup", "FA CUP"), ("carabao", "EFL CUP"),
    ("league cup", "EFL CUP"), ("community shield", "SHIELD"), ("super cup", "SUPER CUP"),
    ("club world cup", "CWC"), ("leagues cup", "LEAGUES CUP"), ("major league soccer", "MLS"),
    ("mls", "MLS"), ("bundesliga", "BUNDESLIGA"), ("dfb pokal", "POKAL"), ("serie a", "SERIE A"),
    ("coppa italia", "COPPA"), ("ligue 1", "LIGUE 1"), ("eredivisie", "EREDIVISIE"), ("nba", "NBA"),
]


def comp_short(name):
    n = (name or "").lower()
    for key, short in COMP_SHORT:
        if key in n:
            return short
    return (name or "").upper()[:10]


def fmt_time(dt):
    return dt.strftime("%-I:%M %p")


def day_label(dt, now):
    days = (dt.date() - now.date()).days
    if days == 0:
        return "TODAY"
    if days == 1:
        return "TMRW"
    if 1 < days < 7:
        return dt.strftime("%a").upper()
    return dt.strftime("%b %-d").upper()


def until(dt, now):
    s = (dt - now).total_seconds()
    if s < 60:
        return "now"
    if s < 3600:
        return f"in {int(s // 60)}m"
    if s < 86400:
        return f"in {int(s // 3600)}h"
    return f"in {int(s // 86400)}d"


def ago(ts):
    s = time.time() - ts
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)}m ago"
    if s < 86400:
        return f"{int(s // 3600)}h ago"
    return f"{int(s // 86400)}d ago"


# --- Views over the store snapshot --------------------------------------------

def all_events(snap):
    out = {}
    for evs in snap["teams"].values():
        for ev in evs:
            out[ev["id"]] = ev
    return out


def live_events(snap):
    return sorted((ev for ev in all_events(snap).values() if ev["state"] == "in"), key=lambda ev: ev["date"])


def upcoming(snap, n):
    now = datetime.now(timezone.utc)
    evs = [ev for ev in all_events(snap).values()
           if ev["state"] == "in" or (ev["state"] == "pre" and ev["date"] >= now - timedelta(hours=3))]
    evs.sort(key=lambda ev: (ev["state"] != "in", ev["date"]))
    return evs[:n]


def by_change(cfg, snap):
    """Symbols from best to worst day; ones without a quote yet go last."""
    def key(sym):
        q = snap["quotes"].get(sym)
        chg = q["change"] if q else None
        return (chg is None, -(chg or 0))
    return sorted(cfg["markets"]["symbols"], key=key)


def result_rows(cfg):
    """Rows on the Results pages: one per team, then IPL."""
    return [("team", t) for t in cfg["teams"]] + ([("ipl", None)] if "ipl" in cfg else [])


# --- Renderer -----------------------------------------------------------------

class Renderer:
    def __init__(self, cfg):
        global font_path
        name = cfg["display"].get("font", "inter").lower()
        if name not in FONTS:
            raise SystemExit(f'font = "{name}" in config.toml: use one of {", ".join(FONTS)}')
        font_path = FONTS[name]
        if not os.path.exists(font_path.format("Regular")):
            raise SystemExit(f"{font_path.format('Regular')} is missing: run ./install.sh to install the {name} font")
        font.cache_clear()
        self.cfg = cfg
        self.followed = {str(t["id"]) for t in cfg["teams"]}

    # Header: three equal sections (clock | day and date | weather), each centred.
    # Sizes are fixed: the largest that fit the widest case, so nothing jumps around.
    SECTION = W / 3
    PAD = 6

    def header_sizes(self):
        if not hasattr(self, "_hdr"):
            room = self.SECTION - 2 * self.PAD
            pf = font(14, "Bold")
            clock = next(s for s in range(56, 20, -1)
                         if font(s, "SemiBold").getlength("12:58") + 2 + pf.getlength("PM") <= room)
            icon = 36
            temp = next(s for s in range(48, 16, -1) if font(s, "SemiBold").getlength("100°") + 2 + icon <= room)
            self._hdr = clock, temp, icon
        return self._hdr

    def header(self, snap, now):
        im = Image.new("RGB", (W, HEADER_H), BG)
        d = ImageDraw.Draw(im)
        clock, temp_size, icon_size = self.header_sizes()
        base = 47

        t, ap = now.strftime("%-I:%M"), now.strftime("%p")
        f, pf = font(clock, "SemiBold"), font(14, "Bold")
        x = (self.SECTION - (f.getlength(t) + 2 + pf.getlength(ap))) / 2
        d.text((x, base), t, font=f, fill=HDR_TEXT, anchor="ls")
        d.text((x + f.getlength(t) + 2, base), ap, font=pf, fill=HDR_MUTED, anchor="ls")

        mid = self.SECTION * 1.5
        d.text((mid, 27), now.strftime("%a").upper(), font=font(17, "Bold"), fill=ACCENT, anchor="ms")
        d.text((mid, base + 3), now.strftime("%b %-d"), font=font(20, "SemiBold"), fill=HDR_TEXT, anchor="ms")

        wx = snap["weather"].get(self.cfg["weather"][0]["name"])
        if wx:
            temp = f"{round(wx['temp'])}°"
            ft = font(temp_size, "SemiBold")
            x = self.SECTION * 2 + (self.SECTION - (icon_size + 2 + ft.getlength(temp))) / 2
            icon = icons.weather(wx["code"], wx["is_day"], icon_size)
            im.paste(icon, (int(x), (HEADER_H - icon_size) // 2), icon)
            d.text((x + icon_size + 2, base), temp, font=ft, fill=HDR_TEXT, anchor="ls")
        d.line([(0, HEADER_H - 1), (W, HEADER_H - 1)], fill=LINE)
        return im

    # Ticker: one long strip, scrolled by the caller.
    def ticker(self, snap):
        quotes = snap["quotes"]
        fs, fp = font(16, "Bold"), font(16, "Medium")
        parts = []
        for sym in by_change(self.cfg, snap):
            q = quotes.get(sym)
            if q and q["price"] is not None:
                parts.append((sym, f"{q['price']:,.2f}", q["change"]))
        if not parts:
            im = Image.new("RGB", (W, TICKER_H), BG)
            d = ImageDraw.Draw(im)
            d.line([(0, 0), (W, 0)], fill=LINE)
            d.text((W / 2, 20), "Markets loading…", font=fp, fill=TEXT2, anchor="ms")
            return im
        widths = []
        for sym, price, chg in parts:
            pct = f"{abs(chg):.2f}%" if chg is not None else ""
            widths.append(fs.getlength(sym) + 7 + fp.getlength(price) + 9 + 10 + 4 + fs.getlength(pct) + 30)
        im = Image.new("RGB", (max(W, int(sum(widths))), TICKER_H), BG)
        d = ImageDraw.Draw(im)
        d.line([(0, 0), (im.width, 0)], fill=LINE)
        x = 14
        for (sym, price, chg), w in zip(parts, widths):
            x0 = x
            d.text((x, 20), sym, font=fs, fill=TEXT, anchor="ls")
            x += fs.getlength(sym) + 7
            d.text((x, 20), price, font=fp, fill=TEXT, anchor="ls")
            x += fp.getlength(price) + 9
            if chg is not None:
                color = GREEN if chg >= 0 else RED
                triangle(d, x, 14.5, 10, chg >= 0, color)
                x += 14
                d.text((x, 20), f"{abs(chg):.2f}%", font=fs, fill=color, anchor="ls")
            x = x0 + w
            d.ellipse([x - 17, 13, x - 13, 17], fill=DIM)
        return im

    # Away screen: full-screen clock and weather while nobody is at the desk.
    # Only the minute and the weather change, so it costs one small redraw a minute.
    def away(self, snap, now):
        im = Image.new("RGB", (W, H), BG)
        d = ImageDraw.Draw(im)

        t, ap = now.strftime("%-I:%M"), now.strftime("%p")
        pf = font(24, "Bold")
        size = next(s for s in range(120, 40, -2)
                    if font(s, "SemiBold").getlength("12:58") + 4 + pf.getlength("PM") <= W - 32)
        f = font(size, "SemiBold")
        x = (W - (f.getlength(t) + 4 + pf.getlength(ap))) / 2
        d.text((x, 150), t, font=f, fill=TEXT, anchor="ls")
        d.text((x + f.getlength(t) + 4, 150), ap, font=pf, fill=TEXT2, anchor="ls")
        d.text((W / 2, 196), now.strftime("%A").upper(), font=font(20, "Bold"), fill=ACCENT, anchor="ms")
        d.text((W / 2, 228), now.strftime("%B %-d"), font=font(24, "SemiBold"), fill=TEXT, anchor="ms")
        d.line([(40, 262), (W - 40, 262)], fill=LINE)

        first, *rest = self.cfg["weather"]
        wx = snap["weather"].get(first["name"])
        d.text((W / 2, 300), first["name"].upper(), font=font(16, "Bold"), fill=ACCENT, anchor="ms")
        if not wx:
            d.text((W / 2, 350), "Loading weather…", font=font(18, "Medium"), fill=TEXT2, anchor="ms")
            return im
        temp, isz = f"{round(wx['temp'])}°", 56
        ft, uf = font(52, "SemiBold"), font(18, "SemiBold")
        x = (W - (isz + 10 + ft.getlength(temp) + uf.getlength(wx["unit"]))) / 2
        icon = icons.weather(wx["code"], wx["is_day"], isz)
        im.paste(icon, (int(x), 314), icon)
        x += isz + 10
        d.text((x, 364), temp, font=ft, fill=TEXT, anchor="ls")
        d.text((x + ft.getlength(temp), 336), wx["unit"], font=uf, fill=TEXT2, anchor="ls")
        today = wx["days"][0]
        line = f"{icons.describe(wx['code'])} · H {round(today['hi'])}° L {round(today['lo'])}°"
        lf = font(17, "Medium")
        d.text((W / 2, 400), ellipsize(line, lf, W - 32), font=lf, fill=TEXT2, anchor="ms")

        if rest:
            city = rest[0]
            other = snap["weather"].get(city["name"])
            if other:
                local = now.astimezone(ZoneInfo(city["tz"]))
                line = f"{city['name']} {fmt_time(local)} · {round(other['temp'])}°{other['unit']}"
                d.text((W / 2, 448), ellipsize(line, lf, W - 32), font=lf, fill=TEXT2, anchor="ms")
        return im

    # Body: one page plus the page dots.
    def body(self, page, snap, updated, now, index, count, paused):
        im = Image.new("RGB", (W, BODY_H), BG)
        d = ImageDraw.Draw(im)
        kind, _, arg = page.partition(":")
        try:
            getattr(self, f"page_{kind}")(im, d, snap, updated, now, arg)
        except Exception as e:  # keep the loop alive; one bad page should not blank the screen
            im = Image.new("RGB", (W, BODY_H), BG)
            d = ImageDraw.Draw(im)
            d.text((W / 2, BODY_H / 2), f"{kind}: {type(e).__name__}", font=font(16), fill=AMBER, anchor="mm")
            log.exception("page %s", page)
        self.dots(d, index, count, paused)
        return im

    def title(self, d, text, updated=None, right=None, right_fill=TEXT2, page=None, pages=1):
        x = spaced(d, 14, 27, text.upper(), font(15, "Bold"), ACCENT, 1.5)
        if pages > 1:
            d.text((x + 6, 27), f"{page + 1}/{pages}", font=font(15, "Bold"), fill=TEXT2, anchor="ls")
        if right is None and updated and time.time() - updated > 3600:
            right, right_fill = f"stale · {ago(updated)}", AMBER
        if right:
            d.text((W - 14, 27), right, font=font(14, "SemiBold"), fill=right_fill, anchor="rs")

    def empty(self, d, msg):
        d.text((W / 2, (TOP + BOTTOM) / 2), msg, font=font(18, "Medium"), fill=TEXT2, anchor="mm")

    def dots(self, d, index, count, paused):
        if paused:
            d.text((W / 2, DOTS_Y + 7), "PAUSED · hold to resume", font=font(14, "Bold"), fill=AMBER, anchor="ms")
            return
        gap, small, big = 6, 5, 16
        x = (W - (big + (count - 1) * small + (count - 1) * gap)) / 2
        for i in range(count):
            if i == index:
                d.rounded_rectangle([x, DOTS_Y, x + big, DOTS_Y + small], radius=2, fill=ACCENT)
                x += big + gap
            else:
                d.ellipse([x, DOTS_Y, x + small, DOTS_Y + small], fill=DIM)
                x += small + gap

    def team_style(self, team, size):
        if team["id"] in self.followed:
            return font(size, "Bold"), TEXT
        return font(size, "Regular"), TEXT2

    def tag(self, d, right, top, text):
        """Competition badge; returns its width."""
        tf = font(13, "Bold")
        tw = tf.getlength(text) + 14
        d.rounded_rectangle([right - tw, top, right, top + 21], radius=10, fill=(38, 38, 46))
        d.text((right - tw / 2, top + 16), text, font=tf, fill=TEXT, anchor="ms")
        return tw

    # Pages ------------------------------------------------------------------

    def page_live(self, im, d, snap, updated, now, arg):
        self.title(d, "Live", right="● LIVE", right_fill=RED)
        y = TOP
        for ev in live_events(snap)[:3]:
            d.rounded_rectangle([8, y, W - 8, y + 104], radius=14, fill=CARD)
            d.text((22, y + 24), comp_short(ev["comp"]), font=font(15, "Bold"), fill=TEXT2, anchor="ls")
            d.text((W - 22, y + 24), ev["detail"], font=font(16, "Bold"), fill=RED, anchor="rs")
            for j, t in enumerate(ev["teams"][:2]):
                ly = y + 36 + j * 32
                paste_logo(im, t, 22, ly, 28)
                f, fill = self.team_style(t, 20)
                d.text((60, ly + 21), ellipsize(t["name"], f, 180), font=f, fill=fill, anchor="ls")
                d.text((W - 22, ly + 23), t["score"] or "0", font=font(28, "Bold"), fill=TEXT, anchor="rs")
            y += 112

    def page_upcoming(self, im, d, snap, updated, now, arg):
        self.title(d, "Up next", updated.get("teams"))
        evs = upcoming(snap, 5)
        if not evs:
            self.empty(d, "No upcoming games" if snap["teams"] else "Loading fixtures…")
            return
        y = TOP
        for i, ev in enumerate(evs):
            loc = ev["date"].astimezone(now.tzinfo)
            live = ev["state"] == "in"
            if live:
                d.text((14, y + 24), "LIVE", font=font(15, "Bold"), fill=RED, anchor="ls")
                d.text((14, y + 48), ellipsize(ev["detail"], font(17, "SemiBold"), 70), font=font(17, "SemiBold"),
                       fill=TEXT, anchor="ls")
                right_edge = W - 44
            else:
                d.text((14, y + 24), day_label(loc, now), font=font(15, "Bold"), fill=ACCENT, anchor="ls")
                d.text((14, y + 48), fmt_time(loc), font=font(17, "SemiBold"), fill=TEXT, anchor="ls")
                tw = self.tag(d, W - 14, y + 8, comp_short(ev["comp"]))
                u = until(loc, now)
                uf = font(15, "Medium")
                d.text((W - 14, y + 50), u, font=uf, fill=TEXT2, anchor="rs")
                right_edge = W - 22 - max(tw, uf.getlength(u))
            for j, t in enumerate(ev["teams"][:2]):
                ly = y + 6 + j * 26
                paste_logo(im, t, 92, ly + 2, 22)
                f, fill = self.team_style(t, 18)
                d.text((120, ly + 19), ellipsize(t["name"], f, right_edge - 120), font=f, fill=fill, anchor="ls")
                if live:
                    d.text((W - 14, ly + 20), t["score"] or "0", font=font(20, "Bold"), fill=TEXT, anchor="rs")
            if i < len(evs) - 1:
                d.line([(14, y + 61), (W - 14, y + 61)], fill=LINE)
            y += 64

    def page_results(self, im, d, snap, updated, now, arg):
        page = int(arg or 0)
        all_rows = result_rows(self.cfg)
        self.title(d, "Results", updated.get("teams"), page=page, pages=-(-len(all_rows) // ROWS))
        if not snap["teams"]:
            self.empty(d, "Loading results…")
            return
        rows = all_rows[page * ROWS:(page + 1) * ROWS]
        y = TOP
        for i, (kind, cfg) in enumerate(rows):
            if kind == "ipl":
                if snap.get("ipl") and snap["ipl"]["events"]:
                    self.ipl_row(d, snap["ipl"], y, now)
            else:
                self.result_row(im, d, snap, cfg, y, now)
            if i < len(rows) - 1:
                d.line([(14, y + 61), (W - 14, y + 61)], fill=LINE)
            y += 64

    def result_row(self, im, d, snap, cfg, y, now):
        evs = snap["teams"].get(cfg["name"]) or []
        tid = str(cfg["id"])
        done = [ev for ev in evs if ev["state"] == "post" and ev["completed"]]
        nxt = next((ev for ev in evs if ev["state"] == "pre"), None)
        ev = done[-1] if done else None
        src = ev or nxt
        me = next((t for t in src["teams"] if t["id"] == tid), None) if src else None
        if me:
            paste_logo(im, me, 14, y + 12, 30)
        name = me["name"] if me else cfg["name"]
        f1 = font(18, "Bold")
        d.text((54, y + 27), name, font=f1, fill=TEXT, anchor="ls")
        if ev and me:
            opp = next((t for t in ev["teams"] if t["id"] != tid), me)
            x = 54 + f1.getlength(name) + 9
            score = f"{me['score'] or 0}–{opp['score'] or 0}"
            d.text((x, y + 27), score, font=f1, fill=TEXT, anchor="ls")
            x += f1.getlength(score) + 9
            of = font(18)
            d.text((x, y + 27), ellipsize(opp["name"], of, W - 52 - x), font=of, fill=TEXT2, anchor="ls")
            loc = ev["date"].astimezone(now.tzinfo)
            d.text((54, y + 50), f"{comp_short(ev['comp'])} · {loc.strftime('%b %-d')}", font=font(15, "Medium"),
                   fill=TEXT2, anchor="ls")
            res, color = ("W", GREEN) if me["winner"] else ("L", RED) if opp["winner"] else ("D", TEXT2)
            d.rounded_rectangle([W - 42, y + 15, W - 14, y + 43], radius=7, fill=tint(color, 0.3))
            d.text((W - 28, y + 35), res, font=font(17, "Bold"), fill=color, anchor="ms")
        else:
            line = "No recent games"
            if nxt:
                opp = next((t for t in nxt["teams"] if t["id"] != tid), None)
                when = nxt["date"].astimezone(now.tzinfo)
                line = f"Next: {day_label(when, now).title()} vs {opp['name'] if opp else '?'}"
            d.text((54, y + 50), ellipsize(line, font(15, "Medium"), W - 68), font=font(15, "Medium"), fill=TEXT2,
                   anchor="ls")

    def ipl_row(self, d, ipl, y, now):
        evs = ipl["events"]
        ev = next((e for e in evs if e["state"] == "in"), None) or evs[-1]
        d.rounded_rectangle([14, y + 16, 44, y + 40], radius=6, fill=(80, 50, 10))
        d.text((29, y + 33), "IPL", font=font(12, "Bold"), fill=AMBER, anchor="ms")
        loc = ev["date"].astimezone(now.tzinfo)
        if ev["state"] == "in":
            line1 = "  ".join(f"{t['abbr']} {t['score'] or ''}".strip() for t in ev["teams"])
            line2 = f"LIVE · {ev['stage']}"
        elif ev["state"] == "pre":
            line1 = ev["name"]
            line2 = f"{ev['stage']} · {day_label(loc, now).title()} {fmt_time(loc)}"
        else:
            line1 = ev["summary"] or ev["name"]
            off = ipl["end"] and now > ipl["end"] + timedelta(days=1)
            line2 = f"{'Season over · ' if off else ''}{ev['stage']} · {loc.strftime('%b %-d')}"
        f1, f2 = font(17, "Bold"), font(15, "Medium")
        d.text((54, y + 27), ellipsize(line1, f1, W - 68), font=f1, fill=TEXT, anchor="ls")
        d.text((54, y + 50), ellipsize(line2, f2, W - 68), font=f2, fill=RED if ev["state"] == "in" else TEXT2,
               anchor="ls")

    def page_weather(self, im, d, snap, updated, now, arg):
        self.title(d, "Weather", updated.get("weather"))
        y = TOP
        card_h = 156
        for city in self.cfg["weather"][:2]:
            d.rounded_rectangle([8, y, W - 8, y + card_h], radius=14, fill=CARD)
            local = now.astimezone(ZoneInfo(city["tz"]))
            d.text((22, y + 26), city["name"], font=font(18, "Bold"), fill=TEXT, anchor="ls")
            stamp = fmt_time(local) if local.date() == now.date() else local.strftime("%a ") + fmt_time(local)
            d.text((W - 22, y + 26), stamp, font=font(15, "Medium"), fill=TEXT2, anchor="rs")
            wx = snap["weather"].get(city["name"])
            if not wx:
                d.text((22, y + 74), "Loading…", font=font(17), fill=TEXT2, anchor="ls")
                y += card_h + 8
                continue
            temp = f"{round(wx['temp'])}°"
            ft = font(50, "SemiBold")
            d.text((20, y + 82), temp, font=ft, fill=TEXT, anchor="ls")
            d.text((24 + ft.getlength(temp), y + 52), wx["unit"], font=font(17, "SemiBold"), fill=TEXT2, anchor="ls")
            icon = icons.weather(wx["code"], wx["is_day"], 60)
            im.paste(icon, (W - 22 - 60, y + 32), icon)
            d.text((22, y + 105), icons.describe(wx["code"]), font=font(17, "SemiBold"), fill=TEXT, anchor="ls")
            today = wx["days"][0]
            d.text((22, y + 125), f"H {round(today['hi'])}°  L {round(today['lo'])}°  ·  Feels {round(wx['feels'])}°",
                   font=font(15, "Medium"), fill=TEXT2, anchor="ls")
            d.line([(22, y + 132), (W - 22, y + 132)], fill=LINE)
            col = (W - 44) / 3
            lf, hf = font(14, "Medium"), font(14, "Bold")
            for k, day in enumerate(wx["days"][1:4]):
                cx = 22 + k * col
                wd = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%a")
                d.text((cx, y + 151), wd, font=lf, fill=TEXT2, anchor="ls")
                ic = icons.weather(day["code"], True, 18)
                im.paste(ic, (int(cx + lf.getlength(wd) + 3), y + 136), ic)
                hi = f"{round(day['hi'])}"
                tx = cx + lf.getlength(wd) + 24
                d.text((tx, y + 151), hi, font=hf, fill=TEXT, anchor="ls")
                d.text((tx + hf.getlength(hi), y + 151), f"/{round(day['lo'])}", font=lf, fill=TEXT2, anchor="ls")
            y += card_h + 8

    def page_markets(self, im, d, snap, updated, now, arg):
        quotes = snap["quotes"]
        state = market_open(quotes)
        right, fill = ("Open", GREEN) if state else ("Closed", TEXT2) if state is False else (None, TEXT2)
        page = int(arg or 0)
        all_syms = by_change(self.cfg, snap)
        self.title(d, "Markets", updated.get("quotes"), right=right, right_fill=fill, page=page,
                   pages=-(-len(all_syms) // ROWS))
        syms = all_syms[page * ROWS:(page + 1) * ROWS]
        y = TOP
        for i, sym in enumerate(syms):
            q = quotes.get(sym)
            d.text((14, y + 27), sym, font=font(20, "Bold"), fill=TEXT, anchor="ls")
            if q:
                d.text((14, y + 50), ellipsize(q["name"], font(14, "Medium"), 112), font=font(14, "Medium"),
                       fill=TEXT2, anchor="ls")
            if q and q["price"] is not None:
                chg = q["change"] or 0
                color = GREEN if chg >= 0 else RED
                spark = icons.sparkline(q["spark"], 76, 38, color, q["prev"])
                im.paste(spark, (132, y + 12), spark)
                d.text((W - 14, y + 27), f"{q['price']:,.2f}", font=font(20, "Bold"), fill=TEXT, anchor="rs")
                pct = f"{abs(chg):.2f}%"
                pf = font(15, "Bold")
                pw = 8 + 10 + 5 + pf.getlength(pct) + 8
                x0 = W - 14 - pw
                d.rounded_rectangle([x0, y + 35, W - 14, y + 57], radius=11, fill=tint(color, 0.25))
                triangle(d, x0 + 8, y + 46, 10, chg >= 0, color)
                d.text((x0 + 23, y + 51), pct, font=pf, fill=color, anchor="ls")
            elif not q:
                d.text((W - 14, y + 27), "…", font=font(20), fill=TEXT2, anchor="rs")
            if i < len(syms) - 1:
                d.line([(14, y + 61), (W - 14, y + 61)], fill=LINE)
            y += 64

    def page_news(self, im, d, snap, updated, now, arg):
        cat = self.cfg["news"][int(arg)]
        items = snap["news"].get(cat["title"])
        self.title(d, cat["title"], updated.get("news"))
        if not items:
            self.empty(d, "Loading headlines…")
            return
        hf, sf, mf = font(18, "SemiBold"), font(14, "Bold"), font(14, "Medium")
        lh = 23
        y = TOP - 2
        for it in items:
            lines = wrap(it["title"], hf, W - 28, 3)
            need = 18 + (len(lines) - 1) * lh + 22
            if y + need > BOTTOM:
                break
            base = y + 18
            for k, ln in enumerate(lines):
                d.text((14, base + k * lh), ln, font=hf, fill=TEXT, anchor="ls")
            meta_y = base + (len(lines) - 1) * lh + 22
            x = spaced(d, 14, meta_y, it["source"].upper(), sf, ACCENT, 0.6)
            if it["ts"]:
                d.text((x + 5, meta_y), f"· {ago(it['ts'])}", font=mf, fill=TEXT2, anchor="ls")
            y = meta_y + 10
            d.line([(14, y), (W - 14, y)], fill=LINE)
            y += 6
