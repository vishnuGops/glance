package io.github.vishnugops.glance

import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement.SpaceBetween
import androidx.compose.foundation.layout.Arrangement.spacedBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import coil3.compose.AsyncImage
import java.time.Duration
import java.time.ZonedDateTime
import java.util.Locale

private class Paint(val bg: Long, val ink: Long)

private val GREEN = Paint(0xFF0E5238, 0xFFFFFFFF)
private val SKY = Paint(0xFF8FC1DC, 0xFF0B2230)
private val ORANGE = Paint(0xFFF2734E, 0xFF2A0D04)
private val PAPER = Paint(0xFFE6E2D8, 0xFF1B1A17)
private val SLATE = Paint(0xFF2B2A2F, 0xFFF3F1EC)
private val UP = Color(0xFF0B5F3A)
private val DOWN = Color(0xFFA32312)

private class Board(val cfg: Config, val data: Data, val now: ZonedDateTime, val taps: Int)

@Composable
fun MosaicScreen(cfg: Config, data: Data, now: ZonedDateTime, taps: Int) {
    val b = Board(cfg, data, now, taps)
    BoxWithConstraints(
        Modifier.fillMaxSize().background(Color.Black).drift(now)
            .windowInsetsPadding(WindowInsets.displayCutout).padding(14.dp)
    ) {
        if (maxHeight > maxWidth) Portrait(b)
        else if (data.live.isNotEmpty()) LandscapeLive(b)
        else LandscapeQuiet(b)
    }
}

@Composable
private fun Portrait(b: Board) = Column(Modifier.fillMaxSize(), spacedBy(10.dp)) {
    Clock(b, 118, 21, Modifier.fillMaxWidth().height(142.dp))
    ScoreTile(b, Modifier.fillMaxWidth().height(150.dp))
    Row(Modifier.fillMaxWidth().height(176.dp), spacedBy(10.dp)) {
        WeatherTile(b, Modifier.weight(1f).fillMaxHeight())
        NextTile(b, 29, Modifier.weight(1f).fillMaxHeight())
    }
    MarketsTile(b, rows = 3, columns = 2, Modifier.fillMaxWidth().weight(1f))
    NewsTile(b, Modifier.fillMaxWidth().height(124.dp))
}

@Composable
private fun LandscapeLive(b: Board) = Row(Modifier.fillMaxSize(), spacedBy(10.dp)) {
    Column(Modifier.weight(1f).fillMaxHeight(), spacedBy(10.dp)) {
        Row(Modifier.weight(1f), spacedBy(10.dp)) {
            Clock(b, 92, 19, Modifier.width(262.dp).fillMaxHeight())
            ScoreTile(b, Modifier.weight(1f).fillMaxHeight())
        }
        Row(Modifier.weight(1f), spacedBy(10.dp)) {
            WeatherTile(b, Modifier.width(262.dp).fillMaxHeight(), compact = true)
            NextTile(b, 30, Modifier.weight(1f).fillMaxHeight())
        }
        NewsTile(b, Modifier.fillMaxWidth().height(92.dp))
    }
    MarketsTile(b, rows = 5, columns = 1, Modifier.width(226.dp).fillMaxHeight())
}

@Composable
private fun LandscapeQuiet(b: Board) = Column(Modifier.fillMaxSize(), spacedBy(10.dp)) {
    Row(Modifier.weight(1f), spacedBy(10.dp)) {
        Clock(b, 180, 23, Modifier.weight(1.7f).fillMaxHeight())
        // No live game: results and fixtures share one tile.
        val fixtures = b.data.upcoming(b.now.toInstant()).isNotEmpty()
        val tick = rememberTick(b.cfg.tileSeconds, 0, b.taps)
        if (tick % 2 == 0 && fixtures) NextTile(b, 34, Modifier.weight(1f).fillMaxHeight(), tick / 2)
        else ScoreTile(b, Modifier.weight(1f).fillMaxHeight(), tick / 2)
    }
    Row(Modifier.height(172.dp), spacedBy(10.dp)) {
        WeatherTile(b, Modifier.weight(1f).fillMaxHeight())
        MarketsTile(b, rows = 3, columns = 1, Modifier.weight(1f).fillMaxHeight(), title = false)
        NewsTile(b, Modifier.weight(1f).fillMaxHeight())
    }
}

// --- Tiles -------------------------------------------------------------------

