"""Background fetchers for scores, weather, quotes and news.

Each source runs in its own thread and replaces its entry in the Store
wholesale, so the render loop can take a cheap snapshot without locking
while it draws. A failed fetch keeps the previous data and retries sooner.
"""
import calendar
import hashlib
import html
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import feedparser
import requests

log = logging.getLogger("sources")

ESPN = "https://site.api.espn.com/apis/site/v2/sports"
CACHE = os.path.expanduser("~/.cache/glance")
LIVE_POLL = 60

S = requests.Session()
S.headers["User-Agent"] = "Mozilla/5.0 (X11; Linux aarch64) glance/1.0"


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.data = {"weather": {}, "quotes": {}, "teams": {}, "news": {}, "ipl": None}
        self.updated = {}
        self.version = 0

    def set(self, section, key, value):
        with self.lock:
            if key is None:
                self.data[section] = value
            else:
                self.data[section][key] = value
            self.updated[section] = time.time()
            self.version += 1

    def snapshot(self):
        with self.lock:
            data = {k: dict(v) if isinstance(v, dict) else v for k, v in self.data.items()}
            return data, dict(self.updated), self.version


def get_json(url, **params):
    r = S.get(url, params=params or None, timeout=15)
    r.raise_for_status()
    return r.json()


def parse_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def logo_path(url):
    """Download a logo once and return its local path (None on failure)."""
    if not url:
        return None
    os.makedirs(f"{CACHE}/logos", exist_ok=True)
    path = f"{CACHE}/logos/{hashlib.md5(url.encode()).hexdigest()}.png"
    with _logo_lock:  # team threads share opponents' logos
        if not os.path.exists(path):
            try:
                r = S.get(url, timeout=15)
                r.raise_for_status()
                with open(path + ".tmp", "wb") as f:
                    f.write(r.content)
                os.replace(path + ".tmp", path)
            except requests.RequestException as e:
                log.warning("logo %s: %s", url, e)
                return None
    return path


_logo_lock = threading.Lock()


# --- Sports (ESPN) ------------------------------------------------------------

def _logo_url(team):
    logos = team.get("logos") or []
    for lg in logos:
        if "dark" in (lg.get("rel") or []):
            return lg.get("href")
    return logos[0].get("href") if logos else team.get("logo")


def _score(c):
    s = c.get("score")
    if isinstance(s, dict):
        return s.get("displayValue")
    return s or None


def parse_event(e, comp_default=""):
    c = e["competitions"][0]
    ty = (c.get("status") or e.get("status") or {}).get("type", {})
    league = e.get("league") or {}
    teams = []
    for x in c.get("competitors", []):
        t = x.get("team", {})
        teams.append({
            "id": str(t.get("id")),
            "name": t.get("shortDisplayName") or t.get("displayName") or t.get("abbreviation", "?"),
            "abbr": t.get("abbreviation", ""),
            "logo": _logo_url(t),
            "score": _score(x),
            "winner": x.get("winner") in (True, "true"),
            "home": x.get("homeAway") == "home",
        })
    teams.sort(key=lambda t: not t["home"])
    return {
        "id": str(e["id"]),
        "date": parse_dt(e["date"]),
        "comp": league.get("name") or comp_default,
        "slug": league.get("slug"),
        "state": ty.get("state", "pre"),
        "detail": ty.get("shortDetail") or ty.get("detail") or "",
        "completed": bool(ty.get("completed")),
        "teams": teams,
    }


def fetch_team(team):
    base = f"{ESPN}/{team['sport']}/{team['league']}/teams/{team['id']}/schedule"
    urls = [base, base + "?fixture=true"] if team["sport"] == "soccer" else [base]
    events = {}
    for url in urls:
        for e in get_json(url).get("events", []):
            try:
                ev = parse_event(e, team.get("comp", ""))
            except (KeyError, IndexError, ValueError):
                continue
            if "friendl" not in ev["comp"].lower():
                events[ev["id"]] = ev
    evs = sorted(events.values(), key=lambda ev: ev["date"])
    for ev in evs:
        for t in ev["teams"]:
            t["logo"] = logo_path(t["logo"])
    return evs


