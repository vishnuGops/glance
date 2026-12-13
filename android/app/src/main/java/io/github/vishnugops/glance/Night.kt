package io.github.vishnugops.glance

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement.spacedBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.unit.dp
import java.time.ZonedDateTime
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

private val EMBER = Color(0xFFB85F47)  // the screen itself is dimmed on top of this

/** A dim red clock face. It wanders further than the daytime screens because it stays up for hours. */
@Composable
fun NightScreen(cfg: Config, data: Data, now: ZonedDateTime) = BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black), Alignment.Center) {
    val portrait = maxHeight > maxWidth
    val step = now.toEpochSecond() / 60
    Box(Modifier.offset(x = (step * 7 % 25 - 12).toInt().dp, y = (step * 11 % (if (portrait) 61 else 25) - 12).toInt().dp)) {
        val words: @Composable () -> Unit = {
            Column(verticalArrangement = spacedBy(8.dp)) {
                Txt(clock(now, suffix = false), if (portrait) 150 else 130, weight = 700, color = EMBER, line = 0.9f, maxLines = 1)
                val temp = cfg.cities.firstOrNull()?.let { data.weather[it.name] }?.let { ", ${deg(it.temp)}" } ?: ""
                Txt(skeleton(now, "EEEE") + temp, 60, weight = 700, color = EMBER, maxLines = 1)
            }
        }
        if (portrait) Column(Modifier.padding(horizontal = 24.dp), spacedBy(70.dp)) { Face(now, Modifier.size(350.dp)); words() }
        else Row(horizontalArrangement = spacedBy(70.dp), verticalAlignment = Alignment.CenterVertically) { Face(now, Modifier.size(356.dp)); words() }
    }
}

@Composable
private fun Face(now: ZonedDateTime, modifier: Modifier) = Canvas(modifier) {
    val r = size.minDimension / 2
    fun line(degrees: Float, from: Float, to: Float, width: Float) {
        val a = degrees * PI.toFloat() / 180
        val way = Offset(sin(a), -cos(a))
        drawLine(EMBER, center + way * (from * r), center + way * (to * r), width * r, StrokeCap.Round)
    }
    for (i in 0 until 12) if (i % 3 == 0) line(i * 30f, 0.84f, 0.97f, 0.055f) else line(i * 30f, 0.92f, 0.97f, 0.035f)
    line((now.hour % 12 + now.minute / 60f) * 30, 0f, 0.54f, 0.085f)
    line(now.minute * 6f, 0f, 0.8f, 0.055f)
}
