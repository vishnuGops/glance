package io.github.vishnugops.glance

import java.time.Instant

// The most a page may hold, so that text stays big.
const val ROWS = 5         // games or tickers
const val HEADLINES = 3    // topics
const val LIVE = 2         // live games

/** As few pages as [max] allows, filled evenly: 7 games are 4 + 3, not 5 + 2. */
fun <T> List<T>.paged(max: Int): List<List<T>> {
    val pages = (size + max - 1) / max
    var rest = this
    return List(pages) { i ->
        val n = (rest.size + pages - i - 1) / (pages - i)
        rest.take(n).also { rest = rest.drop(n) }
    }
}

enum class Kind { Breaking, Live, Clock, Weather, Forecast, Markets, Next, Results, News }

/** One full screen. [index] counts the pages of the same kind. */
data class Page(val kind: Kind, val index: Int = 0)

/** Fresh headlines from the topics marked `breaking` in the config, newest first. */
fun Data.breaking(cfg: Config, now: Instant): List<Headline> = cfg.news.filter { it.breaking }
    .flatMap { news[it.title].orEmpty() }
    .filter { h -> h.time != null && h.time > now.minusSeconds(cfg.breakingMinutes * 60L) && h.time <= now.plusSeconds(120) }
    .distinctBy { it.title.lowercase() }.sortedByDescending { it.time }.take(2)

/** One headline per topic. Each [round] shows the next one; a story that two topics share appears once. */
fun Data.headlines(cfg: Config, round: Int): Map<String, String> {
    val used = mutableSetOf<String>()
    return cfg.news.mapNotNull { topic ->
        val titles = news[topic.title].orEmpty().map { it.title }
        if (titles.isEmpty()) return@mapNotNull null
        val start = round % minOf(titles.size, 4)
        val pick = (titles.drop(start) + titles.take(start)).firstOrNull { it.lowercase() !in used } ?: titles[start]
        used += pick.lowercase()
        topic.title to pick
    }.toMap()
}

/** The loop, in order. Pages without data are left out; live games and breaking news come back every few pages. */
fun pages(cfg: Config, data: Data, now: Instant): List<Page> {
    fun of(kind: Kind, items: Int, perPage: Int) = List((items + perPage - 1) / perPage) { Page(kind, it) }
    val cities = cfg.cities.count { it.name in data.weather }
    val calm = listOf(Page(Kind.Clock)) +
        of(Kind.Weather, cities, 2) + of(Kind.Forecast, cities, 2) +
        of(Kind.Markets, data.movers().size, ROWS) +
        of(Kind.Next, data.upcoming(now).size, ROWS) +
        of(Kind.Results, data.results(now).size, ROWS) +
        of(Kind.News, cfg.news.count { !data.news[it.title].isNullOrEmpty() }, HEADLINES)
    val urgent = of(Kind.Breaking, data.breaking(cfg, now).size, 1) + of(Kind.Live, data.live.size, LIVE)
    return if (urgent.isEmpty()) calm else calm.chunked(3).flatMap { urgent + it }
}