def fetch_live(team, ev):
    """Fresh score and clock for one in-progress game."""
    d = get_json(f"{ESPN}/{team['sport']}/{team['league']}/summary", event=ev["id"])
    h = d["header"]["competitions"][0]
    ty = h["status"]["type"]
    scores = {str(x["team"]["id"]): x for x in h["competitors"]}
    new = dict(ev, state=ty.get("state", ev["state"]), completed=bool(ty.get("completed")),
               detail=ty.get("shortDetail") or ty.get("detail") or ev["detail"], teams=[])
    for t in ev["teams"]:
        x = scores.get(t["id"], {})
        new["teams"].append(dict(t, score=_score(x) or t["score"],
                                 winner=x.get("winner") in (True, "true")))
    return new


def live_loop(store, cfg):
    teams = {t["name"]: t for t in cfg["teams"]}
    while True:
        time.sleep(LIVE_POLL)
        snap, _, _ = store.snapshot()
        now = datetime.now(timezone.utc)
        for name, evs in snap["teams"].items():
            changed = False
            out = []
            for ev in evs:
                window = ev["date"] - timedelta(minutes=10) <= now <= ev["date"] + timedelta(hours=4)
                if window and ev["state"] != "post":
                    try:
                        ev = fetch_live(teams[name], ev)
                        changed = True
                    except Exception as e:
                        log.warning("live %s %s: %s", name, ev["id"], e)
                out.append(ev)
            if changed:
                store.set("teams", name, out)


def fetch_ipl(league):
    d = get_json(f"{ESPN}/cricket/{league}/scoreboard")
    events = []
    for e in d.get("events", []):
        if not e.get("competitions"):  # off-season the scoreboard holds an empty placeholder event
            continue
        c = e["competitions"][0]
        st = c.get("status") or {}
        ty = st.get("type", {})
        events.append({
            "date": parse_dt(e["date"]),
            "name": e.get("shortName") or e.get("name", ""),
            "stage": c.get("description") or "",
            "state": ty.get("state", "pre"),
            "summary": st.get("summary") or ty.get("description") or "",
            "teams": [{"abbr": x.get("team", {}).get("abbreviation", "?"), "score": x.get("score")}
                      for x in c.get("competitors", [])],
        })
    lg = (d.get("leagues") or [{}])[0]
    return {
        "events": sorted(events, key=lambda ev: ev["date"]),
        "start": parse_dt(lg["calendarStartDate"]) if lg.get("calendarStartDate") else None,
        "end": parse_dt(lg["calendarEndDate"]) if lg.get("calendarEndDate") else None,
    }


def ipl_in_season(store):
    ipl = store.data.get("ipl")
    if not ipl or not ipl["start"] or not ipl["end"]:
        return False
    return ipl["start"] <= datetime.now(timezone.utc) <= ipl["end"] + timedelta(days=1)


# --- Weather (Open-Meteo) -----------------------------------------------------

def fetch_weather(city):
    d = get_json(
        "https://api.open-meteo.com/v1/forecast",
        latitude=city["lat"], longitude=city["lon"], timezone=city["tz"],
        temperature_unit=city.get("unit", "fahrenheit"), forecast_days=5,
        current="temperature_2m,apparent_temperature,weather_code,is_day",
        daily="weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset",
    )
    cur, day = d["current"], d["daily"]
    return {
        "temp": cur["temperature_2m"],
        "feels": cur["apparent_temperature"],
        "code": cur["weather_code"],
        "is_day": cur.get("is_day", 1) == 1,
        "unit": "C" if city.get("unit") == "celsius" else "F",
        "days": [{"date": day["time"][i], "code": day["weather_code"][i],
                  "hi": day["temperature_2m_max"][i], "lo": day["temperature_2m_min"][i],
                  "sunrise": day["sunrise"][i], "sunset": day["sunset"][i]}
                 for i in range(len(day["time"]))],
    }


