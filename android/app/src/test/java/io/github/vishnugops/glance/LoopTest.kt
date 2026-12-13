package io.github.vishnugops.glance

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.time.Instant

class LoopTest {
    private val now = Instant.parse("2026-12-12T20:00:00Z")
    private val cfg = Config.parse(File(System.getProperty("exampleConfig")!!).readText())
    private fun game(id: Int, state: String, hours: Long) =
        Game("$id", now.plusSeconds(hours * 3600), "", state, "", List(2) { Team("$it", "T$it", null, "1", false, it == 0) })

    private fun data(vararg games: Game) = Data(games = mapOf("a" to games.toList()))
    private fun kinds(d: Data) = pages(cfg, d, now).map { it.kind }

    @Test fun `without data there is only the clock`() = assertEquals(listOf(Page(Kind.Clock)), pages(cfg, Data(), now))

    @Test fun `five games fit a page, coming up shows every game of the next week`() {
        assertEquals(1, kinds(data(*Array(5) { game(it, "pre", 1L + it) })).count { it == Kind.Next })
        assertEquals(2, kinds(data(*Array(6) { game(it, "pre", 1L + it) })).count { it == Kind.Next })
        assertEquals(3, kinds(data(*Array(14) { game(it, "pre", 1L + it) })).count { it == Kind.Next })
        assertEquals(0, kinds(data(game(1, "pre", 8 * 24))).count { it == Kind.Next })
    }

    @Test fun `pages are filled evenly`() {
        fun sizes(n: Int, max: Int) = List(n) { it }.paged(max).also { assertEquals(List(n) { it }, it.flatten()) }.map { it.size }
        assertEquals(listOf(4, 3), sizes(7, ROWS))
        assertEquals(listOf(5), sizes(5, ROWS))
        assertEquals(listOf(5, 5, 4), sizes(14, ROWS))
        assertEquals(listOf(2, 2), sizes(4, HEADLINES))
        assertEquals(emptyList<Int>(), sizes(0, LIVE))
    }

    @Test fun `results go back two days`() =
        assertEquals(listOf("1"), data(game(1, "post", -47), game(2, "post", -49)).results(now).map { it.id })

    @Test fun `live games share a page in pairs and come back during the loop`() {
        val d = data(*Array(3) { game(it, "in", -1) }, *Array(10) { game(10 + it, "pre", 1L + it) }, game(30, "post", -5))
        val live = listOf(Page(Kind.Live, 0), Page(Kind.Live, 1))
        val loop = pages(cfg, d, now)
        assertEquals(live, loop.take(2))
        assertEquals(live, loop.subList(5, 7))
    }

    @Test fun `only fresh headlines from breaking topics count`() {
        fun h(title: String, minutes: Long) = Headline(title, "", now.minusSeconds(minutes * 60))
        val d = Data(news = mapOf("Top Stories" to listOf(h("old", 16), h("new", 14), h("newer", 3)), "Tech" to listOf(h("tech", 1))))
        assertEquals(listOf("newer", "new"), d.breaking(cfg, now).map { it.title })
        assertTrue(pages(cfg, d, now).first().kind == Kind.Breaking)
    }

    @Test fun `topics do not repeat each other's headline`() {
        fun h(t: String) = Headline(t, "", now)
        val d = Data(news = mapOf("Top Stories" to listOf(h("a"), h("b")), "Tech" to listOf(h("A"), h("c"))))
        assertEquals(mapOf("Top Stories" to "a", "Tech" to "c"), d.headlines(cfg, 0))
        assertEquals(mapOf("Top Stories" to "b", "Tech" to "c"), d.headlines(cfg, 1))
    }

    @Test fun `heartbeat message`() {
        assertEquals(42L, Presence.idleSeconds("glance idle=42"))
        assertNull(Presence.idleSeconds("glance idle=-1"))
        assertNull(Presence.idleSeconds("hello"))
    }
}
