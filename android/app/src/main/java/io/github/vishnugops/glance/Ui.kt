package io.github.vishnugops.glance

import android.text.format.DateFormat
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.text.BasicText
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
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
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.LineHeightStyle
import androidx.compose.ui.layout.layout
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.delay
import java.time.Duration
import java.time.Instant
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

private val Sofia = family(R.font.sofia_sans_extra_condensed, 700, 800, 900)

/** Text in design units. With [min] set it shrinks from [size] until it fits its box. */
@Composable
fun Txt(
    text: String,
    size: Int,
    modifier: Modifier = Modifier,
    weight: Int = 900,
    color: Color = LocalInk.current,
    line: Float = 1f,
    maxLines: Int = Int.MAX_VALUE,
    min: Int? = null,
    align: TextAlign = TextAlign.Start,
    wrap: Boolean = maxLines > 1,
) = BasicText(
    text, if (maxLines == 1) modifier.lineBox(size * line) else modifier,
    style = TextStyle(
        color = color, fontSize = size.sp, fontWeight = FontWeight(weight), fontFamily = Sofia, textAlign = align,
        lineHeight = line.em, letterSpacing = (-0.01).em,
        lineHeightStyle = LineHeightStyle(LineHeightStyle.Alignment.Center, LineHeightStyle.Trim.None),
    ),
    overflow = if (min == null) TextOverflow.Ellipsis else TextOverflow.Clip,
    softWrap = wrap, maxLines = maxLines,
    autoSize = min?.let { TextAutoSize.StepBased(it.sp, size.sp, 1.sp) },
)

/** Gives a single line exactly [units] of height. An auto-sized line ignores its lineHeight and would take far more. */
private fun Modifier.lineBox(units: Float) = layout { measurable, constraints ->
    val p = measurable.measure(constraints.copy(minHeight = 0, maxHeight = Constraints.Infinity))
    val h = units.dp.roundToPx()
    layout(p.width, h) { p.place(0, (h - p.height) / 2) }
}

/** The largest size, up to [max], at which every one of [texts] fits [room] on one line. Keeps the names in a card equal. */
@Composable
fun fitSize(max: Int, room: Dp, vararg texts: String): Int {
    val measurer = rememberTextMeasurer()
    val density = LocalDensity.current
    return remember(max, room, density, texts.toList()) {
        val style = TextStyle(fontSize = max.sp, fontWeight = FontWeight(900), fontFamily = Sofia, letterSpacing = (-0.01).em)
        val widest = texts.maxOf { measurer.measure(it, style, softWrap = false, maxLines = 1, density = density).size.width }
        val px = with(density) { room.toPx() }
        if (widest <= px) max else (max * px / widest).toInt().coerceAtLeast(20)
    }
}

val LocalInk = compositionLocalOf { Color.White }

/** The time, updated on the minute. */
@Composable
fun rememberNow(zone: ZoneId): State<ZonedDateTime> = produceState(ZonedDateTime.now(zone)) {
    while (true) {
        delay(60_000 - System.currentTimeMillis() % 60_000 + 5)
        value = ZonedDateTime.now(zone)
    }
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
        0L -> "Today"
        1L -> "Tomorrow"
        -1L -> "Yesterday"
        in -6L..6L -> skeleton(t, "EEEE")
        else -> if (days > 300) skeleton(t, "yMMMd") else skeleton(t, "MMMd")
    }

/** "5 PM", "5:30 PM" or "17:00". */
@Composable
fun kickoff(t: ZonedDateTime) = if (!LocalClock24.current && t.minute == 0) DateTimeFormatter.ofPattern("h a", Locale.US).format(t) else clock(t)

fun ago(t: Instant?, now: ZonedDateTime): String? {
    val m = Duration.between(t ?: return null, now.toInstant()).toMinutes()
    return when {
        m < 2 -> "just now"
        m < 60 -> "$m min ago"
        m < 24 * 60 -> "${m / 60} h ago"
        else -> "${m / 1440} d ago"
    }
}

fun percent(x: Double) = String.format(Locale.US, "%s%.1f%%", if (x < 0) "−" else "+", abs(x))
fun price(p: Double?) = p?.let { String.format(Locale.US, if (it >= 10_000) "%,.0f" else "%,.2f", it) } ?: ""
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
                        Sky.Fog -> drawLine(Color(0xFFF4FAFD), Offset(16 * u, (70 + i * 11) * u), Offset(84 * u, (70 + i * 11) * u), 5 * u, StrokeCap.Round)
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
    val w = 4.dp.toPx()
    val path = Path()
    values.forEachIndexed { i, v ->
        val x = w + (size.width - 2 * w) * i / (values.size - 1)
        val y = size.height - w - ((v - lo) / range).toFloat() * (size.height - 2 * w)
        if (i == 0) path.moveTo(x, y) else path.lineTo(x, y)
    }
    drawPath(path, color, style = Stroke(w, cap = StrokeCap.Round, join = StrokeJoin.Round))
}
