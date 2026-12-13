package io.github.vishnugops.glance

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ActivityInfo
import android.os.BatteryManager
import android.os.Bundle
import android.os.Process
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.Crossfade
import androidx.compose.animation.core.snap
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.PointerInputChange
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.core.view.WindowCompat
import androidx.core.view.WindowInsetsCompat
import androidx.core.view.WindowInsetsControllerCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import java.io.File
import java.time.Duration
import java.time.ZonedDateTime

class GlanceApp : Application() {
    /** The owner's config.toml if deploy.sh has pushed one, otherwise the bundled example. */
    val config: Result<Config> by lazy {
        runCatching {
            val own = getExternalFilesDir(null)?.let { File(it, "config.toml") }
            Config.parse(if (own?.exists() == true) own.readText() else assets.open("config.example.toml").reader().use { it.readText() })
        }
    }
    val presence by lazy { Presence(this) }
    val engine: Engine? by lazy {
        config.getOrNull()?.let { Engine(it, Sources(OkHttpClient.Builder().callTimeout(Duration.ofSeconds(25)).build())) }
    }
}

class MainActivity : ComponentActivity() {
    private var pinned by mutableStateOf<Pin?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        pin(intent)

        val app = application as GlanceApp
        val config = app.config.getOrNull()
        val engine = app.engine
        if (config != null && engine != null) {
            lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { engine.run() } }
            if (config.away != null) lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { app.presence.run() } }
        }
        setContent {
            Scaled {
                if (config == null || engine == null) {
                    Txt("config.toml has a mistake:\n${app.config.exceptionOrNull()?.message}", 40, weight = 700, color = Color.White, modifier = Modifier.padding(56.dp))
                } else {
                    val data by engine.data.collectAsStateWithLifecycle()
                    val lastUsed by app.presence.lastUsed.collectAsStateWithLifecycle()
                    CompositionLocalProvider(LocalClock24 provides config.clock24) {
                        Glance(config, data, lastUsed, pinned, ::setLook) { Kiosk.openSettings(this) }
                    }
                }
            }
        }
    }

    override fun onStart() {
        super.onStart()
        registerReceiver(power, IntentFilter(Intent.ACTION_BATTERY_CHANGED))  // sticky: fires right away
    }

    override fun onStop() {
        super.onStop()
        unregisterReceiver(power)
    }

    override fun onResume() {
        super.onResume()
        Kiosk.enter(this)
    }

    /** Always on while charging. On battery the normal screen timeout applies, so a power cut doesn't drain it. */
    private val power = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            if (intent.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) != 0) window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            else window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    private fun pin(intent: Intent) {
        pinned = Pin.from(intent)
        requestedOrientation = when {
            !intent.hasExtra("portrait") -> ActivityInfo.SCREEN_ORIENTATION_FULL_SENSOR
            intent.getBooleanExtra("portrait", false) -> ActivityInfo.SCREEN_ORIENTATION_PORTRAIT
            else -> ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // deploy.sh asks for this to load a new config.toml: Android won't force-stop a device owner.
        if (intent.getBooleanExtra("reload", false)) Process.killProcess(Process.myPid())
        pin(intent)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) WindowInsetsControllerCompat(window, window.decorView).run {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
    }

    private fun setLook(look: Look) {
        window.attributes = window.attributes.apply {
            screenBrightness = when (look) {
                Look.Day -> WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
                Look.Saver -> 0.1f
                Look.Night -> 0.01f
            }
            preferredRefreshRate = 60f  // nothing here needs 90 Hz
        }
    }
}

enum class Look { Day, Saver, Night }

/**
 * One screen held still, for checking the design: `am start ... --es show KIND [--ei page N] [--ez saver true] [--ez portrait true|false]`,
 * where KIND is night or a [Kind]. Live and Breaking borrow a recent result or headline when there is nothing real to show.
 */
data class Pin(val show: String, val index: Int, val saver: Boolean) {
    val kind = Kind.entries.firstOrNull { it.name.equals(show, ignoreCase = true) }

    fun sample(data: Data, now: ZonedDateTime) = when {
        kind == Kind.Live && data.live.isEmpty() -> data.results(now.toInstant()).take(if (index == 0) 2 else 1)
            .let { g -> data.copy(games = mapOf("" to g.map { it.copy(state = "in", detail = "58'") })) }
        kind == Kind.Breaking -> data.copy(news = data.news.mapValues { (_, n) -> n.map { it.copy(time = now.toInstant().minusSeconds(240)) } })
        else -> data
    }

