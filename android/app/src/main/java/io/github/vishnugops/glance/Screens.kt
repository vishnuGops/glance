package io.github.vishnugops.glance

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Arrangement.SpaceBetween
import androidx.compose.foundation.layout.Arrangement.SpaceEvenly
import androidx.compose.foundation.layout.Arrangement.spacedBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ColorFilter
import androidx.compose.ui.graphics.ColorMatrix
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import java.time.ZoneId
import java.time.ZonedDateTime
import kotlin.math.abs

/** A screen's colours by day, and the one dim ink it keeps on black in the screensaver. */
private class Tone(val bg: Long, val card: Long, val dim: Long, val ink: Long = 0xFFFFFFFF)

private val CLOCK = Tone(0xFFF6C945, 0, 0xFF9C8747, ink = 0xFF16130A)
private val CITIES = listOf(Tone(0xFF1D5FD6, 0, 0xFF6384B8), Tone(0xFFF48FB1, 0, 0xFFAB7086, ink = 0xFF2A0A16))
private val CITIES_AHEAD = listOf(Tone(0xFF123A8C, 0, 0xFF6384B8), Tone(0xFFB8336A, 0, 0xFFAB7086))
private val MARKETS = Tone(0xFF000000, 0xFF222226, 0xFF8D8D8D)
private val NEXT = Tone(0xFFE2491F, 0xFFA92F0D, 0xFFAD6E58)
private val RESULTS = Tone(0xFF15804A, 0xFF0A4D2A, 0xFF5F9778)
private val NEWS = Tone(0xFF5B38C4, 0xFF341C7C, 0xFF8478B3)
private val BREAKING = Tone(0xFFD8202F, 0, 0xFFB5665F)
private val GREY = Color(0xFF8F8F8F)
private val YELLOW = Color(0xFFFFD84A)

private val LocalSaver = staticCompositionLocalOf { false }

@Composable private fun up() = if (LocalSaver.current) Color(0xFF4F9272) else Color(0xFF3DDC97)
@Composable private fun down() = if (LocalSaver.current) Color(0xFFA8665B) else Color(0xFFFF6A55)

/** Draws one page. [round] counts the loops, so each topic's next headline gets its turn. */
@Composable
fun PageScreen(page: Page, cfg: Config, data: Data, now: ZonedDateTime, round: Int, saver: Boolean) =
    CompositionLocalProvider(LocalSaver provides saver) {
        BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black)) {
            val s = Screen(cfg, data, now, portrait = maxHeight > maxWidth)
            when (page.kind) {
                Kind.Clock -> ClockPage(s)
                Kind.Weather -> CityPage(s, page.index, CITIES) { c, w, l -> WeatherNow(s, c, w, l) }
                Kind.Forecast -> CityPage(s, page.index, CITIES_AHEAD) { c, w, l -> Forecast(s, c, w, l) }
                Kind.Markets -> MarketsPage(s, page.index)
                Kind.Live -> LivePage(s, page.index)
                Kind.Next -> NextPage(s, page.index)
                Kind.Results -> ResultsPage(s, page.index)
                Kind.Breaking -> BreakingPage(s, page.index)
                Kind.News -> NewsPage(s, page.index, round)
            }
        }
    }

private class Screen(val cfg: Config, val data: Data, val now: ZonedDateTime, val portrait: Boolean) {
    val zone: ZoneId get() = now.zone
    val pad = if (portrait) 22.dp else 24.dp
}

// --- Frames ------------------------------------------------------------------

/** A colour field; black with dim ink in the screensaver. */
@Composable
private fun Field(tone: Tone, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    val saver = LocalSaver.current
    CompositionLocalProvider(LocalInk provides Color(if (saver) tone.dim else tone.ink)) {
        Box(modifier.background(if (saver) Color.Black else Color(tone.bg))) { content() }
    }
}

/** Keeps the content clear of the camera hole and drifting a little. */
@Composable
private fun Modifier.safe(s: Screen, sides: WindowInsetsSides = WindowInsetsSides.Horizontal + WindowInsetsSides.Vertical) =
    drift(s.now).windowInsetsPadding(WindowInsets.displayCutout.only(sides)).padding(horizontal = s.pad, vertical = 14.dp)

