package io.github.vishnugops.glance

import android.app.Application
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.Crossfade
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
    val engine: Engine? by lazy {
        config.getOrNull()?.let { Engine(it, Sources(OkHttpClient.Builder().callTimeout(Duration.ofSeconds(25)).build())) }
    }
}

class MainActivity : ComponentActivity() {
    /** `am start ... --es show night|poster|mosaic|quiet` pins one screen, for checking the design. */
    private var pinned by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        WindowCompat.setDecorFitsSystemWindows(window, false)
        pinned = intent.getStringExtra("show")

        val app = application as GlanceApp
        val config = app.config.getOrNull()
        val engine = app.engine
        if (config != null && engine != null) {
            lifecycleScope.launch { repeatOnLifecycle(Lifecycle.State.STARTED) { engine.run() } }
        }
        setContent {
            Scaled {
                if (config == null || engine == null) {
                    Txt("config.toml has a mistake:\n${app.config.exceptionOrNull()?.message}", 22, color = Color.White, modifier = Modifier.padding(56.dp))
                } else {
                    val data by engine.data.collectAsStateWithLifecycle()
                    CompositionLocalProvider(LocalClock24 provides config.clock24) {
                        Glance(config, data, pinned, ::setNightBrightness) { Kiosk.openSettings(this) }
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

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        pinned = intent.getStringExtra("show")
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (hasFocus) WindowInsetsControllerCompat(window, window.decorView).run {
            systemBarsBehavior = WindowInsetsControllerCompat.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE
            hide(WindowInsetsCompat.Type.systemBars())
        }
    }

    private fun setNightBrightness(night: Boolean) {
        window.attributes = window.attributes.apply {
            screenBrightness = if (night) 0.01f else WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE
        }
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
private fun Glance(cfg: Config, data: Data, pinned: String?, onNight: (Boolean) -> Unit, onHold: () -> Unit) {
    val now by rememberNow(cfg.zone)
    var taps by remember { mutableIntStateOf(0) }
    var awakeUntil by remember { mutableStateOf<ZonedDateTime?>(null) }
    var poster by remember { mutableStateOf(true) }
    var turn by remember { mutableIntStateOf(0) }

    val hasLive = data.live.isNotEmpty()
    LaunchedEffect(hasLive, taps) {  // a tap flips between score and mosaic and restarts the timer
        while (hasLive) {
            delay((if (poster) cfg.posterSeconds else cfg.mosaicSeconds) * 1000L)
            if (poster) turn++  // next live game
            poster = !poster || cfg.mosaicSeconds == 0
        }
    }

    val asleep = cfg.night?.contains(now.toLocalTime()) == true && awakeUntil?.isAfter(now) != true
    val screen = when {
        pinned != null -> pinned
        asleep -> "night"
        hasLive && poster -> "poster"
        else -> "mosaic"
    }
    val tap by rememberUpdatedState {
        if (asleep) awakeUntil = now.plusMinutes(5)
        else {
            taps++
            if (hasLive) poster = !poster
        }
    }
    LaunchedEffect(screen == "night") { onNight(screen == "night") }

    Box(
        Modifier.fillMaxSize().pointerInput(Unit) {
            awaitEachGesture {
                awaitFirstDown()
                val released = withTimeoutOrNull(HOLD_MS) { waitForUpOrCancellation() ?: Unit }
                if (released == null) onHold() else if (released is PointerInputChange) tap()
            }
        }
    ) {
        Crossfade(screen, animationSpec = tween(700), label = "screen") {
            when {
                it == "night" -> NightScreen(cfg, data, now)
                it == "poster" && hasLive -> PosterScreen(data, data.live[turn % data.live.size], now, cfg)
                it == "quiet" -> MosaicScreen(cfg, data.copy(games = data.games.mapValues { (_, g) -> g.filter { !it.live } }), now, taps)
                else -> MosaicScreen(cfg, data, now, taps)
            }
        }
    }
}
