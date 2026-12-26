package com.agyphone.app.service

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.agyphone.app.data.PrefsStore

class BootCompletedReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val action = intent.action ?: return
        if (action == Intent.ACTION_BOOT_COMPLETED ||
            action == Intent.ACTION_MY_PACKAGE_REPLACED ||
            action == "android.intent.action.QUICKBOOT_POWERON" ||
            action == "com.htc.intent.action.QUICKBOOT_POWERON"
        ) {
            val settings = PrefsStore(context).load()
            if (settings.isPaired) {
                try {
                    BridgeConnectionService.start(context)
                } catch (_: Exception) {
                    // Android 15 may restrict FGS start in rare conditions; schedule fallback poll.
                    PendingPollReceiver.scheduleNext(context, delayMs = 15_000L)
                }
            }
        }
    }
}
