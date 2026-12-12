package io.github.vishnugops.glance

import androidx.compose.foundation.background
import androidx.compose.ui.Alignment
import androidx.compose.foundation.layout.Arrangement.spacedBy
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import java.time.ZonedDateTime

private val EMBER = Color(0xFFB85F47)

/** A dim red clock. It wanders further than the daytime screens because it stays up for hours. */
@Composable
fun NightScreen(cfg: Config, data: Data, now: ZonedDateTime) = BoxWithConstraints(Modifier.fillMaxSize().background(Color.Black)) {
    val portrait = maxHeight > maxWidth
    val step = now.toEpochSecond() / 60
    Box(Modifier.offset(x = (step * 7 % 25).toInt().dp, y = (step * 11 % 41 - 20).toInt().dp)) {
        Column(Modifier.fillMaxSize().padding(start = 48.dp, end = 32.dp), spacedBy(10.dp, Alignment.CenterVertically)) {
            val time = clock(now, suffix = false)
            Txt(
                time, (if (portrait) 150 else 240) * (if (time.length > 4) 5 else 6) / 6, weight = 400, color = EMBER,
                family = Schibsted, line = 1f, spacing = -0.06f, maxLines = 1, wrap = false,
            )
            val temp = cfg.cities.firstOrNull()?.let { data.weather[it.name] }?.let { ", ${deg(it.temp)}" } ?: ""
            Txt(skeleton(now, "EEEE") + temp, 26, weight = 500, color = EMBER, family = Schibsted)
            data.upcoming(now.toInstant()).firstOrNull()?.let {
                Txt("${it.title}, ${clock(it.date.atZone(now.zone))}", 22, weight = 500, color = EMBER, family = Schibsted, maxLines = 2)
            }
        }
    }
}