@Composable
private fun Header(left: String, right: String, chip: Boolean = false) = Row(Modifier.fillMaxWidth().height(50.dp), SpaceBetween, Alignment.CenterVertically) {
    if (chip && !LocalSaver.current) Box(Modifier.clip(RoundedCornerShape(8.dp)).background(Color.White).padding(horizontal = 14.dp)) {
        Txt(left, 46, weight = 800, color = Color(0xFFB3121F), maxLines = 1)
    } else Txt(left, 46, weight = 800, maxLines = 1)
    Txt(right, 46, weight = 800, maxLines = 1)
}

/** A header and one card per item. The cards always fill the page. [card] gets the width and height it can use. */
@Composable
private fun <T> CardPage(s: Screen, tone: Tone, title: String, items: List<T>, card: @Composable RowScope.(T, Dp, Dp) -> Unit) = Field(tone, Modifier.fillMaxSize()) {
    Column(Modifier.fillMaxSize().safe(s), spacedBy(8.dp)) {
        Header(title, clock(s.now, suffix = false))
        BoxWithConstraints(Modifier.weight(1f)) {
            val gap = if (s.portrait) 12.dp else 8.dp
            val h = (maxHeight - gap * (items.size - 1)) / items.size.coerceAtLeast(1)
            val w = maxWidth - 28.dp
            Column(verticalArrangement = spacedBy(gap)) {
                for (x in items) Row(
                    Modifier.fillMaxWidth().height(h).clip(RoundedCornerShape(if (s.portrait) 20.dp else 14.dp))
                        .background(if (LocalSaver.current) Color(0xFF131313) else Color(tone.card)).padding(horizontal = 14.dp),
                    spacedBy(14.dp), Alignment.CenterVertically,
                ) { card(x, w, h) }
            }
        }
    }
}

/** One or two panes: side by side, or stacked in portrait. */
@Composable
private fun <T> Panes(s: Screen, items: List<T>, pane: @Composable (T, Int, Modifier, WindowInsetsSides) -> Unit) {
    val both = items.size > 1
    if (s.portrait) Column(Modifier.fillMaxSize()) {
        items.forEachIndexed { i, x ->
            val sides = WindowInsetsSides.Horizontal
            pane(x, i, Modifier.weight(1f).fillMaxWidth(), if (i == 0) sides + WindowInsetsSides.Top else sides)
        }
    } else Row(Modifier.fillMaxSize()) {
        items.forEachIndexed { i, x ->
            val side = if (!both) WindowInsetsSides.Horizontal else if (i == 0) WindowInsetsSides.Left else WindowInsetsSides.Right
            pane(x, i, Modifier.weight(1f).fillMaxHeight(), side)
        }
    }
}

// --- Clock and weather -------------------------------------------------------

@Composable
private fun ClockPage(s: Screen) = Field(CLOCK, Modifier.fillMaxSize()) {
    val time = clock(s.now, suffix = false)
    Column(Modifier.fillMaxSize().safe(s), SpaceEvenly) {
        if (s.portrait) {
            for (part in time.split(":")) Txt(part, 430, Modifier.fillMaxWidth(), line = 0.76f, maxLines = 1, min = 200)
            Column {
                Txt(skeleton(s.now, "EEEE"), 78, weight = 800, maxLines = 1)
                Txt(skeleton(s.now, "MMMMd"), 78, weight = 800, maxLines = 1)
            }
        } else {
            Txt(time, 400, Modifier.fillMaxWidth(), line = 0.76f, maxLines = 1, min = 200)
            Txt("${skeleton(s.now, "EEEE")}, ${skeleton(s.now, "MMMMd")}", 72, weight = 800, maxLines = 1)
        }
    }
}

@Composable
private fun CityPage(s: Screen, index: Int, tones: List<Tone>, content: @Composable ColumnScope.(City, Weather, Boolean) -> Unit) {
    val cities = s.cfg.cities.filter { it.name in s.data.weather }.paged(2).getOrNull(index).orEmpty()
    Panes(s, cities) { city, i, modifier, sides ->
        Field(tones[i], modifier) {
            Column(Modifier.fillMaxSize().safe(s, sides), if (s.portrait) SpaceEvenly else SpaceBetween) {
                content(city, s.data.weather.getValue(city.name), i == 0)
            }
        }
    }
}