    companion object {
        fun from(i: Intent) = i.getStringExtra("show")?.let { Pin(it, i.getIntExtra("page", 0), i.getBooleanExtra("saver", false)) }
    }
}

private const val HOLD_MS = 5000L

/** The design is drawn for a screen 412 units wide (short side) and scales to any phone and font setting. */
@Composable
private fun Scaled(content: @Composable () -> Unit) {
    val size = LocalWindowInfo.current.containerSize
    val density = Density(minOf(size.width, size.height).coerceAtLeast(1) / 412f, 1f)
    CompositionLocalProvider(LocalDensity provides density) {
        Box(Modifier.fillMaxSize().background(Color.Black), Alignment.Center) { content() }
    }
}

@Composable
private fun Glance(cfg: Config, data: Data, lastUsed: Long, pinned: Pin?, onLook: (Look) -> Unit, onHold: () -> Unit) {
    val now by rememberNow(cfg.zone)
    var awakeUntil by remember { mutableStateOf<ZonedDateTime?>(null) }
    var taps by remember { mutableIntStateOf(0) }
    var position by remember { mutableIntStateOf(0) }
    var round by remember { mutableIntStateOf(0) }

    val awake = awakeUntil?.isAfter(now) == true
    // now ticks every minute, which is often enough to notice that the heartbeat stopped.
    val away = remember(now, lastUsed) { cfg.away != null && SystemClock.elapsedRealtime() - lastUsed >= cfg.away.minutes * 60_000L }
    val look = when {
        pinned != null -> if (pinned.show == "night") Look.Night else if (pinned.saver) Look.Saver else Look.Day
        awake -> Look.Day
        cfg.night?.contains(now.toLocalTime()) == true -> Look.Night
        away -> Look.Saver
        else -> Look.Day
    }
    LaunchedEffect(look) { onLook(look) }

    val loop = remember(data, now) { pages(cfg, data, now.toInstant()) }
    var page by remember { mutableStateOf(loop[0]) }
    val next by rememberUpdatedState {
        if (position + 1 >= loop.size) round++
        position = (position + 1) % loop.size
        page = loop[position]
    }
    // A page whose data has gone (a game ended) gives way at once.
    LaunchedEffect(loop) { if (page !in loop) next() }
    // A new breaking headline cuts in.
    val breaking = remember(data, now) { data.breaking(cfg, now.toInstant()).firstOrNull()?.title }
    LaunchedEffect(breaking) {
        if (breaking != null) {
            page = Page(Kind.Breaking)
            position = loop.indexOf(page).coerceAtLeast(0)
        }
    }
    LaunchedEffect(look, taps, breaking) {
        val seconds = if (look == Look.Saver) cfg.away?.pageSeconds ?: 30 else cfg.pageSeconds
        while (look != Look.Night) {
            delay(seconds * 1000L)
            next()
        }
    }

    val tap by rememberUpdatedState {
        when (look) {
            Look.Night -> awakeUntil = now.plusMinutes(5)
            Look.Saver -> awakeUntil = now.plusMinutes(cfg.away?.wakeMinutes?.toLong() ?: 10)
            Look.Day -> {
                next()
                taps++  // restarts the timer
            }
        }
    }
    Box(
        Modifier.fillMaxSize().pointerInput(Unit) {
            awaitEachGesture {
                awaitFirstDown()
                val released = withTimeoutOrNull(HOLD_MS) { waitForUpOrCancellation() ?: Unit }
                if (released == null) onHold() else if (released is PointerInputChange) tap()
            }
        }
    ) {
        val shown = pinned?.kind?.let { Page(it, if (it == Kind.Live) 0 else pinned.index) } ?: page
        val content = if (pinned == null) data else remember(data, pinned, now) { pinned.sample(data, now) }
        // The screensaver cuts from page to page: no animation frames.
        Crossfade(shown to look, animationSpec = if (look == Look.Day) tween(500) else snap(), label = "page") { (p, l) ->
            if (l == Look.Night) NightScreen(cfg, data, now) else PageScreen(p, cfg, content, now, round, saver = l == Look.Saver)
        }
    }
}
