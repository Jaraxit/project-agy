package com.agyphone.app.service

import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import androidx.core.app.RemoteInput
import com.agyphone.app.MainActivity

class NotificationActionReceiver : BroadcastReceiver() {
    companion object {
        const val ACTION_ACCEPT_CALL = "com.agyphone.app.ACTION_ACCEPT_CALL"
        const val ACTION_DECLINE_CALL = "com.agyphone.app.ACTION_DECLINE_CALL"
        const val ACTION_DIRECT_REPLY = "com.agyphone.app.ACTION_DIRECT_REPLY"
        const val EXTRA_CALL_ID = "extra_call_id"
        const val KEY_TEXT_REPLY = "key_text_reply"
    }

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ACTION_ACCEPT_CALL -> {
                val callId = intent.getStringExtra(EXTRA_CALL_ID).orEmpty()
                runCatching { BridgeConnectionService.acceptIncomingCall(context, callId) }
                val openIntent = Intent(context, MainActivity::class.java).apply {
                    addFlags(
                        Intent.FLAG_ACTIVITY_NEW_TASK or
                            Intent.FLAG_ACTIVITY_SINGLE_TOP or
                            Intent.FLAG_ACTIVITY_CLEAR_TOP
                    )
                    putExtra("open_call", true)
                    putExtra("callId", callId)
                }
                runCatching { context.startActivity(openIntent) }
            }

            ACTION_DECLINE_CALL -> {
                val callId = intent.getStringExtra(EXTRA_CALL_ID).orEmpty()
                runCatching { BridgeConnectionService.declineIncomingCall(context, callId) }
            }

            ACTION_DIRECT_REPLY -> {
                val remoteInput = RemoteInput.getResultsFromIntent(intent)
                val replyText = remoteInput?.getCharSequence(KEY_TEXT_REPLY)?.toString()?.trim()
                if (!replyText.isNullOrEmpty()) {
                    runCatching {
                        BridgeConnectionService.sendChat(
                            context, replyText, fromVoice = false,
                            target = intent.getStringExtra("reply_target"),
                            replyNotificationId = intent.getIntExtra("notification_id", BridgeConnectionService.NOTIF_ID_MESSAGE)
                        )
                    }.onFailure {
                        android.widget.Toast.makeText(context, "Не удалось отправить ответ", android.widget.Toast.LENGTH_LONG).show()
                    }
                }
            }
        }
    }
}
