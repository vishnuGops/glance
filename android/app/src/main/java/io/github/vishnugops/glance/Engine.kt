package io.github.vishnugops.glance

import android.util.Log
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.time.Instant

/** Keeps [data] fresh while [run] is active. A failed fetch keeps the last good data and retries sooner. */
class Engine(private val cfg: Config, private val src: Sources) {
    private val state = MutableStateFlow(Data())
    val data: StateFlow<Data> = state

    private fun put(change: (Data) -> Data) = state.update { change(it).copy(lastSuccess = Instant.now()) }

    suspend fun run() = coroutineScope {
        fun every(name: String, seconds: () -> Long, fetch: () -> Unit) = launch {
            var failures = 0
            while (true) {
                failures = if (attempt(name, fetch)) 0 else failures + 1
                val wait = if (failures == 0) seconds() else minOf(seconds(), 15L * failures, 120L)
                delay(wait * 1000)
            }
        }
        for (c in cfg.cities) every("weather ${c.name}", { 900 }) {
            val w = src.weather(c)
            put { it.copy(weather = it.weather + (c.name to w)) }
        }
        for (n in cfg.news) every("news ${n.title}", { if (n.breaking) 150 else 600 }) {
            val items = src.news(n)
            put { it.copy(news = it.news + (n.title to items)) }
        }
        for (t in cfg.teams) every("team ${t.name}", { 900 }) {
            val games = src.games(t).map { refresh(t, it) }
            put { it.copy(games = it.games + (t.name to games)) }
        }
        fun closed() = state.value.quotes[cfg.symbols.first()]?.open(Instant.now()) == false
        if (cfg.symbols.isNotEmpty()) every("quotes", { if (closed()) 900 else 60 }) {
            var error: Exception? = null
            for (s in cfg.symbols) try {
                val q = src.quote(s)
                put { it.copy(quotes = it.quotes + (s to q)) }
            } catch (e: Exception) {
                error = e
            }
            error?.let { throw it }
        }
        launch {
            while (true) {
                delay(60_000)
                for (t in cfg.teams) {
                    val games = state.value.games[t.name] ?: continue
                    if (games.none { it.inWindow(Instant.now()) }) continue
                    val fresh = withContext(Dispatchers.IO) { games.map { refresh(t, it) } }
                    if (fresh != games) put { it.copy(games = it.games + (t.name to fresh)) }
                }
            }
        }
    }

    private fun refresh(t: TeamCfg, g: Game) =
        if (!g.inWindow(Instant.now())) g
        else try {
            src.live(t, g)
        } catch (e: Exception) {
            Log.w(TAG, "live ${g.title}: $e")
            // The schedule lags behind live games, so prefer what the last poll saw.
            state.value.games[t.name]?.firstOrNull { it.id == g.id } ?: g
        }

    private suspend fun attempt(name: String, fetch: () -> Unit) = try {
        withContext(Dispatchers.IO) { fetch() }
        true
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        Log.w(TAG, "$name: $e")
        false
    }

    private companion object {
        const val TAG = "Glance"
    }
}
