package io.github.vishnugops.glance

import android.content.Context
import android.net.wifi.WifiManager
import android.os.SystemClock
import android.util.Log
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import java.net.SocketTimeoutException

/**
 * Hears the computer's heartbeat: a UDP broadcast "glance idle=SECONDS" every minute while it is in use
 * (pi/heartbeat/desk-heartbeat.ps1). No heartbeat means nobody is there, so sleep and shutdown count as away.
 */
class Presence(private val context: Context) {
    private val state = MutableStateFlow(SystemClock.elapsedRealtime())

    /** When somebody last used the computer, in elapsedRealtime. Starts as "now". */
    val lastUsed: StateFlow<Long> = state

    suspend fun run() = withContext(Dispatchers.IO) {
        // Without this lock, Wi-Fi may drop broadcasts to save power.
        val lock = context.getSystemService(WifiManager::class.java).createMulticastLock("glance").apply { setReferenceCounted(false) }
        lock.acquire()
        try {
            while (isActive) try {
                DatagramSocket(null).use { s ->
                    s.reuseAddress = true
                    s.soTimeout = 2000  // so a cancelled loop ends
                    s.bind(InetSocketAddress(PORT))
                    val packet = DatagramPacket(ByteArray(64), 64)
                    while (isActive) try {
                        packet.length = 64
                        s.receive(packet)
                        idleSeconds(String(packet.data, 0, packet.length))?.let { idle ->
                            Log.d("Glance", "heartbeat, idle $idle s")
                            val used = SystemClock.elapsedRealtime() - idle * 1000
                            if (used > state.value) state.value = used
                        }
                    } catch (_: SocketTimeoutException) {
                    }
                }
            } catch (e: java.io.IOException) {
                Log.w("Glance", "presence: $e")
                delay(10_000)
            }
        } finally {
            lock.release()
        }
    }

    companion object {
        const val PORT = 45823
        private val MESSAGE = Regex("glance idle=(\\d{1,7})\\s*")
        fun idleSeconds(message: String): Long? = MESSAGE.matchEntire(message)?.groupValues?.get(1)?.toLong()
    }
}