# --- Quotes (Yahoo Finance chart API) -----------------------------------------

def fetch_quote(symbol):
    d = get_json(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}", range="1d", interval="5m")
    r = d["chart"]["result"][0]
    m = r["meta"]
    quote = (r.get("indicators", {}).get("quote") or [{}])[0]
    closes = tuple(c for c in (quote.get("close") or []) if c is not None)
    price = m.get("regularMarketPrice")
    prev = m.get("chartPreviousClose") or m.get("previousClose")
    reg = (m.get("currentTradingPeriod") or {}).get("regular") or {}
    return {
        "name": m.get("shortName") or m.get("longName") or "",
        "price": price,
        "prev": prev,
        "change": (price - prev) / prev * 100 if price and prev else None,
        "spark": closes,
        "open_start": reg.get("start"),
        "open_end": reg.get("end"),
    }


def market_open(quotes):
    q = next(iter(quotes.values()), None)
    if not q or not q.get("open_start"):
        return None
    return q["open_start"] <= time.time() <= q["open_end"]


# --- News (RSS) ---------------------------------------------------------------

def fetch_news(cat):
    """Newest headlines, taking turns between feeds so one busy outlet cannot fill the page."""
    per_feed, seen = [], set()
    for feed in cat["feeds"]:
        items = []
        try:
            r = S.get(feed["url"], timeout=15)
            r.raise_for_status()
            parsed = feedparser.parse(r.content)
        except requests.RequestException as e:
            log.warning("feed %s: %s", feed["name"], e)
            continue
        for en in parsed.entries[:25]:
            title = " ".join(html.unescape(en.get("title", "")).split())
            if not title or title.lower() in seen:
                continue
            seen.add(title.lower())
            tp = en.get("published_parsed") or en.get("updated_parsed")
            items.append({"title": title, "source": feed["name"], "ts": calendar.timegm(tp) if tp else None})
        if items:
            items.sort(key=lambda i: i["ts"] or 0, reverse=True)
            per_feed.append(items)
    if not per_feed:
        raise RuntimeError("no items from any feed")
    per_feed.sort(key=lambda items: items[0]["ts"] or 0, reverse=True)
    mixed = [item for rnd in zip(*(items + [None] * 8 for items in per_feed)) for item in rnd if item]
    return mixed[:8]


# --- Scheduling ---------------------------------------------------------------

def every(name, interval, fn):
    """Run fn now and then every interval() seconds; retry within 2 min on failure."""
    def run():
        while True:
            try:
                fn()
                delay = interval()
            except Exception as e:
                log.warning("%s failed: %s", name, e)
                delay = min(interval(), 120)
            time.sleep(delay)
    threading.Thread(target=run, name=name, daemon=True).start()


def start(store, cfg):
    for city in cfg["weather"]:
        every(f"weather:{city['name']}", lambda: 900,
              lambda city=city: store.set("weather", city["name"], fetch_weather(city)))

    def quotes():
        for sym in cfg["markets"]["symbols"]:
            try:
                store.set("quotes", sym, fetch_quote(sym))
            except Exception as e:
                log.warning("quote %s: %s", sym, e)
    every("quotes", lambda: 900 if market_open(store.data["quotes"]) is False else 60, quotes)

    for team in cfg["teams"]:
        every(f"team:{team['name']}", lambda: 900,
              lambda team=team: store.set("teams", team["name"], fetch_team(team)))
    threading.Thread(target=live_loop, args=(store, cfg), name="live", daemon=True).start()

    if "ipl" in cfg:
        every("ipl", lambda: 300 if ipl_in_season(store) else 21600,
              lambda: store.set("ipl", None, fetch_ipl(cfg["ipl"]["league"])))

    for cat in cfg["news"]:
        every(f"news:{cat['title']}", lambda: 600,
              lambda cat=cat: store.set("news", cat["title"], fetch_news(cat)))