@Composable
private fun WeatherNow(s: Screen, city: City, w: Weather, first: Boolean) {
    Row(Modifier.fillMaxWidth(), SpaceBetween, Alignment.CenterVertically) {
        Txt(city.name, 58, Modifier.weight(1f), weight = 800, maxLines = 1, min = 34)
        Icon(w.code, w.isDay, 64.dp)
    }
    Txt(deg(w.temp), 290, Modifier.fillMaxWidth(), line = 0.8f, maxLines = 1, min = 150)
    Row(Modifier.fillMaxWidth(), SpaceBetween, Alignment.CenterVertically) {
        val there = s.now.withZoneSameInstant(city.tz)
        Txt(if (there.offset == s.now.offset) sky(w.code).label else clock(there), 64, Modifier.weight(1f), weight = 800, maxLines = 1, min = 34)
        w.days.firstOrNull()?.let { Txt("${deg(it.hi)}/${deg(it.lo)}", 64, maxLines = 1) }
    }
}

@Composable
private fun Forecast(s: Screen, city: City, w: Weather, first: Boolean) {
    Txt(city.name, 58, weight = 800, maxLines = 1, min = 34)
    Row(Modifier.fillMaxWidth(), spacedBy(8.dp)) {
        for (d in w.days.drop(1).take(3)) Column(Modifier.weight(1f), spacedBy(8.dp)) {
            Txt(skeleton(d.date.atStartOfDay(s.zone), "EEE"), 58, weight = 800, maxLines = 1)
            Icon(d.code, true, 64.dp)
            Txt(deg(d.hi), 100, line = 0.86f, maxLines = 1, min = 60)
            Txt(deg(d.lo), 62, Modifier.alpha(0.75f), weight = 800, maxLines = 1)
        }
    }
}

@Composable
private fun Icon(code: Int, isDay: Boolean, size: Dp) = SkyIcon(sky(code), isDay, Modifier.size(size).alpha(if (LocalSaver.current) 0.5f else 1f))

// --- Markets -----------------------------------------------------------------

@Composable
private fun MarketsPage(s: Screen, index: Int) {
    val first = s.data.quotes[s.cfg.symbols.firstOrNull()]
    val title = if (first?.time == null || first.open(s.now.toInstant()) != false) "Markets"
    else "${dayName(first.time.atZone(s.zone), s.now)}’s close"
    CardPage(s, MARKETS, title, s.data.movers().paged(ROWS).getOrNull(index).orEmpty()) { q, _, h ->
        val color = if (q.change!! < 0) down() else up()
        val name = q.symbol.removePrefix("^").removeSuffix("-USD")
        if (s.portrait) Column(Modifier.weight(1f).fillMaxHeight().padding(vertical = 6.dp), SpaceEvenly) {
            val k = (h.value / 147).coerceIn(0.8f, 1.2f)  // 147 is a fifth of the page
            fun of(x: Int) = (x * k).toInt()
            Row(Modifier.fillMaxWidth(), spacedBy(12.dp), Alignment.CenterVertically) {
                Logo(s.cfg, q.symbol, name, of(56).dp)
                Txt(name, of(68), Modifier.weight(1f), maxLines = 1, min = 40)
                Spark(q.spark, color, Modifier.size(96.dp, of(48).dp))
            }
            Row(Modifier.fillMaxWidth(), SpaceBetween) {
                Txt(price(q.price), of(60), weight = 800, maxLines = 1)
                Txt(percent(q.change), of(60), color = color, maxLines = 1)
            }
        } else {
            val size = (h.value * 0.86f).toInt().coerceAtMost(72)
            Logo(s.cfg, q.symbol, name, (h.value * 0.74f).coerceAtMost(64f).dp)
            Txt(name, size, Modifier.width(140.dp), maxLines = 1, min = 30)
            Txt(price(q.price), size, Modifier.weight(1f), weight = 800, maxLines = 1, min = 30, align = TextAlign.End)
            Txt(percent(q.change), size, Modifier.width(156.dp), color = color, maxLines = 1, min = 30, align = TextAlign.End)
            Spark(q.spark, color, Modifier.padding(start = 8.dp).size(170.dp, (h.value * 0.7f).coerceAtMost(56f).dp))
        }
    }
}

