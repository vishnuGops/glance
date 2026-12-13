package io.github.vishnugops.glance

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.Instant
import java.time.LocalTime

class ParseTest {
    private fun sample(name: String) = JSONObject(File(System.getProperty("samples"), name).readText())

    @Test fun `soccer schedule drops friendlies and puts the home team first`() {
        val games = Parse.schedule(sample("espn-soccer-schedule.json"), "")
        assertEquals(2, games.size)
        games.forEach {
            assertEquals("post", it.state)
            assertTrue(it.teams[0].home)
            assertNotNull(it.teams[0].score?.toIntOrNull())
            assertFalse("dark" in it.teams[0].logo!!)
            assertTrue("dark" in it.teams[0].logoDark!!)
            assertTrue(it.comp.isNotEmpty())
        }
    }

    @Test fun `nba schedule uses the configured competition and has no score before the game`() {
        val (played, next) = Parse.schedule(sample("espn-nba-schedule.json"), "NBA")
        assertEquals("NBA", played.comp)
        assertNotNull(played.teams[0].score)
        assertEquals("pre", next.state)
        assertNull(next.teams[0].score)
    }

    @Test fun `live summary updates score, clock and colours`() {
        val d = sample("espn-summary-live.json")
        val ids = d.getJSONObject("header").getJSONArray("competitions").getJSONObject(0).getJSONArray("competitors")
            .let { a -> List(a.length()) { a.getJSONObject(it).getString("id") } }
        val before = Game("1", Instant.EPOCH, "", "pre", "", ids.map { Team(it, it, null, null, false, false) })
        val g = Parse.live(d, before)
        assertTrue(g.live)
        assertEquals("58'", g.detail)
        assertEquals(listOf("1", "1"), g.teams.map { it.score })
        assertEquals(0x99c5ea, g.teams[0].color)
    }

    @Test fun `quote skips gaps in the sparkline`() {
        val q = Parse.quote("SPY", sample("yahoo-chart.json"))
        assertEquals(11, q.spark.size)
        assertEquals(0.254, q.change!!, 0.001)
        assertEquals(false, q.open(q.openEnd!!.plusSeconds(1)))
        assertEquals(true, q.open(q.openStart!!.plusSeconds(1)))
    }

    @Test fun `weather has five days`() = assertEquals(5, Parse.weather(sample("open-meteo.json")).days.size)

    @Test fun `rss and atom titles are cleaned and sorted newest first`() {
        val rss = """<?xml version="1.0"?><rss><channel><title>Feed</title>
            <item><title>Old &amp;amp; tired</title><pubDate>Fri, 11 Dec 2026 10:00:00 GMT</pubDate></item>
            <item><title><![CDATA[New &#8216;thing&#x2019;
              here]]></title><pubDate>Sat, 12 Dec 2026 06:00:00 EST</pubDate></item></channel></rss>"""
        val items = Parse.feed("A", rss.toByteArray())
        assertEquals(listOf("New ‘thing’ here", "Old & tired"), items.map { it.title })
        assertEquals(Instant.parse("2026-12-12T11:00:00Z"), items[0].time)
        val atom = """<feed xmlns="http://www.w3.org/2005/Atom"><title>F</title>
            <entry><title type="html">Hello</title><updated>2026-12-12T12:24:57-05:00</updated></entry></feed>"""
        assertEquals(Instant.parse("2026-12-12T17:24:57Z"), Parse.feed("B", atom.toByteArray()).single().time)
    }

    @Test fun `feeds take turns`() {
        fun h(t: String, s: Long) = Headline(t, "", Instant.ofEpochSecond(s))
        val mixed = Parse.mix(listOf(listOf(h("a1", 5), h("a2", 4)), listOf(h("b1", 9), h("A1", 1), h("b3", 0))))
        assertEquals(listOf("b1", "a1", "a2", "b3"), mixed.map { it.title })
    }

    @Test fun `example config parses and night wraps past midnight`() {
        val c = Config.parse(File(System.getProperty("exampleConfig")!!).readText())
        assertEquals(2, c.cities.size)
        assertEquals("2", c.teams[0].id)
        assertEquals(2, c.news[0].feeds.size)
        assertTrue(LocalTime.of(2, 0) in c.night!!)
        assertFalse(LocalTime.of(6, 30) in c.night)
        assertEquals(Away(10, 10, 30), c.away)
        assertEquals(listOf(true, false), c.news.map { it.breaking })
    }

    @Test fun `a config mistake is reported`() {
        assertThrows(IllegalArgumentException::class.java) { Config.parse("[[teams]]\nname = \"X\"") }
    }
}
