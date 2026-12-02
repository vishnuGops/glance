"""Draws the 320x480 portrait dashboard: header, paged body, ticker and away clock.

Supports two RGB565-tuned themes selectable via [display] theme in config.toml:
  - "bento"     tactile dark-slate cards, semantic left stripes, segmented pill nav
  - "precision" pitch-black Swiss/F1 timing grid, aligned scoreboards, amber track nav

Both pair Inter (prose/names/headlines) with Iosevka (tabular clocks, scores, prices).
"""
import hashlib
import logging
import os
import re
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
BODY_H = H - HEADER_H - TICKER_H   # 388
TICKER_Y = H - TICKER_H
TOP, BOTTOM = 38, 358              # content band inside the body
ROWS = 5                           # rows per page on Results and Markets

log = logging.getLogger("render")

INTER_PATH = "/usr/share/fonts/opentype/inter/Inter-{}.otf"
IOSEVKA_PATH = "/usr/local/share/fonts/iosevka/Iosevka-{}.ttf"

_HAS_IOSEVKA = os.path.exists(IOSEVKA_PATH.format("Regular"))
_WARNED_IOSEVKA = False


@lru_cache(maxsize=None)
def f_sans(size, weight="Regular"):
    return ImageFont.truetype(INTER_PATH.format(weight), size)


@lru_cache(maxsize=None)
def f_mono(size, weight="Regular"):
    global _WARNED_IOSEVKA
    if _HAS_IOSEVKA:
        return ImageFont.truetype(IOSEVKA_PATH.format(weight), size)
    if not _WARNED_IOSEVKA:
        log.warning("Iosevka font missing at %s; falling back to Inter (run ./install.sh)", IOSEVKA_PATH.format("Regular"))
        _WARNED_IOSEVKA = True
    return f_sans(size, weight)


# --- Text, color and shape helpers --------------------------------------------

def ellipsize(text, f, width):
    if width <= 4:
        return ""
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
    h = size * 0.72
    if up:
        pts = [(x, cy + h / 2), (x + size, cy + h / 2), (x + size / 2, cy - h / 2)]
    else:
        pts = [(x, cy - h / 2), (x + size, cy - h / 2), (x + size / 2, cy + h / 2)]
    d.polygon(pts, fill=fill)


def tint(color, k):
    return tuple(max(0, min(255, int(c * k))) for c in color)