private val LocalInk = compositionLocalOf { Color.White }

/** A colour tile that fades between [items], one every tile_seconds unless the caller keeps count with [turn]. */
@Composable
private fun <T> Tile(
    b: Board, paint: Paint, items: List<T>, phase: Int, empty: String, modifier: Modifier,
    turn: Int? = null, content: @Composable ColumnScope.(T) -> Unit,
) = Box(modifier.clip(RoundedCornerShape(22.dp)).background(Color(paint.bg))) {
    val ink = Color(paint.ink)
    val tick = turn ?: rememberTick(b.cfg.tileSeconds, phase, b.taps)
    CompositionLocalProvider(LocalInk provides ink) {
        Crossfade(items.getOrNull(if (items.isEmpty()) 0 else tick % items.size), animationSpec = tween(600), label = "tile") { item ->
            Column(Modifier.fillMaxSize().padding(horizontal = 18.dp, vertical = 14.dp), SpaceBetween) {
                if (item == null) Txt(empty, 18, color = ink.copy(alpha = 0.75f)) else content(item)
            }
        }
    }
}

@Composable
private fun Label(left: String, right: String? = null, rightColor: Color? = null) = Row(Modifier.fillMaxWidth(), spacedBy(8.dp)) {
    Txt(left, 16, Modifier.weight(1f), color = LocalInk.current, maxLines = 1)
    if (right != null) Txt(right, 16, color = rightColor ?: LocalInk.current, maxLines = 1)
}

@Composable
private fun Clock(b: Board, size: Int, dateSize: Int, modifier: Modifier) = Column(modifier.padding(start = 6.dp)) {
    Txt(clock(b.now, suffix = false), size, Modifier.weight(1f), color = Color.White, line = 1f, spacing = -0.055f, maxLines = 1, min = 40, wrap = false)
    val last = b.data.lastSuccess
    val stale = last != null && Duration.between(last, b.now.toInstant()).toMinutes() >= 10
    Txt(
        if (stale) "No connection since ${clock(last.atZone(b.now.zone))}" else skeleton(b.now, "EEEEMMMMd"),
        dateSize, weight = 500, color = Color(if (stale) 0xFFF2734E else 0xFFCFCCC5), maxLines = 1,
    )
}

@Composable
private fun ScoreTile(b: Board, modifier: Modifier, turn: Int? = null) {
    val games = b.data.live.ifEmpty { b.data.results(b.now.toInstant()) }
    Tile(b, GREEN, games, 0, if (b.data.games.isEmpty()) "Waiting for scores" else "No recent results", modifier, turn) { g ->
        if (g.live) Label(g.comp, "Live ${g.detail}", Color(0xFFB9F5D3))
        else Label(g.comp, dayName(g.date.atZone(b.now.zone), b.now))
        Column(verticalArrangement = spacedBy(4.dp)) {
            for (t in g.teams) {
                val ink = LocalInk.current.copy(alpha = if (!g.live && g.teams.any { it.winner } && !t.winner) 0.65f else 1f)
                Row(Modifier.fillMaxWidth().height(43.dp), spacedBy(12.dp), Alignment.CenterVertically) {
                    AsyncImage(t.logo, null, Modifier.size(36.dp))
                    Txt(t.name, 36, Modifier.weight(1f), weight = 700, color = ink, maxLines = 1, min = 20, wrap = false)
                    Txt(t.score ?: "", 36, weight = 700, color = ink, maxLines = 1)
                }
            }
        }
    }
}

@Composable
private fun NextTile(b: Board, size: Int, modifier: Modifier, turn: Int? = null) {
    val games = b.data.upcoming(b.now.toInstant()).take(6)
    Tile(b, ORANGE, games, 4, if (b.data.games.isEmpty()) "Waiting for fixtures" else "No games scheduled", modifier, turn) { g ->
        Label(g.comp)
        Txt(
            "${g.teams[0].name}\nv ${g.teams[1].name}", size, Modifier.weight(1f).padding(vertical = 6.dp), weight = 700,
            color = LocalInk.current, line = 1.08f, spacing = -0.02f, maxLines = 2, min = 16, wrap = false,
        )
        Txt(kickoff(g.date, b.now), 18, weight = 700, color = LocalInk.current, maxLines = 1, min = 13, wrap = false)
    }
}