private val GREYSCALE = ColorFilter.colorMatrix(ColorMatrix().apply { setToSaturation(0f) })

@Composable
private fun Logo(cfg: Config, symbol: String, name: String, size: Dp) {
    var failed by remember(symbol) { mutableStateOf(false) }
    val saver = LocalSaver.current
    Box(Modifier.size(size).clip(RoundedCornerShape(12.dp)).background(if (failed) Color(0xFF45454C) else Color.Transparent).alpha(if (saver) 0.6f else 1f), Alignment.Center) {
        if (failed) Txt(name.take(1), (size.value * 0.8f).toInt(), color = Color.White, maxLines = 1)
        else AsyncImage(
            cfg.logos[symbol] ?: "https://assets.parqet.com/logos/symbol/$symbol?format=png&size=200", null, Modifier.fillMaxSize(),
            onError = { failed = true }, colorFilter = if (saver) GREYSCALE else null,
        )
    }
}

// --- Sport -------------------------------------------------------------------

/** A crest on a white disc, so dark crests stay visible on every colour. */
@Composable
private fun Crest(t: Team, size: Dp) {
    val saver = LocalSaver.current
    Box(Modifier.size(size).clip(CircleShape).background(if (saver) Color.Transparent else Color.White).alpha(if (saver) 0.6f else 1f), Alignment.Center) {
        if (t.logo == null) Txt(t.name.split(" ").last().take(1), (size.value * 0.7f).toInt(), color = if (saver) LocalInk.current else Color(0xFF222222), maxLines = 1)
        else AsyncImage((if (saver) t.logoDark else null) ?: t.logo, null, Modifier.size(size * (if (saver) 0.95f else 0.74f)), colorFilter = if (saver) GREYSCALE else null)
    }
}

@Composable
private fun NextPage(s: Screen, index: Int) = CardPage(s, NEXT, "Coming up", s.data.upcoming(s.now.toInstant()).paged(ROWS).getOrNull(index).orEmpty()) { g, w, h ->
    val at = g.date.atZone(s.zone)
    val day = if (at.toLocalDate() == s.now.toLocalDate()) "Today" else skeleton(at, "EEE")
    val time = kickoff(at)
    val names = g.teams.map { it.name }.toTypedArray()
    if (s.portrait) {
        val stacked = h >= 165.dp  // room for the time above the teams, which leaves them the full width
        val crest = if (stacked) (h.value * 0.29f).coerceAtMost(76f).dp else 50.dp
        val room = if (stacked) w - crest - 12.dp else w - 88.dp - 14.dp - crest - 12.dp
        val size = fitSize(if (stacked) (h.value * 0.31f).toInt().coerceAtMost(84) else 50, room, *names)
        val teams: @Composable () -> Unit = {
            for (t in g.teams) Row(horizontalArrangement = spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                Crest(t, crest)
                Txt(t.name, size, maxLines = 1)
            }
        }
        if (stacked) Column(Modifier.weight(1f).fillMaxHeight().padding(vertical = 4.dp), SpaceEvenly) {
            Txt("$day, $time", 42, Modifier.alpha(0.85f), weight = 800, maxLines = 1)
            teams()
        } else {
            Column(Modifier.width(88.dp)) {
                Txt(day, 48, weight = 800, maxLines = 1, min = 28)
                Txt(time, 48, weight = 800, maxLines = 1, min = 28)
            }
            Column(Modifier.weight(1f), spacedBy(8.dp)) { teams() }
        }
    } else {
        val small = (h.value * 0.84f).toInt().coerceAtMost(54)
        val crest = (h.value * 0.78f).coerceAtMost(64f).dp
        val title = "${names[0]} v ${names[1]}"
        val dayW = (small * 1.9f).dp
        val timeW = (small * 2.1f).dp
        Txt(day, small, Modifier.width(dayW), weight = 800, maxLines = 1, min = 28)
        Txt(time, small, Modifier.width(timeW), weight = 800, maxLines = 1, min = 28)
        for (t in g.teams) Crest(t, crest)
        Txt(title, fitSize((h.value * 0.84f).toInt().coerceAtMost(96), w - dayW - timeW - crest * 2 - 57.dp, title), maxLines = 1)
    }
}

