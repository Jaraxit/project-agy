package com.agyphone.app

import android.app.Application
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.os.Build
import android.util.Log
import com.agyphone.app.data.BridgeRepository
import com.agyphone.app.data.PrefsStore

class AgyPhoneApp : Application() {
    companion object {
        private const val TAG = "AgyPhoneApp"
        const val CHANNEL_SERVICE = "agy_bridge_service"
        const val CHANNEL_MESSAGES = "agy_bridge_messages_v2"
        // v3 channel ID so Pixel/Android 14-16 picks up fresh HIGH-importance heads-up behavior.
        // Sound remains null on the channel because CallAudioManager exclusively plays the ringtone.
        const val CHANNEL_CALLS = "agy_bridge_incoming_calls_v3"
    }

    override fun onCreate() {
        super.onCreate()
        BridgeRepository.updateSettings(PrefsStore(this).load())
        createNotificationChannels()
    }

    private fun createNotificationChannels() {
        val nm = getSystemService(NotificationManager::class.java) ?: return

        // Clean up legacy call channels if present
        try {
            nm.deleteNotificationChannel("agy_bridge_incoming_calls")
            nm.deleteNotificationChannel("agy_bridge_incoming_calls_v2")
            nm.deleteNotificationChannel("agy_bridge_messages")
        } catch (e: Exception) {
            Log.w(TAG, "Failed to delete legacy notification channels", e)
        }

        val serviceChannel = NotificationChannel(
            CHANNEL_SERVICE,
            "Подключение к ПК",
            NotificationManager.IMPORTANCE_LOW
        ).apply {
            description = "Поддерживает связь с Project AGY на компьютере для звонков и сообщений"
            setShowBadge(false)
            setSound(null, null)
            enableVibration(false)
        }

        val messageChannel = NotificationChannel(
            CHANNEL_MESSAGES,
            "Сообщения от агентов",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Уведомления о сообщениях и шагах от Antigravity, Nevada и AgyDive"
            enableVibration(true)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
        }

        // Silent call channel: ringtone & vibration are controlled SOLELY by CallAudioManager
        // to eliminate double-ringtone bugs, and bypass DND so urgent calls still break through.
        val callChannel = NotificationChannel(
            CHANNEL_CALLS,
            "Входящие звонки Project AGY",
            NotificationManager.IMPORTANCE_HIGH
        ).apply {
            description = "Входящие голосовые звонки от Antigravity, Nevada и AgyDive"
            setSound(null, null)
            enableVibration(false)
            lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                setBypassDnd(true)
            }
        }

        nm.createNotificationChannel(serviceChannel)
        nm.createNotificationChannel(messageChannel)
        nm.createNotificationChannel(callChannel)
    }
}
