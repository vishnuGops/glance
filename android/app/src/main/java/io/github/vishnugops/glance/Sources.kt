package io.github.vishnugops.glance

import okhttp3.HttpUrl.Companion.toHttpUrl
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import org.w3c.dom.Element
import java.io.ByteArrayInputStream
import java.io.IOException
import java.time.Instant
import java.time.LocalDate
import java.time.OffsetDateTime
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import javax.xml.parsers.DocumentBuilderFactory

/** Fetches the data. The quirks handled here are explained in shared/data-sources.md. */
class Sources(private val http: OkHttpClient) {

    private fun get(url: String, vararg params: Pair<String, Any>): ByteArray {
        val u = url.toHttpUrl().newBuilder().apply { params.forEach { (k, v) -> addQueryParameter(k, v.toString()) } }.build()
        val req = Request.Builder().url(u).header("User-Agent", "Mozilla/5.0 (Linux; Android) glance/1.0").build()
        return http.newCall(req).execute().use {
            if (!it.isSuccessful) throw IOException("HTTP ${it.code} from ${u.host}")
            it.body.bytes()
        }
    }

    private fun json(url: String, vararg params: Pair<String, Any>) = JSONObject(get(url, *params).decodeToString())

    fun games(t: TeamCfg): List<Game> {
        val url = "$ESPN/${t.sport}/${t.league}/teams/${t.id}/schedule"
        val games = Parse.schedule(json(url), t.comp).associateBy { it.id }.toMutableMap()
        if (t.sport == "soccer") Parse.schedule(json(url, "fixture" to "true"), t.comp).associateByTo(games) { it.id }
        return games.values.sortedBy { it.date }
    }

    fun live(t: TeamCfg, g: Game) = Parse.live(json("$ESPN/${t.sport}/${t.league}/summary", "event" to g.id), g)

    fun weather(c: City) = Parse.weather(
        json(
            "https://api.open-meteo.com/v1/forecast",
            "latitude" to c.lat, "longitude" to c.lon, "timezone" to c.tz.id,
            "temperature_unit" to c.unit, "forecast_days" to 5,
            "current" to "temperature_2m,apparent_temperature,weather_code,is_day",
            "daily" to "weather_code,temperature_2m_max,temperature_2m_min",
        )
    )

    fun quote(symbol: String) =
        Parse.quote(symbol, json("https://query1.finance.yahoo.com/v8/finance/chart/$symbol", "range" to "1d", "interval" to "5m"))

    /** One broken feed must not take its topic down; all of them broken is a failure. */
    fun news(n: NewsCfg): List<Headline> {
        var error: Exception? = null
        val feeds = n.feeds.mapNotNull { f ->
            try {
                Parse.feed(f.name, get(f.url)).ifEmpty { null }
            } catch (e: Exception) {
                error = e
                null
            }
        }
        if (feeds.isEmpty()) throw error ?: IOException("no items in any feed")
        return Parse.mix(feeds)
    }

    private companion object {
        const val ESPN = "https://site.api.espn.com/apis/site/v2/sports"
    }
}

object Parse {
    private fun JSONArray?.objects() = this?.let { a -> (0 until a.length()).mapNotNull { a.optJSONObject(it) } }.orEmpty()
    private fun JSONObject.text(key: String): String? = if (isNull(key)) null else optString(key).ifBlank { null }
    private fun JSONObject.number(key: String): Double? = optDouble(key).takeIf { !it.isNaN() }

    private fun team(x: JSONObject): Team {
        val t = x.getJSONObject("team")
        val logos = t.optJSONArray("logos").objects()
        val dark = logos.firstOrNull { l ->
            l.optJSONArray("rel")?.let { r -> (0 until r.length()).any { r.optString(it) == "dark" } } == true
        }
        val score = x.optJSONObject("score")  // an object in schedules, a plain value in summaries
        return Team(
            id = t.optString("id"),
            name = t.text("shortDisplayName") ?: t.text("displayName") ?: t.text("abbreviation") ?: "?",
            logo = logos.firstOrNull()?.text("href") ?: t.text("logo"),
            logoDark = dark?.text("href"),
            score = if (score != null) score.text("displayValue") else x.text("score"),
            winner = x.optString("winner") == "true",
            home = x.optString("homeAway") == "home",
            color = t.text("color")?.toIntOrNull(16),
            alt = t.text("alternateColor")?.toIntOrNull(16),
        )
    }

    fun schedule(d: JSONObject, defaultComp: String): List<Game> = d.optJSONArray("events").objects().mapNotNull { e ->
        try {
            val c = e.getJSONArray("competitions").getJSONObject(0)
            val type = (c.optJSONObject("status") ?: e.optJSONObject("status"))?.optJSONObject("type") ?: JSONObject()
            Game(
                id = e.getString("id"),
                date = OffsetDateTime.parse(e.getString("date")).toInstant(),
                comp = e.optJSONObject("league")?.let { it.text("shortName") ?: it.text("name") } ?: defaultComp,
                state = type.text("state") ?: "pre",
                detail = type.text("shortDetail") ?: type.text("detail") ?: "",
                teams = c.optJSONArray("competitors").objects().map(::team).sortedByDescending { it.home },
            ).takeIf { it.teams.size == 2 && "friendl" !in it.comp.lowercase() }
        } catch (_: Exception) {  // one malformed event must not hide the rest
            null
        }
    }