@Composable
private fun ResultsPage(s: Screen, index: Int) = CardPage(s, RESULTS, "Last 2 days", s.data.results(s.now.toInstant()).paged(ROWS).getOrNull(index).orEmpty()) { g, w, h ->
    val (home, away) = g.teams
    fun lost(t: Team) = !t.winner && g.teams.any { it.winner }
    fun Modifier.faded(t: Team) = if (lost(t)) alpha(0.65f) else this
    if (s.portrait) {
        val crest = (h.value * 0.35f).coerceAtMost(76f).dp
        val score = (h.value * 0.42f).toInt().coerceAtMost(88)
        val digits = g.teams.maxOf { it.score?.length ?: 0 }
        val size = fitSize((h.value * 0.38f).toInt().coerceAtMost(84), w - crest - 24.dp - (digits * score * 0.42f).dp, home.name, away.name)
        Column(Modifier.weight(1f).fillMaxHeight().padding(vertical = 6.dp), SpaceEvenly) {
            for (t in g.teams) Row(Modifier.fillMaxWidth(), spacedBy(12.dp), Alignment.CenterVertically) {
                Crest(t, crest)
                Txt(t.name, size, Modifier.weight(1f).faded(t), maxLines = 1)
                Txt(t.score ?: "", score, Modifier.faded(t), maxLines = 1)
            }
        }
    } else {
        val crest = (h.value * 0.8f).coerceAtMost(84f).dp
        val score = "${home.score ?: ""}–${away.score ?: ""}"
        // The score is centred, so both halves need room for the longer name.
        val size = fitSize((h.value * 0.86f).toInt().coerceAtMost(100), w - crest * 2 - 58.dp, "${home.name}$score${home.name}", "${away.name}$score${away.name}")
        Crest(home, crest)
        Txt(home.name, size, Modifier.weight(1f).faded(home), maxLines = 1)
        Txt(score, size, maxLines = 1)
        Txt(away.name, size, Modifier.weight(1f).faded(away), maxLines = 1, align = TextAlign.End)
        Crest(away, crest)
    }
}

@Composable
private fun LivePage(s: Screen, index: Int) {
    val games = s.data.live.paged(LIVE).getOrNull(index).orEmpty()
    val saver = LocalSaver.current
    if (games.size == 1) {
        val g = games[0]
        val wide = g.teams.any { (it.score?.length ?: 0) > 1 }  // keep clear of the clock label
        val colors = teamColors(g.teams[0], g.teams[1]).toList()
        Box(Modifier.fillMaxSize()) {
            Panes(s, g.teams) { t, i, modifier, sides ->
                Pane(colors[i], modifier) {
                    Column(Modifier.fillMaxSize().safe(s, sides).padding(start = if (i == 1 && !s.portrait) 14.dp else 0.dp, top = if (wide && !s.portrait) 50.dp else 0.dp), SpaceEvenly) {
                        Row(Modifier.fillMaxWidth(), spacedBy(22.dp), Alignment.CenterVertically) {
                            Crest(t, 110.dp)
                            Txt(t.score ?: "0", 300, Modifier.weight(1f), line = 0.78f, maxLines = 1, min = 110)
                        }
                        Txt(t.name, 100, Modifier.fillMaxWidth(), maxLines = 1, min = 50)
                    }
                }
            }
            val at = if (s.portrait) Modifier.align(Alignment.CenterEnd).padding(end = 22.dp) else Modifier.align(Alignment.TopCenter).padding(top = 14.dp)
            Box(at.clip(RoundedCornerShape(14.dp)).background(if (saver) Color.Black else Color.White).padding(horizontal = 16.dp, vertical = 2.dp)) {
                Txt(g.detail, 60, color = if (saver) GREY else Color(0xFF111111), maxLines = 1)
            }
        }
    } else Panes(s, games) { g, i, modifier, sides ->
        Pane(teamColors(g.teams[0], g.teams[1]).first, modifier) {
            Column(Modifier.fillMaxSize().safe(s, sides), SpaceEvenly) {
                Txt(g.detail, 58, weight = 800, maxLines = 1, min = 34)
                for (t in g.teams) Row(Modifier.fillMaxWidth(), spacedBy(12.dp), Alignment.CenterVertically) {
                    Crest(t, 60.dp)
                    Txt(t.name, 76, Modifier.weight(1f), maxLines = 1, min = 36)
                    val score = t.score ?: "0"
                    val size = if (score.length > 2) 96 else 140
                    Txt(score, size, line = 115f / size, maxLines = 1)  // same height, so that both games line up
                }
            }
        }
    }
}

