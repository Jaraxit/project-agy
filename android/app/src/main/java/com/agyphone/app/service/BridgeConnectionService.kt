package com.agyphone.app.service

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.graphics.Color
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.BatteryManager
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.Person
import androidx.core.app.RemoteInput
import androidx.core.content.ContextCompat
import com.agyphone.app.AgyPhoneApp
import com.agyphone.app.MainActivity
import com.agyphone.app.R
import com.agyphone.app.data.ActiveCallState
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.ActorIdentity
import com.agyphone.app.data.AgyDiveStepCard
import com.agyphone.app.data.AppSettings
import com.agyphone.app.data.BridgeRepository
import com.agyphone.app.data.CallPhase
import com.agyphone.app.data.ChatAttachment
import com.agyphone.app.data.ChatMessage
import com.agyphone.app.data.ChatMessageAction
import com.agyphone.app.data.CleartextPolicy
import com.agyphone.app.data.ConnectionState
import com.agyphone.app.data.PrefsStore
import com.agyphone.app.data.ScoutDelegation
import com.agyphone.app.data.ScoutLogEntry
import com.agyphone.app.data.ScoutPcSummary
import com.agyphone.app.data.ScoutTopic
import com.agyphone.app.data.TranscriptLine
import com.agyphone.app.data.VoiceOption
import com.agyphone.app.ui.IncomingCallActivity
import com.agyphone.app.ui.IncomingCallOverlay
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.net.URLEncoder
import java.util.Collections
import java.util.UUID
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

