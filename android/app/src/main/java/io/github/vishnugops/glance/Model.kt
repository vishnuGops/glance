package io.github.vishnugops.glance

import java.time.Duration
import java.time.Instant
import java.time.LocalDate
import kotlin.math.abs

data class Team(
    val id: String,
    val name: String,
    val logo: String?,
    val score: String?,
    val winner: Boolean,
    val home: Boolean,
    val color: Int? = null,  // 0xRRGGBB; only known once the game has been live
    val alt: Int? = null,
    val logoDark: String? = null,  // for black backgrounds
)

data class Game(
    val id: String,
    val date: Instant,
    val comp: String,
    val state: String,  // pre, in, post
    val detail: String,
    val teams: List<Team>,  // home first
) {
    val live get() = state == "in"
    val title get() = teams.joinToString(" v ") { it.name }

    /** Kick-off is near or the game is on: worth asking for a live score. */
    fun inWindow(now: Instant) = state != "post" &&
        now >= date.minus(Duration.ofMinutes(10)) && now <= date.plus(Duration.ofHours(4))
}

data class Day(val date: LocalDate, val code: Int, val hi: Double, val lo: Double)
data class Weather(val temp: Double, val feels: Double, val code: Int, val isDay: Boolean, val days: List<Day>)
data class Quote(
    val symbol: String,
    val price: Double?,
    val change: Double?,
    val spark: List<Double>,
    val time: Instant?,
    val openStart: Instant?,
    val openEnd: Instant?,
) {
    fun open(now: Instant): Boolean? = if (openStart == null || openEnd == null) null else now in openStart..openEnd
}

data class Headline(val title: String, val source: String, val time: Instant?)

/** Everything on screen. Keys are the names from the config. */
data class Data(
    val weather: Map<String, Weather> = emptyMap(),
    val quotes: Map<String, Quote> = emptyMap(),
    val games: Map<String, List<Game>> = emptyMap(),
    val news: Map<String, List<Headline>> = emptyMap(),
    val lastSuccess: Instant? = null,
) {
    private val all = games.values.flatten().distinctBy { it.id }  // two followed teams can meet

    val live = all.filter { it.live }.sortedBy { it.date }

    /** Games in the next week, soonest first. */
    fun upcoming(now: Instant) =
        all.filter { it.state == "pre" && it.date > now && it.date < now.plus(Duration.ofDays(7)) }.sortedBy { it.date }

    /** Everything that ended in the last two days, newest first. */
    fun results(now: Instant) =
        all.filter { it.state == "post" && it.date > now.minus(Duration.ofDays(2)) }.sortedByDescending { it.date }

    /** Biggest movers first. */
    fun movers() = quotes.values.filter { it.change != null }.sortedByDescending { abs(it.change!!) }
}
