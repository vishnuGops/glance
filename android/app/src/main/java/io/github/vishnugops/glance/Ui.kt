package io.github.vishnugops.glance

import android.text.format.DateFormat
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.BlendMode
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.CompositingStrategy
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.time.Duration
import java.time.Instant
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.time.temporal.ChronoUnit
import java.util.Locale
import kotlin.math.abs
import kotlin.math.roundToInt

@OptIn(ExperimentalTextApi::class)
private fun family(res: Int, vararg weights: Int) = FontFamily(weights.map {
    Font(res, FontWeight(it), variationSettings = FontVariation.Settings(FontVariation.weight(it)))
})

val Onest = family(R.font.onest, 500, 600, 700)
val Sofia = family(R.font.sofia_sans_extra_condensed, 600, 800, 900)
val Schibsted = family(R.font.schibsted_grotesk, 400, 500)

/** Text in design units. With [min] set it shrinks from [size] until it fits its box. */
@Composable
fun Txt(
    text: String,
    size: Int,
    modifier: Modifier = Modifier,
    weight: Int = 600,
    color: Color = Color.Unspecified,
    family: FontFamily = Onest,
    line: Float = 1.2f,
    spacing: Float = 0f,
    maxLines: Int = Int.MAX_VALUE,
    min: Int? = null,
    align: TextAlign = TextAlign.Start,
    wrap: Boolean = true,
) = BasicText(
    text, modifier,
    style = TextStyle(
        color = color, fontSize = size.sp, fontWeight = FontWeight(weight), fontFamily = family,
        lineHeight = line.em, letterSpacing = spacing.em, fontFeatureSettings = if (family == Schibsted) null else "tnum"  /* its colon gets digit-wide */, textAlign = align,
    ),
    overflow = if (min == null) TextOverflow.Ellipsis else TextOverflow.Clip,
    softWrap = wrap, maxLines = maxLines,
    autoSize = min?.let { TextAutoSize.StepBased(it.sp, size.sp, 1.sp) },
)

/** The time, updated on the minute. */
@Composable
fun rememberNow(zone: ZoneId): State<ZonedDateTime> = produceState(ZonedDateTime.now(zone)) {
    while (true) {
        delay(60_000 - System.currentTimeMillis() % 60_000 + 5)
        value = ZonedDateTime.now(zone)
    }
}

/** Counts up every [seconds], starting [phase] seconds late so tiles don't all change at once. */
@Composable
fun rememberTick(seconds: Int, phase: Int, taps: Int): Int {
    var n by remember { mutableIntStateOf(0) }
    LaunchedEffect(seconds) {
        delay(phase * 1000L)
        while (true) {
            delay(seconds * 1000L)
            n++
        }
    }
    return n + taps
}

/** OLED care: drift everything by a few pixels, a new spot every two minutes. */
fun Modifier.drift(now: ZonedDateTime): Modifier {
    val step = now.toEpochSecond() / 120
    return offset((abs(step % 8 - 4) - 2).toInt().dp, (abs(step % 12 - 6) - 3).toInt().dp)
}

val LocalClock24 = staticCompositionLocalOf { false }

// --- Words -------------------------------------------------------------------

@Composable
fun clock(t: ZonedDateTime, suffix: Boolean = true): String {
    val pattern = if (LocalClock24.current) "HH:mm" else if (suffix) "h:mm a" else "h:mm"
    return DateTimeFormatter.ofPattern(pattern, Locale.US).format(t)
}

fun skeleton(t: ZonedDateTime, skeleton: String): String =
    DateTimeFormatter.ofPattern(DateFormat.getBestDateTimePattern(Locale.getDefault(), skeleton)).format(t)

fun dayName(t: ZonedDateTime, now: ZonedDateTime): String =
    when (val days = ChronoUnit.DAYS.between(now.toLocalDate(), t.toLocalDate())) {
        0L -> if (t > now && t.toLocalTime() >= LocalTime.of(17, 0)) "Tonight" else "Today"
        1L -> "Tomorrow"
        -1L -> "Yesterday"
        in -6L..6L -> skeleton(t, "EEEE")
        else -> if (days > 300) skeleton(t, "yMMMd") else skeleton(t, "MMMd")
    }

/** "7:30 PM, in 6 h" today, "Tomorrow 7:30 PM" later on. */
@Composable
fun kickoff(at: Instant, now: ZonedDateTime): String {
    val t = at.atZone(now.zone)
    if (t.toLocalDate() != now.toLocalDate()) return "${dayName(t, now)} ${clock(t)}"
    val m = Duration.between(now, t).toMinutes()
    return "${clock(t)}, in ${if (m < 60) "$m min" else "${(m / 60.0).roundToInt()} h"}"
}