    /** The game with its fresh score, clock and team colours. */
    fun live(d: JSONObject, g: Game): Game {
        val c = d.getJSONObject("header").getJSONArray("competitions").getJSONObject(0)
        val type = c.getJSONObject("status").getJSONObject("type")
        val fresh = c.getJSONArray("competitors").objects().map(::team).associateBy { it.id }
        return g.copy(
            state = type.text("state") ?: g.state,
            detail = type.text("shortDetail") ?: type.text("detail") ?: g.detail,
            teams = g.teams.map { t ->
                val f = fresh[t.id] ?: return@map t
                t.copy(score = f.score ?: t.score, winner = f.winner, color = f.color ?: t.color, alt = f.alt ?: t.alt)
            },
        )
    }

    fun weather(d: JSONObject): Weather {
        val cur = d.getJSONObject("current")
        val day = d.getJSONObject("daily")
        val dates = day.getJSONArray("time")
        return Weather(
            temp = cur.getDouble("temperature_2m"),
            feels = cur.getDouble("apparent_temperature"),
            code = cur.getInt("weather_code"),
            isDay = cur.optInt("is_day", 1) == 1,
            days = List(dates.length()) {
                Day(
                    LocalDate.parse(dates.getString(it)),
                    day.getJSONArray("weather_code").getInt(it),
                    day.getJSONArray("temperature_2m_max").getDouble(it),
                    day.getJSONArray("temperature_2m_min").getDouble(it),
                )
            },
        )
    }

    fun quote(symbol: String, d: JSONObject): Quote {
        val r = d.getJSONObject("chart").getJSONArray("result").getJSONObject(0)
        val m = r.getJSONObject("meta")
        val price = m.number("regularMarketPrice")
        val prev = m.number("chartPreviousClose") ?: m.number("previousClose")
        val closes = r.optJSONObject("indicators")?.optJSONArray("quote")?.optJSONObject(0)?.optJSONArray("close")
        val hours = m.optJSONObject("currentTradingPeriod")?.optJSONObject("regular")
        fun JSONObject.instant(key: String) = optLong(key).takeIf { it > 0 }?.let(Instant::ofEpochSecond)
        return Quote(
            symbol = symbol,
            price = price,
            change = if (price != null && prev != null && prev != 0.0) (price - prev) / prev * 100 else null,
            spark = closes?.let { c -> (0 until c.length()).mapNotNull { i -> c.optDouble(i).takeIf { !it.isNaN() } } }.orEmpty(),
            time = m.instant("regularMarketTime"),
            openStart = hours?.instant("start"),
            openEnd = hours?.instant("end"),
        )
    }

    /** RSS or Atom, newest first. */
    fun feed(source: String, xml: ByteArray): List<Headline> {
        val doc = DocumentBuilderFactory.newInstance().newDocumentBuilder().parse(ByteArrayInputStream(xml))
        val items = doc.getElementsByTagName("item").let { if (it.length > 0) it else doc.getElementsByTagName("entry") }
        return (0 until minOf(items.length, 25)).mapNotNull { i ->
            val fields = items.item(i).childNodes.let { n -> (0 until n.length).mapNotNull { n.item(it) as? Element } }
            fun field(vararg names: String) =
                names.firstNotNullOfOrNull { n -> fields.firstOrNull { it.tagName == n } }?.textContent?.trim()
            val title = clean(field("title").orEmpty())
            if (title.isEmpty()) null
            else Headline(title, source, field("pubDate", "published", "updated", "dc:date")?.let(::date))
        }.sortedByDescending { it.time ?: Instant.EPOCH }
    }

    /** Feeds take turns, freshest feed first, so one busy outlet cannot fill the topic. */
    fun mix(feeds: List<List<Headline>>, count: Int = 8): List<Headline> {
        val order = feeds.sortedByDescending { it.first().time ?: Instant.EPOCH }
        return (0 until order.maxOf { it.size }).flatMap { i -> order.mapNotNull { it.getOrNull(i) } }
            .distinctBy { it.title.lowercase() }.take(count)
    }

    private val ZONES = mapOf("EST" to "-0500", "EDT" to "-0400", "CST" to "-0600", "CDT" to "-0500", "PST" to "-0800", "PDT" to "-0700")

    fun date(s: String): Instant? {
        val rfc = ZONES.entries.firstOrNull { s.endsWith(it.key) }?.let { s.removeSuffix(it.key) + it.value } ?: s
        return runCatching { OffsetDateTime.parse(s).toInstant() }.getOrNull()
            ?: runCatching { ZonedDateTime.parse(rfc, DateTimeFormatter.RFC_1123_DATE_TIME).toInstant() }.getOrNull()
    }

    private val TAG = Regex("</?[a-zA-Z][^>]*>")
    private val SPACE = Regex("\\s+")
    private val ENTITY = Regex("&(#[xX]?[0-9a-fA-F]+|[a-zA-Z]+);")
    private val NAMED = mapOf(
        "amp" to "&", "lt" to "<", "gt" to ">", "quot" to "\"", "apos" to "'", "nbsp" to " ", "hellip" to "…",
        "lsquo" to "‘", "rsquo" to "’", "ldquo" to "“", "rdquo" to "”", "ndash" to "–", "mdash" to "—",
    )

    /** Titles are often HTML inside XML: drop tags, decode entities, collapse whitespace. */
    fun clean(s: String) = s.replace(TAG, "").replace(ENTITY) { m ->
        val e = m.groupValues[1]
        val code = when {
            e.startsWith("#x", ignoreCase = true) -> e.drop(2).toIntOrNull(16)
            e.startsWith("#") -> e.drop(1).toIntOrNull()
            else -> null
        }
        code?.takeIf(Character::isValidCodePoint)?.let { String(Character.toChars(it)) } ?: NAMED[e] ?: m.value
    }.replace(SPACE, " ").trim()
}