class BridgeConnectionService : Service() {
    companion object {
        private const val TAG = "BridgeConnectionService"
        const val NOTIF_ID_SERVICE = 1001
        const val NOTIF_ID_MESSAGE = 1002
        const val NOTIF_ID_INCOMING_CALL = 1003

        private const val CMD_CONNECT = "cmd_connect"
        private const val CMD_RECONNECT = "cmd_reconnect"
        private const val CMD_POLL_PENDING = "cmd_poll_pending"
        private const val CMD_CHAT_SEND = "cmd_chat_send"
        private const val CMD_CHAT_AUDIO = "cmd_chat_audio"
        private const val CMD_NEW_CONV = "cmd_new_conv"
        private const val CMD_CLEAR_HISTORY = "cmd_clear_history"
        private const val CMD_CALL_START = "cmd_call_start"
        private const val CMD_CALL_ACCEPT = "cmd_call_accept"
        private const val CMD_CALL_DECLINE = "cmd_call_decline"
        private const val CMD_CALL_END = "cmd_call_end"
        private const val CMD_TOGGLE_MUTE = "cmd_toggle_mute"
        private const val CMD_TOGGLE_SPEAKER = "cmd_toggle_speaker"
        private const val CMD_INTERRUPT_LISTEN = "cmd_interrupt_listen"
        private const val CMD_UPDATE_SETTINGS = "cmd_update_settings"
        private const val CMD_TEST_CALL = "cmd_test_call"
        private const val CMD_SCOUT_DECISION = "cmd_scout_decision"
        private const val CMD_SCOUT_REFRESH_LOG = "cmd_scout_refresh_log"
        private const val CMD_SCOUT_SCAN_NOW = "cmd_scout_scan_now"
        private const val CMD_SCOUT_TOPIC_ACTION = "cmd_scout_topic_action"

        private val JSON_MEDIA = "application/json; charset=utf-8".toMediaType()

        private val pendingChatAudioQueue = ConcurrentLinkedQueue<Pair<String, String?>>()
        private val pendingChatImagesQueue = ConcurrentLinkedQueue<List<Pair<String, String>>>()

        private fun sendCommand(context: Context, cmd: String, extras: (Intent.() -> Unit)? = null) {
            val intent = Intent(context, BridgeConnectionService::class.java).apply {
                action = cmd
                extras?.invoke(this)
            }
            ContextCompat.startForegroundService(context, intent)
        }

        fun start(context: Context) = sendCommand(context, CMD_CONNECT)
        fun reconnect(context: Context) = sendCommand(context, CMD_RECONNECT)
        fun pollPendingNow(context: Context) = sendCommand(context, CMD_POLL_PENDING)

        fun sendChat(
            context: Context,
            text: String,
            fromVoice: Boolean = false,
            target: String? = null,
            imageBase64: String? = null,
            imageMime: String = "image/jpeg",
            images: List<Pair<String, String>> = emptyList(),
            replyNotificationId: Int? = null
        ) {
            val allImgs = if (images.isNotEmpty()) {
                images.take(6)
            } else if (!imageBase64.isNullOrBlank()) {
                listOf(imageBase64 to imageMime)
            } else {
                emptyList()
            }
            val hasImg = allImgs.isNotEmpty()
            if (hasImg) {
                pendingChatImagesQueue.add(allImgs)
            }
            sendCommand(context, CMD_CHAT_SEND) {
                putExtra("text", text)
                putExtra("fromVoice", fromVoice)
                putExtra("hasImage", hasImg)
                replyNotificationId?.let { putExtra("replyNotificationId", it) }
                if (target != null) putExtra("target", target)
            }
        }

        fun sendChatAudio(context: Context, audioBase64: String, target: String? = null) {
            pendingChatAudioQueue.add(audioBase64 to target)
            sendCommand(context, CMD_CHAT_AUDIO)
        }

        fun newConversation(context: Context) = sendCommand(context, CMD_NEW_CONV)
        fun clearAllHistory(context: Context) = sendCommand(context, CMD_CLEAR_HISTORY)

        fun startOutgoingCall(context: Context, target: String? = null) =
            sendCommand(context, CMD_CALL_START) {
                if (target != null) putExtra("target", target)
            }

        fun acceptIncomingCall(context: Context, callId: String) =
            sendCommand(context, CMD_CALL_ACCEPT) { putExtra("callId", callId) }

        fun declineIncomingCall(context: Context, callId: String) =
            sendCommand(context, CMD_CALL_DECLINE) { putExtra("callId", callId) }

        fun endCall(context: Context) = sendCommand(context, CMD_CALL_END)
        fun toggleMute(context: Context) = sendCommand(context, CMD_TOGGLE_MUTE)
        fun toggleSpeaker(context: Context) = sendCommand(context, CMD_TOGGLE_SPEAKER)
        fun interruptAndListen(context: Context) = sendCommand(context, CMD_INTERRUPT_LISTEN)

        fun updateRemoteSettings(
            context: Context,
            voiceName: String? = null,
            ttsProvider: String? = null,
            target: String? = null,
            pcSilent: Boolean? = null,
            assistantName: String? = null
        ) = sendCommand(context, CMD_UPDATE_SETTINGS) {
            if (voiceName != null) putExtra("voiceName", voiceName)
            if (ttsProvider != null) putExtra("ttsProvider", ttsProvider)
            if (target != null) putExtra("target", target)
            if (!assistantName.isNullOrBlank()) putExtra("assistantName", assistantName.trim())
            if (pcSilent != null) {
                putExtra("hasPcSilent", true)
                putExtra("pcSilent", pcSilent)
            }
        }

        fun triggerTestCall(context: Context) = sendCommand(context, CMD_TEST_CALL)

        fun decideScoutDelegation(context: Context, delegationId: String, approve: Boolean) =
            sendCommand(context, CMD_SCOUT_DECISION) {
                putExtra("delegationId", delegationId)
                putExtra("approve", approve)
            }

        fun refreshScoutLog(context: Context) = sendCommand(context, CMD_SCOUT_REFRESH_LOG)

        fun scanScoutNow(context: Context) = sendCommand(context, CMD_SCOUT_SCAN_NOW)

        fun scoutTopicAction(context: Context, action: String, topicId: String = "", name: String = "") =
            sendCommand(context, CMD_SCOUT_TOPIC_ACTION) {
                putExtra("topicAction", action)
                putExtra("topicId", topicId)
                putExtra("topicName", name)
            }
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val httpExecutor = Executors.newSingleThreadExecutor()
    private lateinit var prefsStore: PrefsStore
    private lateinit var callAudio: CallAudioManager
    private lateinit var audioRecorder: AudioRecorderHelper
    private lateinit var notificationManager: NotificationManager
    private lateinit var incomingCallOverlay: IncomingCallOverlay
    private var connectivityManager: ConnectivityManager? = null
    private var networkCallback: ConnectivityManager.NetworkCallback? = null

    private val okHttpClient = OkHttpClient.Builder()
        .addInterceptor(CleartextPolicy.okhttpInterceptor)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(0, TimeUnit.MILLISECONDS)
        .pingInterval(20, TimeUnit.SECONDS)
        .build()

    private val pollHttpClient = OkHttpClient.Builder()
        .addInterceptor(CleartextPolicy.okhttpInterceptor)
        .connectTimeout(5, TimeUnit.SECONDS)
        .readTimeout(7, TimeUnit.SECONDS)
        .writeTimeout(7, TimeUnit.SECONDS)
        .build()

    private var webSocket: WebSocket? = null
    private var reconnectAttempts = 0
    private var hostRotationIndex = 0
    private var listenRetryCount = 0
    private var wakeLock: PowerManager.WakeLock? = null
    private var delayedListenRunnable: Runnable? = null
    private var lastNetworkKey: String = ""
    private var pollInFlight = false
    private var pendingAcceptCallId: String? = null
    private var acceptTimeoutRunnable: Runnable? = null
    private val seenPendingIds = Collections.newSetFromMap(
        object : LinkedHashMap<String, Boolean>(64, 0.75f, true) {
            override fun removeEldestEntry(eldest: MutableMap.MutableEntry<String, Boolean>?): Boolean = size > 128
        }
    )

    private val reconnectRunnable = Runnable { connectWebSocket() }
    private val heartbeatRunnable = object : Runnable {
        override fun run() {
            sendWsJson(JSONObject().put("type", "ping"))
            mainHandler.postDelayed(this, 15_000L)
        }
    }
    private val fallbackPollRunnable = object : Runnable {
        override fun run() {
            if (BridgeRepository.connectionState.value != ConnectionState.CONNECTED && prefsStore.load().isPaired) {
                pollPendingHttpAsync()
            }
            mainHandler.postDelayed(this, 12_000L)
        }
    }

    override fun onCreate() {
        super.onCreate()
        prefsStore = PrefsStore(this)
        callAudio = CallAudioManager(this)
        audioRecorder = AudioRecorderHelper()
        notificationManager = getSystemService(NotificationManager::class.java)
        incomingCallOverlay = IncomingCallOverlay(this)
        connectivityManager = getSystemService(ConnectivityManager::class.java)

        startAsForeground("Подключение к ПК...")
        registerNetworkCallback()
        connectWebSocket()
        mainHandler.postDelayed(fallbackPollRunnable, 6_000L)
    }

    private fun startAsForeground(statusText: String) {
        val notif = buildServiceNotification(statusText)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIF_ID_SERVICE,
                notif,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE
            )
        } else {
            startForeground(NOTIF_ID_SERVICE, notif)
        }
    }

    override fun onTimeout(startId: Int, fgsType: Int) {
        // Android 15 graceful FGS timeout handler
        closeWebSocket()
        PendingPollReceiver.scheduleNext(this, delayMs = 60_000L)
        stopSelf(startId)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            CMD_CONNECT -> {
                if (webSocket == null && BridgeRepository.connectionState.value != ConnectionState.CONNECTING) {
                    connectWebSocket()
                }
            }
            CMD_RECONNECT -> {
                reconnectAttempts = 0
                hostRotationIndex = 0
                closeWebSocket()
                connectWebSocket()
            }
            CMD_POLL_PENDING -> {
                if (prefsStore.load().isPaired &&
                    BridgeRepository.connectionState.value != ConnectionState.CONNECTED
                ) {
                    if (webSocket == null && BridgeRepository.connectionState.value != ConnectionState.CONNECTING) {
                        connectWebSocket()
                    }
                    pollPendingHttpAsync()
                }
            }
            CMD_CHAT_SEND -> {
                val text = intent.getStringExtra("text").orEmpty().trim()
                val fromVoice = intent.getBooleanExtra("fromVoice", false)
                val hasImage = intent.getBooleanExtra("hasImage", false)
                val imgList = if (hasImage) pendingChatImagesQueue.poll().orEmpty() else emptyList()
                val target = intent.getStringExtra("target")?.takeIf { it.isNotBlank() }
                    ?: prefsStore.load().selectedTarget
                if (text.isNotEmpty() || imgList.isNotEmpty()) {
                    val obj = JSONObject()
                        .put("type", "chat_send")
                        .put("text", text)
                        .put("fromVoice", fromVoice)
                        .put("target", target)
                    if (imgList.isNotEmpty()) {
                        obj.put("imageBase64", imgList.first().first)
                        obj.put("imageMime", imgList.first().second)
                        val arr = JSONArray()
                        for ((b64, mime) in imgList) {
                            arr.put(JSONObject().put("base64", b64).put("mime", mime))
                        }
                        obj.put("images", arr)
                    }
                    val sent = sendWsJson(obj)
                    if (intent.hasExtra("replyNotificationId")) {
                        if (sent) notificationManager.cancel(intent.getIntExtra("replyNotificationId", NOTIF_ID_MESSAGE))
                        else android.widget.Toast.makeText(this, "Не удалось отправить ответ", android.widget.Toast.LENGTH_LONG).show()
                    }
                }
            }
            CMD_CHAT_AUDIO -> {
                val settings = prefsStore.load()
                while (true) {
                    val item = pendingChatAudioQueue.poll() ?: break
                    val (b64, itemTarget) = item
                    if (b64.isNotEmpty()) {
                        val target = itemTarget?.takeIf { it.isNotBlank() }
                            ?: settings.selectedTarget
                        sendWsJson(
                            JSONObject()
                                .put("type", "chat_audio_in")
                                .put("audioBase64", b64)
                                .put("language", settings.voiceLanguage)
                                .put("target", target)
                        )
                    }
                }
            }
            CMD_NEW_CONV -> sendWsJson(JSONObject().put("type", "new_conversation"))
            CMD_CLEAR_HISTORY -> {
                BridgeRepository.clearHistory()
                val sent = sendWsJson(JSONObject().put("type", "clear_history"))
                if (!sent) {
                    val host = BridgeRepository.activeHost.value.ifBlank { prefsStore.load().serverUrl }
                    val tok = prefsStore.load().pairingToken
                    if (host.isNotBlank() && tok.isNotBlank()) {
                        httpExecutor.execute {
                            runCatching {
                                val base = if (host.startsWith("http", true)) host.trimEnd('/') else "http://${host.trimEnd('/')}"
                                val req = Request.Builder()
                                    .url("$base/api/history/clear")
                                    .addHeader("Authorization", "Bearer $tok")
                                    .post(ByteArray(0).toRequestBody(null))
                                    .build()
                                pollHttpClient.newCall(req).execute().close()
                            }
                        }
                    }
                }
            }
            CMD_SCOUT_DECISION -> {
                val did = intent.getStringExtra("delegationId").orEmpty().trim()
                val approve = intent.getBooleanExtra("approve", false)
                val decision = if (approve) "approve" else "reject"
                if (did.isNotEmpty()) {
                    val sent = sendWsJson(
                        JSONObject()
                            .put("type", "scout_delegation_decision")
                            .put("id", did)
                            .put("decision", decision)
                    )
                    if (!sent) {
                        val host = BridgeRepository.activeHost.value.ifBlank { prefsStore.load().serverUrl }
                        val tok = prefsStore.load().pairingToken
                        if (host.isNotBlank() && tok.isNotBlank()) {
                            httpExecutor.execute {
                                runCatching {
                                    val base = if (host.startsWith("http", true)) host.trimEnd('/') else "http://${host.trimEnd('/')}"
                                    val req = Request.Builder()
                                        .url("$base/api/scout/delegations/$did/$decision")
                                        .addHeader("Authorization", "Bearer $tok")
                                        .post(JSONObject().put("by", "android").toString().toRequestBody(JSON_MEDIA))
                                        .build()
                                    pollHttpClient.newCall(req).execute().close()
                                }
                                refreshScoutLogHttp()
                            }
                        }
                    }
                }
            }
            CMD_SCOUT_REFRESH_LOG -> {
                httpExecutor.execute { refreshScoutLogHttp() }
            }
            CMD_SCOUT_SCAN_NOW -> {
                val sent = sendWsJson(JSONObject().put("type", "scout_scan_now"))
                if (!sent) {
                    val host = BridgeRepository.activeHost.value.ifBlank { prefsStore.load().serverUrl }
                    val tok = prefsStore.load().pairingToken
                    if (host.isNotBlank() && tok.isNotBlank()) {
                        httpExecutor.execute {
                            runCatching {
                                val base = if (host.startsWith("http", true)) host.trimEnd('/') else "http://${host.trimEnd('/')}"
                                val req = Request.Builder()
                                    .url("$base/api/scout/scan")
                                    .addHeader("Authorization", "Bearer $tok")
                                    .post(ByteArray(0).toRequestBody(null))
                                    .build()
                                pollHttpClient.newCall(req).execute().close()
                            }
                        }
                    }
                }
            }
            CMD_SCOUT_TOPIC_ACTION -> {
                val act = intent.getStringExtra("topicAction").orEmpty().trim()
                val tid = intent.getStringExtra("topicId").orEmpty().trim()
                val nm = intent.getStringExtra("topicName").orEmpty().trim()
                if (act.isNotEmpty()) {
                    val payload = JSONObject().put("type", "scout_topic_action").put("action", act)
                    if (tid.isNotEmpty()) payload.put("id", tid)
                    if (nm.isNotEmpty()) payload.put("name", nm)
                    val sent = sendWsJson(payload)
                    if (!sent) {
                        val host = BridgeRepository.activeHost.value.ifBlank { prefsStore.load().serverUrl }
                        val tok = prefsStore.load().pairingToken
                        if (host.isNotBlank() && tok.isNotBlank()) {
                            httpExecutor.execute {
                                runCatching {
                                    val base = if (host.startsWith("http", true)) host.trimEnd('/') else "http://${host.trimEnd('/')}"
                                    val url = if (act == "add") "$base/api/scout/topics" else "$base/api/scout/topics/$tid"
                                    val bodyJson = if (act == "add") {
                                        JSONObject().put("name", nm)
                                    } else {
                                        JSONObject().put("action", act).put("by", "android")
                                    }
                                    val req = Request.Builder()
                                        .url(url)
                                        .addHeader("Authorization", "Bearer $tok")
                                        .post(bodyJson.toString().toRequestBody(JSON_MEDIA))
                                        .build()
                                    pollHttpClient.newCall(req).execute().close()
                                }
                                refreshScoutLogHttp()
                            }
                        }
                    }
                }
            }
            CMD_CALL_START -> {
                val target = intent.getStringExtra("target")?.takeIf { it.isNotBlank() }
                    ?: prefsStore.load().selectedTarget
                startOutgoingCallInternal(target)
            }
            CMD_CALL_ACCEPT -> {
                val cid = intent.getStringExtra("callId").orEmpty()
                    .ifEmpty { BridgeRepository.activeCall.value.callId }
                acceptIncomingCallInternal(cid)
            }
            CMD_CALL_DECLINE -> {
                val cid = intent.getStringExtra("callId").orEmpty()
                    .ifEmpty { BridgeRepository.activeCall.value.callId }
                declineIncomingCallInternal(cid)
            }
            CMD_CALL_END -> endCallInternal(notifyServer = true)
            CMD_TOGGLE_MUTE -> toggleMuteInternal()
            CMD_TOGGLE_SPEAKER -> toggleSpeakerInternal()
            CMD_INTERRUPT_LISTEN -> interruptAndStartListening()
            CMD_UPDATE_SETTINGS -> {
                val payload = JSONObject().put("type", "update_settings")
                val v = intent.getStringExtra("voiceName")
                val p = intent.getStringExtra("ttsProvider")
                val t = intent.getStringExtra("target")
                if (!v.isNullOrEmpty()) {
                    payload.put("voiceName", v)
                    VoiceOption.find(v)?.let {
                        payload.put("ttsProvider", p ?: it.provider)
                    }
                } else if (!p.isNullOrEmpty()) {
                    payload.put("ttsProvider", p)
                }
                if (!t.isNullOrEmpty()) payload.put("target", t)
                val aName = intent.getStringExtra("assistantName")
                if (!aName.isNullOrBlank()) payload.put("assistantName", aName.trim())
                if (intent.getBooleanExtra("hasPcSilent", false)) {
                    payload.put("nevadaSilent", intent.getBooleanExtra("pcSilent", false))
                }
                sendWsJson(payload)
            }
            CMD_TEST_CALL -> {
                val id = BridgeRepository.identity.value
                handleIncomingCall(
                    callId = "local_test_${UUID.randomUUID().toString().take(8)}",
                    reason = "Проверка рингтона, вибрации, полноэкранного UI и обхода DND",
                    openingMessage = "Тестовый звонок AgyPhone работает!",
                    actor = id.effectiveActor,
                    parent = id.parent,
                    silent = false,
                    chainLabel = id.displayChain,
                    isLocalTest = true
                )
            }
        }
        return START_STICKY
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onDestroy() {
        incomingCallOverlay.dismiss()
        unregisterNetworkCallback()
        PendingPollReceiver.cancel(this)
        mainHandler.removeCallbacksAndMessages(null)
        closeWebSocket()
        httpExecutor.shutdownNow()
        audioRecorder.stop()
        callAudio.release()
        releaseWakeLock()
        super.onDestroy()
    }

    // ==================== Network Callback ====================

    private fun registerNetworkCallback() {
        val cm = connectivityManager ?: return
        try {
            val req = NetworkRequest.Builder()
                .addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
                .build()
            val cb = object : ConnectivityManager.NetworkCallback() {
                override fun onAvailable(network: Network) {
                    val key = network.toString()
                    if (key != lastNetworkKey) {
                        lastNetworkKey = key
                        mainHandler.post {
                            if (prefsStore.load().isPaired &&
                                BridgeRepository.connectionState.value != ConnectionState.CONNECTED
                            ) {
                                reconnectAttempts = 0
                                hostRotationIndex = 0
                                connectWebSocket()
                            }
                        }
                    }
                }

                override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
                    val hasWifi = caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
                    val hasCell = caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)
                    val key = "${network}_w${hasWifi}_c${hasCell}"
                    if (key != lastNetworkKey) {
                        lastNetworkKey = key
                        mainHandler.post {
                            if (prefsStore.load().isPaired &&
                                BridgeRepository.connectionState.value != ConnectionState.CONNECTED
                            ) {
                                reconnectAttempts = 0
                                connectWebSocket()
                            }
                        }
                    }
                }

                override fun onLost(network: Network) {
                    mainHandler.post {
                        if (prefsStore.load().isPaired &&
                            BridgeRepository.connectionState.value == ConnectionState.DISCONNECTED
                        ) {
                            PendingPollReceiver.scheduleNext(this@BridgeConnectionService, 5 * 60_000L)
                        }
                    }
                }
            }
            networkCallback = cb
            cm.registerNetworkCallback(req, cb)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to register network callback", e)
        }
    }

    private fun unregisterNetworkCallback() {
        val cm = connectivityManager ?: return
        val cb = networkCallback ?: return
        try {
            cm.unregisterNetworkCallback(cb)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to unregister network callback", e)
        }
        networkCallback = null
    }

    // ==================== WebSocket + Multi-Host Failover ====================

    private fun closeWebSocket() {
        mainHandler.removeCallbacks(reconnectRunnable)
        mainHandler.removeCallbacks(heartbeatRunnable)
        try {
            webSocket?.close(1000, "Reconnecting")
        } catch (e: Exception) {
            Log.w(TAG, "Failed to close WebSocket", e)
        }
        webSocket = null
    }

    private fun buildWsUrl(host: String, settings: AppSettings): String? {
        val raw = AppSettings.normalizeHost(host)
        if (raw.isEmpty()) return null

        val wsBase = when {
            raw.startsWith("https://", ignoreCase = true) -> "wss://" + raw.substring(8)
            raw.startsWith("http://", ignoreCase = true) -> "ws://" + raw.substring(7)
            raw.startsWith("ws://", ignoreCase = true) || raw.startsWith("wss://", ignoreCase = true) -> raw
            else -> "ws://$raw"
        }

        val device = URLEncoder.encode("${Build.MANUFACTURER} ${Build.MODEL}".trim(), "UTF-8")
        val token = URLEncoder.encode(settings.pairingToken, "UTF-8")
        val prefs = getSharedPreferences("agy_install", MODE_PRIVATE)
        val installation = prefs.getString("device", null) ?: UUID.randomUUID().toString().also {
            prefs.edit().putString("device", it).apply()
        }
        return "$wsBase/ws?token=$token&client=android&device=$device&device_id=$installation"
    }

    private fun connectWebSocket() {
        mainHandler.removeCallbacks(reconnectRunnable)
        closeWebSocket()

        val settings = prefsStore.load()
        BridgeRepository.updateSettings(settings)

        val hosts = settings.allHosts()
        if (hosts.isEmpty() || settings.pairingToken.isBlank()) {
            BridgeRepository.setConnection(
                ConnectionState.DISCONNECTED,
                "Отсканируй QR-код на ПК для привязки"
            )
            updateServiceNotification("Не привязан к ПК")
            return
        }

        val targetHost = hosts[hostRotationIndex % hosts.size]
        val wsUrl = buildWsUrl(targetHost, settings) ?: return

        BridgeRepository.setActiveHost(targetHost)
        BridgeRepository.setConnection(ConnectionState.CONNECTING, targetHost)
        updateServiceNotification("Подключение к $targetHost...")

        val request = try {
            Request.Builder().url(wsUrl).build()
        } catch (e: Exception) {
            BridgeRepository.setConnection(ConnectionState.DISCONNECTED, "Ошибка URL: ${e.message}")
            scheduleReconnect(hosts.size)
            return
        }

        webSocket = okHttpClient.newWebSocket(request, object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                if (webSocket !== this@BridgeConnectionService.webSocket) return
                reconnectAttempts = 0
                PendingPollReceiver.cancel(this@BridgeConnectionService)
                BridgeRepository.setActiveHost(targetHost)
                BridgeRepository.setLastPollError("")
                // Promote working host to primary if different
                val latest = prefsStore.load()
                if (latest.serverUrl != targetHost) {
                    val updated = latest.copy(serverUrl = targetHost)
                    prefsStore.save(updated)
                    BridgeRepository.updateSettings(updated)
                }
                val id = BridgeRepository.identity.value
                updateServiceNotification("На связи · ${id.displayChain}")
                sendDeviceInfo()
                pendingAcceptCallId?.let { acceptCid ->
                    if (BridgeRepository.activeCall.value.phase == CallPhase.CONNECTING &&
                        BridgeRepository.activeCall.value.callId == acceptCid
                    ) {
                        sendWsJson(JSONObject().put("type", "call_accept").put("callId", acceptCid))
                        pendingAcceptCallId = null
                    }
                }
                mainHandler.removeCallbacks(heartbeatRunnable)
                mainHandler.postDelayed(heartbeatRunnable, 15_000L)
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                if (webSocket !== this@BridgeConnectionService.webSocket) return
                handleServerMessage(text)
            }

            override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                webSocket.close(1000, null)
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                if (webSocket !== this@BridgeConnectionService.webSocket) return
                this@BridgeConnectionService.webSocket = null
                mainHandler.removeCallbacks(heartbeatRunnable)
                if (code == 4001) {
                    BridgeRepository.setConnection(ConnectionState.AUTH_ERROR, "Неверный токен спаривания")
                    updateServiceNotification("Ошибка токена — перепривяжите по QR")
                } else {
                    BridgeRepository.setConnection(ConnectionState.DISCONNECTED, "Соединение закрыто")
                    updateServiceNotification("Переподключение к ПК...")
                    PendingPollReceiver.scheduleNext(this@BridgeConnectionService, 5 * 60_000L)
                    scheduleReconnect(hosts.size)
                }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                if (webSocket !== this@BridgeConnectionService.webSocket) return
                this@BridgeConnectionService.webSocket = null
                mainHandler.removeCallbacks(heartbeatRunnable)
                val code = response?.code
                if (code == 401 || code == 403) {
                    BridgeRepository.setConnection(ConnectionState.AUTH_ERROR, "Неверный токен спаривания")
                    updateServiceNotification("Ошибка токена — перепривяжите по QR")
                    return
                }
                BridgeRepository.setConnection(
                    ConnectionState.DISCONNECTED,
                    t.message ?: "Сервер недоступен ($targetHost)"
                )
                updateServiceNotification("Ожидание ПК...")
                PendingPollReceiver.scheduleNext(this@BridgeConnectionService, 5 * 60_000L)
                scheduleReconnect(hosts.size)
            }
        })
    }

    private fun scheduleReconnect(hostCount: Int) {
        reconnectAttempts++
        if (hostCount > 1) {
            hostRotationIndex = (hostRotationIndex + 1) % hostCount
        }
        val delayMs = when {
            hostCount > 1 && reconnectAttempts < hostCount -> 900L
            reconnectAttempts <= hostCount + 2 -> 2500L
            reconnectAttempts <= hostCount + 6 -> 5000L
            else -> 10_000L
        }
        mainHandler.removeCallbacks(reconnectRunnable)
        mainHandler.postDelayed(reconnectRunnable, delayMs)
    }

    // ==================== HTTP Fallback Polling ====================

    private fun pollPendingHttpAsync() {
        if (pollInFlight) return
        val settings = prefsStore.load()
        val hosts = settings.allHosts()
        if (hosts.isEmpty() || settings.pairingToken.isBlank()) return

        pollInFlight = true
        httpExecutor.execute {
            try {
                for (host in hosts) {
                    val base = AppSettings.normalizeHost(host).trimEnd('/')
                    val url = "$base/api/phone/pending"
                    val req = Request.Builder()
                        .url(url)
                        .addHeader("Authorization", "Bearer ${settings.pairingToken}")
                        .get()
                        .build()
                    try {
                        var polledHostOk = false
                        pollHttpClient.newCall(req).execute().use { resp ->
                            if (!resp.isSuccessful) return@use
                            polledHostOk = true
                            val body = resp.body?.string().orEmpty()
                            if (body.isBlank()) return@use
                            val json = JSONObject(body)
                            val ackIds = processPendingPayload(json)
                            if (ackIds.isNotEmpty()) {
                                postPendingAck(base, settings.pairingToken, ackIds)
                            }
                            BridgeRepository.setLastPollError("")
                        }
                        if (polledHostOk) break
                    } catch (e: Exception) {
                        BridgeRepository.setLastPollError(e.message ?: "HTTP poll error")
                    }
                }
            } finally {
                pollInFlight = false
            }
        }
    }

    private fun processPendingPayload(root: JSONObject): List<String> {
        val ackIds = mutableListOf<String>()

        fun handleItem(item: JSONObject, fallbackType: String) {
            val id = item.optString("id", item.optString("eventId", item.optString("callId", "")))
            if (id.isNotBlank() && !seenPendingIds.add(id)) {
                ackIds.add(id)
                return
            }
            val type = item.optString("type", fallbackType)
            when (type) {
                "incoming_call", "call" -> {
                    val callId = item.optString("callId", id.ifBlank { UUID.randomUUID().toString() })
                    val reason = item.optString("reason", "Нужно уточнение по задаче")
                    val opening = item.optString("openingMessage", "")
                    val parsedId = parseIdentity(item)
                    mainHandler.post {
                        handleIncomingCall(
                            callId = callId,
                            reason = reason,
                            openingMessage = opening,
                            actor = parsedId.effectiveActor,
                            parent = parsedId.parent,
                            silent = parsedId.silent,
                            chainLabel = parsedId.displayChain
                        )
                    }
                }
                "chat_message", "message" -> {
                    val msgObj = item.optJSONObject("message") ?: item
                    val msg = parseMessage(msgObj)
                    if (msg != null) {
                        val allowNotify = msgObj.optBoolean("notify", true)
                        mainHandler.post {
                            BridgeRepository.addOrUpdateMessage(msg)
                            if (msg.role == "agent" && !BridgeRepository.isAppInForeground && (msg.actor != ActorId.AGYSCOUT || allowNotify)) {
                                showMessageNotification(msg)
                            }
                        }
                    }
                }
            }
            if (id.isNotBlank()) ackIds.add(id)
        }

        val combined = root.optJSONArray("pending")
            ?: root.optJSONArray("items")
            ?: root.optJSONArray("events")
        if (combined != null) {
            for (i in 0 until combined.length()) {
                combined.optJSONObject(i)?.let { handleItem(it, "message") }
            }
        }
        val calls = root.optJSONArray("calls")
        if (calls != null) {
            for (i in 0 until calls.length()) {
                calls.optJSONObject(i)?.let { handleItem(it, "incoming_call") }
            }
        }
        val msgs = root.optJSONArray("messages")
        if (msgs != null) {
            for (i in 0 until msgs.length()) {
                msgs.optJSONObject(i)?.let { handleItem(it, "chat_message") }
            }
        }
        return ackIds.distinct()
    }

    private fun postPendingAck(baseUrl: String, token: String, ids: List<String>) {
        try {
            val arr = JSONArray()
            ids.forEach { arr.put(it) }
            val bodyJson = JSONObject().put("ids", arr)
            if (ids.size == 1) bodyJson.put("id", ids[0])
            val req = Request.Builder()
                .url("$baseUrl/api/phone/ack")
                .addHeader("Authorization", "Bearer $token")
                .post(bodyJson.toString().toRequestBody(JSON_MEDIA))
                .build()
            pollHttpClient.newCall(req).execute().close()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to post pending ack for ${ids.size} items", e)
        }
    }

    private fun sendWsJson(obj: JSONObject): Boolean {
        return try {
            webSocket?.send(obj.toString()) ?: false
        } catch (_: Exception) {
            false
        }
    }

    private fun sendDeviceInfo() {
        val bm = getSystemService(BATTERY_SERVICE) as? BatteryManager
        val battery = bm?.getIntProperty(BatteryManager.BATTERY_PROPERTY_CAPACITY) ?: -1
        val appVer = runCatching {
            packageManager.getPackageInfo(packageName, 0).versionName.orEmpty()
        }.getOrNull()?.takeIf { it.isNotBlank() } ?: "2.4.0"
        val payload = JSONObject()
            .put("type", "device_info")
            .put("deviceName", "${Build.MANUFACTURER} ${Build.MODEL}".trim())
            .put("appVersion", appVer)
        if (battery in 0..100) payload.put("battery", battery)
        sendWsJson(payload)
    }

    // ==================== Message Parsing ====================

    private fun parseIdentity(obj: JSONObject?): ActorIdentity {
        if (obj == null) return BridgeRepository.identity.value
        val nested = obj.optJSONObject("identity") ?: obj
        val silent = nested.optBoolean("silent", obj.optBoolean("silent", false))
        val actorRaw = nested.optString("actor", obj.optString("activeActor", "")).ifBlank {
            obj.optString("actor", "")
        }
        val actor = ActorId.fromWire(actorRaw.ifBlank { null }, silent)
        val parentRaw = nested.optString("parent", obj.optString("parent", "")).takeIf { it.isNotBlank() && it != "null" }
        val parent = parentRaw?.let { ActorId.fromWire(it, false) }
        val chainLabel = nested.optString(
            "chain_label",
            nested.optString("chainLabel", obj.optString("chain_label", obj.optString("chainLabel", "")))
        )
        val state = nested.optString("state", obj.optString("state", ""))
        val task = nested.optString("task", obj.optString("task", ""))
        return ActorIdentity(
            actor = actor,
            parent = parent,
            silent = silent || actor == ActorId.NEVADA_SILENT,
            chainLabel = chainLabel.ifBlank {
                if (parent != null && parent != actor) "${parent.badgeLabel} → ${actor.badgeLabel}"
                else actor.badgeLabel
            },
            state = state,
            task = task
        )
    }

    private fun parseHostsFromWelcome(json: JSONObject) {
        val discovered = mutableListOf<String>()
        val sources = listOfNotNull(json, json.optJSONObject("serverInfo"), json.optJSONObject("settings"))
        for (src in sources) {
            listOf("candidateHosts", "candidate_hosts", "hosts", "lanUrls", "lan_urls").forEach { key ->
                val arr = src.optJSONArray(key) ?: return@forEach
                for (i in 0 until arr.length()) {
                    val h = arr.optString(i).trim()
                    if (h.isNotBlank()) discovered.add(h)
                }
            }
            listOf("publicUrl", "public_url", "vpnUrl", "vpn_url", "lanUrl", "lan_url").forEach { key ->
                val h = src.optString(key).trim()
                if (h.isNotBlank() && h != "null") discovered.add(h)
            }
        }
        if (discovered.isNotEmpty()) {
            val updated = prefsStore.addCandidateHosts(discovered)
            BridgeRepository.updateSettings(updated)
        }
    }

    private fun parseSettingsUpdate(json: JSONObject) {
        val sources = listOfNotNull(
            json.optJSONObject("serverInfo"),
            json.optJSONObject("settings"),
            json
        )
        fun optBool(vararg keys: String, default: Boolean): Boolean {
            for (s in sources) {
                for (k in keys) {
                    if (s.has(k) && !s.isNull(k)) return s.optBoolean(k)
                }
            }
            return default
        }
        fun optStr(vararg keys: String, default: String): String {
            for (s in sources) {
                for (k in keys) {
                    if (s.has(k) && !s.isNull(k)) {
                        val v = s.optString(k).trim()
                        if (v.isNotBlank() && v != "null") return v
                    }
                }
            }
            return default
        }

        BridgeRepository.updateRuntimeSettings { cur ->
            val activeRaw = optStr("activeActor", "active_actor", default = "").takeIf { it.isNotBlank() }
            val pcSilent = optBool("pcSilent", "pc_silent", "nevadaSilent", "nevada_silent", default = cur.pcSilent)
            val gamingMode = optBool("gamingMode", "gaming_mode", default = cur.gamingMode)
            val sttEngine = optStr("sttEngine", "stt_engine", default = cur.sttEngine)
            val ttsProvider = optStr("ttsProvider", "tts_provider", default = cur.ttsProvider)
            val voiceName = optStr("voiceName", "voice_name", default = cur.voiceName)
            val assistantName = optStr("assistantName", "assistant_name", default = cur.assistantName)
                .trim().ifEmpty { cur.assistantName }
            val activeActor = if (activeRaw != null) {
                ActorId.fromWire(activeRaw, activeRaw == "nevada" && pcSilent)
            } else cur.activeActor

            val modsObj = sources.firstNotNullOfOrNull { it.optJSONObject("modules") }
            val agyDiveEnabled = modsObj?.optBoolean("agyDive", cur.agyDiveEnabled) ?: cur.agyDiveEnabled
            val agyPhoneEnabled = modsObj?.optBoolean("agyPhone", cur.agyPhoneEnabled) ?: cur.agyPhoneEnabled
            val agyConsoleEnabled = modsObj?.optBoolean("agyConsole", cur.agyConsoleEnabled) ?: cur.agyConsoleEnabled
            val agyQuickTaskEnabled = modsObj?.optBoolean("agyQuickTask", cur.agyQuickTaskEnabled) ?: cur.agyQuickTaskEnabled

            cur.copy(
                pcSilent = pcSilent,
                gamingMode = gamingMode,
                sttEngine = sttEngine,
                ttsProvider = ttsProvider,
                voiceName = voiceName,
                activeActor = activeActor,
                assistantName = assistantName,
                agyDiveEnabled = agyDiveEnabled,
                agyPhoneEnabled = agyPhoneEnabled,
                agyConsoleEnabled = agyConsoleEnabled,
                agyScoutEnabled = modsObj?.optBoolean("agyScout", false) ?: cur.agyScoutEnabled,
                agyQuickTaskEnabled = agyQuickTaskEnabled
            )
        }
    }

    private fun handleServerMessage(raw: String) {
        val json = try {
            JSONObject(raw)
        } catch (_: Exception) {
            return
        }

        when (json.optString("type")) {
            "scout_error" -> {
                val message = json.optString("message", "AgyScout error")
                mainHandler.post { android.widget.Toast.makeText(this, message, android.widget.Toast.LENGTH_LONG).show() }
            }
            "welcome" -> {
                BridgeRepository.clearStreaming()
                parseHostsFromWelcome(json)
                if (json.has("identity") || json.has("actor") || json.has("activeActor")) {
                    val id = parseIdentity(json)
                    BridgeRepository.updateIdentity(id)
                    updateServiceNotification("На связи · ${id.displayChain}")
                }
                if (json.has("serverInfo") || json.has("settings") || json.has("pcSilent") || json.has("ttsProvider")) {
                    parseSettingsUpdate(json)
                }
                val arr = json.optJSONArray("history") ?: JSONArray()
                val msgs = mutableListOf<ChatMessage>()
                for (i in 0 until arr.length()) {
                    parseMessage(arr.optJSONObject(i))?.let { msgs.add(it) }
                }
                BridgeRepository.setHistory(msgs)
                BridgeRepository.setConnection(ConnectionState.CONNECTED)
                val scout = json.optJSONObject("scout")
                applyScoutSnapshot(scout)
                if (BridgeRepository.runtimeSettings.value.agyScoutEnabled) pollPendingHttpAsync()
            }

            "identity_updated" -> {
                val id = parseIdentity(json)
                BridgeRepository.updateIdentity(id)
                updateServiceNotification(
                    if (id.state.isNotBlank()) "${id.displayChain} · ${id.state}"
                    else "На связи · ${id.displayChain}"
                )
                BridgeRepository.updateCall { call ->
                    if (call.phase != CallPhase.IDLE) {
                        call.copy(
                            actor = id.effectiveActor,
                            parent = id.parent,
                            silent = id.silent,
                            chainLabel = id.displayChain
                        )
                    } else call
                }
            }

            "settings_updated" -> {
                parseSettingsUpdate(json)
            }

            "scout_status" -> {
                json.optJSONArray("messages")?.let { arr ->
                    val history = (0 until arr.length()).mapNotNull { parseMessage(arr.optJSONObject(it)) }
                    BridgeRepository.setScoutHistory(history)
                }
                applyScoutSnapshot(json)
            }

            "scout_log" -> {
                parseScoutLogEntry(json.optJSONObject("entry"))?.let {
                    BridgeRepository.appendScoutLog(it)
                }
            }

            "scout_message_updated" -> {
                parseMessage(json.optJSONObject("message"))?.let {
                    BridgeRepository.addOrUpdateMessage(it)
                }
            }

            "history_cleared" -> {
                BridgeRepository.clearHistory()
            }

            "agydive_step" -> {
                val id = parseIdentity(
                    if (json.has("actor")) json
                    else JSONObject(json.toString()).put("actor", "agydive")
                )
                val stepNum = json.optInt("step", 0)
                val totalSteps = json.optInt("totalSteps", json.optInt("total_steps", 0))
                val action = json.optString("action", "")
                val say = json.optString("say", "")
                val shot = json.optString("screenshotBase64", json.optString("screenshot_b64", ""))
                    .takeIf { it.isNotBlank() && it != "null" }
                val cardId = json.optString("id", "dive_step_${stepNum}_${json.optString("taskId").ifBlank { UUID.randomUUID().toString() }}")
                val stepCard = AgyDiveStepCard(
                    id = cardId,
                    step = stepNum,
                    totalSteps = totalSteps,
                    action = action,
                    say = say,
                    screenshotBase64 = shot,
                    actor = id.effectiveActor,
                    parent = id.parent,
                    silent = id.silent,
                    chainLabel = id.displayChain
                )
                BridgeRepository.updateIdentity(
                    id.copy(
                        state = if (totalSteps > 0) "Выполняю шаг $stepNum/$totalSteps" else "Выполняю шаг $stepNum",
                        task = say.ifBlank { action }
                    )
                )
                BridgeRepository.addOrUpdateDiveStep(stepCard)
            }

            "ping" -> sendWsJson(JSONObject().put("type", "pong"))

            "chat_message" -> {
                val msgObj = json.optJSONObject("message") ?: return
                val msg = parseMessage(msgObj, fallback = json) ?: return
                BridgeRepository.addOrUpdateMessage(msg)
                if (msg.role == "agent" && msg.actor == ActorId.AGYSCOUT) {
                    if (!BridgeRepository.isAppInForeground && msgObj.optBoolean("notify", true)) {
                        showMessageNotification(msg)
                    }
                } else if (msg.role == "agent") {
                    BridgeRepository.updateIdentity(
                        BridgeRepository.identity.value.copy(
                            actor = msg.actor,
                            parent = msg.parent,
                            silent = msg.silent,
                            chainLabel = msg.chainLabel.ifBlank { msg.actor.badgeLabel },
                            state = ""
                        )
                    )
                    if (!BridgeRepository.isAppInForeground) {
                        showMessageNotification(msg)
                    }
                }
            }

            "chat_stream_start" -> {
                if (json.has("actor") || json.has("identity")) {
                    BridgeRepository.updateIdentity(parseIdentity(json))
                }
                BridgeRepository.setStreaming("", json.optString("status", "Думаю..."))
            }

            "chat_status" -> {
                if (json.has("actor") || json.has("identity")) {
                    BridgeRepository.updateIdentity(parseIdentity(json))
                }
                BridgeRepository.setAgentStatus(json.optString("status", ""))
            }

            "chat_delta" -> {
                BridgeRepository.setStreaming(json.optString("fullText", ""))
            }

            "chat_stream_end" -> {
                BridgeRepository.clearStreaming()
            }

            "incoming_call" -> {
                val callId = json.optString("callId", UUID.randomUUID().toString())
                val reason = json.optString("reason", "Нужно уточнение по задаче")
                val opening = json.optString("openingMessage", "")
                val id = parseIdentity(json)
                mainHandler.post {
                    handleIncomingCall(
                        callId = callId,
                        reason = reason,
                        openingMessage = opening,
                        actor = id.effectiveActor,
                        parent = id.parent,
                        silent = id.silent,
                        chainLabel = id.displayChain
                    )
                }
            }

            "call_connected" -> {
                callAudio.stopRinging()
                notificationManager.cancel(NOTIF_ID_INCOMING_CALL)
                cancelAcceptTimeout()
                pendingAcceptCallId = null
                val callId = json.optString("callId")
                val direction = json.optString("direction", "user_to_agent")
                val id = if (json.has("actor") || json.has("identity")) parseIdentity(json) else null
                BridgeRepository.updateCall {
                    it.copy(
                        callId = callId.ifEmpty { it.callId },
                        direction = direction,
                        phase = CallPhase.CONNECTING,
                        statusText = "На связи",
                        startedAt = if (it.startedAt == 0L) System.currentTimeMillis() else it.startedAt,
                        actor = id?.effectiveActor ?: it.actor,
                        parent = id?.parent ?: it.parent,
                        silent = id?.silent ?: it.silent,
                        chainLabel = id?.displayChain ?: it.chainLabel
                    )
                }
            }

            "call_status" -> {
                val status = json.optString("status", "")
                val softProgress = json.optBoolean("softProgress", json.optBoolean("soft_progress", false))
                val id = if (json.has("actor") || json.has("identity")) parseIdentity(json) else null
                if (id != null && !softProgress) BridgeRepository.updateIdentity(id.copy(state = status))
                BridgeRepository.updateCall {
                    it.copy(
                        // Never interrupt LISTENING / mic capture on soft progress updates!
                        phase = if (softProgress || it.phase == CallPhase.IDLE) {
                            it.phase
                        } else if (it.phase == CallPhase.LISTENING && status.contains("Слуша", true)) {
                            CallPhase.LISTENING
                        } else {
                            CallPhase.AI_THINKING
                        },
                        statusText = status.ifBlank { it.statusText },
                        actor = id?.effectiveActor ?: it.actor,
                        parent = id?.parent ?: it.parent,
                        silent = id?.silent ?: it.silent,
                        chainLabel = id?.displayChain ?: it.chainLabel
                    )
                }
            }

            "call_transcript" -> {
                val role = json.optString("role", "agent")
                val text = json.optString("text", "")
                if (text.isNotEmpty()) {
                    val id = if (json.has("actor")) parseIdentity(json) else BridgeRepository.identity.value
                    BridgeRepository.updateCall {
                        it.copy(
                            transcript = it.transcript + TranscriptLine(
                                role = role,
                                text = text,
                                actor = id.effectiveActor,
                                chainLabel = id.displayChain
                            )
                        )
                    }
                }
            }

            "call_audio" -> {
                val callId = json.optString("callId")
                val utteranceId = json.optString("utteranceId", json.optString("utterance_id", ""))
                val text = json.optString("text", "")
                val mimeType = json.optString("mimeType", "audio/wav")
                val audioB64 = if (json.isNull("audioBase64")) null else json.optString("audioBase64", "")
                val expectReply = json.optBoolean("expectReply", true)
                val endAfterAudio = json.optBoolean("endAfterAudio", false)
                val id = if (json.has("actor") || json.has("identity")) parseIdentity(json) else null
                mainHandler.post {
                    handleCallAudio(callId, utteranceId, text, mimeType, audioB64, expectReply, endAfterAudio, id)
                }
            }

            "call_resume_listen" -> {
                val hint = json.optString("hint", "")
                mainHandler.post {
                    val active = BridgeRepository.activeCall.value
                    if (active.phase != CallPhase.IDLE && active.isMuted) {
                        BridgeRepository.updateCall { it.copy(phase = CallPhase.LISTENING) }
                    } else if (active.phase != CallPhase.IDLE) {
                        if (hint.isNotEmpty()) {
                            BridgeRepository.updateCall { it.copy(statusText = hint) }
                        }
                        scheduleCallListening(200L)
                    }
                }
            }

            "call_ended" -> {
                val endedId = json.optString("callId", "")
                mainHandler.post {
                    val activeId = BridgeRepository.activeCall.value.callId
                    if (endedId.isBlank() || activeId.isBlank() || endedId == activeId) {
                        endCallInternal(notifyServer = false)
                    }
                }
            }
        }
    }

    private fun parseMessage(obj: JSONObject?, fallback: JSONObject? = null): ChatMessage? {
        if (obj == null) return null
        val text = obj.optString("text", "")
        if (text.isEmpty()) return null
        val silent = obj.optBoolean("silent", fallback?.optBoolean("silent", false) ?: false)
        val actorRaw = obj.optString("actor", fallback?.optString("actor", "") ?: "").takeIf { it.isNotBlank() }
        val actor = ActorId.fromWire(actorRaw, silent)
        val parentRaw = obj.optString("parent", fallback?.optString("parent", "") ?: "").takeIf { it.isNotBlank() && it != "null" }
        val parent = parentRaw?.let { ActorId.fromWire(it, false) }
        val chainLabel = obj.optString("chain_label").ifBlank {
            obj.optString("chainLabel").ifBlank {
                fallback?.optString("chain_label").orEmpty().ifBlank {
                    fallback?.optString("chainLabel").orEmpty()
                }
            }
        }
        val screenshot = obj.optString("screenshotBase64", obj.optString("screenshot_b64", ""))
            .takeIf { it.isNotBlank() && it != "null" }
        val attachmentUrl = obj.optString("attachmentUrl", obj.optString("attachment_url", ""))
            .takeIf { it.isNotBlank() && it != "null" }
        val mediaType = obj.optString("mediaType", obj.optString("media_type", ""))
            .takeIf { it.isNotBlank() && it != "null" }
        val durationS = obj.optDouble("durationS", obj.optDouble("duration_s", 0.0)).toFloat()
        val attachmentSteps = obj.optInt("steps", 0)
        val parsedAttachments = mutableListOf<ChatAttachment>()
        val attArr = obj.optJSONArray("attachments")
        if (attArr != null) {
            for (i in 0 until attArr.length()) {
                val it = attArr.optJSONObject(i) ?: continue
                val u = it.optString("url", "").trim()
                if (u.isNotBlank() && u != "null") {
                    parsedAttachments.add(
                        ChatAttachment(
                            url = u,
                            mediaType = it.optString("mediaType", it.optString("media_type", "image/jpeg")),
                            filename = it.optString("filename", "")
                        )
                    )
                }
            }
        }
        if (parsedAttachments.isEmpty() && !attachmentUrl.isNullOrBlank()) {
            parsedAttachments.add(
                ChatAttachment(
                    url = attachmentUrl,
                    mediaType = mediaType ?: "image/jpeg",
                    filename = obj.optString("filename", "")
                )
            )
        }

        val actionObj = obj.optJSONObject("action")
        val parsedAction = if (actionObj != null && actionObj.optString("id").isNotBlank()) {
            ChatMessageAction(
                type = actionObj.optString("type", ""),
                id = actionObj.optString("id", ""),
                label = actionObj.optString("title", actionObj.optString("name", "")),
                status = actionObj.optString("status", "")
            )
        } else null

        return ChatMessage(
            id = obj.optString("id", UUID.randomUUID().toString()),
            role = obj.optString("role", "agent"),
            sender = obj.optString("sender", actor.displayName),
            text = text,
            timestamp = obj.optLong("ts", System.currentTimeMillis()),
            urgent = obj.optBoolean("urgent", false),
            fromVoice = obj.optBoolean("fromVoice", false),
            isQuestion = obj.optBoolean("isQuestion", false),
            actor = actor,
            parent = parent,
            silent = silent || actor == ActorId.NEVADA_SILENT,
            chainLabel = chainLabel,
            screenshotBase64 = screenshot,
            attachmentUrl = attachmentUrl,
            mediaType = mediaType,
            durationS = durationS,
            attachmentSteps = attachmentSteps,
            attachments = parsedAttachments,
            action = parsedAction
        )
    }

    // ==================== Calling Logic ====================

    private fun acquireWakeLock(timeoutMs: Long = 65_000L) {
        try {
            releaseWakeLock()
            val pm = getSystemService(Context.POWER_SERVICE) as PowerManager
            @Suppress("DEPRECATION")
            wakeLock = pm.newWakeLock(
                PowerManager.SCREEN_BRIGHT_WAKE_LOCK or PowerManager.ACQUIRE_CAUSES_WAKEUP,
                "agyphone:call_wake"
            ).apply {
                setReferenceCounted(false)
                acquire(timeoutMs)
            }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to acquire wake lock", e)
        }
    }

    private fun releaseWakeLock() {
        try {
            if (wakeLock?.isHeld == true) wakeLock?.release()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to release wake lock", e)
        }
        wakeLock = null
    }

    private fun handleIncomingCall(
        callId: String,
        reason: String,
        openingMessage: String,
        actor: ActorId = ActorId.ANTIGRAVITY,
        parent: ActorId? = null,
        silent: Boolean = false,
        chainLabel: String = "",
        isLocalTest: Boolean = false
    ) {
        if (!isLocalTest && !BridgeRepository.runtimeSettings.value.agyPhoneEnabled) {
            return
        }
        acquireWakeLock(65_000L)
        val settings = prefsStore.load()
        val effectiveChain = chainLabel.ifBlank {
            if (parent != null && parent != actor) "${parent.badgeLabel} → ${actor.badgeLabel}"
            else actor.badgeLabel
        }
        BridgeRepository.updateIdentity(
            ActorIdentity(
                actor = actor,
                parent = parent,
                silent = silent,
                chainLabel = effectiveChain,
                state = "Звоню...",
                task = reason
            )
        )
        BridgeRepository.updateCall {
            ActiveCallState(
                callId = callId,
                direction = "agent_to_user",
                phase = CallPhase.RINGING_INCOMING,
                reason = reason,
                openingMessage = openingMessage,
                statusText = if (isLocalTest) "Тестовый входящий звонок" else "Входящий звонок...",
                isSpeakerOn = settings.autoSpeaker,
                actor = actor,
                parent = parent,
                silent = silent,
                chainLabel = effectiveChain
            )
        }
        callAudio.startRinging()
        showIncomingCallNotification(callId, reason, actor, effectiveChain)

        // When unlocked on Android 14–16, fullScreenIntent becomes a heads-up notification.
        // If SYSTEM_ALERT_WINDOW is granted, render our real full-screen call overlay immediately.
        val km = getSystemService(android.app.KeyguardManager::class.java)
        val pm = getSystemService(PowerManager::class.java)
        val useOverlay = incomingCallOverlay.canShow() && km?.isKeyguardLocked != true && pm?.isInteractive != false
        if (useOverlay) {
            incomingCallOverlay.show(
                callId = callId,
                actor = actor,
                chainLabel = effectiveChain,
                reason = reason,
                onAccept = {
                    acceptIncomingCallInternal(callId)
                    try {
                        startActivity(
                            Intent(this, MainActivity::class.java).apply {
                                addFlags(
                                    Intent.FLAG_ACTIVITY_NEW_TASK or
                                        Intent.FLAG_ACTIVITY_SINGLE_TOP or
                                        Intent.FLAG_ACTIVITY_CLEAR_TOP
                                )
                                putExtra("open_call", true)
                                putExtra("callId", callId)
                            }
                        )
                    } catch (e: Exception) {
                        Log.w(TAG, "Failed to open MainActivity from incoming call overlay", e)
                    }
                },
                onDecline = {
                    declineIncomingCallInternal(callId)
                }
            )
            return
        }

        try {
            val actIntent = Intent(this, IncomingCallActivity::class.java).apply {
                addFlags(
                    Intent.FLAG_ACTIVITY_NEW_TASK or
                        Intent.FLAG_ACTIVITY_SINGLE_TOP or
                        Intent.FLAG_ACTIVITY_CLEAR_TOP or
                        Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
                )
                putExtra("callId", callId)
                putExtra("reason", reason)
                putExtra("actor", actor.wireId)
                putExtra("chainLabel", effectiveChain)
            }
            startActivity(actIntent)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to start IncomingCallActivity", e)
        }
    }

    private fun startOutgoingCallInternal(target: String) {
        val callId = "call_${UUID.randomUUID().toString().take(8)}"
        val settings = prefsStore.load()
        val actor = ActorId.fromWire(target, target == "nevada_silent")
        callAudio.stopRinging()
        callAudio.enterCallAudioMode(settings.autoSpeaker)
        BridgeRepository.updateCall {
            ActiveCallState(
                callId = callId,
                direction = "user_to_agent",
                phase = CallPhase.CONNECTING,
                reason = "Звонок · ${actor.displayName}",
                statusText = "Соединение с ПК...",
                startedAt = System.currentTimeMillis(),
                isSpeakerOn = settings.autoSpeaker,
                actor = actor,
                silent = actor.silent,
                chainLabel = actor.badgeLabel
            )
        }
        val sent = sendWsJson(
            JSONObject()
                .put("type", "call_start")
                .put("callId", callId)
                .put("target", target)
        )
        if (sent) scheduleAcceptTimeout(callId) else endCallInternal(notifyServer = false)
    }

    private fun acceptIncomingCallInternal(callId: String) {
        incomingCallOverlay.dismiss()
        notificationManager.cancel(NOTIF_ID_INCOMING_CALL)
        callAudio.stopRinging()
        releaseWakeLock()

        val settings = prefsStore.load()
        callAudio.enterCallAudioMode(settings.autoSpeaker)
        val isLocalTest = callId.startsWith("local_test_")
        BridgeRepository.updateCall {
            it.copy(
                callId = callId.ifEmpty { it.callId },
                phase = CallPhase.CONNECTING,
                statusText = if (isLocalTest) "Тест пройден!" else "Подключаю голос...",
                startedAt = System.currentTimeMillis(),
                isSpeakerOn = settings.autoSpeaker
            )
        }
        if (isLocalTest) {
            handleCallAudio(
                callId = callId,
                utteranceId = "local_test_utt",
                text = "Связь отличная! Рингтон, экран звонка и озвучка работают корректно.",
                mimeType = "audio/wav",
                audioBase64 = null,
                expectReply = false,
                endAfterAudio = true,
                identityUpdate = null
            )
            return
        }
        val effectiveCallId = callId.ifEmpty { BridgeRepository.activeCall.value.callId }
        val sent = sendWsJson(JSONObject().put("type", "call_accept").put("callId", effectiveCallId))
        if (!sent) {
            pendingAcceptCallId = effectiveCallId
            BridgeRepository.updateCall {
                it.copy(statusText = "Переподключаюсь к ПК...")
            }
            if (BridgeRepository.connectionState.value != ConnectionState.CONNECTING) {
                reconnectAttempts = 0
                connectWebSocket()
            }
        } else {
            pendingAcceptCallId = null
        }
        scheduleAcceptTimeout(effectiveCallId)
    }

    private fun scheduleAcceptTimeout(callId: String) {
        cancelAcceptTimeout()
        val task = Runnable {
            acceptTimeoutRunnable = null
            val active = BridgeRepository.activeCall.value
            if (active.phase == CallPhase.CONNECTING && active.callId == callId) {
                pendingAcceptCallId = null
                endCallInternal(notifyServer = false)
                android.widget.Toast.makeText(this, "Не удалось подключиться к звонку", android.widget.Toast.LENGTH_LONG).show()
            }
        }
        acceptTimeoutRunnable = task
        mainHandler.postDelayed(task, 12_000L)
    }

    private fun cancelAcceptTimeout() {
        acceptTimeoutRunnable?.let { mainHandler.removeCallbacks(it) }
        acceptTimeoutRunnable = null
    }

    private fun declineIncomingCallInternal(callId: String) {
        incomingCallOverlay.dismiss()
        cancelAcceptTimeout()
        pendingAcceptCallId = null
        notificationManager.cancel(NOTIF_ID_INCOMING_CALL)
        callAudio.stopRinging()
        releaseWakeLock()
        if (!callId.startsWith("local_test_")) {
            sendWsJson(JSONObject().put("type", "call_decline").put("callId", callId))
        }
        BridgeRepository.resetCall()
    }

    private fun cancelScheduledListen() {
        delayedListenRunnable?.let { mainHandler.removeCallbacks(it) }
        delayedListenRunnable = null
    }

    private fun scheduleCallListening(delayMs: Long) {
        cancelScheduledListen()
        val task = Runnable {
            delayedListenRunnable = null
            val latest = BridgeRepository.activeCall.value
            if (latest.phase != CallPhase.IDLE && !latest.isMuted) {
                startCallListening()
            }
        }
        delayedListenRunnable = task
        mainHandler.postDelayed(task, delayMs)
    }

    private fun handleCallAudio(
        callId: String,
        utteranceId: String,
        text: String,
        mimeType: String,
        audioBase64: String?,
        expectReply: Boolean,
        endAfterAudio: Boolean,
        identityUpdate: ActorIdentity?
    ) {
        val current = BridgeRepository.activeCall.value
        if (current.phase == CallPhase.IDLE) return

        cancelScheduledListen()
        audioRecorder.stop()
        listenRetryCount = 0
        val effectiveActor = identityUpdate?.effectiveActor ?: current.effectiveActor
        BridgeRepository.updateCall {
            it.copy(
                phase = CallPhase.AI_SPEAKING,
                statusText = "${effectiveActor.displayName} говорит...",
                partialSpeech = "",
                micLevel = 0f,
                isSpeechDetected = false,
                actor = identityUpdate?.effectiveActor ?: it.actor,
                parent = identityUpdate?.parent ?: it.parent,
                silent = identityUpdate?.silent ?: it.silent,
                chainLabel = identityUpdate?.displayChain ?: it.chainLabel
            )
        }

        val lang = prefsStore.load().voiceLanguage
        callAudio.playAiAudio(audioBase64, mimeType, text, lang) {
            // Exact playback completion ack so the bridge never chops replies with hardcoded timers!
            if (!callId.startsWith("local_test_")) {
                val ack = JSONObject()
                    .put("type", "call_audio_done")
                    .put("callId", callId.ifEmpty { BridgeRepository.activeCall.value.callId })
                if (utteranceId.isNotBlank()) ack.put("utteranceId", utteranceId)
                sendWsJson(ack)
            }

            val after = BridgeRepository.activeCall.value
            if (after.phase == CallPhase.IDLE || (callId.isNotEmpty() && after.callId != callId)) return@playAiAudio

            if (endAfterAudio) {
                mainHandler.postDelayed({ if (BridgeRepository.activeCall.value.callId == after.callId) endCallInternal(notifyServer = false) }, 350)
            } else if (expectReply && !after.isMuted) {
                BridgeRepository.updateCall {
                    it.copy(phase = CallPhase.LISTENING, statusText = "Слушаю тебя...")
                }
                scheduleCallListening(300L)
            } else {
                BridgeRepository.updateCall {
                    it.copy(
                        phase = CallPhase.LISTENING,
                        statusText = if (it.isMuted) "Микрофон выключен" else "Нажми «Сказать», чтобы говорить"
                    )
                }
            }
        }
    }

    private fun interruptAndStartListening() {
        val current = BridgeRepository.activeCall.value
        if (current.phase == CallPhase.IDLE) return

        if (current.phase == CallPhase.LISTENING && current.isSpeechDetected) {
            audioRecorder.finishNow()
            return
        }
        if (current.phase == CallPhase.LISTENING && !current.isMuted) {
            audioRecorder.forceStartSpeech()
            return
        }

        cancelScheduledListen()
        listenRetryCount = 0
        callAudio.stopAiAudio()
        if (!current.callId.startsWith("local_test_")) {
            sendWsJson(JSONObject().put("type", "call_interrupt").put("callId", current.callId))
        }
        if (current.isMuted) {
            BridgeRepository.updateCall { it.copy(isMuted = false) }
        }
        startCallListening()
    }

    private fun startCallListening() {
        cancelScheduledListen()
        val current = BridgeRepository.activeCall.value
        if (current.phase == CallPhase.IDLE || current.isMuted) return

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            BridgeRepository.updateCall {
                it.copy(phase = CallPhase.LISTENING, statusText = "Нет доступа к микрофону")
            }
            return
        }

        callAudio.prepareForListening()
        BridgeRepository.updateCall {
            it.copy(
                phase = CallPhase.LISTENING,
                statusText = "Слушаю тебя...",
                partialSpeech = "",
                micLevel = 0f,
                isSpeechDetected = false
            )
        }

        val lang = prefsStore.load().voiceLanguage
        audioRecorder.startVoiceTurn(
            autoVad = true,
            onReady = {
                listenRetryCount = 0
                val active = BridgeRepository.activeCall.value
                if (active.phase == CallPhase.LISTENING) {
                    BridgeRepository.updateCall { it.copy(statusText = "Слушаю тебя...") }
                }
            },
            onLevel = { level ->
                val active = BridgeRepository.activeCall.value
                if (active.phase == CallPhase.LISTENING) {
                    BridgeRepository.updateCall { it.copy(micLevel = level) }
                }
            },
            onSpeechStarted = {
                val active = BridgeRepository.activeCall.value
                if (active.phase == CallPhase.LISTENING) {
                    BridgeRepository.updateCall {
                        it.copy(statusText = "Слышу тебя...", isSpeechDetected = true)
                    }
                }
            },
            onAudioReady = { wavBase64 ->
                val active = BridgeRepository.activeCall.value
                if (active.phase == CallPhase.IDLE) return@startVoiceTurn
                if (wavBase64.isEmpty()) {
                    if (!active.isMuted) scheduleCallListening(200L)
                    return@startVoiceTurn
                }
                BridgeRepository.updateCall {
                    it.copy(
                        phase = CallPhase.AI_THINKING,
                        statusText = "Распознаю речь...",
                        micLevel = 0f,
                        isSpeechDetected = false
                    )
                }
                sendWsJson(
                    JSONObject()
                        .put("type", "call_audio_in")
                        .put("callId", active.callId)
                        .put("audioBase64", wavBase64)
                        .put("language", lang)
                        .put("target", prefsStore.load().selectedTarget)
                )
            },
            onError = { errMsg ->
                val active = BridgeRepository.activeCall.value
                if (active.phase != CallPhase.LISTENING || active.isMuted) return@startVoiceTurn
                if (listenRetryCount < 8) {
                    listenRetryCount++
                    BridgeRepository.updateCall { it.copy(statusText = "Перезапуск микрофона...") }
                    scheduleCallListening(500L)
                } else {
                    BridgeRepository.updateCall { it.copy(statusText = errMsg) }
                }
            }
        )
    }

    private fun toggleMuteInternal() {
        val nextMuted = !BridgeRepository.activeCall.value.isMuted
        cancelScheduledListen()
        BridgeRepository.updateCall {
            it.copy(
                isMuted = nextMuted,
                micLevel = 0f,
                isSpeechDetected = false,
                statusText = when {
                    nextMuted -> "Микрофон выключен"
                    it.phase == CallPhase.LISTENING -> "Слушаю тебя..."
                    it.phase == CallPhase.AI_SPEAKING -> "Говорю..."
                    else -> "Ожидаю ответ..."
                }
            )
        }
        if (nextMuted) {
            audioRecorder.stop()
        } else if (BridgeRepository.activeCall.value.phase == CallPhase.LISTENING) {
            listenRetryCount = 0
            startCallListening()
        }
    }

    private fun toggleSpeakerInternal() {
        val nextSpeaker = !BridgeRepository.activeCall.value.isSpeakerOn
        BridgeRepository.updateCall { it.copy(isSpeakerOn = nextSpeaker) }
        callAudio.setSpeakerphone(nextSpeaker)
    }

    private fun endCallInternal(notifyServer: Boolean) {
        val callId = BridgeRepository.activeCall.value.callId
        incomingCallOverlay.dismiss()
        cancelAcceptTimeout()
        pendingAcceptCallId = null
        cancelScheduledListen()
        listenRetryCount = 0
        notificationManager.cancel(NOTIF_ID_INCOMING_CALL)
        callAudio.stopRinging()
        audioRecorder.stop()
        callAudio.exitCallAudioMode()
        releaseWakeLock()
        if (notifyServer && callId.isNotEmpty() && !callId.startsWith("local_test_")) {
            sendWsJson(JSONObject().put("type", "call_end").put("callId", callId))
        }
        BridgeRepository.resetCall()
    }

    // ==================== Notifications ====================

    private fun buildServiceNotification(statusText: String): Notification {
        val openIntent = PendingIntent.getActivity(
            this,
            0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val accent = Color.parseColor(
            String.format("#%06X", 0xFFFFFF and BridgeRepository.identity.value.effectiveActor.colorHex.toInt())
        )
        return NotificationCompat.Builder(this, AgyPhoneApp.CHANNEL_SERVICE)
            .setSmallIcon(R.drawable.ic_phone_notif)
            .setColor(accent)
            .setContentTitle("AgyPhone · Project AGY")
            .setContentText(statusText)
            .setOngoing(true)
            .setSilent(true)
            .setContentIntent(openIntent)
            .build()
    }

    private fun updateServiceNotification(statusText: String) {
        notificationManager.notify(NOTIF_ID_SERVICE, buildServiceNotification(statusText))
    }

    private fun showIncomingCallNotification(
        callId: String,
        reason: String,
        actor: ActorId,
        chainLabel: String
    ) {
        val fsIntent = Intent(this, IncomingCallActivity::class.java).apply {
            addFlags(
                Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_ACTIVITY_SINGLE_TOP or
                    Intent.FLAG_ACTIVITY_CLEAR_TOP or
                    Intent.FLAG_ACTIVITY_REORDER_TO_FRONT
            )
            putExtra("callId", callId)
            putExtra("reason", reason)
            putExtra("actor", actor.wireId)
            putExtra("chainLabel", chainLabel)
        }
        val fullScreenIntent = PendingIntent.getActivity(
            this,
            200,
            fsIntent,
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val acceptPending = PendingIntent.getBroadcast(
            this,
            201,
            Intent(this, NotificationActionReceiver::class.java).apply {
                action = NotificationActionReceiver.ACTION_ACCEPT_CALL
                putExtra(NotificationActionReceiver.EXTRA_CALL_ID, callId)
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val declinePending = PendingIntent.getBroadcast(
            this,
            202,
            Intent(this, NotificationActionReceiver::class.java).apply {
                action = NotificationActionReceiver.ACTION_DECLINE_CALL
                putExtra(NotificationActionReceiver.EXTRA_CALL_ID, callId)
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val callerLabel = chainLabel.ifBlank { actor.displayName }
        val caller = Person.Builder()
            .setName(callerLabel)
            .setImportant(true)
            .build()
        val accent = Color.parseColor(String.format("#%06X", 0xFFFFFF and actor.colorHex.toInt()))

        val notif = try {
            NotificationCompat.Builder(this, AgyPhoneApp.CHANNEL_CALLS)
                .setSmallIcon(R.drawable.ic_phone_notif)
                .setColor(accent)
                .setColorized(true)
                .setContentTitle("$callerLabel звонит")
                .setContentText(reason)
                .setPriority(NotificationCompat.PRIORITY_MAX)
                .setCategory(NotificationCompat.CATEGORY_CALL)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                .setVibrate(longArrayOf(0)) // Do NOT use setSilent(true): it suppresses heads-up peeks on Android 14–16
                .setOnlyAlertOnce(false)
                .setOngoing(true)
                .setAutoCancel(false)
                .setContentIntent(fullScreenIntent)
                .setFullScreenIntent(fullScreenIntent, true)
                .setStyle(NotificationCompat.CallStyle.forIncomingCall(caller, declinePending, acceptPending))
                .build()
        } catch (_: Exception) {
            NotificationCompat.Builder(this, AgyPhoneApp.CHANNEL_CALLS)
                .setSmallIcon(R.drawable.ic_phone_notif)
                .setColor(accent)
                .setContentTitle("$callerLabel звонит")
                .setContentText(reason)
                .setPriority(NotificationCompat.PRIORITY_MAX)
                .setCategory(NotificationCompat.CATEGORY_CALL)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                .setVibrate(longArrayOf(0))
                .setOnlyAlertOnce(false)
                .setOngoing(true)
                .setContentIntent(fullScreenIntent)
                .setFullScreenIntent(fullScreenIntent, true)
                .addAction(R.drawable.ic_phone_notif, "Отклонить", declinePending)
                .addAction(R.drawable.ic_phone_notif, "Принять", acceptPending)
                .build()
        }

        try {
            notificationManager.notify(NOTIF_ID_INCOMING_CALL, notif)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to post incoming call notification", e)
        }
    }

    private fun showMessageNotification(msg: ChatMessage) {
        val scout = msg.actor == ActorId.AGYSCOUT
        val notificationId = if (scout) msg.id.hashCode() or 0x40000000 else NOTIF_ID_MESSAGE
        val openIntent = PendingIntent.getActivity(
            this,
            if (scout) notificationId else 300,
            Intent(this, MainActivity::class.java).apply {
                putExtra("open_scout", scout)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val remoteInput = RemoteInput.Builder(NotificationActionReceiver.KEY_TEXT_REPLY)
            .setLabel("Ответить агенту...")
            .build()

        val replyPending = PendingIntent.getBroadcast(
            this,
            if (scout) notificationId else 301,
            Intent(this, NotificationActionReceiver::class.java).apply {
                action = NotificationActionReceiver.ACTION_DIRECT_REPLY
                putExtra("reply_target", msg.actor.wireId)
                putExtra("notification_id", notificationId)
            },
            PendingIntent.FLAG_MUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )

        val replyAction = NotificationCompat.Action.Builder(
            R.drawable.ic_phone_notif,
            "Ответить",
            replyPending
        ).addRemoteInput(remoteInput).build()

        val title = msg.chainLabel.ifBlank { msg.sender.ifBlank { msg.actor.displayName } }
        val accent = Color.parseColor(String.format("#%06X", 0xFFFFFF and msg.actor.colorHex.toInt()))

        val notif = NotificationCompat.Builder(this, AgyPhoneApp.CHANNEL_MESSAGES)
            .setSmallIcon(R.drawable.ic_phone_notif)
            .setColor(accent)
            .setContentTitle(title)
            .setContentText(msg.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(msg.text))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_MESSAGE)
            .setAutoCancel(true)
            .setContentIntent(openIntent)
            .addAction(replyAction)
            .build()

        notificationManager.notify(notificationId, notif)
    }

    private fun parseScoutLogEntry(obj: JSONObject?): ScoutLogEntry? {
        if (obj == null) return null
        val id = obj.optString("id").ifBlank { return null }
        return ScoutLogEntry(
            id = id,
            ts = obj.optLong("ts", System.currentTimeMillis()),
            kind = obj.optString("kind", "info"),
            status = obj.optString("status", "ok"),
            summary = obj.optString("summary", ""),
            detail = obj.optString("detail", ""),
            target = obj.optString("target", ""),
            model = obj.optString("model", "")
        )
    }

    private fun parseScoutDelegation(obj: JSONObject?): ScoutDelegation? {
        if (obj == null) return null
        val id = obj.optString("id").ifBlank { return null }
        return ScoutDelegation(
            id = id,
            title = obj.optString("title", id),
            prompt = obj.optString("prompt", ""),
            reason = obj.optString("reason", ""),
            source = obj.optString("source", "scout"),
            status = obj.optString("status", "pending"),
            createdAt = obj.optLong("createdAt", 0L),
            updatedAt = obj.optLong("updatedAt", 0L),
            decidedBy = obj.optString("decidedBy", ""),
            result = obj.optString("result", "")
        )
    }

    private fun applyScoutSnapshot(scout: JSONObject?) {
        if (scout != null) {
            scout.optJSONArray("logs")?.let { arr ->
                val rows = (0 until arr.length()).mapNotNull { parseScoutLogEntry(arr.optJSONObject(it)) }
                BridgeRepository.setScoutLogs(rows)
            }
            scout.optJSONArray("delegations")?.let { arr ->
                val rows = (0 until arr.length()).mapNotNull { parseScoutDelegation(arr.optJSONObject(it)) }
                BridgeRepository.setScoutDelegations(rows)
            }
            scout.optJSONArray("topics")?.let { arr ->
                val rows = (0 until arr.length()).mapNotNull { idx ->
                    val o = arr.optJSONObject(idx) ?: return@mapNotNull null
                    val id = o.optString("id").ifBlank { return@mapNotNull null }
                    ScoutTopic(
                        id = id,
                        name = o.optString("name", id),
                        query = o.optString("query", ""),
                        reason = o.optString("reason", ""),
                        source = o.optString("source", "scout"),
                        status = o.optString("status", "proposed")
                    )
                }
                BridgeRepository.setScoutTopics(rows)
            }
            scout.optJSONObject("pcSummary")?.let { pc ->
                val disks = pc.optJSONArray("disks")
                val diskTxt = if (disks != null && disks.length() > 0) {
                    val d0 = disks.optJSONObject(0)
                    "${d0?.optString("drive")} ${d0?.optDouble("freeGb", 0.0)} GB"
                } else "—"
                val ram = if (pc.has("ramPercent") && !pc.isNull("ramPercent")) "${pc.optDouble("ramPercent")}%" else "?"
                val cpu = if (pc.has("cpuPercent") && !pc.isNull("cpuPercent")) "${pc.optDouble("cpuPercent")}%" else "?"
                val mb = pc.optDouble("reclaimableCandidateMb", 0.0)
                val storTxt = if (pc.optLong("lastPcScan", 0L) > 0L) {
                    val sz = if (mb >= 1024) String.format("%.1f GB", mb / 1024.0) else String.format("%.0f MB", mb)
                    "$sz · ${pc.optInt("largeFileCount", 0)} big"
                } else "—"
                val regTxt = if (pc.optLong("lastPcScan", 0L) > 0L) {
                    "${pc.optInt("orphanedRegistryCount", 0)} / ${pc.optInt("brokenStartupCount", 0)}"
                } else "—"
                BridgeRepository.setScoutPcSummary(ScoutPcSummary(diskTxt, "$ram / $cpu", storTxt, regTxt))
            }
        }
        val pendingCount = scout?.optInt("pendingDelegations", 0)
            ?: BridgeRepository.scoutDelegations.value.count { it.status == "pending" }
        BridgeRepository.updateRuntimeSettings {
            it.copy(
                scoutBusy = scout != null && (scout.optString("model").isNotBlank() || scout.optInt("queued") > 0),
                scoutPendingDelegations = pendingCount
            )
        }
    }

    private fun refreshScoutLogHttp() {
        val host = BridgeRepository.activeHost.value.ifBlank { prefsStore.load().serverUrl }
        val tok = prefsStore.load().pairingToken
        if (host.isBlank() || tok.isBlank()) return
        runCatching {
            val base = if (host.startsWith("http", true)) host.trimEnd('/') else "http://${host.trimEnd('/')}"
            val req = Request.Builder()
                .url("$base/api/scout/log?limit=200")
                .addHeader("Authorization", "Bearer $tok")
                .get()
                .build()
            pollHttpClient.newCall(req).execute().use { res ->
                if (!res.isSuccessful) return
                val body = res.body?.string().orEmpty()
                if (body.isBlank()) return
                val json = JSONObject(body)
                applyScoutSnapshot(json.optJSONObject("status") ?: json)
                json.optJSONArray("logs")?.let { arr ->
                    BridgeRepository.setScoutLogs((0 until arr.length()).mapNotNull { parseScoutLogEntry(arr.optJSONObject(it)) })
                }
            }
        }
    }
}
