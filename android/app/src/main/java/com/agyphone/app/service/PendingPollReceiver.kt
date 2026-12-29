package com.agyphone.app.service

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.util.Log
import com.agyphone.app.data.PrefsStore

class PendingPollReceiver : BroadcastReceiver() {
    companion object {
        private const val TAG = "PendingPollReceiver"
        const val ACTION_POLL_PENDING = "com.agyphone.app.ACTION_POLL_PENDING"
        private const val REQUEST_CODE = 9001

        fun scheduleNext(context: Context, delayMs: Long = 15 * 60_000L) {
            try {
                val am = context.getSystemService(Context.ALARM_SERVICE) as? AlarmManager ?: return
                val pi = buildPendingIntent(context)
                val triggerAt = SystemClock.elapsedRealtime() + delayMs
                am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, triggerAt, pi)
            } catch (e: Exception) {
                Log.w(TAG, "Failed to schedule pending poll alarm", e)
            }
        }

        fun cancel(context: Context) {
            try {
                val am = context.getSystemService(Context.ALARM_SERVICE) as? AlarmManager ?: return
                am.cancel(buildPendingIntent(context))
            } catch (e: Exception) {
                Log.w(TAG, "Failed to cancel pending poll alarm", e)
            }
        }

        private fun buildPendingIntent(context: Context): PendingIntent {
            val intent = Intent(context, PendingPollReceiver::class.java).apply {
                action = ACTION_POLL_PENDING
            }
            return PendingIntent.getBroadcast(
                context,
                REQUEST_CODE,
                intent,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
            )
        }
    }

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION_POLL_PENDING) return
        val settings = PrefsStore(context).load()
        if (!settings.isPaired) return
        try {
            BridgeConnectionService.pollPendingNow(context)
        } catch (_: Exception) {
            // Re-schedule if OS denied background FGS start
            scheduleNext(context, delayMs = 5 * 60_000L)
        }
    }
}