/** Half a live page in a team's colour, with a hairline between halves that would look alike. */
@Composable
private fun Pane(color: Color, modifier: Modifier, content: @Composable () -> Unit) {
    val saver = LocalSaver.current
    val ink = if (saver) GREY else if (color.luminance() > 0.35f) Color(0xFF0C1016) else Color.White
    CompositionLocalProvider(LocalInk provides ink) { Box(modifier.padding(1.dp).background(if (saver) Color.Black else color)) { content() } }
}

/** Each team's own colour, falling back to its second one when the two would look alike. */
internal fun teamColors(home: Team, away: Team): Pair<Color, Color> {
    fun options(t: Team, fallback: Int) = (listOfNotNull(t.color, t.alt).filter { !it.nearWhite() } + fallback)
    val h = options(home, 0x1B41C8).first()
    val a = options(away, 0x7A1838).let { o -> o.firstOrNull { distance(it, h) > 110 } ?: 0x222222 }
    return Color(0xFF000000 or h.toLong()) to Color(0xFF000000 or a.toLong())
}

private fun channels(c: Int) = listOf(c shr 16 and 255, c shr 8 and 255, c and 255)
private fun Int.nearWhite() = channels(this).min() > 225  // a white half would glare on an OLED
private fun distance(a: Int, b: Int) = channels(a).zip(channels(b)) { x, y -> abs(x - y) }.sum()

// --- News --------------------------------------------------------------------

@Composable
private fun BreakingPage(s: Screen, index: Int) = Field(BREAKING, Modifier.fillMaxSize()) {
    val h = s.data.breaking(s.cfg, s.now.toInstant()).getOrNull(index)
    Column(Modifier.fillMaxSize().safe(s), spacedBy(8.dp)) {
        Header("Breaking", ago(h?.time, s.now) ?: "", chip = true)
        Box(Modifier.weight(1f).fillMaxWidth(), if (s.portrait) Alignment.BottomStart else Alignment.CenterStart) {
            Txt(h?.title ?: "", if (s.portrait) 94 else 106, line = 0.96f, min = 44)
        }
    }
}

@Composable
private fun NewsPage(s: Screen, index: Int, round: Int) {
    val topics = s.cfg.news.filter { !s.data.news[it.title].isNullOrEmpty() }.paged(HEADLINES).getOrNull(index).orEmpty()
    val headlines = s.data.headlines(s.cfg, round)
    CardPage(s, NEWS, "News", topics) { topic, _, _ ->
        val headline = headlines.getValue(topic.title)
        val ink = if (LocalSaver.current) LocalInk.current else YELLOW
        if (s.portrait) Column(Modifier.weight(1f).fillMaxHeight().padding(vertical = 10.dp), spacedBy(2.dp)) {
            Txt(topic.title, 42, weight = 800, color = ink, maxLines = 1)
            Txt(headline, 60, Modifier.weight(1f), line = 0.98f, min = 30)
        } else {
            Txt(topic.title, 46, Modifier.width(166.dp), weight = 800, color = ink, maxLines = 2, min = 28)
            Box(Modifier.weight(1f).fillMaxHeight().padding(vertical = 4.dp), Alignment.CenterStart) { Txt(headline, 52, line = 0.96f, min = 28) }
        }
    }
}