def draw_temp_bar(d, x, y, w, h, lo, hi, all_lo, all_hi, track=(36, 44, 58)):
    d.rounded_rectangle([x, y, x + w, y + h], radius=h // 2, fill=track)
    span = max(1.0, all_hi - all_lo)
    f0 = max(0.0, min(1.0, (lo - all_lo) / span))
    f1 = max(f0 + 0.14, min(1.0, (hi - all_lo) / span))
    x0 = int(x + f0 * w)
    x1 = int(x + f1 * w)
    mid = (f0 + f1) / 2
    col = (88, 176, 255) if mid < 0.4 else (120, 212, 184) if mid < 0.68 else (255, 176, 64)
    d.rounded_rectangle([x0, y, max(x0 + h, x1), y + h], radius=h // 2, fill=col)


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
        im.paste(lg, (int(x), int(y)), lg)
        return
    d = ImageDraw.Draw(im)
    d.ellipse([x, y, x + size - 1, y + size - 1], fill=(48, 52, 64))
    d.text((x + size / 2, y + size / 2), (team.get("abbr") or "?")[:3],
           font=f_sans(max(8, size // 3), "Bold"), fill=(255, 255, 255), anchor="mm")


COMP_SHORT = [
    ("champions league", "UCL"), ("europa league", "UEL"), ("conference league", "UECL"),
    ("premier league", "EPL"), ("laliga", "LALIGA"), ("copa del rey", "COPA"),
    ("supercopa", "SUPERCOPA"), ("fa cup", "FA CUP"), ("carabao", "EFL CUP"),
    ("league cup", "EFL CUP"), ("community shield", "SHIELD"), ("super cup", "SUPER CUP"),
    ("club world cup", "CWC"), ("leagues cup", "LEAGUES CUP"), ("major league soccer", "MLS"),
    ("mls", "MLS"), ("bundesliga", "BUNDESLIGA"), ("dfb pokal", "POKAL"), ("serie a", "SERIE A"),
    ("coppa italia", "COPPA"), ("ligue 1", "LIGUE 1"), ("eredivisie", "EREDIVISIE"), ("nba", "NBA"),
]

COMP_COLORS = {
    "NBA": ((72, 36, 12), (255, 176, 56)),
    "UCL": ((20, 44, 96), (112, 184, 255)),
    "UEL": ((72, 40, 12), (255, 168, 72)),
    "UECL": ((20, 60, 44), (96, 224, 160)),
    "EPL": ((56, 24, 84), (208, 148, 255)),
    "LALIGA": ((80, 24, 28), (255, 136, 128)),
    "MLS": ((16, 64, 44), (88, 224, 152)),
    "BUNDESLIGA": ((80, 24, 28), (255, 136, 128)),
    "SERIE A": ((20, 48, 92), (112, 192, 255)),
    "LIGUE 1": ((24, 52, 84), (120, 200, 255)),
    "COPA": ((72, 28, 44), (248, 144, 184)),
    "FA CUP": ((72, 28, 44), (248, 144, 184)),
    "EFL CUP": ((24, 56, 72), (104, 208, 240)),
}

SOURCE_COLORS = {
    "BBC": ((88, 24, 28), (255, 124, 124)),
    "BBC SPORT": ((88, 24, 28), (255, 124, 124)),
    "NPR": ((24, 52, 96), (120, 188, 255)),
    "NYT": ((48, 52, 62), (224, 228, 240)),
    "CNBC": ((16, 56, 76), (96, 212, 244)),
    "MARKETWATCH": ((20, 64, 36), (96, 228, 140)),
    "TECHCRUNCH": ((16, 64, 36), (88, 232, 136)),
    "THE VERGE": ((64, 24, 76), (224, 128, 248)),
    "ARS TECHNICA": ((76, 36, 16), (255, 160, 88)),
    "ESPN": ((84, 24, 24), (255, 120, 112)),
    "THE HINDU": ((24, 48, 88), (128, 188, 255)),
    "NDTV": ((80, 24, 28), (255, 128, 124)),
    "TOI": ((68, 40, 16), (255, 180, 72)),
}

_FALLBACK_SOURCES = [
    ((24, 52, 88), (128, 192, 255)),
    ((20, 60, 48), (96, 224, 168)),
    ((60, 32, 76), (212, 152, 255)),
    ((72, 40, 16), (255, 176, 76)),
]


def comp_short(name):
    n = (name or "").lower()
    for key, short in COMP_SHORT:
        if key in n:
            return short
    return (name or "").upper()[:10]


def comp_palette(short):
    return COMP_COLORS.get(short, ((36, 44, 58), (192, 204, 224)))


def source_palette(name):
    key = (name or "").upper()
    if key in SOURCE_COLORS:
        return SOURCE_COLORS[key]
    idx = hashlib.md5(key.encode()).digest()[0] % len(_FALLBACK_SOURCES)
    return _FALLBACK_SOURCES[idx]


def clean_company(name, sym=""):
    if not name:
        return sym
    s = name
    s = re.sub(r"^State Street\s+", "", s, flags=re.I)
    s = re.sub(r"^Invesco\s+", "", s, flags=re.I)
    s = re.sub(r"^SPDR\s+S&P\s+500.*", "S&P 500 ETF", s, flags=re.I)
    s = re.sub(r"^QQQ\s+Trust.*", "Nasdaq-100 ETF", s, flags=re.I)
    s = re.sub(r"^lululemon\s+athletica.*", "Lululemon", s, flags=re.I)
    s = re.sub(
        r",?\s*\b(Incorporated|Corporation|Technologies|Technology|Holdings|Company|"
        r"Limited|Group|Platforms|Motors|Systems|A/S|S\.A\.|N\.V\.|Inc\.?|Corp\.?|"
        r"Ltd\.?|LLC|PLC|LP)\b\.?",
        "", s, flags=re.I,
    )
    s = re.sub(r"\s*,\s*$", "", s).strip()
    s = re.sub(r"\s{2,}", " ", s)
    return s or name


def fmt_time(dt):
    return dt.strftime("%-I:%M %p")


def fmt_time_short(dt):
    return dt.strftime("%-I:%M%p").lower().replace("am", "a").replace("pm", "p")


def day_label(dt, now):
    days = (dt.date() - now.date()).days
    if days == 0:
        return "TODAY"
    if days == 1:
        return "TMRW"
    if 1 < days < 7:
        return dt.strftime("%a").upper()
    return dt.strftime("%b %-d").upper()


def rel_date(dt, now):
    days = (now.date() - dt.date()).days
    if days == 0:
        return "Today"
    if days == 1:
        return "Yest"
    if 2 <= days <= 6:
        return dt.strftime("%a")
    return dt.strftime("%b %-d")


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


# --- Shared Base Renderer -----------------------------------------------------

SECTIONS = [
    ("upcoming", "NEXT"),
    ("results", "RES"),
    ("weather", "WX"),
    ("markets", "MKTS"),
    ("news", "NEWS"),
]


class _BaseRenderer:
    BG = (0, 0, 0)
    TEXT = (255, 255, 255)
    SLATE = (156, 170, 194)
    MUTED = (112, 124, 148)
    GREEN = (52, 214, 100)
    RED = (255, 84, 76)
    AMBER = (255, 176, 40)
    ACCENT = (64, 152, 255)
    TICKER_BG = (8, 10, 16)
    TICKER_LINE = (36, 44, 58)

    def __init__(self, cfg):
        if not os.path.exists(INTER_PATH.format("Regular")):
            raise SystemExit(f"{INTER_PATH.format('Regular')} is missing: run ./install.sh to install fonts-inter")
        self.cfg = cfg
        self.followed = {str(t["id"]) for t in cfg["teams"]}

    def section_info(self, page):
        kind, _, arg = page.partition(":")
        sub_idx = int(arg) if arg.isdigit() else 0
        if kind == "results":
            sub_cnt = max(1, -(-len(result_rows(self.cfg)) // ROWS))
        elif kind == "markets":
            sub_cnt = max(1, -(-len(self.cfg["markets"]["symbols"]) // ROWS))
        elif kind == "news":
            sub_cnt = max(1, len(self.cfg["news"]))
        else:
            sub_cnt = 1
        return kind, sub_idx, sub_cnt

    def empty(self, d, msg):
        d.text((W / 2, (TOP + BOTTOM) / 2), msg, font=f_sans(16, "Medium"), fill=self.SLATE, anchor="mm")

    def ticker(self, snap):
        quotes = snap["quotes"]
        fs, fp = f_mono(15, "Bold"), f_mono(15, "Medium")
        parts = []
        for sym in by_change(self.cfg, snap):
            q = quotes.get(sym)
            if q and q["price"] is not None:
                parts.append((sym, f"{q['price']:,.2f}", q["change"]))
        if not parts:
            im = Image.new("RGB", (W, TICKER_H), self.TICKER_BG)
            d = ImageDraw.Draw(im)
            d.line([(0, 0), (W, 0)], fill=self.TICKER_LINE)
            d.text((W / 2, 20), "Markets loading…", font=f_sans(13, "Medium"), fill=self.SLATE, anchor="ms")
            return im
        widths = []
        for sym, price, chg in parts:
            pct = f"{abs(chg):.2f}%" if chg is not None else ""
            widths.append(fs.getlength(sym) + 6 + fp.getlength(price) + 7 + 9 + 4 + fs.getlength(pct) + 26)
        im = Image.new("RGB", (max(W, int(sum(widths)) + 20), TICKER_H), self.TICKER_BG)
        d = ImageDraw.Draw(im)
        d.line([(0, 0), (im.width, 0)], fill=self.TICKER_LINE)
        x = 12
        for (sym, price, chg), w in zip(parts, widths):
            x0 = x
            d.text((x, 20), sym, font=fs, fill=self.TEXT, anchor="ls")
            x += fs.getlength(sym) + 6
            d.text((x, 20), price, font=fp, fill=self.SLATE, anchor="ls")
            x += fp.getlength(price) + 7
            if chg is not None:
                color = self.GREEN if chg >= 0 else self.RED
                triangle(d, x, 14.5, 9, chg >= 0, color)
                x += 13
                d.text((x, 20), f"{abs(chg):.2f}%", font=fs, fill=color, anchor="ls")
            x = x0 + w
            d.ellipse([x - 15, 13, x - 11, 17], fill=(56, 64, 80))
        return im

    def body(self, page, snap, updated, now, index, count, paused):
        im = Image.new("RGB", (W, BODY_H), self.BG)
        d = ImageDraw.Draw(im)
        kind, sub_idx, sub_cnt = self.section_info(page)
        try:
            getattr(self, f"page_{kind}")(im, d, snap, updated, now, sub_idx, sub_cnt)
        except Exception as e:
            im = Image.new("RGB", (W, BODY_H), self.BG)
            d = ImageDraw.Draw(im)
            d.text((W / 2, BODY_H / 2), f"{kind}: {type(e).__name__}", font=f_sans(15, "SemiBold"),
                   fill=self.AMBER, anchor="mm")
            log.exception("page %s", page)
        self.nav_bar(d, kind, sub_idx, sub_cnt, paused, bool(live_events(snap)))
        return im

    def _is_stale(self, updated_ts):
        return bool(updated_ts and time.time() - updated_ts > 3600)


# --- Theme A: Crisp Bento -----------------------------------------------------

class _BentoRenderer(_BaseRenderer):
    BG = (0, 0, 0)
    CARD = (20, 24, 34)
    BORDER = (40, 48, 66)
    ACCENT = (64, 152, 255)
    ACCENT_BG = (28, 72, 148)
    TICKER_BG = (8, 10, 16)
    TICKER_LINE = (36, 44, 58)

    def header(self, snap, now):
        im = Image.new("RGB", (W, HEADER_H), self.BG)
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([8, 6, W - 8, HEADER_H - 6], radius=12, fill=self.CARD, outline=self.BORDER, width=1)
        d.line([(114, 15), (114, HEADER_H - 15)], fill=self.BORDER)
        d.line([(206, 15), (206, HEADER_H - 15)], fill=self.BORDER)

        t_str, ap = now.strftime("%-I:%M"), now.strftime("%p")
        ft, fap = f_mono(27, "Bold"), f_sans(11, "Bold")
        tw = ft.getlength(t_str) + 3 + fap.getlength(ap)
        cx = 8 + (106 - tw) / 2
        d.text((cx, 42), t_str, font=ft, fill=self.TEXT, anchor="ls")
        d.text((cx + ft.getlength(t_str) + 3, 42), ap, font=fap, fill=self.SLATE, anchor="ls")

        mid = 160
        day_txt = now.strftime("%a").upper()
        fd = f_sans(10, "Bold")
        pw = fd.getlength(day_txt) + 14
        d.rounded_rectangle([mid - pw / 2, 13, mid + pw / 2, 28], radius=7, fill=self.ACCENT_BG)
        d.text((mid, 24), day_txt, font=fd, fill=(176, 216, 255), anchor="ms")
        d.text((mid, 50), now.strftime("%b %-d"), font=f_sans(16, "Bold"), fill=self.TEXT, anchor="ms")

        wx = snap["weather"].get(self.cfg["weather"][0]["name"])
        if wx:
            temp = f"{round(wx['temp'])}°"
            ftw, isz = f_mono(25, "Bold"), 30
            ww = isz + 4 + ftw.getlength(temp)
            wx0 = 206 + (106 - ww) / 2
            ic = icons.weather(wx["code"], wx["is_day"], isz)
            im.paste(ic, (int(wx0), (HEADER_H - isz) // 2), ic)
            d.text((wx0 + isz + 4, 42), temp, font=ftw, fill=self.TEXT, anchor="ls")
        return im

    def title_bar(self, d, text, updated_ts=None, sub=None, right=None, right_pill=None):
        x = spaced(d, 12, 25, text.upper(), f_sans(13, "Bold"), self.ACCENT, 1.3)
        if sub:
            d.text((x + 6, 25), sub, font=f_mono(13, "Bold"), fill=self.SLATE, anchor="ls")
        if self._is_stale(updated_ts):
            right_pill = (f"stale · {ago(updated_ts)}", (64, 40, 10), self.AMBER, False)
        if right_pill:
            lbl, bg, fg, dot = right_pill
            rf = f_sans(11, "Bold")
            rw = rf.getlength(lbl) + (24 if dot else 14)
            x0 = W - 10 - rw
            d.rounded_rectangle([x0, 9, W - 10, 29], radius=10, fill=bg)
            tx = x0 + 7
            if dot:
                d.ellipse([x0 + 7, 16, x0 + 13, 22], fill=fg)
                tx = x0 + 17
            d.text((tx, 23), lbl, font=rf, fill=fg, anchor="ls")
        elif right:
            d.text((W - 12, 25), right, font=f_sans(12, "SemiBold"), fill=self.SLATE, anchor="rs")

    def nav_bar(self, d, active_kind, sub_idx, sub_cnt, paused, has_live):
        y0, y1 = 363, 383
        if paused:
            d.rounded_rectangle([32, y0, W - 32, y1], radius=8, fill=(64, 42, 10), outline=self.AMBER, width=1)
            d.text((W / 2, y0 + 14), "PAUSED · hold to resume", font=f_sans(11, "Bold"), fill=self.AMBER, anchor="ms")
            return
        secs = ([("live", "LIVE")] + SECTIONS) if (has_live or active_kind == "live") else SECTIONS
        gap = 4
        pw = (W - 20 - gap * (len(secs) - 1)) / len(secs)
        for i, (kind, label) in enumerate(secs):
            x0 = 10 + i * (pw + gap)
            x1 = x0 + pw
            active = (kind == active_kind)
            is_live_tab = (kind == "live")
            if active:
                bg = (112, 28, 28) if is_live_tab else self.ACCENT_BG
                ol = self.RED if is_live_tab else self.ACCENT
                d.rounded_rectangle([x0, y0, x1, y1], radius=6, fill=bg, outline=ol, width=1)
                d.text(((x0 + x1) / 2, y0 + 13), label, font=f_sans(10, "Bold"), fill=self.TEXT, anchor="ms")
                if sub_cnt > 1:
                    bw = (x1 - x0) - 10
                    bx0 = x0 + 5
                    seg = bw / sub_cnt
                    d.rectangle([bx0, y1 - 3, bx0 + bw, y1 - 1], fill=(24, 48, 96))
                    d.rectangle([bx0 + sub_idx * seg, y1 - 3, bx0 + (sub_idx + 1) * seg, y1 - 1], fill=(160, 212, 255))
            elif is_live_tab:
                d.rounded_rectangle([x0, y0, x1, y1], radius=6, fill=(48, 16, 18), outline=(120, 40, 40), width=1)
                d.text(((x0 + x1) / 2, y0 + 14), label, font=f_sans(10, "Bold"), fill=self.RED, anchor="ms")
            else:
                d.rounded_rectangle([x0, y0, x1, y1], radius=6, fill=(16, 20, 28))
                d.text(((x0 + x1) / 2, y0 + 14), label, font=f_sans(10, "SemiBold"), fill=self.MUTED, anchor="ms")

    def draw_card(self, d, y, h, stripe=None, fill=None, outline=None):
        d.rounded_rectangle([8, y, W - 8, y + h], radius=10, fill=fill or self.CARD, outline=outline or self.BORDER, width=1)
        if stripe:
            d.rounded_rectangle([9, y + 7, 12, y + h - 7], radius=1, fill=stripe)

    def page_live(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        self.title_bar(d, "Live", right_pill=("LIVE", (88, 22, 24), self.RED, True))
        evs = live_events(snap)[:3]
        if not evs:
            self.empty(d, "No live games right now")
            return
        y = 36
        for ev in evs:
            self.draw_card(d, y, 100, stripe=self.RED, fill=(28, 18, 22), outline=(104, 40, 44))
            short = comp_short(ev["comp"])
            cbg, cfg_c = comp_palette(short)
            tf = f_sans(10, "Bold")
            tw = tf.getlength(short) + 12
            d.rounded_rectangle([18, y + 8, 18 + tw, y + 24], radius=7, fill=cbg)
            d.text((18 + tw / 2, y + 19), short, font=tf, fill=cfg_c, anchor="ms")

            d.text((W - 16, y + 21), ellipsize(ev["detail"] or "LIVE", f_mono(13, "Bold"), 140),
                   font=f_mono(13, "Bold"), fill=self.RED, anchor="rs")

            for j, t in enumerate(ev["teams"][:2]):
                ty = y + 32 + j * 31
                paste_logo(im, t, 18, ty, 26)
                is_me = t["id"] in self.followed
                f = f_sans(17, "Bold") if is_me else f_sans(16, "Medium")
                fill = self.TEXT if is_me else self.SLATE
                if is_me:
                    ha = "H" if t["home"] else "A"
                    d.text((50, ty + 18), ha, font=f_mono(10, "Bold"),
                           fill=(104, 184, 255) if t["home"] else self.MUTED, anchor="ls")
                    nx = 61
                else:
                    nx = 50
                d.text((nx, ty + 19), ellipsize(t["name"], f, W - 70 - nx), font=f, fill=fill, anchor="ls")
                d.text((W - 16, ty + 21), str(t["score"] or "0"), font=f_mono(24, "Bold"), fill=self.TEXT, anchor="rs")
            y += 108

    def page_upcoming(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        evs = upcoming(snap, 5)
        self.title_bar(d, "Up Next", updated_ts=updated.get("teams"),
                       right=f"{len(evs)} fixtures" if evs else None)
        if not evs:
            self.empty(d, "No upcoming games" if snap["teams"] else "Loading fixtures…")
            return
        y = 36
        for ev in evs:
            loc = ev["date"].astimezone(now.tzinfo)
            live = ev["state"] == "in"
            day_lbl = day_label(loc, now)
            soon = live or day_lbl == "TODAY" or (loc - now).total_seconds() < 12 * 3600
            stripe = self.RED if live else (self.AMBER if soon else self.ACCENT)
            card_fill = (36, 18, 20) if live else ((28, 24, 20) if soon else self.CARD)
            card_ol = (112, 40, 44) if live else ((88, 64, 28) if soon else self.BORDER)
            self.draw_card(d, y, 58, stripe=stripe, fill=card_fill, outline=card_ol)

            if live:
                d.rounded_rectangle([17, y + 8, 64, y + 24], radius=4, fill=(88, 22, 24))
                d.text((40.5, y + 20), "LIVE", font=f_sans(10, "Bold"), fill=self.RED, anchor="ms")
                d.text((18, y + 45), ellipsize(ev["detail"] or comp_short(ev["comp"]), f_mono(13, "SemiBold"), 62),
                       font=f_mono(13, "SemiBold"), fill=self.TEXT, anchor="ls")
                right_edge = W - 54
            else:
                if day_lbl == "TODAY":
                    d.rounded_rectangle([17, y + 8, 63, y + 24], radius=4, fill=(76, 48, 12))
                    d.text((40, y + 20), "TODAY", font=f_sans(10, "Bold"), fill=self.AMBER, anchor="ms")
                else:
                    d.text((18, y + 22), day_lbl, font=f_sans(12, "Bold"),
                           fill=self.AMBER if soon else self.ACCENT, anchor="ls")
                d.text((18, y + 45), fmt_time_short(loc), font=f_mono(15, "Bold"), fill=self.TEXT, anchor="ls")

                short = comp_short(ev["comp"])
                cbg, cfg_c = comp_palette(short)
                tf = f_sans(10, "Bold")
                tw = tf.getlength(short) + 12
                d.rounded_rectangle([W - 16 - tw, y + 8, W - 16, y + 25], radius=8, fill=cbg)
                d.text((W - 16 - tw / 2, y + 20), short, font=tf, fill=cfg_c, anchor="ms")

                u = until(loc, now)
                uf = f_mono(13, "SemiBold")
                d.text((W - 16, y + 46), u, font=uf, fill=self.AMBER if soon else self.SLATE, anchor="rs")
                right_edge = W - 24 - max(tw, uf.getlength(u))

            for j, t in enumerate(ev["teams"][:2]):
                ty = y + 7 + j * 24
                paste_logo(im, t, 84, ty, 20)
                is_me = t["id"] in self.followed
                f = f_sans(15, "Bold") if is_me else f_sans(14, "Medium")
                fill = self.TEXT if is_me else self.SLATE
                if is_me:
                    ha = "H" if t["home"] else "A"
                    d.text((108, ty + 15), ha, font=f_mono(10, "Bold"),
                           fill=(104, 184, 255) if t["home"] else self.MUTED, anchor="ls")
                    nx = 119
                else:
                    nx = 108
                d.text((nx, ty + 16), ellipsize(t["name"], f, right_edge - nx), font=f, fill=fill, anchor="ls")
                if live:
                    d.text((W - 16, ty + 17), str(t["score"] or "0"), font=f_mono(18, "Bold"), fill=self.TEXT, anchor="rs")
            y += 64

    def page_results(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        all_rows = result_rows(self.cfg)
        self.title_bar(d, "Results", updated_ts=updated.get("teams"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None)
        if not snap["teams"]:
            self.empty(d, "Loading results…")
            return
        rows = all_rows[sub_idx * ROWS:(sub_idx + 1) * ROWS]
        y = 36
        for kind, cfg_t in rows:
            if kind == "ipl":
                self._ipl_row(d, snap.get("ipl"), y, now)
            else:
                self._result_row(im, d, snap, cfg_t, y, now)
            y += 64

    def _result_row(self, im, d, snap, cfg_t, y, now):
        evs = snap["teams"].get(cfg_t["name"]) or []
        tid = str(cfg_t["id"])
        done = [ev for ev in evs if ev["state"] == "post" and ev["completed"]]
        nxt = next((ev for ev in evs if ev["state"] == "pre"), None)
        ev = done[-1] if done else None
        src = ev or nxt
        me = next((t for t in src["teams"] if t["id"] == tid), None) if src else None

        if not (ev and me):
            self.draw_card(d, y, 58, stripe=self.MUTED)
            if me:
                paste_logo(im, me, 18, y + 15, 28)
            d.text((52, y + 25), me["name"] if me else cfg_t["name"], font=f_sans(16, "Bold"), fill=self.TEXT, anchor="ls")
            line = "No recent games"
            if nxt:
                opp = next((t for t in nxt["teams"] if t["id"] != tid), None)
                when = nxt["date"].astimezone(now.tzinfo)
                line = f"Next: {day_label(when, now).title()} vs {opp['name'] if opp else '?'}"
            d.text((52, y + 48), ellipsize(line, f_sans(13, "Medium"), W - 70), font=f_sans(13, "Medium"), fill=self.SLATE, anchor="ls")
            return

        opp = next((t for t in ev["teams"] if t["id"] != tid), me)
        res, col = ("W", self.GREEN) if me["winner"] else ("L", self.RED) if opp["winner"] else ("D", self.SLATE)
        self.draw_card(d, y, 58, stripe=col)
        paste_logo(im, me, 18, y + 15, 28)

        d.rounded_rectangle([W - 40, y + 8, W - 16, y + 30], radius=6, fill=tint(col, 0.28), outline=tint(col, 0.6))
        d.text((W - 28, y + 24), res, font=f_sans(13, "Bold"), fill=col, anchor="ms")

        s_me, s_opp = str(me["score"] or 0), str(opp["score"] or 0)
        sf = f_mono(17, "Bold")
        opp_w, dash_w, me_w = sf.getlength(s_opp), sf.getlength("–"), sf.getlength(s_me)
        sx_end = W - 48
        me_col = self.TEXT if me["winner"] or res == "D" else self.SLATE
        opp_col = self.TEXT if opp["winner"] or res == "D" else self.SLATE
        d.text((sx_end, y + 25), s_opp, font=sf, fill=opp_col, anchor="rs")
        d.text((sx_end - opp_w - 2, y + 25), "–", font=sf, fill=self.MUTED, anchor="rs")
        d.text((sx_end - opp_w - dash_w - 4, y + 25), s_me, font=sf, fill=me_col, anchor="rs")
        score_left = sx_end - opp_w - dash_w - me_w - 10

        nf = f_sans(16, "Bold")
        d.text((52, y + 25), ellipsize(me["name"], nf, score_left - 52), font=nf, fill=self.TEXT, anchor="ls")

        loc = ev["date"].astimezone(now.tzinfo)
        meta = f"{comp_short(ev['comp'])} · {rel_date(loc, now)}"
        mf = f_mono(12, "Medium")
        d.text((W - 16, y + 48), meta, font=mf, fill=self.MUTED, anchor="rs")
        meta_left = W - 16 - mf.getlength(meta) - 8

        venue = "vs" if me["home"] else "@"
        vf = f_sans(12, "Bold")
        d.text((52, y + 48), venue, font=vf, fill=self.ACCENT if me["home"] else self.MUTED, anchor="ls")
        lx = 52 + vf.getlength(venue) + 5
        paste_logo(im, opp, lx, y + 35, 16)
        ox = lx + 20
        of = f_sans(13, "Medium")
        d.text((ox, y + 48), ellipsize(opp["name"], of, meta_left - ox), font=of, fill=self.SLATE, anchor="ls")

    def _ipl_row(self, d, ipl, y, now):
        if not ipl or not ipl.get("events"):
            self.draw_card(d, y, 58, stripe=self.AMBER)
            d.rounded_rectangle([18, y + 17, 48, y + 41], radius=6, fill=(72, 44, 10))
            d.text((33, y + 33), "IPL", font=f_sans(11, "Bold"), fill=self.AMBER, anchor="ms")
            d.text((56, y + 25), "IPL Cricket", font=f_sans(15, "Bold"), fill=self.TEXT, anchor="ls")
            d.text((56, y + 48), "Off-season" if ipl is not None else "Loading…",
                   font=f_sans(13, "Medium"), fill=self.SLATE, anchor="ls")
            return
        evs = ipl["events"]
        ev = next((e for e in evs if e["state"] == "in"), None) or evs[-1]
        live = ev["state"] == "in"
        self.draw_card(d, y, 58, stripe=self.RED if live else self.AMBER)
        d.rounded_rectangle([18, y + 17, 48, y + 41], radius=6, fill=(88, 22, 24) if live else (72, 44, 10))
        d.text((33, y + 33), "IPL", font=f_sans(11, "Bold"), fill=self.RED if live else self.AMBER, anchor="ms")
        loc = ev["date"].astimezone(now.tzinfo)
        if live:
            line1 = "  ".join(f"{t['abbr']} {t['score'] or ''}".strip() for t in ev["teams"])
            line2 = f"LIVE · {ev['stage']}"
        elif ev["state"] == "pre":
            line1 = ev["name"]
            line2 = f"{ev['stage']} · {day_label(loc, now).title()} {fmt_time_short(loc)}"
        else:
            line1 = ev["summary"] or ev["name"]
            off = ipl.get("end") and now > ipl["end"] + timedelta(days=1)
            line2 = f"{'Season over · ' if off else ''}{ev['stage']} · {loc.strftime('%b %-d')}"
        d.text((56, y + 25), ellipsize(line1, f_sans(15, "Bold"), W - 72), font=f_sans(15, "Bold"), fill=self.TEXT, anchor="ls")
        d.text((56, y + 48), ellipsize(line2, f_sans(13, "Medium"), W - 72),
               font=f_sans(13, "Medium"), fill=self.RED if live else self.SLATE, anchor="ls")

    def page_weather(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        cities = self.cfg["weather"][:2]
        self.title_bar(d, "Weather", updated_ts=updated.get("weather"),
                       right=f"{len(cities)} {'city' if len(cities) == 1 else 'cities'}")
        y = 36
        card_h = 154
        for city in cities:
            wx = snap["weather"].get(city["name"])
            is_day = wx["is_day"] if wx else True
            fill = (16, 28, 44) if is_day else (18, 20, 36)
            ol = (44, 76, 116) if is_day else (48, 52, 88)
            stripe = (255, 196, 56) if is_day else (140, 148, 232)
            self.draw_card(d, y, card_h, stripe=stripe, fill=fill, outline=ol)

            local = now.astimezone(ZoneInfo(city["tz"]))
            d.text((20, y + 25), city["name"], font=f_sans(18, "Bold"), fill=self.TEXT, anchor="ls")
            stamp = (fmt_time_short(local) if local.date() == now.date()
                     else local.strftime("%a ") + fmt_time_short(local))
            tag = ("DAY · " if is_day else "NIGHT · ") + stamp
            tf = f_mono(12, "SemiBold")
            tw = tf.getlength(tag) + 14
            pill_bg = (28, 52, 84) if is_day else (32, 34, 64)
            d.rounded_rectangle([W - 16 - tw, y + 9, W - 16, y + 27], radius=9, fill=pill_bg)
            d.text((W - 16 - tw / 2, y + 22), tag, font=tf,
                   fill=(255, 212, 112) if is_day else (180, 188, 255), anchor="ms")

            if not wx:
                d.text((20, y + 78), "Loading…", font=f_sans(16, "Medium"), fill=self.SLATE, anchor="ls")
                y += card_h + 10
                continue

            num = f"{round(wx['temp'])}°"
            ft = f_mono(46, "Bold")
            d.text((20, y + 80), num, font=ft, fill=self.TEXT, anchor="ls")
            d.text((20 + ft.getlength(num) + 1, y + 52), wx["unit"], font=f_sans(14, "Bold"), fill=self.SLATE, anchor="ls")

            icon = icons.weather(wx["code"], wx["is_day"], 54)
            im.paste(icon, (W - 72, y + 34), icon)

            mid_x = 110
            d.text((mid_x, y + 54), ellipsize(icons.describe(wx["code"]), f_sans(15, "SemiBold"), 128),
                   font=f_sans(15, "SemiBold"), fill=self.TEXT, anchor="ls")
            d.text((mid_x, y + 73), f"Feels {round(wx['feels'])}°", font=f_sans(13, "Medium"), fill=self.SLATE, anchor="ls")
            today = wx["days"][0]
            hf = f_mono(13, "Bold")
            h_txt = f"H {round(today['hi'])}°"
            d.text((mid_x, y + 92), h_txt, font=hf, fill=(255, 180, 80), anchor="ls")
            d.text((mid_x + hf.getlength(h_txt) + 10, y + 92), f"L {round(today['lo'])}°",
                   font=hf, fill=(116, 188, 255), anchor="ls")

            d.line([(20, y + 102), (W - 20, y + 102)], fill=ol)
            days3 = wx["days"][1:4]
            if days3:
                all_lo = min(dd["lo"] for dd in days3)
                all_hi = max(dd["hi"] for dd in days3)
                col_w, col_gap = 86, 11
                for k, day in enumerate(days3):
                    cx = 20 + k * (col_w + col_gap)
                    wd = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%a")
                    d.text((cx, y + 121), wd, font=f_sans(13, "SemiBold"), fill=self.SLATE, anchor="ls")
                    ic = icons.weather(day["code"], True, 18)
                    im.paste(ic, (int(cx + col_w - 20), y + 106), ic)
                    draw_temp_bar(d, cx, y + 127, col_w, 5, day["lo"], day["hi"], all_lo, all_hi,
                                  track=(32, 44, 64) if is_day else (36, 38, 64))
                    d.text((cx, y + 148), f"{round(day['lo'])}°", font=f_mono(12, "Medium"), fill=self.SLATE, anchor="ls")
                    d.text((cx + col_w, y + 148), f"{round(day['hi'])}°", font=f_mono(12, "Bold"), fill=self.TEXT, anchor="rs")
            y += card_h + 10

    def page_markets(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        quotes = snap["quotes"]
        state = market_open(quotes)
        pill = (("OPEN", (16, 60, 32), self.GREEN, True) if state
                else ("CLOSED", (32, 36, 48), self.SLATE, False) if state is False
                else None)
        all_syms = by_change(self.cfg, snap)
        self.title_bar(d, "Markets", updated_ts=updated.get("quotes"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None, right_pill=pill)
        syms = all_syms[sub_idx * ROWS:(sub_idx + 1) * ROWS]
        y = 36
        for sym in syms:
            q = quotes.get(sym)
            chg = q["change"] if (q and q["change"] is not None) else None
            col = self.GREEN if (chg or 0) >= 0 else self.RED
            big = chg is not None and abs(chg) >= 2.0
            self.draw_card(d, y, 58, stripe=col if q else self.MUTED,
                           outline=tint(col, 0.55) if big else self.BORDER)
            d.text((20, y + 26), sym, font=f_sans(17, "Bold"), fill=self.TEXT, anchor="ls")
            if q:
                cname = clean_company(q["name"], sym)
                d.text((20, y + 46), ellipsize(cname, f_sans(12, "Medium"), 98),
                       font=f_sans(12, "Medium"), fill=self.SLATE, anchor="ls")
            if q and q["price"] is not None:
                spark = icons.sparkline(q["spark"], 82, 38, col, q["prev"])
                im.paste(spark, (120, y + 10), spark)
                d.text((W - 16, y + 25), f"{q['price']:,.2f}", font=f_mono(18, "Bold"), fill=self.TEXT, anchor="rs")
                if chg is not None:
                    pct = f"{'+' if chg >= 0 else '-'}{abs(chg):.2f}%"
                    pf = f_mono(13, "Bold")
                    pw = pf.getlength(pct) + 14
                    x0 = W - 16 - pw
                    p_fill = tint(col, 0.38) if big else tint(col, 0.22)
                    p_ol = col if big else tint(col, 0.45)
                    d.rounded_rectangle([x0, y + 32, W - 16, y + 51], radius=9, fill=p_fill, outline=p_ol, width=1)
                    d.text((W - 16 - pw / 2, y + 46), pct, font=pf, fill=self.TEXT if big else col, anchor="ms")
            else:
                d.text((W - 16, y + 34), "…", font=f_mono(18, "Medium"), fill=self.MUTED, anchor="rs")
            y += 64

    def page_news(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        cat = self.cfg["news"][sub_idx]
        items = snap["news"].get(cat["title"])
        self.title_bar(d, cat["title"], updated_ts=updated.get("news"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None)
        if not items:
            self.empty(d, "Loading headlines…")
            return
        y = 36
        hf = f_sans(16, "SemiBold")
        for it in items[:3]:
            lines = wrap(it["title"], hf, W - 44, 3)
            card_h = 38 + len(lines) * 20
            if y + card_h > 356 and len(lines) > 2:
                lines = wrap(it["title"], hf, W - 44, 2)
                card_h = 38 + len(lines) * 20
            if y + card_h > 358:
                break
            sbg, sfg = source_palette(it["source"])
            self.draw_card(d, y, card_h, stripe=sfg)

            sf = f_sans(10, "Bold")
            src_txt = it["source"].upper()
            sw = sf.getlength(src_txt) + 12
            d.rounded_rectangle([18, y + 8, 18 + sw, y + 24], radius=5, fill=sbg)
            d.text((18 + sw / 2, y + 19), src_txt, font=sf, fill=sfg, anchor="ms")

            if it["ts"]:
                fresh = (time.time() - it["ts"]) < 3600
                t_lbl = ("● " if fresh else "") + ago(it["ts"])
                d.text((W - 16, y + 20), t_lbl, font=f_mono(12, "SemiBold" if fresh else "Medium"),
                       fill=self.AMBER if fresh else self.MUTED, anchor="rs")

            for k, ln in enumerate(lines):
                d.text((18, y + 44 + k * 20), ln, font=hf, fill=self.TEXT, anchor="ls")
            y += card_h + 8

    def away(self, snap, now):
        im = Image.new("RGB", (W, H), self.BG)
        d = ImageDraw.Draw(im)

        t_str, ap = now.strftime("%-I:%M"), now.strftime("%p")
        pf = f_sans(20, "Bold")
        size = next(s for s in range(104, 48, -2)
                    if f_mono(s, "Bold").getlength("12:58") + 6 + pf.getlength("PM") <= W - 36)
        ft = f_mono(size, "Bold")
        x = (W - (ft.getlength(t_str) + 6 + pf.getlength(ap))) / 2
        d.text((x, 140), t_str, font=ft, fill=self.TEXT, anchor="ls")
        d.text((x + ft.getlength(t_str) + 6, 140), ap, font=pf, fill=self.SLATE, anchor="ls")

        day_txt = now.strftime("%A").upper()
        fd = f_sans(13, "Bold")
        pw = fd.getlength(day_txt) + 22
        d.rounded_rectangle([(W - pw) / 2, 166, (W + pw) / 2, 190], radius=12, fill=self.ACCENT_BG)
        d.text((W / 2, 183), day_txt, font=fd, fill=(176, 216, 255), anchor="ms")
        d.text((W / 2, 224), now.strftime("%B %-d"), font=f_sans(22, "Bold"), fill=self.TEXT, anchor="ms")

        first, *rest = self.cfg["weather"]
        wx = snap["weather"].get(first["name"])
        is_day = wx["is_day"] if wx else True
        fill = (16, 28, 44) if is_day else (18, 20, 36)
        ol = (44, 76, 116) if is_day else (48, 52, 88)
        stripe = (255, 196, 56) if is_day else (140, 148, 232)
        d.rounded_rectangle([14, 256, W - 14, 456], radius=14, fill=fill, outline=ol, width=1)
        d.rounded_rectangle([15, 266, 18, 446], radius=1, fill=stripe)

        d.text((30, 286), first["name"], font=f_sans(17, "Bold"), fill=self.TEXT, anchor="ls")
        d.text((W - 26, 286), "DAY" if is_day else "NIGHT", font=f_mono(12, "Bold"),
               fill=(255, 212, 112) if is_day else (180, 188, 255), anchor="rs")
        if not wx:
            d.text((W / 2, 354), "Loading weather…", font=f_sans(16, "Medium"), fill=self.SLATE, anchor="mm")
            return im

        num = f"{round(wx['temp'])}°"
        ftw = f_mono(52, "Bold")
        d.text((30, 352), num, font=ftw, fill=self.TEXT, anchor="ls")
        d.text((30 + ftw.getlength(num) + 2, 320), wx["unit"], font=f_sans(16, "Bold"), fill=self.SLATE, anchor="ls")
        ic = icons.weather(wx["code"], wx["is_day"], 60)
        im.paste(ic, (W - 86, 302), ic)

        today = wx["days"][0]
        cond = f"{icons.describe(wx['code'])} · H {round(today['hi'])}° L {round(today['lo'])}°"
        d.text((30, 386), ellipsize(cond, f_sans(14, "Medium"), W - 58), font=f_sans(14, "Medium"), fill=self.SLATE, anchor="ls")

        if rest:
            city = rest[0]
            other = snap["weather"].get(city["name"])
            if other:
                d.line([(28, 404), (W - 28, 404)], fill=ol)
                local = now.astimezone(ZoneInfo(city["tz"]))
                d.text((30, 434), city["name"], font=f_sans(14, "SemiBold"), fill=self.TEXT, anchor="ls")
                d.text((W - 26, 434), f"{fmt_time_short(local)} · {round(other['temp'])}°{other['unit']}",
                       font=f_mono(14, "Bold"), fill=self.SLATE, anchor="rs")
        return im


# --- Theme B: Precision Instrument --------------------------------------------

class _PrecisionRenderer(_BaseRenderer):
    BG = (0, 0, 0)
    LINE = (44, 48, 56)
    AMBER = (255, 176, 32)
    GREEN = (48, 224, 116)
    RED = (255, 80, 72)
    SLATE = (156, 168, 188)
    MUTED = (108, 118, 136)
    TICKER_BG = (0, 0, 0)
    TICKER_LINE = (44, 48, 56)

    def header(self, snap, now):
        im = Image.new("RGB", (W, HEADER_H), self.BG)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 2], fill=self.AMBER)

        t_str, ap = now.strftime("%-I:%M"), now.strftime("%p")
        ft, fap = f_mono(31, "Bold"), f_mono(12, "Bold")
        d.text((12, 44), t_str, font=ft, fill=self.TEXT, anchor="ls")
        d.text((12 + ft.getlength(t_str) + 4, 28), ap, font=fap, fill=self.AMBER, anchor="ls")
        d.text((12 + ft.getlength(t_str) + 4, 44), now.strftime("%Z")[:3],
               font=f_mono(10, "Medium"), fill=self.MUTED, anchor="ls")

        d.line([(122, 14), (122, 50)], fill=self.LINE)
        d.line([(210, 14), (210, 50)], fill=self.LINE)

        mid = 166
        d.text((mid, 27), now.strftime("%a").upper(), font=f_mono(13, "Bold"), fill=self.AMBER, anchor="ms")
        d.text((mid, 48), now.strftime("%d %b").upper(), font=f_mono(17, "Bold"), fill=self.TEXT, anchor="ms")

        wx = snap["weather"].get(self.cfg["weather"][0]["name"])
        if wx:
            temp = f"{round(wx['temp'])}°"
            ftw, isz = f_mono(28, "Bold"), 30
            ww = isz + 4 + ftw.getlength(temp)
            wx0 = 210 + (110 - ww) / 2
            ic = icons.weather(wx["code"], wx["is_day"], isz)
            im.paste(ic, (int(wx0), 17), ic)
            d.text((wx0 + isz + 4, 44), temp, font=ftw, fill=self.TEXT, anchor="ls")

        d.line([(0, HEADER_H - 1), (W, HEADER_H - 1)], fill=self.LINE)
        return im

    def title_bar(self, d, text, updated_ts=None, sub=None, right=None, right_col=None):
        d.rectangle([12, 13, 16, 27], fill=self.AMBER)
        x = spaced(d, 22, 25, text.upper(), f_mono(14, "Bold"), self.TEXT, 1.4)
        if sub:
            d.text((x + 6, 25), f"[{sub}]", font=f_mono(13, "Bold"), fill=self.AMBER, anchor="ls")
        if self._is_stale(updated_ts):
            right, right_col = f"STALE · {ago(updated_ts)}", self.AMBER
        if right:
            d.text((W - 12, 25), right.upper(), font=f_mono(12, "Bold"), fill=right_col or self.SLATE, anchor="rs")
        d.line([(12, 33), (W - 12, 33)], fill=self.LINE)

    def nav_bar(self, d, active_kind, sub_idx, sub_cnt, paused, has_live):
        if paused:
            d.rectangle([12, 363, W - 12, 383], fill=(36, 24, 6), outline=self.AMBER, width=1)
            d.text((W / 2, 377), "[ PAUSED · HOLD TO RESUME ]", font=f_mono(11, "Bold"), fill=self.AMBER, anchor="ms")
            return
        secs = ([("live", "LIVE")] + SECTIONS) if (has_live or active_kind == "live") else SECTIONS
        y_txt, y_bar, gap = 374, 380, 4
        seg_w = (W - 24 - gap * (len(secs) - 1)) / len(secs)
        fsize = 10 if len(secs) > 5 else 11
        for i, (kind, label) in enumerate(secs):
            x0 = 12 + i * (seg_w + gap)
            x1 = x0 + seg_w
            active = (kind == active_kind)
            is_live_tab = (kind == "live")
            txt = f"{label} {sub_idx + 1}/{sub_cnt}" if (active and sub_cnt > 1) else label
            if active:
                txt_col = self.RED if is_live_tab else self.AMBER
            elif is_live_tab:
                txt_col = self.RED
            else:
                txt_col = self.MUTED
            d.text(((x0 + x1) / 2, y_txt), txt, font=f_mono(fsize, "Bold" if (active or is_live_tab) else "Medium"),
                   fill=txt_col, anchor="ms")
            d.rectangle([x0, y_bar, x1, y_bar + 3], fill=(96, 28, 28) if (is_live_tab and not active) else (40, 44, 52))
            if active:
                sw = (x1 - x0) / sub_cnt
                bar_col = self.RED if is_live_tab else self.AMBER
                d.rectangle([x0 + sub_idx * sw, y_bar, x0 + (sub_idx + 1) * sw, y_bar + 3], fill=bar_col)

    def page_live(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        self.title_bar(d, "Live", right="● LIVE", right_col=self.RED)
        evs = live_events(snap)[:3]
        if not evs:
            self.empty(d, "No live games right now")
            return
        y = 38
        for ev in evs:
            d.rectangle([10, y, W - 10, y + 100], fill=(14, 14, 18), outline=self.LINE, width=1)
            d.rectangle([10, y, W - 10, y + 3], fill=self.RED)
            short = comp_short(ev["comp"])
            _, cfg_c = comp_palette(short)
            tf = f_mono(11, "Bold")
            tw = tf.getlength(short) + 10
            d.rectangle([18, y + 9, 18 + tw, y + 25], outline=cfg_c, width=1)
            d.text((18 + tw / 2, y + 21), short, font=tf, fill=cfg_c, anchor="ms")

            clk = (ev["detail"] or "LIVE").upper()
            cf = f_mono(12, "Bold")
            cw = cf.getlength(clk) + 12
            d.rectangle([W - 18 - cw, y + 9, W - 18, y + 25], fill=self.RED)
            d.text((W - 18 - cw / 2, y + 21), clk, font=cf, fill=(0, 0, 0), anchor="ms")

            for j, t in enumerate(ev["teams"][:2]):
                ty = y + 33 + j * 31
                paste_logo(im, t, 18, ty, 24)
                is_me = t["id"] in self.followed
                f = f_sans(16, "Bold") if is_me else f_sans(15, "Regular")
                fill = self.TEXT if is_me else self.SLATE
                if is_me:
                    ha = "H" if t["home"] else "A"
                    d.text((48, ty + 17), ha, font=f_mono(10, "Bold"),
                           fill=self.AMBER if t["home"] else self.MUTED, anchor="ls")
                    nx = 59
                else:
                    nx = 48
                d.text((nx, ty + 18), ellipsize(t["name"], f, W - 76 - nx), font=f, fill=fill, anchor="ls")
                d.rectangle([W - 64, ty + 1, W - 18, ty + 25], fill=(22, 24, 30), outline=self.LINE, width=1)
                d.text((W - 41, ty + 20), str(t["score"] or "0"), font=f_mono(20, "Bold"), fill=self.TEXT, anchor="ms")
            y += 108

    def page_upcoming(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        self.title_bar(d, "Up Next", updated_ts=updated.get("teams"), right="Schedule")
        evs = upcoming(snap, 5)
        if not evs:
            self.empty(d, "No upcoming games" if snap["teams"] else "Loading fixtures…")
            return
        y = 38
        for i, ev in enumerate(evs):
            loc = ev["date"].astimezone(now.tzinfo)
            live = ev["state"] == "in"
            day_lbl = day_label(loc, now)
            soon = live or day_lbl == "TODAY" or (loc - now).total_seconds() < 12 * 3600

            if live:
                d.rectangle([12, y + 6, 62, y + 23], fill=self.RED)
                d.text((37, y + 19), "LIVE", font=f_mono(11, "Bold"), fill=(0, 0, 0), anchor="ms")
                d.text((12, y + 46), ellipsize(ev["detail"] or comp_short(ev["comp"]), f_mono(13, "Bold"), 64),
                       font=f_mono(13, "Bold"), fill=self.TEXT, anchor="ls")
                right_edge = W - 50
            else:
                if day_lbl == "TODAY":
                    d.rectangle([12, y + 6, 62, y + 23], fill=self.AMBER)
                    d.text((37, y + 19), "TODAY", font=f_mono(11, "Bold"), fill=(0, 0, 0), anchor="ms")
                else:
                    d.text((12, y + 22), day_lbl, font=f_mono(13, "Bold"),
                           fill=self.AMBER if soon else self.SLATE, anchor="ls")
                d.text((12, y + 46), fmt_time_short(loc), font=f_mono(15, "Bold"), fill=self.TEXT, anchor="ls")

                short = comp_short(ev["comp"])
                _, cfg_c = comp_palette(short)
                tf = f_mono(11, "Bold")
                tw = tf.getlength(short) + 10
                d.rectangle([W - 12 - tw, y + 7, W - 12, y + 24], outline=cfg_c, width=1)
                d.text((W - 12 - tw / 2, y + 20), short, font=tf, fill=cfg_c, anchor="ms")

                u = until(loc, now)
                uf = f_mono(13, "Bold" if soon else "Medium")
                d.text((W - 12, y + 46), u, font=uf, fill=self.AMBER if soon else self.MUTED, anchor="rs")
                right_edge = W - 20 - max(tw, uf.getlength(u))

            d.line([(80, y + 8), (80, y + 52)], fill=self.LINE)

            for j, t in enumerate(ev["teams"][:2]):
                ty = y + 6 + j * 24
                paste_logo(im, t, 88, ty, 20)
                is_me = t["id"] in self.followed
                f = f_sans(15, "Bold") if is_me else f_sans(14, "Regular")
                fill = self.TEXT if is_me else self.SLATE
                if is_me:
                    tag = "H" if t["home"] else "A"
                    d.text((112, ty + 15), tag, font=f_mono(10, "Bold"),
                           fill=self.AMBER if t["home"] else self.MUTED, anchor="ls")
                    nx = 123
                else:
                    nx = 112
                d.text((nx, ty + 16), ellipsize(t["name"], f, right_edge - nx), font=f, fill=fill, anchor="ls")
                if live:
                    d.text((W - 12, ty + 17), str(t["score"] or "0"), font=f_mono(18, "Bold"), fill=self.TEXT, anchor="rs")

            if i < len(evs) - 1:
                d.line([(12, y + 60), (W - 12, y + 60)], fill=self.LINE)
            y += 63

    def page_results(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        all_rows = result_rows(self.cfg)
        self.title_bar(d, "Results", updated_ts=updated.get("teams"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None, right="Scoreboard")
        if not snap["teams"]:
            self.empty(d, "Loading results…")
            return
        rows = all_rows[sub_idx * ROWS:(sub_idx + 1) * ROWS]
        y = 38
        for i, (kind, cfg_t) in enumerate(rows):
            if kind == "ipl":
                self._ipl_row(d, snap.get("ipl"), y, now)
            else:
                self._result_row(im, d, snap, cfg_t, y, now)
            if i < len(rows) - 1:
                d.line([(12, y + 60), (W - 12, y + 60)], fill=self.LINE)
            y += 63

    def _result_row(self, im, d, snap, cfg_t, y, now):
        evs = snap["teams"].get(cfg_t["name"]) or []
        tid = str(cfg_t["id"])
        done = [ev for ev in evs if ev["state"] == "post" and ev["completed"]]
        nxt = next((ev for ev in evs if ev["state"] == "pre"), None)
        ev = done[-1] if done else None
        src = ev or nxt
        me = next((t for t in src["teams"] if t["id"] == tid), None) if src else None

        if not (ev and me):
            if me:
                paste_logo(im, me, 12, y + 6, 22)
            d.text((38, y + 23), me["name"] if me else cfg_t["name"], font=f_sans(15, "Bold"), fill=self.TEXT, anchor="ls")
            line = "No recent games"
            if nxt:
                opp = next((t for t in nxt["teams"] if t["id"] != tid), None)
                when = nxt["date"].astimezone(now.tzinfo)
                line = f"NEXT: {day_label(when, now)} vs {opp['name'] if opp else '?'}"
            d.text((12, y + 49), ellipsize(line, f_mono(12, "Medium"), W - 24), font=f_mono(12, "Medium"), fill=self.SLATE, anchor="ls")
            return

        opp = next((t for t in ev["teams"] if t["id"] != tid), me)
        res, col = ("W", self.GREEN) if me["winner"] else ("L", self.RED) if opp["winner"] else ("D", self.SLATE)

        paste_logo(im, me, 12, y + 6, 22)
        nf = f_sans(15, "Bold")
        d.text((38, y + 23), ellipsize(me["name"], nf, 94), font=nf, fill=self.TEXT, anchor="ls")

        d.rectangle([136, y + 5, 204, y + 29], fill=(20, 22, 28), outline=self.LINE, width=1)
        s_me, s_opp = str(me["score"] or 0), str(opp["score"] or 0)
        sf = f_mono(15, "Bold")
        me_col = self.TEXT if me["winner"] or res == "D" else self.SLATE
        opp_col = self.TEXT if opp["winner"] or res == "D" else self.SLATE
        mid_s = 170
        d.text((mid_s, y + 22), ":", font=sf, fill=self.MUTED, anchor="ms")
        d.text((mid_s - 5, y + 22), s_me, font=sf, fill=me_col, anchor="rs")
        d.text((mid_s + 5, y + 22), s_opp, font=sf, fill=opp_col, anchor="ls")

        paste_logo(im, opp, 209, y + 6, 22)
        abbr = (opp.get("abbr") or opp["name"][:3]).upper()[:4]
        d.text((235, y + 23), abbr, font=f_mono(14, "Bold"), fill=self.SLATE, anchor="ls")

        d.rectangle([W - 34, y + 5, W - 12, y + 29], fill=col if res != "D" else (60, 66, 78))
        d.text((W - 23, y + 22), res, font=f_mono(14, "Bold"), fill=(0, 0, 0) if res != "D" else self.TEXT, anchor="ms")

        loc = ev["date"].astimezone(now.tzinfo)
        venue = "HOME vs" if me["home"] else "AWAY @"
        meta_r = f"{comp_short(ev['comp'])} · {rel_date(loc, now).upper()}"
        mrf = f_mono(11, "Medium")
        d.text((W - 12, y + 49), meta_r, font=mrf, fill=self.MUTED, anchor="rs")
        avail = W - 12 - mrf.getlength(meta_r) - 10 - 12
        d.text((12, y + 49), ellipsize(f"{venue} {opp['name']}", f_sans(12, "Medium"), avail),
               font=f_sans(12, "Medium"), fill=self.SLATE, anchor="ls")

    def _ipl_row(self, d, ipl, y, now):
        if not ipl or not ipl.get("events"):
            d.rectangle([12, y + 7, 44, y + 29], fill=(44, 30, 6), outline=self.AMBER, width=1)
            d.text((28, y + 22), "IPL", font=f_mono(11, "Bold"), fill=self.AMBER, anchor="ms")
            d.text((52, y + 23), "IPL Cricket", font=f_sans(15, "Bold"), fill=self.TEXT, anchor="ls")
            d.text((12, y + 49), "OFF-SEASON" if ipl is not None else "LOADING…",
                   font=f_mono(11, "Medium"), fill=self.SLATE, anchor="ls")
            return
        evs = ipl["events"]
        ev = next((e for e in evs if e["state"] == "in"), None) or evs[-1]
        live = ev["state"] == "in"
        d.rectangle([12, y + 7, 44, y + 29], fill=self.RED if live else (44, 30, 6),
                    outline=self.RED if live else self.AMBER, width=1)
        d.text((28, y + 22), "IPL", font=f_mono(11, "Bold"), fill=(0, 0, 0) if live else self.AMBER, anchor="ms")
        loc = ev["date"].astimezone(now.tzinfo)
        if live:
            line1 = "  ".join(f"{t['abbr']} {t['score'] or ''}".strip() for t in ev["teams"])
            line2 = f"LIVE · {ev['stage']}"
        elif ev["state"] == "pre":
            line1 = ev["name"]
            line2 = f"{ev['stage']} · {day_label(loc, now)} {fmt_time_short(loc)}"
        else:
            line1 = ev["summary"] or ev["name"]
            off = ipl.get("end") and now > ipl["end"] + timedelta(days=1)
            line2 = f"{'SEASON OVER · ' if off else ''}{ev['stage']} · {loc.strftime('%b %-d')}"
        d.text((52, y + 23), ellipsize(line1, f_sans(15, "Bold"), W - 64), font=f_sans(15, "Bold"), fill=self.TEXT, anchor="ls")
        d.text((12, y + 49), ellipsize(line2.upper(), f_mono(11, "Medium"), W - 24),
               font=f_mono(11, "Medium"), fill=self.RED if live else self.SLATE, anchor="ls")

    def page_weather(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        self.title_bar(d, "Weather", updated_ts=updated.get("weather"), right="Conditions")
        y = 40
        card_h = 152
        for city in self.cfg["weather"][:2]:
            wx = snap["weather"].get(city["name"])
            is_day = wx["is_day"] if wx else True
            d.rectangle([10, y, W - 10, y + card_h], fill=(12, 14, 18), outline=self.LINE, width=1)
            d.rectangle([10, y, W - 10, y + 3], fill=self.AMBER if is_day else (96, 128, 224))

            local = now.astimezone(ZoneInfo(city["tz"]))
            d.text((20, y + 26), city["name"].upper(), font=f_mono(16, "Bold"), fill=self.TEXT, anchor="ls")
            stamp = (fmt_time_short(local) if local.date() == now.date()
                     else local.strftime("%a ") + fmt_time_short(local)).upper()
            tag = ("DAY " if is_day else "NGT ") + stamp
            d.text((W - 20, y + 26), tag, font=f_mono(13, "Bold"),
                   fill=self.AMBER if is_day else (140, 168, 255), anchor="rs")

            if not wx:
                d.text((20, y + 78), "LOADING…", font=f_mono(14, "Medium"), fill=self.SLATE, anchor="ls")
                y += card_h + 10
                continue

            num = f"{round(wx['temp'])}°"
            ft = f_mono(46, "Bold")
            d.text((20, y + 80), num, font=ft, fill=self.TEXT, anchor="ls")
            d.text((20 + ft.getlength(num) + 1, y + 52), wx["unit"], font=f_mono(15, "Bold"), fill=self.AMBER, anchor="ls")

            icon = icons.weather(wx["code"], wx["is_day"], 52)
            im.paste(icon, (W - 72, y + 34), icon)

            mid_x = 110
            d.text((mid_x, y + 54), ellipsize(icons.describe(wx["code"]), f_sans(15, "SemiBold"), 130),
                   font=f_sans(15, "SemiBold"), fill=self.TEXT, anchor="ls")
            d.text((mid_x, y + 73), f"FEELS {round(wx['feels'])}°", font=f_mono(12, "Medium"), fill=self.SLATE, anchor="ls")
            today = wx["days"][0]
            d.text((mid_x, y + 91), f"HI {round(today['hi'])}°  LO {round(today['lo'])}°",
                   font=f_mono(12, "Bold"), fill=self.SLATE, anchor="ls")

            d.line([(10, y + 102), (W - 10, y + 102)], fill=self.LINE)
            days3 = wx["days"][1:4]
            if days3:
                col_w = (W - 20) / 3
                for k, day in enumerate(days3):
                    cx = 10 + k * col_w
                    if k > 0:
                        d.line([(cx, y + 102), (cx, y + card_h)], fill=self.LINE)
                    wd = datetime.strptime(day["date"], "%Y-%m-%d").strftime("%a").upper()
                    d.text((cx + 10, y + 122), wd, font=f_mono(12, "Bold"), fill=self.AMBER, anchor="ls")
                    ic = icons.weather(day["code"], True, 18)
                    im.paste(ic, (int(cx + col_w - 28), y + 107), ic)
                    d.text((cx + 10, y + 144), f"{round(day['hi'])}°", font=f_mono(14, "Bold"), fill=self.TEXT, anchor="ls")
                    d.text((cx + col_w - 10, y + 144), f"{round(day['lo'])}°", font=f_mono(13, "Medium"), fill=self.SLATE, anchor="rs")
            y += card_h + 10

    def page_markets(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        quotes = snap["quotes"]
        state = market_open(quotes)
        all_syms = by_change(self.cfg, snap)
        right = "● LIVE MKT" if state else ("MKT CLOSED" if state is False else None)
        right_col = self.GREEN if state else self.MUTED
        self.title_bar(d, "Markets", updated_ts=updated.get("quotes"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None,
                       right=right, right_col=right_col)
        syms = all_syms[sub_idx * ROWS:(sub_idx + 1) * ROWS]
        y = 38
        for i, sym in enumerate(syms):
            q = quotes.get(sym)
            chg = q["change"] if (q and q["change"] is not None) else None
            col = self.GREEN if (chg or 0) >= 0 else self.RED
            big = chg is not None and abs(chg) >= 2.0

            d.text((12, y + 25), sym, font=f_mono(19, "Bold"), fill=self.TEXT, anchor="ls")
            if q:
                cname = clean_company(q["name"], sym)
                d.text((12, y + 46), ellipsize(cname, f_sans(12, "Medium"), 100),
                       font=f_sans(12, "Medium"), fill=self.SLATE, anchor="ls")
            if q and q["price"] is not None:
                spark = icons.sparkline(q["spark"], 82, 38, col, q["prev"])
                im.paste(spark, (118, y + 10), spark)
                d.text((W - 12, y + 24), f"{q['price']:,.2f}", font=f_mono(18, "Bold"), fill=self.TEXT, anchor="rs")
                if chg is not None:
                    pct = f"{'+' if chg >= 0 else '-'}{abs(chg):.2f}%"
                    pf = f_mono(13, "Bold")
                    pw = pf.getlength(pct) + 12
                    x0 = W - 12 - pw
                    if big:
                        d.rectangle([x0, y + 32, W - 12, y + 51], fill=col)
                        d.text((W - 12 - pw / 2, y + 46), pct, font=pf, fill=(0, 0, 0), anchor="ms")
                    else:
                        d.rectangle([x0, y + 32, W - 12, y + 51], fill=tint(col, 0.2), outline=tint(col, 0.7), width=1)
                        d.text((W - 12 - pw / 2, y + 46), pct, font=pf, fill=col, anchor="ms")
            else:
                d.text((W - 12, y + 34), "…", font=f_mono(18, "Medium"), fill=self.MUTED, anchor="rs")
            if i < len(syms) - 1:
                d.line([(12, y + 60), (W - 12, y + 60)], fill=self.LINE)
            y += 63

    def page_news(self, im, d, snap, updated, now, sub_idx, sub_cnt):
        cat = self.cfg["news"][sub_idx]
        items = snap["news"].get(cat["title"])
        self.title_bar(d, cat["title"], updated_ts=updated.get("news"),
                       sub=f"{sub_idx + 1}/{sub_cnt}" if sub_cnt > 1 else None, right="Wire")
        if not items:
            self.empty(d, "Loading headlines…")
            return
        y = 40
        hf = f_sans(16, "SemiBold")
        for idx, it in enumerate(items[:3]):
            lines = wrap(it["title"], hf, W - 24, 3)
            need = 22 + len(lines) * 21 + 10
            if y + need > 358 and len(lines) > 2:
                lines = wrap(it["title"], hf, W - 24, 2)
                need = 22 + len(lines) * 21 + 10
            if y + need > 360:
                break
            d.text((12, y + 15), f"0{idx + 1}", font=f_mono(12, "Bold"), fill=self.AMBER, anchor="ls")
            _, sfg = source_palette(it["source"])
            d.text((34, y + 15), it["source"].upper(), font=f_mono(12, "Bold"), fill=sfg, anchor="ls")
            if it["ts"]:
                fresh = (time.time() - it["ts"]) < 3600
                t_lbl = ("NEW · " if fresh else "") + ago(it["ts"]).upper()
                d.text((W - 12, y + 15), t_lbl, font=f_mono(11, "Bold" if fresh else "Medium"),
                       fill=self.AMBER if fresh else self.MUTED, anchor="rs")
            for k, ln in enumerate(lines):
                d.text((12, y + 38 + k * 21), ln, font=hf,
                       fill=self.TEXT if idx == 0 else (228, 232, 240), anchor="ls")
            y += 22 + len(lines) * 21 + 8
            if idx < min(len(items), 3) - 1:
                d.line([(12, y), (W - 12, y)], fill=self.LINE)
                y += 10

    def away(self, snap, now):
        im = Image.new("RGB", (W, H), self.BG)
        d = ImageDraw.Draw(im)
        d.rectangle([0, 0, W, 3], fill=self.AMBER)

        t_str, ap = now.strftime("%-I:%M"), now.strftime("%p")
        pf = f_mono(22, "Bold")
        size = next(s for s in range(106, 48, -2)
                    if f_mono(s, "Bold").getlength("12:58") + 8 + pf.getlength("PM") <= W - 32)
        ft = f_mono(size, "Bold")
        x = (W - (ft.getlength(t_str) + 8 + pf.getlength(ap))) / 2
        d.text((x, 146), t_str, font=ft, fill=self.TEXT, anchor="ls")
        d.text((x + ft.getlength(t_str) + 8, 118), ap, font=pf, fill=self.AMBER, anchor="ls")
        d.text((x + ft.getlength(t_str) + 8, 144), now.strftime("%Z")[:3], font=f_mono(14, "Medium"), fill=self.MUTED, anchor="ls")

        d.text((W / 2, 192), now.strftime("%A").upper(), font=f_mono(18, "Bold"), fill=self.AMBER, anchor="ms")
        d.text((W / 2, 224), now.strftime("%d %B %Y").upper(), font=f_mono(18, "SemiBold"), fill=self.TEXT, anchor="ms")
        d.line([(20, 250), (W - 20, 250)], fill=self.LINE)

        first, *rest = self.cfg["weather"]
        wx = snap["weather"].get(first["name"])
        is_day = wx["is_day"] if wx else True
        d.rectangle([16, 268, W - 16, 456], fill=(12, 14, 18), outline=self.LINE, width=1)
        d.rectangle([16, 268, W - 16, 271], fill=self.AMBER if is_day else (96, 128, 224))
        d.text((28, 298), first["name"].upper(), font=f_mono(16, "Bold"), fill=self.TEXT, anchor="ls")
        d.text((W - 28, 298), "DAY" if is_day else "NIGHT", font=f_mono(12, "Bold"),
               fill=self.AMBER if is_day else (140, 168, 255), anchor="rs")
        if not wx:
            d.text((W / 2, 360), "LOADING WEATHER…", font=f_mono(15, "Medium"), fill=self.SLATE, anchor="mm")
            return im

        num = f"{round(wx['temp'])}°"
        ftw = f_mono(52, "Bold")
        d.text((28, 362), num, font=ftw, fill=self.TEXT, anchor="ls")
        d.text((28 + ftw.getlength(num) + 2, 330), wx["unit"], font=f_mono(16, "Bold"), fill=self.AMBER, anchor="ls")
        ic = icons.weather(wx["code"], wx["is_day"], 56)
        im.paste(ic, (W - 84, 312), ic)

        today = wx["days"][0]
        cond = f"{icons.describe(wx['code'])} · HI {round(today['hi'])}° LO {round(today['lo'])}°"
        d.text((28, 394), ellipsize(cond, f_mono(13, "Medium"), W - 56), font=f_mono(13, "Medium"), fill=self.SLATE, anchor="ls")

        if rest:
            city = rest[0]
            other = snap["weather"].get(city["name"])
            if other:
                d.line([(16, 412), (W - 16, 412)], fill=self.LINE)
                local = now.astimezone(ZoneInfo(city["tz"]))
                d.text((28, 440), city["name"].upper(), font=f_mono(13, "Bold"), fill=self.AMBER, anchor="ls")
                d.text((W - 28, 440), f"{fmt_time_short(local).upper()} · {round(other['temp'])}°{other['unit']}",
                       font=f_mono(13, "Bold"), fill=self.TEXT, anchor="rs")
        return im


THEMES = {
    "bento": _BentoRenderer,
    "a": _BentoRenderer,
    "precision": _PrecisionRenderer,
    "b": _PrecisionRenderer,
}


def Renderer(cfg):
    raw = cfg.get("display", {}).get("theme", "bento").lower()
    cls = THEMES.get(raw)
    if cls is None:
        raise SystemExit(f'theme = "{raw}" in config.toml: use "bento" or "precision"')
    return cls(cfg)
