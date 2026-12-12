package io.github.vishnugops.glance

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement.SpaceBetween
import androidx.compose.foundation.layout.Arrangement.spacedBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.asPaddingValues
import androidx.compose.foundation.layout.calculateEndPadding
import androidx.compose.foundation.layout.calculateStartPadding
import androidx.compose.foundation.layout.displayCutout
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.dp
import java.time.ZonedDateTime
import kotlin.math.abs

/** One live game, readable from across the room, in the two teams' colours. */
@Composable
fun PosterScreen(data: Data, game: Game, now: ZonedDateTime, cfg: Config) {
    val (home, away) = game.teams
    val (homeBg, awayBg) = posterColors(home, away)
    val cut = WindowInsets.displayCutout.asPaddingValues()
    val left = cut.calculateStartPadding(LayoutDirection.Ltr)
    val right = cut.calculateEndPadding(LayoutDirection.Ltr)
    val time = clock(now, suffix = false)
    val temp = cfg.cities.firstOrNull()?.let { data.weather[it.name] }?.let { deg(it.temp) } ?: ""
    val other = data.live.firstOrNull { it.id != game.id }
    val next = data.upcoming(now.toInstant()).firstOrNull()
    val footer = when {
        other != null -> other.run { "${teams[0].name} ${teams[0].score}–${teams[1].score} ${teams[1].name}" to detail }
        next != null -> next.title to kickoff(next.date, now).substringBefore(", in")
        else -> "" to ""
    }

    BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black)) {
        if (maxHeight > maxWidth) {
            val top = maxOf(cut.calculateTopPadding(), 14.dp)
            val footerH = 124.dp
            val homeH = (maxHeight - footerH) * 0.54f
            Column(Modifier.fillMaxSize()) {
                Half(home, homeBg, Modifier.fillMaxWidth().height(homeH), PaddingValues(24.dp, 0.dp, 28.dp, 40.dp), 290)
                Half(away, awayBg, Modifier.fillMaxWidth().weight(1f), PaddingValues(24.dp, 0.dp, 28.dp, 32.dp), 290)
                Footer(footer, Modifier.fillMaxWidth().height(footerH).padding(horizontal = 24.dp))
            }
            Row(Modifier.fillMaxWidth().padding(start = 24.dp, end = 24.dp, top = top), SpaceBetween) {
                Head(time, homeBg)
                Head(temp, homeBg)
            }
            Minute(game.detail, 44, Modifier.offset(x = 24.dp, y = homeH - 28.dp))
        } else {
            val start: Dp = maxOf(left + 10.dp, 32.dp)
            val end: Dp = maxOf(right + 10.dp, 32.dp)
            Column(Modifier.fillMaxSize()) {
                Row(Modifier.weight(1f)) {
                    Half(home, homeBg, Modifier.weight(1f).fillMaxHeight(), PaddingValues(start, 0.dp, 40.dp, 32.dp), 300)
                    Half(away, awayBg, Modifier.weight(1f).fillMaxHeight(), PaddingValues(40.dp, 0.dp, end, 32.dp), 300, mirrored = true)
                }
                Footer(footer, Modifier.fillMaxWidth().height(72.dp).padding(start = start, end = end))
            }
            Row(Modifier.fillMaxWidth().padding(start = start, end = end, top = 16.dp), SpaceBetween) {
                Head(time, homeBg)
                Head(temp, awayBg)
            }
            Minute(game.detail, 42, Modifier.align(Alignment.TopCenter).padding(top = 18.dp))
        }
    }
}

@Composable
private fun Half(t: Team, bg: Color, modifier: Modifier, pad: PaddingValues, size: Int, mirrored: Boolean = false) =
    Row(modifier.background(bg).padding(pad), spacedBy(16.dp), Alignment.Bottom) {
        val score = t.score ?: "0"
        val digits = if (score.length <= 1) size else if (score.length == 2) size * 7 / 10 else size / 2
        val name: @Composable () -> Unit = {
            Txt(stack(t.name), 92, Modifier.weight(1f), weight = 800, color = inkOn(bg), family = Sofia, line = 0.9f, maxLines = 2, min = 30, wrap = false)
        }
        if (!mirrored) name()
        Txt(score, digits, weight = 900, color = inkOn(bg), family = Sofia, line = 0.8f, spacing = -0.02f, maxLines = 1, wrap = false)
        if (mirrored) name()
    }

@Composable
private fun Head(text: String, bg: Color) = Txt(text, 48, weight = 800, color = inkOn(bg), family = Sofia, line = 1f, maxLines = 1)

@Composable
private fun Minute(text: String, size: Int, modifier: Modifier) = Box(modifier.background(Color.White).padding(horizontal = 16.dp, vertical = 6.dp)) {
    Txt(text, size, weight = 900, color = Color(0xFF111111), family = Sofia, line = 1f, maxLines = 1)
}

@Composable
private fun Footer(text: Pair<String, String>, modifier: Modifier) = Row(modifier, spacedBy(16.dp), Alignment.CenterVertically) {
    Txt(text.first, 40, Modifier.weight(1f), weight = 800, color = Color.White, family = Sofia, line = 1f, maxLines = 1, min = 24, wrap = false)
    Txt(text.second, 36, weight = 600, color = Color.White, family = Sofia, line = 1f, maxLines = 1)
}

/** "Crystal Palace" on two lines; longer names break where the halves are most even. */
private fun stack(name: String): String {
    val breaks = name.indices.filter { name[it] == ' ' }
    val at = breaks.minByOrNull { abs(it - (name.length - it)) } ?: return name
    return name.replaceRange(at, at + 1, "\n")
}

private fun inkOn(bg: Color) = if (bg.luminance() > 0.35f) Color(0xFF0C1016) else Color.White

/** Each team's own colour, falling back to its second one when the two would look alike. */
internal fun posterColors(home: Team, away: Team): Pair<Color, Color> {
    fun options(t: Team, fallback: Int) = (listOfNotNull(t.color, t.alt).filter { !it.nearWhite() } + fallback)
    val h = options(home, 0x1B41C8).first()
    val a = options(away, 0x7A1838).let { o -> o.firstOrNull { distance(it, h) > 110 } ?: 0x222222 }
    return Color(0xFF000000 or h.toLong()) to Color(0xFF000000 or a.toLong())
}

private fun channels(c: Int) = listOf(c shr 16 and 255, c shr 8 and 255, c and 255)
private fun Int.nearWhite() = channels(this).min() > 225  // a white half would glare on an OLED
private fun distance(a: Int, b: Int) = channels(a).zip(channels(b)) { x, y -> abs(x - y) }.sum()
