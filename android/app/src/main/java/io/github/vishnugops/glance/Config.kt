package io.github.vishnugops.glance

import org.tomlj.Toml
import org.tomlj.TomlArray
import org.tomlj.TomlTable
import java.time.LocalTime
import java.time.ZoneId

data class City(val name: String, val lat: Double, val lon: Double, val tz: ZoneId, val unit: String)
data class TeamCfg(val name: String, val sport: String, val league: String, val id: String, val comp: String)
data class Feed(val name: String, val url: String)
data class NewsCfg(val title: String, val feeds: List<Feed>)
data class Night(val start: LocalTime, val end: LocalTime) {
    operator fun contains(t: LocalTime) = if (start <= end) t >= start && t < end else t >= start || t < end
}

data class Config(
    val clock24: Boolean,
    val tileSeconds: Int,
    val posterSeconds: Int,
    val mosaicSeconds: Int,
    val night: Night?,
    val symbols: List<String>,
    val cities: List<City>,
    val teams: List<TeamCfg>,
    val news: List<NewsCfg>,
) {
    /** The dashboard's own time zone: a phone without a SIM often has the wrong one. */
    val zone: ZoneId get() = cities.firstOrNull()?.tz ?: ZoneId.systemDefault()

    companion object {
        /** Throws an exception with a readable message when the file is wrong. */
        fun parse(text: String): Config {
            val t = Toml.parse(text)
            require(!t.hasErrors()) { t.errors().first().let { "${it.message} (${it.position()})" } }
            val display = t.getTable("display")
            fun seconds(key: String, default: Int, min: Int) =
                (display?.getLong(key)?.toInt() ?: default).coerceAtLeast(min)
            return Config(
                clock24 = display?.getString("clock") == "24h",
                tileSeconds = seconds("tile_seconds", 12, 3),
                posterSeconds = seconds("poster_seconds", 45, 5),
                mosaicSeconds = seconds("mosaic_seconds", 15, 0),
                night = t.getTable("night")?.let { Night(LocalTime.parse(it.str("start")), LocalTime.parse(it.str("end"))) },
                symbols = t.getArray("markets.symbols")?.let { a -> List(a.size()) { a.getString(it) } }.orEmpty(),
                cities = t.getArray("weather").tables().map {
                    City(it.str("name"), it.num("lat"), it.num("lon"), ZoneId.of(it.str("tz")), it.getString("unit") ?: "fahrenheit")
                },
                teams = t.getArray("teams").tables().map {
                    TeamCfg(it.str("name"), it.str("sport"), it.str("league"), it.str("id"), it.getString("comp") ?: "")
                },
                news = t.getArray("news").tables().map { n ->
                    NewsCfg(n.str("title"), n.getArray("feeds").tables().map { Feed(it.str("name"), it.str("url")) })
                },
            )
        }

        private fun TomlArray?.tables(): List<TomlTable> = this?.let { a -> List(a.size()) { a.getTable(it) } }.orEmpty()
        private fun TomlTable.str(key: String) = requireNotNull(getString(key)) { "missing \"$key\"" }
        private fun TomlTable.num(key: String) = requireNotNull((get(key) as? Number)?.toDouble()) { "missing \"$key\"" }
    }
}
