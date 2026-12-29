package com.agyphone.app

import android.Manifest
import android.app.NotificationManager
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.PowerManager
import android.provider.Settings
import android.util.Base64
import android.util.Log
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
import java.io.ByteArrayOutputStream
import java.util.UUID
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.AppSettings
import com.agyphone.app.data.AppUpdater
import com.agyphone.app.data.BridgeRepository
import com.agyphone.app.data.CallPhase
import com.agyphone.app.data.ConnectionState
import com.agyphone.app.data.PendingImage
import com.agyphone.app.data.PrefsStore
import com.agyphone.app.data.ReadinessItem
import com.agyphone.app.data.ReadinessLevel
import com.agyphone.app.data.UpdateStatus
import com.agyphone.app.data.VoiceOption
import com.agyphone.app.service.AudioRecorderHelper
import com.agyphone.app.service.BridgeConnectionService
import com.agyphone.app.ui.CallScreen
import com.agyphone.app.ui.ChatScreen
import com.agyphone.app.ui.IncomingCallActivity
import com.agyphone.app.ui.SettingsScreen
import com.agyphone.app.ui.stringsForLang
import com.agyphone.app.ui.theme.AgyPhoneTheme
import com.journeyapps.barcodescanner.ScanContract
import com.journeyapps.barcodescanner.ScanOptions

class MainActivity : ComponentActivity() {
    private lateinit var prefsStore: PrefsStore
    private lateinit var chatRecorder: AudioRecorderHelper

    private var showSettings by mutableStateOf(false)
    private var isDictating by mutableStateOf(false)
    private var permissionRevision by mutableStateOf(0)
    private var pendingImages by mutableStateOf<List<PendingImage>>(emptyList())