fun ago(t: Instant?, now: ZonedDateTime): String? {
    val m = Duration.between(t ?: return null, now.toInstant()).toMinutes()
    return when {
        m < 2 -> "just now"
        m < 60 -> "$m min ago"
        m < 24 * 60 -> "${m / 60} h ago"
        else -> "${m / 1440} d ago"
    }
}

fun percent(x: Double) = String.format(Locale.US, "%s%.2f%%", if (x < 0) "−" else "+", abs(x))
fun deg(x: Double) = "${x.roundToInt()}°"

enum class Sky(val label: String) {
    Clear("Clear"), Partly("Partly cloudy"), Cloudy("Cloudy"), Fog("Fog"), Rain("Rain"), Snow("Snow"), Storm("Storms")
}

/** WMO weather code, as Open-Meteo reports it. */
fun sky(code: Int) = when (code) {
    0 -> Sky.Clear
    1, 2 -> Sky.Partly
    3 -> Sky.Cloudy
    45, 48 -> Sky.Fog
    in 71..77, 85, 86 -> Sky.Snow
    in 95..99 -> Sky.Storm
    else -> Sky.Rain
}

// --- Pictures ----------------------------------------------------------------

@Composable
fun SkyIcon(sky: Sky, isDay: Boolean, modifier: Modifier = Modifier) =
    Canvas(modifier.graphicsLayer(compositingStrategy = CompositingStrategy.Offscreen)) {
        val u = minOf(size.width, size.height) / 100f
        val body = if (isDay) Color(0xFFFFD23C) else Color(0xFFF4F0DC)
        fun celestial(x: Float, y: Float, r: Float) {
            drawCircle(body, r * u, Offset(x * u, y * u))
            if (!isDay) drawCircle(Color.Black, r * 0.8f * u, Offset((x + r * 0.5f) * u, (y - r * 0.3f) * u), blendMode = BlendMode.Clear)
        }
        when (sky) {
            Sky.Clear -> celestial(50f, 50f, 34f)
            Sky.Partly -> {
                celestial(66f, 34f, 22f)
                cloud(u, 0f, Color(0xFFF4FAFD))
            }
            else -> {
                cloud(u, -12f, if (sky == Sky.Cloudy || sky == Sky.Fog) Color(0xFFF4FAFD) else Color(0xFFDCE6EC))
                val ink = Color(0xFF14405A)
                for (i in 0..2) {
                    val x = (28f + i * 20f) * u
                    when (sky) {
                        Sky.Rain -> drawLine(ink, Offset(x, 74 * u), Offset(x - 6 * u, 92 * u), 6 * u, StrokeCap.Round)
                        Sky.Snow -> drawCircle(Color.White, 5 * u, Offset(x, (if (i == 1) 90 else 80) * u))
                        Sky.Fog -> drawLine(ink, Offset(16 * u, (70 + i * 11) * u), Offset(84 * u, (70 + i * 11) * u), 5 * u, StrokeCap.Round)
                        Sky.Storm -> if (i == 1) drawPath(
                            Path().apply {
                                moveTo(54 * u, 60 * u); lineTo(38 * u, 82 * u); lineTo(49 * u, 82 * u)
                                lineTo(43 * u, 100 * u); lineTo(63 * u, 75 * u); lineTo(52 * u, 75 * u); close()
                            }, Color(0xFFFFB400)
                        )
                        else -> Unit
                    }
                }
            }
        }
    }

private fun DrawScope.cloud(u: Float, dy: Float, color: Color) {
    drawCircle(color, 17 * u, Offset(25 * u, (63 + dy) * u))
    drawCircle(color, 24 * u, Offset(46 * u, (52 + dy) * u))
    drawCircle(color, 18 * u, Offset(70 * u, (62 + dy) * u))
    drawRect(color, Offset(25 * u, (58 + dy) * u), Size(45 * u, 22 * u))
}

@Composable
fun Spark(values: List<Double>, color: Color, modifier: Modifier = Modifier) = Canvas(modifier) {
    if (values.size < 2) return@Canvas
    val lo = values.min()
    val range = (values.max() - lo).takeIf { it > 0 } ?: 1.0
    val w = 2.4.dp.toPx()
    val path = Path()
    values.forEachIndexed { i, v ->
        val x = w + (size.width - 2 * w) * i / (values.size - 1)
        val y = size.height - w - ((v - lo) / range).toFloat() * (size.height - 2 * w)
        if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
    }
    drawPath(path, color, style = Stroke(w, cap = StrokeCap.Round, join = StrokeJoin.Round))
}
