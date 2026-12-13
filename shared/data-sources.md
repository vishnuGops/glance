# Data sources

What every Glance app needs to know about its data. The reference implementation is
[`pi/sources.py`](../pi/sources.py); update this page when a source changes.

All sources are free and keyless. ESPN and Yahoo are unofficial and can change without notice, so a failed
fetch should keep the last good data and retry within 2 minutes.

| Source | Used for | Refresh |
|---|---|---|
| ESPN site API | Fixtures and results | 15 min |
| ESPN site API | Games in progress | 60 s |
| ESPN site API | Cricket league | 5 min in season, otherwise 6 h |
| Open-Meteo | Weather | 15 min |
| Yahoo chart API | Quotes and sparklines | 60 s, or 15 min when the market is closed |
| RSS | Headlines | 10 min (Android: 2.5 min for breaking news topics) |
| Parqet | Company logos (Android) | Cached |

## Sports (ESPN)

Base URL: `https://site.api.espn.com/apis/site/v2/sports`

- **Schedule**: `/{sport}/{league}/teams/{id}/schedule`. For soccer, also fetch it with `?fixture=true` and
  merge the two by event id. Use league `all` to include cups and European games.
- **Live game**: `/{sport}/{league}/summary?event={id}`, read from `header.competitions[0]`. Poll from 10 minutes
  before the start until 4 hours after it, or until the state is `post`.
- **Cricket**: `/cricket/{league}/scoreboard`. Off-season it holds a placeholder event with no `competitions`.
- `score` is either a plain value or an object with `displayValue`. `winner` can be a boolean or the string `"true"`.
- The state is `pre`, `in` or `post`, under `status.type.state`.
- For dark backgrounds, prefer the logo whose `rel` contains `dark`. Cache logos: they rarely change.
- Team colours (`color`, `alternateColor`) are in the live summary, not in the schedule's opponents.
- Friendlies are left out (competition name contains "friendl").

## Weather (Open-Meteo)

`https://api.open-meteo.com/v1/forecast` with `latitude`, `longitude`, `timezone`, `temperature_unit` and:

- `current=temperature_2m,apparent_temperature,weather_code,is_day`
- `daily=weather_code,temperature_2m_max,temperature_2m_min`

## Markets (Yahoo)

`https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?range=1d&interval=5m`, read from `chart.result[0]`.

- Price: `meta.regularMarketPrice`. Previous close: `meta.chartPreviousClose`, else `meta.previousClose`.
- Sparkline: `indicators.quote[0].close`, which contains nulls to skip.
- Trading hours: `meta.currentTradingPeriod.regular` (`start` and `end`, Unix seconds).
- The Pi app sends a browser-like `User-Agent`.

## News (RSS)

Decode HTML entities in titles, collapse whitespace and drop duplicate titles. Sort each feed newest first, then
take turns between feeds so one busy outlet can't fill the page.

Feeds don't mark breaking news. The Android app treats a very recent publication time as breaking, but feeds often list
a story late: at a quiet hour, 1 of 12 feeds had one under 15 minutes old.

## Company logos (Parqet)

`https://assets.parqet.com/logos/symbol/{symbol}?format=png&size=200`. It covers US stocks and large ETFs. A few are wrong
(`NOW`), so the app's config can name another image per symbol.
