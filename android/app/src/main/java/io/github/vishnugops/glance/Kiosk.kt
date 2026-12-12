package io.github.vishnugops.glance

import android.app.Activity
import android.app.admin.DeviceAdminReceiver
import android.app.admin.DevicePolicyManager
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager
import android.provider.Settings
import android.util.Log

/**
 * Kiosk mode: with Glance as the phone's device owner, it is the home screen, starts after every boot, hides the
 * system bars and the lock screen, and can't be left by accident. `./deploy.sh --kiosk on|off` switches it.
 * Holding the screen for five seconds opens Settings, so there is a way out without a computer.
 */
object Kiosk {
    private fun dpm(c: Context) = c.getSystemService(DevicePolicyManager::class.java)
    private fun admin(c: Context) = ComponentName(c, AdminReceiver::class.java)
    private fun isOwner(c: Context) = dpm(c).isDeviceOwnerApp(c.packageName)

    /** Applies the policies and locks the phone to Glance. Does nothing unless Glance is the device owner. */
    fun enter(a: Activity) {
        if (!isOwner(a)) return
        val dpm = dpm(a)
        val admin = admin(a)
        // System UI shows the "Allow USB debugging?" prompt, which kiosk mode would otherwise block.
        dpm.setLockTaskPackages(admin, arrayOf(a.packageName, "com.android.systemui"))
        dpm.setLockTaskFeatures(admin, DevicePolicyManager.LOCK_TASK_FEATURE_GLOBAL_ACTIONS)  // keep the power menu
        val home = IntentFilter(Intent.ACTION_MAIN).apply {
            addCategory(Intent.CATEGORY_HOME)
            addCategory(Intent.CATEGORY_DEFAULT)
        }
        dpm.addPersistentPreferredActivity(admin, home, ComponentName(a, MainActivity::class.java))
        dpm.setKeyguardDisabled(admin, true)
        dpm.setGlobalSetting(admin, Settings.Global.STAY_ON_WHILE_PLUGGED_IN, ANY_CHARGER.toString())
        // Some phones turn USB debugging off at boot, which would cut off deploy.sh.
        dpm.setGlobalSetting(admin, Settings.Global.ADB_ENABLED, "1")
        a.startLockTask()
    }

    /** Opens Settings. Coming back to Glance locks the phone again. */
    fun openSettings(a: Activity) {
        if (isOwner(a)) a.stopLockTask()
        a.startActivity(Intent(Settings.ACTION_SETTINGS).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** Undoes everything [enter] did and gives up device ownership. */
    fun leave(c: Context) {
        if (!isOwner(c)) return
        val dpm = dpm(c)
        val admin = admin(c)
        dpm.setLockTaskPackages(admin, emptyArray())  // also ends lock task mode
        dpm.clearPackagePersistentPreferredActivities(admin, c.packageName)
        dpm.setKeyguardDisabled(admin, false)
        dpm.setGlobalSetting(admin, Settings.Global.STAY_ON_WHILE_PLUGGED_IN, "0")
        @Suppress("DEPRECATION")  // the only way to step down without a factory reset
        dpm.clearDeviceOwnerApp(c.packageName)
        Log.i("Glance", "kiosk off")
    }

    private const val ANY_CHARGER =
        BatteryManager.BATTERY_PLUGGED_AC or BatteryManager.BATTERY_PLUGGED_USB or BatteryManager.BATTERY_PLUGGED_WIRELESS
}

class AdminReceiver : DeviceAdminReceiver()

/** Only adb can send this: the manifest requires the DUMP permission, which apps can't hold. */
class KioskOffReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) = Kiosk.leave(context)
}