@Composable
private fun WeatherTile(b: Board, modifier: Modifier, compact: Boolean = false) {
    // Each city takes two turns: now, then the next days.
    val pages = b.cfg.cities.filter { it.name in b.data.weather }.flatMap { listOf(it to false, it to true) }
    Tile(b, SKY, pages, 8, "Waiting for weather", modifier) { (city, forecast) ->
        val w = b.data.weather.getValue(city.name)
        val ink = LocalInk.current
        if (forecast) {
            Label(city.name)
            Row(Modifier.fillMaxWidth(), SpaceBetween) {
                for (d in w.days.drop(1).take(3)) Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Txt(skeleton(d.date.atStartOfDay(b.now.zone), "EEE"), 17, color = ink)
                    SkyIcon(sky(d.code), true, Modifier.size(38.dp))
                    if (compact) Txt("${deg(d.hi)}/${deg(d.lo)}", 17, weight = 700, color = ink)
                    else {
                        Txt(deg(d.hi), 22, weight = 700, color = ink, line = 1.1f)
                        Txt(deg(d.lo), 17, color = ink, line = 1.1f)
                    }
                }
            }
        } else {
            Row(Modifier.fillMaxWidth(), SpaceBetween) {
                Txt(deg(w.temp), if (compact) 50 else 62, color = ink, line = 1f, spacing = -0.04f, maxLines = 1)
                SkyIcon(sky(w.code), w.isDay, Modifier.size(if (compact) 46.dp else 54.dp))
            }
            Column {
                Label(city.name)
                val today = w.days.firstOrNull()
                Txt(if (today == null) sky(w.code).label else "${sky(w.code).label}${if (compact) ", " else "\n"}${deg(today.hi)}/${deg(today.lo)}", 17, color = ink, line = 1.25f)
            }
        }
    }
}

@Composable
private fun MarketsTile(b: Board, rows: Int, columns: Int, modifier: Modifier, title: Boolean = true) {
    val pages = b.data.movers().map { it.symbol }.chunked(rows * columns)
    Tile(b, PAPER, pages, 2, "Waiting for markets", modifier) { page ->
        val first = b.data.quotes[b.cfg.symbols.first()]
        if (title) Label(
            if (first?.open(b.now.toInstant()) != false || first.time == null) "Markets"
            else "${dayName(first.time.atZone(b.now.zone), b.now)}’s close"
        )
        Column(Modifier.weight(1f).padding(top = if (title) 8.dp else 0.dp)) {
            for (r in 0 until rows) Row(Modifier.weight(1f), spacedBy(24.dp), Alignment.CenterVertically) {
                for (c in 0 until columns) Box(Modifier.weight(1f)) {
                    page.getOrNull(r * columns + c)?.let { b.data.quotes[it] }?.let { Ticker(it) }
                }
            }
        }
    }
}

@Composable
private fun Ticker(q: Quote) = Row(Modifier.fillMaxWidth(), SpaceBetween, Alignment.CenterVertically) {
    val color = if (q.change!! < 0) DOWN else UP
    Column {
        Txt(q.symbol.removeSuffix("-USD"), 21, weight = 700, color = LocalInk.current, line = 1.1f, maxLines = 1)
        Txt(percent(q.change), 16, color = color, line = 1.15f, maxLines = 1)
    }
    Column(horizontalAlignment = Alignment.End) {
        Spark(q.spark, color, Modifier.size(62.dp, 24.dp))
        Txt(price(q.price), 15, color = LocalInk.current, line = 1.2f, maxLines = 1, align = TextAlign.End)
    }
}

private fun price(p: Double?) = p?.let { String.format(Locale.US, if (it >= 10_000) "%,.0f" else "%,.2f", it) } ?: ""

@Composable
private fun NewsTile(b: Board, modifier: Modifier) {
    // One headline per topic, then each topic's second, then its third.
    val items = (0..2).flatMap { i -> b.cfg.news.mapNotNull { n -> b.data.news[n.title]?.getOrNull(i)?.let { n.title to it } } }
    Tile(b, SLATE, items, 6, "Waiting for news", modifier) { (topic, h) ->
        Label(topic, listOfNotNull(h.source, ago(h.time, b.now)).joinToString(", "))
        Txt(h.title, 23, Modifier.weight(1f).padding(top = 6.dp), color = LocalInk.current, line = 1.18f, min = 15)
    }
}