    private val imagePickerLauncher = registerForActivityResult(
        ActivityResultContracts.PickMultipleVisualMedia(6)
    ) { uris ->
        if (uris.isEmpty()) return@registerForActivityResult
        val maxSlots = (6 - pendingImages.size).coerceAtLeast(0)
        if (maxSlots == 0) {
            Toast.makeText(this, stringsForLang(prefsStore.load().appLanguage).maxImagesToast, Toast.LENGTH_SHORT).show()
            return@registerForActivityResult
        }
        val toRead = uris.take(maxSlots)
        val appCtx = applicationContext
        Thread {
            val encodedList = mutableListOf<PendingImage>()
            for (uri in toRead) {
                val item = runCatching {
                    val maxSide = 1280
                    val boundsOpts = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                    appCtx.contentResolver.openInputStream(uri)?.use {
                        BitmapFactory.decodeStream(it, null, boundsOpts)
                        Unit
                    } ?: return@runCatching null
                    val maxDim = maxOf(boundsOpts.outWidth, boundsOpts.outHeight).coerceAtLeast(1)
                    var sample = 1
                    while (maxDim / sample > maxSide * 2) sample *= 2
                    val decodeOpts = BitmapFactory.Options().apply { inSampleSize = sample }
                    val orig = appCtx.contentResolver.openInputStream(uri)?.use {
                        BitmapFactory.decodeStream(it, null, decodeOpts)
                    } ?: return@runCatching null
                    var bmp = orig
                    try {
                        val scale = minOf(1f, maxSide.toFloat() / maxOf(orig.width, orig.height).coerceAtLeast(1))
                        if (scale < 0.99f) {
                            bmp = Bitmap.createScaledBitmap(
                                orig,
                                (orig.width * scale).toInt().coerceAtLeast(1),
                                (orig.height * scale).toInt().coerceAtLeast(1),
                                true
                            )
                        }
                        val out = ByteArrayOutputStream()
                        bmp.compress(Bitmap.CompressFormat.JPEG, 80, out)
                        val bytes = out.toByteArray()
                        PendingImage(
                            id = UUID.randomUUID().toString(),
                            bytes = bytes,
                            base64 = Base64.encodeToString(bytes, Base64.NO_WRAP),
                            mime = "image/jpeg"
                        )
                    } finally {
                        if (bmp !== orig) bmp.recycle()
                        orig.recycle()
                    }
                }.getOrNull()
                if (item != null) encodedList.add(item)
            }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                if (encodedList.isNotEmpty()) {
                    pendingImages = (pendingImages + encodedList).take(6)
                    if (uris.size > maxSlots) {
                        Toast.makeText(this, stringsForLang(prefsStore.load().appLanguage).maxImagesToast, Toast.LENGTH_SHORT).show()
                    }
                } else {
                    Toast.makeText(this, "Не удалось прочитать изображение", Toast.LENGTH_SHORT).show()
                }
            }
        }.start()
    }

    private val permissionsLauncher = registerForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions()
    ) {
        permissionRevision++
    }

    private val qrLauncher = registerForActivityResult(ScanContract()) { result ->
        val contents = result.contents ?: return@registerForActivityResult
        applyPairingUri(contents)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        prefsStore = PrefsStore(this)
        chatRecorder = AudioRecorderHelper()

        handleIncomingIntent(intent)
        requestNecessaryPermissions()
        BridgeConnectionService.start(this)

        setContent {
            val settings by BridgeRepository.settings.collectAsStateWithLifecycle()
            AgyPhoneTheme(appTheme = settings.appTheme, appLanguage = settings.appLanguage) {
                val connectionState by BridgeRepository.connectionState.collectAsStateWithLifecycle()
                val connectionError by BridgeRepository.connectionError.collectAsStateWithLifecycle()
                val activeHost by BridgeRepository.activeHost.collectAsStateWithLifecycle()
                val messages by BridgeRepository.messages.collectAsStateWithLifecycle()
                val streamingText by BridgeRepository.streamingText.collectAsStateWithLifecycle()
                val agentStatus by BridgeRepository.agentStatus.collectAsStateWithLifecycle()
                val activeCall by BridgeRepository.activeCall.collectAsStateWithLifecycle()
                val identity by BridgeRepository.identity.collectAsStateWithLifecycle()
                val runtimeSettings by BridgeRepository.runtimeSettings.collectAsStateWithLifecycle()
                val ttsReady by BridgeRepository.ttsReady.collectAsStateWithLifecycle()
                val scoutLogs by BridgeRepository.scoutLogs.collectAsStateWithLifecycle()
                val scoutDelegations by BridgeRepository.scoutDelegations.collectAsStateWithLifecycle()
                val scoutTopics by BridgeRepository.scoutTopics.collectAsStateWithLifecycle()
                val scoutPcSummary by BridgeRepository.scoutPcSummary.collectAsStateWithLifecycle()
                val updateState by AppUpdater.state.collectAsStateWithLifecycle()

                LaunchedEffect(connectionState, activeHost, settings.pairingToken) {
                    if (connectionState == ConnectionState.CONNECTED && activeHost.isNotBlank() && settings.pairingToken.isNotBlank()) {
                        AppUpdater.checkOnceForHost(this@MainActivity, activeHost, settings.pairingToken)
                    }
                }
                LaunchedEffect(connectionState, runtimeSettings.agyScoutEnabled, runtimeSettings.agyPhoneEnabled, runtimeSettings.agyDiveEnabled, runtimeSettings.agyQuickTaskEnabled, settings.selectedTarget) {
                    val cur = settings.selectedTarget.lowercase()
                    val invalid = (cur == "agyscout" && connectionState == ConnectionState.CONNECTED &&
                        (!runtimeSettings.agyScoutEnabled || !runtimeSettings.agyPhoneEnabled)) ||
                        (cur == "agydive" && !runtimeSettings.agyDiveEnabled) ||
                        ((cur == "nevada_silent" || cur == "nevada" || cur == "agyquicktask") && !runtimeSettings.agyQuickTaskEnabled)
                    if (invalid) {
                        val updated = prefsStore.updateTarget(ActorId.ANTIGRAVITY.wireId)
                        BridgeRepository.updateSettings(updated)
                    }
                }
                val handleInstallUpdate: () -> Unit = {
                    val host = activeHost.ifBlank { settings.serverUrl }
                    when (updateState.status) {
                        UpdateStatus.NEEDS_PERMISSION, UpdateStatus.READY_TO_INSTALL ->
                            if (!AppUpdater.triggerInstallOrPermission(this@MainActivity)) AppUpdater.downloadAndInstall(this@MainActivity, host, settings.pairingToken)
                        else ->
                            AppUpdater.downloadAndInstall(this@MainActivity, host, settings.pairingToken)
                    }
                }

                // Recompute diagnostics whenever permissionRevision, connection or TTS updates
                val rev = permissionRevision
                val readiness = buildReadinessItems(
                    connectionState = connectionState,
                    ttsReady = ttsReady,
                    revision = rev
                )
                val fullScreenOk = readiness.firstOrNull { it.id == "fullscreen" }?.level == ReadinessLevel.OK
                val needsFix = readiness.any {
                    it.fixable && it.level != ReadinessLevel.OK && (
                        it.id in setOf("notifications", "fullscreen", "battery", "mic", "dnd") ||
                            (it.id == "overlay" && !fullScreenOk)
                        )
                }

                // Android Back gesture / button closes Settings instead of exiting the whole app
                BackHandler(enabled = showSettings && (activeCall.phase == CallPhase.IDLE || activeCall.phase == CallPhase.RINGING_INCOMING)) {
                    showSettings = false
                }

                if (activeCall.phase != CallPhase.IDLE && activeCall.phase != CallPhase.RINGING_INCOMING) {
                    CallScreen(
                        call = activeCall,
                        onToggleMute = { BridgeConnectionService.toggleMute(this) },
                        onToggleSpeaker = { BridgeConnectionService.toggleSpeaker(this) },
                        onInterruptListen = { BridgeConnectionService.interruptAndListen(this) },
                        onEndCall = { BridgeConnectionService.endCall(this) }
                    )
                } else if (showSettings) {
                    SettingsScreen(
                        settings = settings,
                        runtimeSettings = runtimeSettings,
                        readinessItems = readiness,
                        activeHost = activeHost,
                        updateState = updateState,
                        onCheckUpdate = {
                            val host = activeHost.ifBlank { settings.serverUrl }
                            AppUpdater.checkForUpdates(this@MainActivity, host, settings.pairingToken, manual = true)
                        },
                        onInstallUpdate = handleInstallUpdate,
                        onBack = { showSettings = false },
                        onScanQr = { launchQrScanner() },
                        onSave = { updated, voiceEdited ->
                            val onlyThemeOrLang = (updated.appTheme != settings.appTheme || updated.appLanguage != settings.appLanguage) &&
                                updated.copy(appTheme = settings.appTheme, appLanguage = settings.appLanguage) == settings
                            prefsStore.save(updated)
                            BridgeRepository.updateSettings(updated)
                            val voiceOpt = if (voiceEdited) VoiceOption.find(updated.voiceName) else null
                            val nameChanged = updated.assistantName.isNotBlank() && updated.assistantName != runtimeSettings.assistantName.ifBlank { settings.assistantName }
                            BridgeConnectionService.updateRemoteSettings(
                                this,
                                voiceName = if (voiceEdited) updated.voiceName else null,
                                ttsProvider = voiceOpt?.provider,
                                target = updated.selectedTarget.takeUnless { it == "agyscout" },
                                assistantName = if (nameChanged) updated.assistantName else null
                            )
                            if (!onlyThemeOrLang) {
                                BridgeConnectionService.reconnect(this)
                                showSettings = false
                                Toast.makeText(this, stringsForLang(updated.appLanguage).connectingToast, Toast.LENGTH_SHORT).show()
                            }
                        },
                        onFixReadinessItem = { id -> fixReadinessItem(id) },
                        onTestCall = {
                            BridgeConnectionService.triggerTestCall(this)
                        }
                    )
                } else {
                    ChatScreen(
                        connectionState = connectionState,
                        connectionError = connectionError,
                        activeHost = activeHost,
                        pairingToken = settings.pairingToken,
                        isPaired = settings.isPaired,
                        identity = identity,
                        runtimeSettings = runtimeSettings,
                        selectedTarget = settings.selectedTarget,
                        messages = messages,
                        streamingText = if (settings.selectedTarget == "agyscout") "" else streamingText,
                        agentStatus = if (settings.selectedTarget == "agyscout") {
                            if (runtimeSettings.scoutBusy) "AgyScout…" else ""
                        } else agentStatus,
                        isDictating = isDictating,
                        pendingImages = if (settings.selectedTarget == "agyscout") emptyList() else pendingImages,
                        scoutLogs = scoutLogs,
                        scoutDelegations = scoutDelegations,
                        onDecideScoutDelegation = { id, approve ->
                            BridgeConnectionService.decideScoutDelegation(this, id, approve)
                        },
                        onRefreshScoutLog = {
                            BridgeConnectionService.refreshScoutLog(this)
                        },
                        scoutTopics = scoutTopics,
                        scoutPcSummary = scoutPcSummary,
                        onScanScoutNow = {
                            BridgeConnectionService.scanScoutNow(this)
                        },
                        onScoutTopicAction = { action, id, name ->
                            BridgeConnectionService.scoutTopicAction(this, action, id, name)
                        },
                        needsCallReadinessFix = needsFix,
                        updateState = updateState,
                        onInstallUpdate = handleInstallUpdate,
                        onSelectTarget = { actor ->
                            val updated = prefsStore.updateTarget(actor.wireId)
                            BridgeRepository.updateSettings(updated)
                            if (actor != ActorId.AGYSCOUT) BridgeConnectionService.updateRemoteSettings(
                                this,
                                target = actor.wireId
                            )
                        },
                        onTogglePcSilent = {
                            val nextSilent = !runtimeSettings.pcSilent
                            BridgeRepository.updateRuntimeSettings { it.copy(pcSilent = nextSilent) }
                            BridgeConnectionService.updateRemoteSettings(this, pcSilent = nextSilent)
                        },
                        onSendMessage = { text ->
                            val imgs = if (settings.selectedTarget == "agyscout") emptyList() else pendingImages
                            val s = stringsForLang(settings.appLanguage)
                            val sendText = text.ifBlank {
                                when (imgs.size) {
                                    0 -> ""
                                    1 -> s.imageAttachedFallback
                                    else -> s.multiImageFallback(imgs.size)
                                }
                            }
                            if (sendText.isNotBlank() || imgs.isNotEmpty()) {
                                BridgeConnectionService.sendChat(
                                    this,
                                    sendText,
                                    fromVoice = false,
                                    target = settings.selectedTarget,
                                    images = imgs.map { it.base64 to it.mime }
                                )
                                if (imgs.isNotEmpty()) pendingImages = emptyList()
                            }
                        },
                        onPickImage = {
                            if (pendingImages.size >= 6) {
                                Toast.makeText(this, stringsForLang(settings.appLanguage).maxImagesToast, Toast.LENGTH_SHORT).show()
                            } else {
                                imagePickerLauncher.launch(
                                    PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly)
                                )
                            }
                        },
                        onRemoveImage = { imgId ->
                            pendingImages = pendingImages.filterNot { it.id == imgId }
                        },
                        onToggleDictation = { toggleChatDictation() },
                        onStartCall = {
                            if (ensureMicPermission()) {
                                BridgeConnectionService.startOutgoingCall(this, settings.selectedTarget)
                            }
                        },
                        onNewConversation = {
                            BridgeConnectionService.newConversation(this)
                        },
                        onClearAgyPhone = {
                            BridgeConnectionService.clearAllHistory(this)
                        },
                        onOpenSettings = {
                            permissionRevision++
                            showSettings = true
                        },
                        onScanQr = { launchQrScanner() }
                    )
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        handleIncomingIntent(intent)
    }

    override fun onResume() {
        super.onResume()
        BridgeRepository.isAppInForeground = true
        permissionRevision++
        AppUpdater.resumePendingInstall(this)
        BridgeConnectionService.start(this)
    }

    override fun onPause() {
        super.onPause()
        BridgeRepository.isAppInForeground = false
        if (isDictating) {
            chatRecorder.stop()
            isDictating = false
        }
    }

    override fun onDestroy() {
        chatRecorder.stop()
        super.onDestroy()
    }

    private fun handleIncomingIntent(intent: Intent?) {
        if (intent == null) return

        if (intent.hasExtra("open_scout")) {
            showSettings = false
            BridgeRepository.updateSettings(prefsStore.updateTarget(if (intent.getBooleanExtra("open_scout", false)) ActorId.AGYSCOUT.wireId else ActorId.ANTIGRAVITY.wireId))
            intent.removeExtra("open_scout")
        }
        // Handle notification / action tap for active or ringing call
        if (intent.getBooleanExtra("open_call", false)) {
            showSettings = false
            val call = BridgeRepository.activeCall.value
            if (call.phase == CallPhase.RINGING_INCOMING) {
                val incIntent = Intent(this, IncomingCallActivity::class.java).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
                    putExtra("callId", intent.getStringExtra("callId").orEmpty().ifEmpty { call.callId })
                    putExtra("reason", call.reason)
                    putExtra("actor", call.effectiveActor.wireId)
                    putExtra("chainLabel", call.displayChain)
                }
                startActivity(incIntent)
            }
            intent.removeExtra("open_call")
        }

        // Support both agyphone://pair and projectagy://pair deep links
        val data = intent.data ?: return
        val scheme = data.scheme?.lowercase()
        if ((scheme == "agyphone" || scheme == "projectagy") && data.host?.lowercase() == "pair") {
            confirmDeepLinkPairing(data.toString())
            intent.data = null
        }
    }

    private fun confirmDeepLinkPairing(raw: String) {
        val uri = runCatching { Uri.parse(raw) }.getOrNull() ?: return
        val url = uri.getQueryParameter("url").orEmpty()
        val token = uri.getQueryParameter("token").orEmpty()
        if (url.isBlank() || token.isBlank()) {
            Toast.makeText(this, stringsForLang(prefsStore.load().appLanguage).invalidQrToast, Toast.LENGTH_SHORT).show()
            return
        }
        val normalized = AppSettings.normalizeHost(url)
        android.app.AlertDialog.Builder(this)
            .setTitle("Project AGY")
            .setMessage("Привязать AgyPhone к серверу?\n$normalized")
            .setPositiveButton("Да") { _, _ -> applyPairingUri(raw) }
            .setNegativeButton("Отмена", null)
            .show()
    }

    private fun applyPairingUri(raw: String) {
        try {
            val uri = Uri.parse(raw)
            val url = uri.getQueryParameter("url")
            val token = uri.getQueryParameter("token")
            if (url.isNullOrBlank() || token.isNullOrBlank()) {
                Toast.makeText(this, stringsForLang(prefsStore.load().appLanguage).invalidQrToast, Toast.LENGTH_SHORT).show()
                return
            }

            val mergedHosts = LinkedHashSet<String>()
            mergedHosts.add(AppSettings.normalizeHost(url))
            listOf("hosts", "alt", "fallback").forEach { key ->
                uri.getQueryParameter(key)
                    ?.split(",")
                    ?.map { AppSettings.normalizeHost(it) }
                    ?.filter { it.isNotBlank() }
                    ?.let { mergedHosts.addAll(it) }
            }
            listOf("lan", "vpn", "publicUrl", "public_url").forEach { key ->
                uri.getQueryParameter(key)
                    ?.takeIf { it.isNotBlank() }
                    ?.let { mergedHosts.add(AppSettings.normalizeHost(it)) }
            }

            val updated = prefsStore.load().copy(
                serverUrl = AppSettings.normalizeHost(url),
                candidateHosts = mergedHosts.toList(),
                pairingToken = token.trim()
            )
            prefsStore.save(updated)
            BridgeRepository.updateSettings(updated)
            BridgeConnectionService.reconnect(this)
            showSettings = false
            Toast.makeText(
                this,
                "Привязано! Хостов: ${mergedHosts.size}",
                Toast.LENGTH_SHORT
            ).show()
        } catch (_: Exception) {
            Toast.makeText(this, "Не удалось прочитать QR-код", Toast.LENGTH_SHORT).show()
        }
    }

    private fun launchQrScanner() {
        val options = ScanOptions().apply {
            setDesiredBarcodeFormats(ScanOptions.QR_CODE)
            setPrompt("Наведи камеру на QR-код привязки на экране Project AGY")
            setBeepEnabled(true)
            setOrientationLocked(true)
        }
        qrLauncher.launch(options)
    }

    private fun toggleChatDictation() {
        if (isDictating) {
            chatRecorder.finishNow()
            isDictating = false
            return
        }
        if (!ensureMicPermission()) return
        isDictating = true
        val target = prefsStore.load().selectedTarget
        chatRecorder.startVoiceTurn(
            autoVad = false,
            onAudioReady = { wavB64 ->
                isDictating = false
                if (wavB64.isNotBlank()) {
                    BridgeConnectionService.sendChatAudio(this, wavB64, target = target)
                }
            },
            onError = {
                isDictating = false
            }
        )
    }

    private fun ensureMicPermission(): Boolean {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO)
            == PackageManager.PERMISSION_GRANTED
        ) {
            return true
        }
        permissionsLauncher.launch(arrayOf(Manifest.permission.RECORD_AUDIO))
        Toast.makeText(this, "Разрешите доступ к микрофону для звонков", Toast.LENGTH_SHORT).show()
        return false
    }

    private fun requestNecessaryPermissions() {
        val needed = mutableListOf<String>()
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            needed.add(Manifest.permission.RECORD_AUDIO)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            needed.add(Manifest.permission.POST_NOTIFICATIONS)
        }
        if (needed.isNotEmpty()) {
            permissionsLauncher.launch(needed.toTypedArray())
        }
    }

    @Suppress("UNUSED_PARAMETER")
    private fun buildReadinessItems(
        connectionState: ConnectionState,
        ttsReady: Boolean,
        revision: Int
    ): List<ReadinessItem> {
        val nm = getSystemService(NotificationManager::class.java)
        val pm = getSystemService(PowerManager::class.java)

        val notifGranted = (nm?.areNotificationsEnabled() == true) && (
            Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED
            )
        val fullScreenGranted = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            nm?.canUseFullScreenIntent() == true
        } else true
        val overlayGranted = Settings.canDrawOverlays(this)
        val batteryUnrestricted = pm?.isIgnoringBatteryOptimizations(packageName) == true
        val dndAccessGranted = nm?.isNotificationPolicyAccessGranted == true
        val callChannelBypassDnd = try {
            nm?.getNotificationChannel(AgyPhoneApp.CHANNEL_CALLS)?.canBypassDnd() == true
        } catch (_: Exception) {
            false
        }
        val micGranted = ContextCompat.checkSelfPermission(
            this,
            Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

        return listOf(
            ReadinessItem(
                id = "notifications",
                title = "Уведомления",
                detail = if (notifGranted) "Разрешены" else "Выключены — звонки не покажутся",
                level = if (notifGranted) ReadinessLevel.OK else ReadinessLevel.ERROR,
                fixable = true
            ),
            ReadinessItem(
                id = "fullscreen",
                title = "Полноэкранные звонки",
                detail = if (fullScreenGranted) "Разрешено (экран блокировки)" else "Запрещено на Android 14+",
                level = if (fullScreenGranted) ReadinessLevel.OK else ReadinessLevel.ERROR,
                fixable = true
            ),
            ReadinessItem(
                id = "overlay",
                title = "Поверх других окон",
                detail = if (overlayGranted) {
                    "Разрешено"
                } else {
                    "Необязательно. Если серый (Android 13+/Pixel): О приложении → ⋮ → Разрешить ограниченные настройки"
                },
                level = if (overlayGranted) ReadinessLevel.OK else ReadinessLevel.WARN,
                fixable = true
            ),
            ReadinessItem(
                id = "battery",
                title = "Без экономии батареи",
                detail = if (batteryUnrestricted) "Фон не ограничен" else "Android может усыплять связь",
                level = if (batteryUnrestricted) ReadinessLevel.OK else ReadinessLevel.WARN,
                fixable = true
            ),
            ReadinessItem(
                id = "dnd",
                title = "Обход «Не беспокоить» (DND)",
                detail = when {
                    callChannelBypassDnd -> "Канал звонков обходит DND"
                    dndAccessGranted -> "Доступ есть — проверь канал звонков"
                    else -> "Разреши, чтобы звонки проходили ночью"
                },
                level = if (callChannelBypassDnd) ReadinessLevel.OK else ReadinessLevel.WARN,
                fixable = true
            ),
            ReadinessItem(
                id = "mic",
                title = "Микрофон",
                detail = if (micGranted) "Доступ выдан" else "Нужен для голосовых звонков",
                level = if (micGranted) ReadinessLevel.OK else ReadinessLevel.ERROR,
                fixable = true
            ),
            ReadinessItem(
                id = "bridge",
                title = "Связь с Project AGY (ПК)",
                detail = when (connectionState) {
                    ConnectionState.CONNECTED -> "WebSocket подключён"
                    ConnectionState.CONNECTING -> "Подключаюсь..."
                    ConnectionState.AUTH_ERROR -> "Ошибка токена — перепривяжи QR"
                    ConnectionState.DISCONNECTED -> "Нет соединения WebSocket"
                },
                level = when (connectionState) {
                    ConnectionState.CONNECTED -> ReadinessLevel.OK
                    ConnectionState.CONNECTING -> ReadinessLevel.WARN
                    else -> ReadinessLevel.ERROR
                },
                fixable = false
            ),
            ReadinessItem(
                id = "tts",
                title = "Голосовой движок телефона",
                detail = if (ttsReady) "Резервный TTS готов" else "Инициализация / отсутствует пакет речи",
                level = if (ttsReady) ReadinessLevel.OK else ReadinessLevel.WARN,
                fixable = false
            )
        )
    }

    private fun fixReadinessItem(id: String) {
        when (id) {
            "notifications" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
                    ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                ) {
                    permissionsLauncher.launch(arrayOf(Manifest.permission.POST_NOTIFICATIONS))
                } else {
                    safeStart(
                        Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).apply {
                            putExtra(Settings.EXTRA_APP_PACKAGE, packageName)
                        }
                    )
                }
            }
            "fullscreen" -> {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    safeStart(
                        Intent(
                            Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT,
                            Uri.parse("package:$packageName")
                        )
                    )
                } else {
                    openAppDetailsSettings()
                }
            }
            "overlay" -> {
                Toast.makeText(
                    this,
                    "Если переключатель серый: нажми «О приложении» → ⋮ → «Разрешить ограниченные настройки»",
                    Toast.LENGTH_LONG
                ).show()
                safeStart(
                    Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:$packageName")
                    )
                )
            }
            "app_info" -> openAppDetailsSettings()
            "battery" -> {
                safeStart(
                    Intent(
                        Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                        Uri.parse("package:$packageName")
                    ),
                    fallback = Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS)
                )
            }
            "dnd" -> {
                safeStart(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
            }
            "mic" -> ensureMicPermission()
        }
    }

    private fun safeStart(intent: Intent, fallback: Intent? = null) {
        try {
            startActivity(intent)
        } catch (e: Exception) {
            Log.w("MainActivity", "Failed to start settings intent: ${intent.action}", e)
            if (fallback != null) {
                try {
                    startActivity(fallback)
                    return
                } catch (fallbackErr: Exception) {
                    Log.w("MainActivity", "Failed to start fallback intent: ${fallback.action}", fallbackErr)
                }
            }
            openAppDetailsSettings()
        }
    }

    private fun openAppDetailsSettings() {
        try {
            startActivity(
                Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))
            )
        } catch (e: Exception) {
            Log.w("MainActivity", "Failed to open app details settings", e)
        }
    }
}
