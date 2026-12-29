package com.agyphone.app.ui

import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.util.Base64
import android.widget.VideoView
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.OpenInNew
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.Add
import androidx.compose.material.icons.rounded.AddComment
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.DeleteSweep
import androidx.compose.material.icons.rounded.Image
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.Pause
import androidx.compose.material.icons.rounded.PlayArrow
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Replay
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.FileProvider
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.Request
import java.io.File
import java.time.Instant
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.util.concurrent.TimeUnit
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.ActorIdentity
import com.agyphone.app.data.ChatAttachment
import com.agyphone.app.data.ChatMessage
import com.agyphone.app.data.CleartextPolicy
import com.agyphone.app.data.ConnectionState
import com.agyphone.app.data.PendingImage
import com.agyphone.app.data.ScoutDelegation
import com.agyphone.app.data.ScoutLogEntry
import com.agyphone.app.data.ScoutPcSummary
import com.agyphone.app.data.ScoutTopic
import com.agyphone.app.data.ServerRuntimeSettings
import com.agyphone.app.data.UpdateState
import com.agyphone.app.data.UpdateStatus
import com.agyphone.app.ui.theme.BorderSubtle
import com.agyphone.app.ui.theme.CallGreen
import com.agyphone.app.ui.theme.HangupRed
import com.agyphone.app.ui.theme.SurfaceCard
import com.agyphone.app.ui.theme.SurfaceDark
import com.agyphone.app.ui.theme.TextPrimary
import com.agyphone.app.ui.theme.TextSecondary
import com.agyphone.app.ui.theme.UserBubble
import com.agyphone.app.ui.theme.WarnAmber
import com.agyphone.app.ui.theme.accentColor
import java.util.Locale

private val CHAT_TIME_FORMATTER: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm")
private val LOG_TIME_FORMATTER: DateTimeFormatter = DateTimeFormatter.ofPattern("HH:mm:ss")

@Composable
fun ChatScreen(
    connectionState: ConnectionState,
    connectionError: String,
    activeHost: String,
    pairingToken: String,
    isPaired: Boolean,
    identity: ActorIdentity,
    runtimeSettings: ServerRuntimeSettings,
    selectedTarget: String,
    messages: List<ChatMessage>,
    streamingText: String,
    agentStatus: String,
    isDictating: Boolean,
    pendingImages: List<PendingImage> = emptyList(),
    scoutLogs: List<ScoutLogEntry> = emptyList(),
    scoutDelegations: List<ScoutDelegation> = emptyList(),
    onDecideScoutDelegation: (String, Boolean) -> Unit = { _, _ -> },
    onRefreshScoutLog: () -> Unit = {},
    scoutTopics: List<ScoutTopic> = emptyList(),
    scoutPcSummary: ScoutPcSummary = ScoutPcSummary(),
    onScanScoutNow: () -> Unit = {},
    onScoutTopicAction: (String, String, String) -> Unit = { _, _, _ -> },
    needsCallReadinessFix: Boolean,
    updateState: UpdateState,
    onInstallUpdate: () -> Unit,
    onSelectTarget: (ActorId) -> Unit,
    onTogglePcSilent: () -> Unit,
    onSendMessage: (String) -> Unit,
    onPickImage: () -> Unit = {},
    onRemoveImage: (String) -> Unit = {},
    onToggleDictation: () -> Unit,
    onStartCall: () -> Unit,
    onNewConversation: () -> Unit,
    onClearAgyPhone: () -> Unit,
    onOpenSettings: () -> Unit,
    onScanQr: () -> Unit
) {
    val s = LocalStrings.current
    val scout = selectedTarget == "agyscout"
    var inputText by remember(scout) { mutableStateOf("") }
    var showClearDialog by remember { mutableStateOf(false) }
    var showScoutLogDialog by remember { mutableStateOf(false) }
    var showScoutRequestsDialog by remember { mutableStateOf(false) }
    var showScoutTopicsDialog by remember { mutableStateOf(false) }
    var newTopicText by remember { mutableStateOf("") }
    var scoutLogFilter by remember { mutableStateOf("all") }
    val pendingDelegations = remember(scoutDelegations) {
        scoutDelegations.filter { it.status == "pending" }
    }
    val proposedTopics = remember(scoutTopics) {
        scoutTopics.filter { it.status == "proposed" }
    }
    val listState = rememberLazyListState()
    val visibleMessages = remember(messages, scout, runtimeSettings.agyDiveEnabled, runtimeSettings.agyQuickTaskEnabled) {
        val filtered = messages.filter { msg ->
            if (scout || msg.actor == ActorId.AGYSCOUT) return@filter scout && msg.actor == ActorId.AGYSCOUT
            val isDive = msg.actor == ActorId.AGYDIVE || msg.diveStep != null || msg.chainLabel.contains("AGYDIVE", ignoreCase = true)
            val isQt = msg.actor == ActorId.NEVADA || msg.actor == ActorId.NEVADA_SILENT || msg.chainLabel.contains("AGYQUICKTASK", ignoreCase = true)
            when {
                isDive && !runtimeSettings.agyDiveEnabled -> false
                isQt && !isDive && !runtimeSettings.agyQuickTaskEnabled -> false
                else -> true
            }
        }
        if (scout) filtered.sortedBy { it.timestamp } else filtered
    }
    val targetActor = ActorId.fromWire(selectedTarget, selectedTarget == "nevada_silent")
    val targetAccent by animateColorAsState(
        targetValue = targetActor.accentColor(),
        animationSpec = tween(250),
        label = "targetAccent"
    )

    LaunchedEffect(scout, visibleMessages.isNotEmpty()) {
        val total = visibleMessages.size + (if (streamingText.isNotEmpty() || agentStatus.isNotEmpty()) 1 else 0)
        if (total > 0) {
            listState.scrollToItem(total - 1)
        }
    }
    LaunchedEffect(scout, visibleMessages.lastOrNull()?.id, streamingText.length, agentStatus) {
        val total = visibleMessages.size + (if (streamingText.isNotEmpty() || agentStatus.isNotEmpty()) 1 else 0)
        if (total > 0) {
            if (!scout || visibleMessages.lastOrNull()?.role == "user") {
                listState.animateScrollToItem(total - 1)
            }
        }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(MaterialTheme.colorScheme.background)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
    ) {
        // Global Actor Identity Banner
        GlobalActorBanner(
            identity = identity,
            connectionState = connectionState,
            connectionError = connectionError,
            activeHost = activeHost,
            runtimeSettings = runtimeSettings,
            agentStatus = agentStatus
        )

        // Compact Top Action Bar
        Surface(
            color = MaterialTheme.colorScheme.surface,
            modifier = Modifier.fillMaxWidth()
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 12.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "AgyPhone",
                    color = TextPrimary,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.Bold,
                    modifier = Modifier.weight(1f)
                )

                if (!scout) FilledIconButton(
                    onClick = onStartCall,
                    enabled = connectionState == ConnectionState.CONNECTED,
                    shape = CircleShape,
                    colors = IconButtonDefaults.filledIconButtonColors(
                        containerColor = CallGreen,
                        contentColor = Color(0xFF041B0B),
                        disabledContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                        disabledContentColor = TextSecondary
                    ),
                    modifier = Modifier.size(38.dp)
                ) {
                    Icon(
                        imageVector = Icons.Rounded.Call,
                        contentDescription = s.callAgentCd,
                        modifier = Modifier.size(20.dp)
                    )
                }

                if (!scout) IconButton(onClick = onNewConversation) {
                    Icon(
                        imageVector = Icons.Rounded.AddComment,
                        contentDescription = s.newChatCd,
                        tint = TextSecondary
                    )
                }

                IconButton(onClick = { showClearDialog = true }) {
                    Icon(
                        imageVector = Icons.Rounded.DeleteSweep,
                        contentDescription = s.clearPhoneCd,
                        tint = TextSecondary
                    )
                }

                IconButton(onClick = onOpenSettings) {
                    Icon(
                        imageVector = Icons.Rounded.Settings,
                        contentDescription = s.settingsCd,
                        tint = TextSecondary
                    )
                }
            }
        }

        // Quick Mode Switcher Pill Bar
        QuickModeSwitcherBar(
            selectedTarget = selectedTarget,
            pcSilent = runtimeSettings.pcSilent,
            agyQuickTaskEnabled = runtimeSettings.agyQuickTaskEnabled,
            agyDiveEnabled = runtimeSettings.agyDiveEnabled,
            agyScoutEnabled = runtimeSettings.agyScoutEnabled && runtimeSettings.agyPhoneEnabled,
            onSelectTarget = onSelectTarget,
            onTogglePcSilent = onTogglePcSilent
        )

        if (scout) {
            Row(
                Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 12.dp),
                horizontalArrangement = Arrangement.spacedBy(14.dp)
            ) {
                val en = s.langCode == "en"
                Text(if (en) "+ Task" else "+ Задача", color = targetAccent, fontSize = 13.sp,
                    modifier = Modifier.clickable { inputText = "/task " + inputText.removePrefix("/task ") }.padding(vertical = 8.dp))
                Text(s.scoutScanBtn, color = CallGreen, fontSize = 13.sp, fontWeight = FontWeight.Medium,
                    modifier = Modifier.clickable { onScanScoutNow() }.padding(vertical = 8.dp))
                Text(s.scoutLogBtn, color = targetAccent, fontSize = 13.sp,
                    modifier = Modifier.clickable {
                        onRefreshScoutLog()
                        showScoutLogDialog = true
                    }.padding(vertical = 8.dp))
                Text(if (en) "Tasks" else "Задачи", color = targetAccent, fontSize = 13.sp,
                    modifier = Modifier.clickable { onSendMessage("/tasks") }.padding(vertical = 8.dp))
                Text(if (en) "Stop ID" else "Стоп ID", color = targetAccent, fontSize = 13.sp,
                    modifier = Modifier.clickable { inputText = "/stop " }.padding(vertical = 8.dp))
            }
        }

        if (!runtimeSettings.agyPhoneEnabled) {
            Surface(
                color = WarnAmber.copy(alpha = 0.16f),
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    text = s.phonePausedBanner,
                    color = WarnAmber,
                    fontSize = 11.5.sp,
                    modifier = Modifier.padding(horizontal = 12.dp, vertical = 6.dp)
                )
            }
        }

        // Compact In-App Update Banner
        if (isPaired && updateState.status in setOf(
                UpdateStatus.AVAILABLE,
                UpdateStatus.DOWNLOADING,
                UpdateStatus.NEEDS_PERMISSION,
                UpdateStatus.READY_TO_INSTALL
            )
        ) {
            val pct = (updateState.progress * 100).toInt().coerceIn(0, 100)
            Surface(
                color = targetAccent.copy(alpha = 0.16f),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        val label = when (updateState.status) {
                            UpdateStatus.DOWNLOADING -> s.updateDownloading(pct)
                            UpdateStatus.NEEDS_PERMISSION -> s.updateNeedsPerm
                            UpdateStatus.READY_TO_INSTALL -> s.updateAvailable(updateState.remoteVersionName.ifBlank { "APK" })
                            else -> s.updateAvailable(updateState.remoteVersionName.ifBlank { "v${updateState.remoteVersionCode}" })
                        }
                        Text(
                            text = label,
                            color = TextPrimary,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            modifier = Modifier.weight(1f)
                        )
                        if (updateState.status != UpdateStatus.DOWNLOADING) {
                            val btnText = when (updateState.status) {
                                UpdateStatus.NEEDS_PERMISSION -> s.updateAllowBtn
                                UpdateStatus.READY_TO_INSTALL -> s.updateReadyBtn
                                else -> s.updateInstallBtn
                            }
                            Button(
                                onClick = onInstallUpdate,
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = targetAccent,
                                    contentColor = Color.White
                                ),
                                shape = RoundedCornerShape(8.dp),
                                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp),
                                modifier = Modifier.height(30.dp)
                            ) {
                                Text(btnText, fontSize = 11.5.sp, fontWeight = FontWeight.Bold)
                            }
                        }
                    }
                    if (updateState.status == UpdateStatus.DOWNLOADING) {
                        Spacer(Modifier.height(5.dp))
                        LinearProgressIndicator(
                            progress = { updateState.progress },
                            color = targetAccent,
                            trackColor = Color.White.copy(alpha = 0.14f),
                            modifier = Modifier.fillMaxWidth().height(4.dp).clip(RoundedCornerShape(2.dp))
                        )
                    }
                }
            }
        }

        // Unpaired onboarding card
        if (!isPaired) {
            Surface(
                color = targetAccent.copy(alpha = 0.14f),
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(12.dp),
                shape = RoundedCornerShape(16.dp)
            ) {
                Column(
                    modifier = Modifier.padding(16.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(
                        text = s.pairTitle,
                        color = TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.Bold
                    )
                    Text(
                        text = s.pairDesc,
                        color = TextSecondary,
                        fontSize = 13.sp,
                        textAlign = TextAlign.Center,
                        lineHeight = 18.sp
                    )
                    Button(
                        onClick = onScanQr,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = CallGreen,
                            contentColor = Color(0xFF041B0B)
                        ),
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Icon(Icons.Rounded.QrCodeScanner, contentDescription = null)
                        Spacer(Modifier.width(8.dp))
                        Text(s.scanQr, fontWeight = FontWeight.Bold)
                    }
                }
            }
        } else if (needsCallReadinessFix) {
            Surface(
                color = WarnAmber.copy(alpha = 0.14f),
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable { onOpenSettings() }
            ) {
                Text(
                    text = s.permWarning,
                    color = WarnAmber,
                    fontSize = 12.sp,
                    lineHeight = 16.sp,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp)
                )
            }
        }

        // Messages list
        if (visibleMessages.isEmpty() && streamingText.isEmpty() && agentStatus.isEmpty()) {
            Box(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth()
                    .padding(28.dp),
                contentAlignment = Alignment.Center
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    Box(
                        modifier = Modifier
                            .size(58.dp)
                            .clip(CircleShape)
                            .background(targetAccent.copy(alpha = 0.18f))
                            .border(1.dp, targetAccent.copy(alpha = 0.55f), CircleShape),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = actorIcon(targetActor),
                            contentDescription = null,
                            tint = targetAccent,
                            modifier = Modifier.size(30.dp)
                        )
                    }
                    Spacer(Modifier.height(14.dp))
                    Text(
                        text = s.modeTitle(targetActor.displayName),
                        color = TextPrimary,
                        fontSize = 18.sp,
                        fontWeight = FontWeight.SemiBold
                    )
                    Spacer(Modifier.height(8.dp))
                    Text(
                        text = s.modeDesc(targetActor),
                        color = TextSecondary,
                        fontSize = 14.sp,
                        textAlign = TextAlign.Center,
                        lineHeight = 20.sp
                    )
                }
            }
        } else {
            LazyColumn(
                state = listState,
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentPadding = PaddingValues(horizontal = 12.dp, vertical = 10.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                items(visibleMessages, key = { it.id }) { msg ->
                    val step = msg.diveStep
                    if (step != null) {
                        AgyDiveStepCardView(step = step)
                    } else {
                        ChatBubble(
                            msg = msg,
                            activeHost = activeHost,
                            pairingToken = pairingToken,
                            onDecideScoutDelegation = onDecideScoutDelegation,
                            onScoutTopicAction = onScoutTopicAction
                        )
                    }
                }

                if (streamingText.isNotEmpty() || agentStatus.isNotEmpty()) {
                    item(key = "streaming") {
                        val sActor = identity.effectiveActor
                        val sColor = sActor.accentColor()
                        Surface(
                            shape = RoundedCornerShape(18.dp, 18.dp, 18.dp, 4.dp),
                            color = MaterialTheme.colorScheme.surfaceVariant,
                            modifier = Modifier
                                .fillMaxWidth(0.86f)
                                .border(0.8.dp, sColor.copy(alpha = 0.4f), RoundedCornerShape(18.dp, 18.dp, 18.dp, 4.dp))
                        ) {
                            Column(modifier = Modifier.padding(12.dp)) {
                                if (agentStatus.isNotEmpty()) {
                                    Text(
                                        text = "${identity.displayChain} · $agentStatus",
                                        color = sColor,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.SemiBold
                                    )
                                    if (streamingText.isNotEmpty()) Spacer(Modifier.height(4.dp))
                                }
                                if (streamingText.isNotEmpty()) {
                                    Text(
                                        text = streamingText,
                                        color = TextPrimary,
                                        fontSize = 15.sp,
                                        lineHeight = 21.sp
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }

        // Composer bar
        Surface(
            color = MaterialTheme.colorScheme.surface,
            modifier = Modifier.fillMaxWidth()
        ) {
            Column(modifier = Modifier.fillMaxWidth()) {
                if (pendingImages.isNotEmpty()) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(start = 12.dp, end = 12.dp, top = 8.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        LazyRow(
                            modifier = Modifier.weight(1f),
                            horizontalArrangement = Arrangement.spacedBy(8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            items(pendingImages, key = { it.id }) { img ->
                                val previewBmp = remember(img.id) {
                                    runCatching {
                                        BitmapFactory.decodeByteArray(img.bytes, 0, img.bytes.size)?.asImageBitmap()
                                    }.getOrNull()
                                }
                                Box(modifier = Modifier.size(58.dp)) {
                                    if (previewBmp != null) {
                                        Image(
                                            bitmap = previewBmp,
                                            contentDescription = s.attachImageCd,
                                            contentScale = ContentScale.Crop,
                                            modifier = Modifier
                                                .fillMaxSize()
                                                .clip(RoundedCornerShape(10.dp))
                                                .border(1.dp, targetAccent.copy(alpha = 0.6f), RoundedCornerShape(10.dp))
                                        )
                                    }
                                    Box(
                                        modifier = Modifier
                                            .align(Alignment.TopEnd)
                                            .size(20.dp)
                                            .clip(CircleShape)
                                            .background(Color.Black.copy(alpha = 0.8f))
                                            .clickable { onRemoveImage(img.id) },
                                        contentAlignment = Alignment.Center
                                    ) {
                                        Icon(
                                            imageVector = Icons.Rounded.Close,
                                            contentDescription = s.removeImageCd,
                                            tint = Color.White,
                                            modifier = Modifier.size(13.dp)
                                        )
                                    }
                                }
                            }
                            if (pendingImages.size < 6) {
                                item(key = "add_more") {
                                    Box(
                                        modifier = Modifier
                                            .size(58.dp)
                                            .clip(RoundedCornerShape(10.dp))
                                            .background(MaterialTheme.colorScheme.surfaceVariant)
                                            .border(1.dp, targetAccent.copy(alpha = 0.45f), RoundedCornerShape(10.dp))
                                            .clickable { onPickImage() },
                                        contentAlignment = Alignment.Center
                                    ) {
                                        Icon(
                                            imageVector = Icons.Rounded.Add,
                                            contentDescription = s.attachImageCd,
                                            tint = targetAccent,
                                            modifier = Modifier.size(24.dp)
                                        )
                                    }
                                }
                            }
                        }
                        Text(
                            text = "${pendingImages.size}/6",
                            color = TextSecondary,
                            fontSize = 11.5.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                    }
                }
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 10.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    IconButton(
                        onClick = onToggleDictation,
                        modifier = Modifier
                            .size(42.dp)
                            .clip(CircleShape)
                            .background(if (isDictating) HangupRed.copy(alpha = 0.25f) else MaterialTheme.colorScheme.surfaceVariant)
                    ) {
                        Icon(
                            imageVector = if (isDictating) Icons.Rounded.Stop else Icons.Rounded.Mic,
                            contentDescription = s.voiceInputCd,
                            tint = if (isDictating) HangupRed else targetAccent
                        )
                    }

                    Spacer(Modifier.width(6.dp))

                    if (!scout) Box {
                        IconButton(
                            onClick = onPickImage,
                            modifier = Modifier
                                .size(42.dp)
                                .clip(CircleShape)
                                .background(MaterialTheme.colorScheme.surfaceVariant)
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.Image,
                                contentDescription = s.attachImageCd,
                                tint = targetAccent
                            )
                        }
                        if (pendingImages.isNotEmpty()) {
                            Box(
                                modifier = Modifier
                                    .align(Alignment.TopEnd)
                                    .size(17.dp)
                                    .clip(CircleShape)
                                    .background(targetAccent),
                                contentAlignment = Alignment.Center
                            ) {
                                Text(
                                    text = "${pendingImages.size}",
                                    color = Color.White,
                                    fontSize = 10.sp,
                                    fontWeight = FontWeight.Bold
                                )
                            }
                        }
                    }

                    Spacer(Modifier.width(6.dp))

                    OutlinedTextField(
                        value = inputText,
                        onValueChange = { inputText = if (scout) it.take(4000) else it },
                        placeholder = {
                            Text(
                                text = if (isDictating) s.listening else s.writeTo(targetActor.shortLabel),
                                color = TextSecondary,
                                fontSize = 14.sp
                            )
                        },
                        maxLines = 4,
                        shape = RoundedCornerShape(22.dp),
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = targetAccent,
                            unfocusedBorderColor = MaterialTheme.colorScheme.primary.copy(alpha = 0.38f),
                            focusedContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                            unfocusedContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        ),
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                        keyboardActions = KeyboardActions(onSend = {
                            if (connectionState != ConnectionState.CONNECTED) return@KeyboardActions
                            val t = inputText.trim()
                            if (t.isNotEmpty() || pendingImages.isNotEmpty()) {
                                onSendMessage(t)
                                inputText = ""
                            }
                        }),
                        modifier = Modifier.weight(1f)
                    )

                    Spacer(Modifier.width(6.dp))

                    FilledIconButton(
                        onClick = {
                            val t = inputText.trim()
                            if (t.isNotEmpty() || pendingImages.isNotEmpty()) {
                                onSendMessage(t)
                                inputText = ""
                            }
                        },
                        enabled = (inputText.isNotBlank() || pendingImages.isNotEmpty()) && connectionState == ConnectionState.CONNECTED,
                        shape = CircleShape,
                        colors = IconButtonDefaults.filledIconButtonColors(
                            containerColor = targetAccent,
                            contentColor = Color.White,
                            disabledContainerColor = MaterialTheme.colorScheme.surfaceVariant,
                            disabledContentColor = TextSecondary
                        ),
                        modifier = Modifier.size(44.dp)
                    ) {
                        Icon(
                            imageVector = Icons.AutoMirrored.Rounded.Send,
                            contentDescription = s.sendCd,
                            modifier = Modifier.size(20.dp)
                        )
                    }
                }
            }
        }
    }

    if (showClearDialog) {
        AlertDialog(
            onDismissRequest = { showClearDialog = false },
            title = { Text(s.clearPhoneTitle, color = TextPrimary) },
            text = { Text(s.clearPhoneDesc, color = TextSecondary) },
            confirmButton = {
                Button(
                    onClick = {
                        showClearDialog = false
                        onClearAgyPhone()
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = HangupRed, contentColor = Color.White)
                ) {
                    Text(s.clearPhoneConfirm, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                TextButton(onClick = { showClearDialog = false }) {
                    Text(s.cancelBtn, color = TextSecondary)
                }
            }
        )
    }

    if (showScoutLogDialog) {
        val en = s.langCode == "en"
        val filteredLogs = remember(scoutLogs, scoutLogFilter) {
            scoutLogs.filter { entry ->
                when (scoutLogFilter) {
                    "all" -> true
                    "error" -> entry.kind == "error" || entry.status == "error"
                    else -> entry.kind == scoutLogFilter
                }
            }.asReversed()
        }
        AlertDialog(
            onDismissRequest = { showScoutLogDialog = false },
            containerColor = SurfaceCard,
            title = { Text("${s.scoutLogTitle} (${scoutLogs.size})", color = TextPrimary, fontSize = 16.sp) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        val chips = listOf(
                            "all" to (if (en) "All" else "Все"),
                            "pc" to (if (en) "PC" else "ПК"),
                            "storage" to (if (en) "Disk" else "Диск"),
                            "registry" to (if (en) "Registry" else "Реестр"),
                            "news" to (if (en) "News" else "Новости"),
                            "scan" to "GitHub",
                            "model" to (if (en) "Model" else "Модель"),
                            "task" to (if (en) "Task" else "Задачи"),
                            "delegate" to (if (en) "Delegate" else "Делег."),
                            "error" to (if (en) "Error" else "Ошибки")
                        )
                        chips.forEach { (key, label) ->
                            val active = scoutLogFilter == key
                            Surface(
                                color = if (active) targetAccent.copy(alpha = 0.22f) else SurfaceDark,
                                shape = RoundedCornerShape(999.dp),
                                modifier = Modifier
                                    .border(1.dp, if (active) targetAccent else BorderSubtle, RoundedCornerShape(999.dp))
                                    .clickable { scoutLogFilter = key }
                            ) {
                                Text(
                                    text = label,
                                    color = if (active) TextPrimary else TextSecondary,
                                    fontSize = 11.sp,
                                    modifier = Modifier.padding(horizontal = 9.dp, vertical = 4.dp)
                                )
                            }
                        }
                    }
                    if (filteredLogs.isEmpty()) {
                        Text(s.scoutLogEmpty, color = TextSecondary, fontSize = 12.sp)
                    } else {
                        Column(
                            modifier = Modifier.fillMaxWidth().height(320.dp).verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            filteredLogs.forEach { entry ->
                                val tint = when {
                                    entry.kind == "error" || entry.status == "error" -> HangupRed
                                    entry.kind == "delegate" || entry.status == "pending" || entry.status == "warn" -> WarnAmber
                                    else -> targetAccent
                                }
                                Surface(
                                    color = SurfaceDark,
                                    shape = RoundedCornerShape(8.dp),
                                    modifier = Modifier.fillMaxWidth().border(1.dp, tint.copy(alpha = 0.3f), RoundedCornerShape(8.dp))
                                ) {
                                    Column(modifier = Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                                        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                            Text(
                                                Instant.ofEpochMilli(entry.ts).atZone(ZoneId.systemDefault()).format(LOG_TIME_FORMATTER),
                                                color = TextSecondary,
                                                fontSize = 10.sp
                                            )
                                            Text(entry.kind.uppercase(), color = tint, fontSize = 10.sp, fontWeight = FontWeight.Bold)
                                            if (entry.model.isNotBlank()) {
                                                Text(entry.model, color = TextSecondary, fontSize = 10.sp)
                                            }
                                        }
                                        Text(entry.summary, color = TextPrimary, fontSize = 12.sp)
                                        if (entry.detail.isNotBlank()) {
                                            Text(entry.detail, color = TextSecondary, fontSize = 11.sp)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = onRefreshScoutLog) {
                    Text(s.retryBtn, color = targetAccent)
                }
            },
            dismissButton = {
                TextButton(onClick = { showScoutLogDialog = false }) {
                    Text(s.closeBtn, color = TextSecondary)
                }
            }
        )
    }

    if (showScoutRequestsDialog) {
        val en = s.langCode == "en"
        val ordered = remember(scoutDelegations) {
            scoutDelegations.sortedWith(compareBy<ScoutDelegation> { if (it.status == "pending") 0 else 1 }.thenByDescending { it.updatedAt })
        }
        AlertDialog(
            onDismissRequest = { showScoutRequestsDialog = false },
            containerColor = SurfaceCard,
            title = { Text(s.scoutRequestsTitle, color = TextPrimary, fontSize = 16.sp) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(s.scoutRequestsHint, color = TextSecondary, fontSize = 11.5.sp)
                    if (ordered.isEmpty()) {
                        Text(s.scoutRequestsEmpty, color = TextSecondary, fontSize = 12.sp)
                    } else {
                        Column(
                            modifier = Modifier.fillMaxWidth().height(320.dp).verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(8.dp)
                        ) {
                            ordered.forEach { d ->
                                val pending = d.status == "pending"
                                val tint = when (d.status) {
                                    "pending" -> WarnAmber
                                    "error" -> HangupRed
                                    "running", "done" -> CallGreen
                                    else -> BorderSubtle
                                }
                                Surface(
                                    color = SurfaceDark,
                                    shape = RoundedCornerShape(10.dp),
                                    modifier = Modifier.fillMaxWidth().border(1.dp, tint.copy(alpha = 0.55f), RoundedCornerShape(10.dp))
                                ) {
                                    Column(modifier = Modifier.padding(10.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                                        Text("${d.title} · ${d.id}", color = TextPrimary, fontSize = 12.5.sp, fontWeight = FontWeight.SemiBold)
                                        Text(
                                            when (d.status) {
                                                "pending" -> if (en) "Awaiting approval" else "Ждёт разрешения"
                                                "running" -> if (en) "Running…" else "Выполняется…"
                                                "done" -> if (en) "Done" else "Готово"
                                                "rejected" -> if (en) "Declined" else "Отклонено"
                                                "error" -> if (en) "Error" else "Ошибка"
                                                else -> d.status
                                            },
                                            color = tint,
                                            fontSize = 11.sp,
                                            fontWeight = FontWeight.Medium
                                        )
                                        if (d.reason.isNotBlank()) {
                                            Text(d.reason, color = TextSecondary, fontSize = 11.sp)
                                        }
                                        Text(d.prompt, color = TextPrimary, fontSize = 11.5.sp)
                                        if (d.result.isNotBlank()) {
                                            Text(d.result, color = TextSecondary, fontSize = 11.sp)
                                        }
                                        if (pending) {
                                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                                Button(
                                                    onClick = { onDecideScoutDelegation(d.id, true) },
                                                    colors = ButtonDefaults.buttonColors(containerColor = CallGreen, contentColor = Color(0xFF041B0B)),
                                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
                                                ) {
                                                    Text(s.scoutApproveBtn, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                                }
                                                TextButton(onClick = { onDecideScoutDelegation(d.id, false) }) {
                                                    Text(s.scoutRejectBtn, color = HangupRed, fontSize = 12.sp)
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { showScoutRequestsDialog = false }) {
                    Text(s.closeBtn, color = targetAccent)
                }
            }
        )
    }

    if (showScoutTopicsDialog) {
        val en = s.langCode == "en"
        val ordered = remember(scoutTopics) {
            scoutTopics.sortedWith(compareBy<ScoutTopic> { if (it.status == "proposed") 0 else if (it.status == "approved") 1 else 2 })
        }
        AlertDialog(
            onDismissRequest = { showScoutTopicsDialog = false },
            containerColor = SurfaceCard,
            title = { Text(s.scoutTopicsTitle, color = TextPrimary, fontSize = 16.sp) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Surface(
                        color = SurfaceDark,
                        shape = RoundedCornerShape(8.dp),
                        modifier = Modifier.fillMaxWidth().border(1.dp, BorderSubtle, RoundedCornerShape(8.dp))
                    ) {
                        Column(modifier = Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                            Text("${if (en) "Disk" else "Диск"}: ${scoutPcSummary.diskText.ifBlank { "—" }} · RAM/CPU: ${scoutPcSummary.ramCpuText.ifBlank { "—" }}", color = TextPrimary, fontSize = 11.sp)
                            Text("${if (en) "Cache" else "Кэш"}: ${scoutPcSummary.storageText.ifBlank { "—" }} · ${if (en) "Reg/Startup" else "Реестр/авто"}: ${scoutPcSummary.registryText.ifBlank { "—" }}", color = TextSecondary, fontSize = 11.sp)
                        }
                    }
                    Text(s.scoutTopicsHint, color = TextSecondary, fontSize = 11.5.sp)
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        OutlinedTextField(
                            value = newTopicText,
                            onValueChange = { newTopicText = it },
                            singleLine = true,
                            placeholder = { Text(if (en) "Add topic..." else "Добавить тему...", fontSize = 12.sp) },
                            modifier = Modifier.weight(1f),
                            colors = OutlinedTextFieldDefaults.colors(
                                focusedBorderColor = targetAccent,
                                unfocusedBorderColor = BorderSubtle,
                                focusedTextColor = TextPrimary,
                                unfocusedTextColor = TextPrimary
                            )
                        )
                        Button(
                            onClick = {
                                val nm = newTopicText.trim()
                                if (nm.isNotEmpty()) {
                                    onScoutTopicAction("add", "", nm)
                                    newTopicText = ""
                                }
                            },
                            contentPadding = PaddingValues(horizontal = 10.dp, vertical = 8.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = targetAccent, contentColor = Color(0xFF041B0B))
                        ) { Text("+") }
                    }
                    if (ordered.isEmpty()) {
                        Text(s.scoutTopicsEmpty, color = TextSecondary, fontSize = 12.sp)
                    } else {
                        Column(
                            modifier = Modifier.fillMaxWidth().height(230.dp).verticalScroll(rememberScrollState()),
                            verticalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            ordered.forEach { tp ->
                                val tint = when (tp.status) {
                                    "proposed" -> WarnAmber
                                    "approved" -> CallGreen
                                    else -> BorderSubtle
                                }
                                Surface(
                                    color = SurfaceDark,
                                    shape = RoundedCornerShape(9.dp),
                                    modifier = Modifier.fillMaxWidth().border(1.dp, tint.copy(alpha = 0.5f), RoundedCornerShape(9.dp))
                                ) {
                                    Column(modifier = Modifier.padding(8.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                        Text("${tp.name} · ${tp.status}", color = TextPrimary, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                                        if (tp.reason.isNotBlank() && tp.source != "user") {
                                            Text(tp.reason, color = TextSecondary, fontSize = 11.sp)
                                        }
                                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            if (tp.status != "approved") {
                                                TextButton(onClick = { onScoutTopicAction("approve", tp.id, "") }) {
                                                    Text(s.scoutTopicTrackBtn, color = CallGreen, fontSize = 11.5.sp)
                                                }
                                            } else {
                                                TextButton(onClick = { onScoutTopicAction("mute", tp.id, "") }) {
                                                    Text(s.scoutTopicMuteBtn, color = WarnAmber, fontSize = 11.5.sp)
                                                }
                                            }
                                            TextButton(onClick = { onScoutTopicAction("delete", tp.id, "") }) {
                                                Text(s.scoutTopicDelBtn, color = HangupRed, fontSize = 11.5.sp)
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = { onScanScoutNow() }) {
                    Text(s.scoutScanBtn, color = CallGreen)
                }
            },
            dismissButton = {
                TextButton(onClick = { showScoutTopicsDialog = false }) {
                    Text(s.closeBtn, color = TextSecondary)
                }
            }
        )
    }
}

private val mediaHttpClient: OkHttpClient by lazy {
    OkHttpClient.Builder()
        .addInterceptor(CleartextPolicy.okhttpInterceptor)
        .connectTimeout(8, TimeUnit.SECONDS)
        .readTimeout(25, TimeUnit.SECONDS)
        .build()
}

private fun buildRawMediaUrl(activeHost: String, path: String): String {
    val cleanPath = path.trim()
    return if (cleanPath.startsWith("http://", true) || cleanPath.startsWith("https://", true)) {
        cleanPath
    } else {
        val base = if (activeHost.startsWith("http", true)) activeHost.trimEnd('/') else "http://${activeHost.trimEnd('/')}"
        "$base${if (cleanPath.startsWith("/")) cleanPath else "/$cleanPath"}"
    }
}

private fun sameOrigin(urlA: String, urlB: String): Boolean {
    return runCatching {
        val u1 = java.net.URI(urlA)
        val u2 = java.net.URI(urlB)
        val p1 = if (u1.port != -1) u1.port else if (u1.scheme.equals("https", true)) 443 else 80
        val p2 = if (u2.port != -1) u2.port else if (u2.scheme.equals("https", true)) 443 else 80
        u1.scheme.equals(u2.scheme, true) && u1.host.equals(u2.host, true) && p1 == p2
    }.getOrDefault(false)
}

private fun safeCacheFileName(pathOrUrl: String, fallbackExt: String): String {
    val digest = java.security.MessageDigest.getInstance("SHA-256")
        .digest(pathOrUrl.toByteArray(Charsets.UTF_8))
        .take(8)
        .joinToString("") { "%02x".format(it) }
    val rawName = pathOrUrl.substringBefore("?").substringAfterLast("/").trim()
    val ext = rawName.substringAfterLast(".", fallbackExt)
        .replace(Regex("[^A-Za-z0-9]"), "")
        .take(6)
        .ifBlank { fallbackExt }
    return "media_${digest}.$ext"
}

private fun downloadMediaToCache(
    ctx: Context,
    activeHost: String,
    token: String,
    pathOrUrl: String,
    subdir: String,
    fallbackExt: String
): File? {
    val dir = File(ctx.cacheDir, subdir).apply { mkdirs() }
    val outFile = File(dir, safeCacheFileName(pathOrUrl, fallbackExt))
    if (outFile.isFile && outFile.length() > 100L) return outFile
    val base = if (activeHost.startsWith("http", true)) activeHost.trimEnd('/') else "http://${activeHost.trimEnd('/')}"
    val url = buildRawMediaUrl(activeHost, pathOrUrl)
    val reqBuilder = Request.Builder().url(url).get()
    if (token.isNotBlank() && sameOrigin(url, base)) {
        reqBuilder.addHeader("Authorization", "Bearer $token")
    }
    val tmp = File(dir, "${outFile.name}.${java.util.UUID.randomUUID().toString().take(8)}.tmp")
    return runCatching {
        mediaHttpClient.newCall(reqBuilder.build()).execute().use { resp ->
            if (!resp.isSuccessful) return@use null
            val stream = resp.body?.byteStream() ?: return@use null
            var total = 0L
            stream.use { input ->
                java.io.FileOutputStream(tmp).use { output ->
                    val buf = ByteArray(32 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n <= 0) break
                        output.write(buf, 0, n)
                        total += n
                    }
                }
            }
            if (total <= 0L) {
                tmp.delete()
                return@use null
            }
            if (outFile.exists()) outFile.delete()
            if (!tmp.renameTo(outFile)) {
                tmp.copyTo(outFile, overwrite = true)
                tmp.delete()
            }
            outFile
        }
    }.onFailure { tmp.delete() }.getOrNull()
}

private fun shareCachedFileExternally(ctx: Context, file: File, mimeType: String) {
    runCatching {
        val uri = FileProvider.getUriForFile(ctx, "${ctx.packageName}.fileprovider", file)
        val intent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, mimeType)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        ctx.startActivity(Intent.createChooser(intent, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}

private fun formatMs(ms: Int): String {
    val totalSec = (ms / 1000).coerceAtLeast(0)
    val m = totalSec / 60
    val s = totalSec % 60
    return String.format(Locale.US, "%02d:%02d", m, s)
}

@Composable
private fun TimelapsePlayerDialog(
    ctx: Context,
    activeHost: String,
    pairingToken: String,
    rawPath: String,
    mediaType: String,
    accentColor: Color,
    onDismiss: () -> Unit
) {
    val s = LocalStrings.current
    val scope = rememberCoroutineScope()
    var cachedFile by remember(rawPath) { mutableStateOf<File?>(null) }
    var loading by remember(rawPath) { mutableStateOf(true) }
    var loadError by remember(rawPath) { mutableStateOf(false) }
    var retryKey by remember(rawPath) { mutableIntStateOf(0) }
    var videoViewRef by remember { mutableStateOf<VideoView?>(null) }
    var isPlaying by remember { mutableStateOf(false) }
    var posMs by remember { mutableIntStateOf(0) }
    var durMs by remember { mutableIntStateOf(0) }

    LaunchedEffect(rawPath, activeHost, pairingToken, retryKey) {
        loading = true
        loadError = false
        val file = withContext(Dispatchers.IO) {
            if (retryKey > 0) cachedFile?.delete()
            downloadMediaToCache(ctx, activeHost, pairingToken, rawPath, "timelapses", "mp4")
        }
        cachedFile = file
        loading = false
        if (file == null) loadError = true
    }

    LaunchedEffect(videoViewRef, isPlaying, cachedFile) {
        while (true) {
            val vv = videoViewRef
            if (vv != null && cachedFile != null) {
                runCatching {
                    val d = vv.duration
                    if (d > 0) durMs = d
                    posMs = vv.currentPosition.coerceIn(0, durMs.coerceAtLeast(1))
                    isPlaying = vv.isPlaying
                }
            }
            delay(150L)
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = Color(0xFF0E0E13),
        title = { Text(s.watchTimelapse, color = TextPrimary, fontSize = 16.sp, fontWeight = FontWeight.SemiBold) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.fillMaxWidth()) {
                when {
                    loading -> {
                        Row(
                            modifier = Modifier.fillMaxWidth().height(180.dp),
                            horizontalArrangement = Arrangement.Center,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            CircularProgressIndicator(color = accentColor, modifier = Modifier.size(28.dp))
                            Spacer(Modifier.width(10.dp))
                            Text(s.downloadingVideo, color = TextSecondary, fontSize = 13.sp)
                        }
                    }
                    loadError || cachedFile == null -> {
                        Column(
                            modifier = Modifier.fillMaxWidth().padding(vertical = 18.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            Text(s.videoLoadError, color = WarnAmber, fontSize = 13.sp, textAlign = TextAlign.Center)
                            TextButton(onClick = { retryKey++ }) {
                                Text(s.retryBtn, color = accentColor, fontWeight = FontWeight.SemiBold)
                            }
                        }
                    }
                    else -> {
                        cachedFile?.let { file ->
                            AndroidView(
                            factory = { c ->
                                VideoView(c).apply {
                                    videoViewRef = this
                                    setVideoURI(Uri.fromFile(file))
                                    setOnPreparedListener { mp ->
                                        mp.isLooping = true
                                        durMs = mp.duration.coerceAtLeast(1)
                                        start()
                                        isPlaying = true
                                    }
                                    setOnErrorListener { _, _, _ ->
                                        loadError = true
                                        true
                                    }
                                }
                            },
                            modifier = Modifier
                                .fillMaxWidth()
                                .height(220.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .background(Color.Black)
                        )
                        }
                        // Inline controls anchored cleanly inside the dialog!
                        Column(modifier = Modifier.fillMaxWidth()) {
                            Slider(
                                value = if (durMs > 0) posMs.toFloat() / durMs.toFloat() else 0f,
                                onValueChange = { frac ->
                                    val target = (frac * durMs).toInt()
                                    posMs = target
                                    runCatching { videoViewRef?.seekTo(target) }
                                },
                                colors = SliderDefaults.colors(
                                    thumbColor = accentColor,
                                    activeTrackColor = accentColor,
                                    inactiveTrackColor = Color.White.copy(alpha = 0.2f)
                                ),
                                modifier = Modifier.fillMaxWidth().height(26.dp)
                            )
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                    IconButton(
                                        onClick = {
                                            val vv = videoViewRef ?: return@IconButton
                                            runCatching {
                                                if (vv.isPlaying) { vv.pause(); isPlaying = false }
                                                else { vv.start(); isPlaying = true }
                                            }
                                        },
                                        modifier = Modifier.size(34.dp).clip(CircleShape).background(accentColor)
                                    ) {
                                        Icon(
                                            imageVector = if (isPlaying) Icons.Rounded.Pause else Icons.Rounded.PlayArrow,
                                            contentDescription = null,
                                            tint = Color.White,
                                            modifier = Modifier.size(20.dp)
                                        )
                                    }
                                    IconButton(
                                        onClick = {
                                            val vv = videoViewRef ?: return@IconButton
                                            runCatching {
                                                vv.seekTo(0)
                                                posMs = 0
                                                vv.start()
                                                isPlaying = true
                                            }
                                        },
                                        modifier = Modifier.size(32.dp)
                                    ) {
                                        Icon(Icons.Rounded.Replay, contentDescription = null, tint = TextSecondary, modifier = Modifier.size(18.dp))
                                    }
                                }
                                Text(
                                    text = "${formatMs(posMs)} / ${formatMs(durMs)}",
                                    color = TextSecondary,
                                    fontSize = 12.sp
                                )
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(
                enabled = cachedFile != null,
                onClick = {
                    cachedFile?.let { shareCachedFileExternally(ctx, it, mediaType.ifBlank { "video/mp4" }) }
                    scope.launch {}
                }
            ) {
                Text(s.openExternal, color = if (cachedFile != null) accentColor else TextSecondary)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text(s.closeBtn, color = TextSecondary)
            }
        }
    )
}

@Composable
private fun ChatBubble(
    msg: ChatMessage,
    activeHost: String,
    pairingToken: String,
    onDecideScoutDelegation: (String, Boolean) -> Unit = { _, _ -> },
    onScoutTopicAction: (String, String, String) -> Unit = { _, _, _ -> }
) {
    val s = LocalStrings.current
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val isUser = msg.role == "user"
    var showVideoDialog by remember(msg.id) { mutableStateOf(false) }
    var previewImageAtt by remember(msg.id) { mutableStateOf<ChatAttachment?>(null) }
    val timeText = remember(msg.timestamp) {
        Instant.ofEpochMilli(msg.timestamp).atZone(ZoneId.systemDefault()).format(CHAT_TIME_FORMATTER)
    }
    val actorColor = msg.actor.accentColor()
    val bubbleShape = if (isUser) {
        RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp)
    } else {
        RoundedCornerShape(18.dp, 18.dp, 18.dp, 4.dp)
    }
    val isVideoAttachment = remember(msg.attachmentUrl, msg.mediaType) {
        val mt = msg.mediaType.orEmpty().lowercase()
        val u = msg.attachmentUrl.orEmpty().lowercase()
        mt.startsWith("video/") || u.endsWith(".mp4") || u.contains("/api/timelapses/")
    }
    val imageAttachments = remember(msg.attachments, msg.attachmentUrl, msg.mediaType, isVideoAttachment) {
        if (isVideoAttachment) emptyList()
        else if (msg.attachments.isNotEmpty()) msg.attachments
        else if (!msg.attachmentUrl.isNullOrBlank()) listOf(ChatAttachment(msg.attachmentUrl, msg.mediaType ?: "image/jpeg"))
        else emptyList()
    }
    val screenshotBitmap by produceState<ImageBitmap?>(initialValue = null, msg.screenshotBase64) {
        value = if (!msg.screenshotBase64.isNullOrBlank()) {
            withContext(Dispatchers.IO) {
                runCatching {
                    val b = Base64.decode(msg.screenshotBase64, Base64.DEFAULT)
                    BitmapFactory.decodeByteArray(b, 0, b.size)?.asImageBitmap()
                }.getOrNull()
            }
        } else null
    }

    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
    ) {
        Surface(
            shape = bubbleShape,
            color = when {
                isUser -> UserBubble
                msg.isQuestion || msg.urgent -> actorColor.copy(alpha = 0.18f)
                else -> MaterialTheme.colorScheme.surfaceVariant
            },
            modifier = Modifier
                .fillMaxWidth(0.86f)
                .then(
                    if (!isUser) Modifier.border(0.8.dp, actorColor.copy(alpha = 0.35f), bubbleShape)
                    else Modifier
                )
        ) {
            Column(modifier = Modifier.padding(horizontal = 13.dp, vertical = 9.dp)) {
                if (!isUser) {
                    Row(
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(5.dp)
                    ) {
                        Icon(
                            imageVector = actorIcon(msg.actor),
                            contentDescription = null,
                            tint = actorColor,
                            modifier = Modifier.size(12.dp)
                        )
                        Text(
                            text = msg.chainLabel.ifBlank { msg.sender.ifBlank { msg.actor.displayName } },
                            color = actorColor,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.Bold
                        )
                    }
                    Spacer(Modifier.height(3.dp))
                }
                screenshotBitmap?.let { bmp ->
                    Image(
                        bitmap = bmp,
                        contentDescription = null,
                        contentScale = ContentScale.FillWidth,
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    )
                    Spacer(Modifier.height(6.dp))
                }
                if (imageAttachments.isNotEmpty() && activeHost.isNotBlank()) {
                    if (imageAttachments.size == 1) {
                        val att = imageAttachments[0]
                        val bmp by produceState<ImageBitmap?>(initialValue = null, att.url, activeHost, pairingToken) {
                            value = withContext(Dispatchers.IO) {
                                runCatching {
                                    val f = downloadMediaToCache(ctx, activeHost, pairingToken, att.url, "images", "jpg") ?: return@runCatching null
                                    BitmapFactory.decodeFile(f.absolutePath)?.asImageBitmap()
                                }.getOrNull()
                            }
                        }
                        bmp?.let { imageBmp ->
                            Image(
                                bitmap = imageBmp,
                                contentDescription = null,
                                contentScale = ContentScale.FillWidth,
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(10.dp))
                                    .clickable { previewImageAtt = att }
                            )
                            Spacer(Modifier.height(6.dp))
                        }
                    } else {
                        LazyRow(
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            items(imageAttachments, key = { it.url }) { att ->
                                var failed by remember(att.url, activeHost, pairingToken) { mutableStateOf(false) }
                                val bmp by produceState<ImageBitmap?>(initialValue = null, att.url, activeHost, pairingToken) {
                                    value = withContext(Dispatchers.IO) {
                                        runCatching {
                                            val f = downloadMediaToCache(ctx, activeHost, pairingToken, att.url, "images", "jpg") ?: return@runCatching null
                                            BitmapFactory.decodeFile(f.absolutePath)?.asImageBitmap()
                                        }.getOrNull()
                                    }
                                    failed = value == null
                                }
                                Box(
                                    modifier = Modifier
                                        .size(112.dp)
                                        .clip(RoundedCornerShape(10.dp))
                                        .background(Color(0xFF0E0E13))
                                        .clickable { previewImageAtt = att },
                                    contentAlignment = Alignment.Center
                                ) {
                                    val imageBmp = bmp
                                    if (imageBmp != null) {
                                        Image(
                                            bitmap = imageBmp,
                                            contentDescription = null,
                                            contentScale = ContentScale.Crop,
                                            modifier = Modifier.fillMaxSize()
                                        )
                                    } else {
                                        if (failed) Text("⚠", color = actorColor) else CircularProgressIndicator(color = actorColor, modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                                    }
                                }
                            }
                        }
                        Spacer(Modifier.height(6.dp))
                    }
                }
                Text(
                    text = msg.text,
                    color = TextPrimary,
                    fontSize = 15.sp,
                    lineHeight = 21.sp
                )
                if (isVideoAttachment && !msg.attachmentUrl.isNullOrBlank() && activeHost.isNotBlank()) {
                    Spacer(Modifier.height(8.dp))
                    val meta = buildList {
                        if (msg.durationS > 0f) add("${String.format(Locale.US, "%.1f", msg.durationS)}s")
                        if (msg.attachmentSteps > 0) add(s.stepsCountLabel(msg.attachmentSteps))
                    }.joinToString(" · ")
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .background(Color(0xFF0E0E13))
                            .border(1.dp, actorColor.copy(alpha = 0.55f), RoundedCornerShape(12.dp))
                            .clickable { showVideoDialog = true }
                            .padding(horizontal = 12.dp, vertical = 10.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(34.dp)
                                .clip(CircleShape)
                                .background(actorColor),
                            contentAlignment = Alignment.Center
                        ) {
                            Icon(
                                imageVector = Icons.Rounded.PlayArrow,
                                contentDescription = s.watchTimelapse,
                                tint = Color.White,
                                modifier = Modifier.size(22.dp)
                            )
                        }
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = s.watchTimelapse,
                                color = TextPrimary,
                                fontSize = 13.5.sp,
                                fontWeight = FontWeight.SemiBold
                            )
                            if (meta.isNotEmpty()) {
                                Text(
                                    text = meta,
                                    color = TextSecondary,
                                    fontSize = 11.5.sp
                                )
                            }
                        }
                        IconButton(
                            onClick = {
                                scope.launch {
                                    val f = withContext(Dispatchers.IO) {
                                        downloadMediaToCache(ctx, activeHost, pairingToken, msg.attachmentUrl, "timelapses", "mp4")
                                    }
                                    if (f != null) shareCachedFileExternally(ctx, f, msg.mediaType ?: "video/mp4")
                                }
                            },
                            modifier = Modifier.size(30.dp)
                        ) {
                            Icon(
                                imageVector = Icons.AutoMirrored.Rounded.OpenInNew,
                                contentDescription = s.openExternal,
                                tint = TextSecondary,
                                modifier = Modifier.size(18.dp)
                            )
                        }
                    }
                }
                val inlineAct = msg.action
                if (inlineAct != null && msg.actor == ActorId.AGYSCOUT) {
                    val en = s.langCode == "en"
                    Spacer(Modifier.height(6.dp))
                    Row(
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        when (inlineAct.type) {
                            "delegation" -> if (inlineAct.status == "pending") {
                                Button(
                                    onClick = { onDecideScoutDelegation(inlineAct.id, true) },
                                    colors = ButtonDefaults.buttonColors(containerColor = CallGreen, contentColor = Color(0xFF041B0B)),
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
                                ) { Text(s.scoutApproveBtn, fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                                TextButton(onClick = { onDecideScoutDelegation(inlineAct.id, false) }) {
                                    Text(s.scoutRejectBtn, color = HangupRed, fontSize = 12.sp)
                                }
                            } else {
                                val stText = if (en) when (inlineAct.status) {
                                    "running" -> "Running…"
                                    "done" -> "Done"
                                    "rejected" -> "Declined"
                                    "error" -> "Error"
                                    "cancelled" -> "Cancelled"
                                    else -> inlineAct.status
                                } else when (inlineAct.status) {
                                    "running" -> "Выполняется…"
                                    "done" -> "Готово"
                                    "rejected" -> "Отклонено"
                                    "error" -> "Ошибка"
                                    "cancelled" -> "Отменено"
                                    else -> inlineAct.status
                                }
                                Text(stText, color = TextSecondary, fontSize = 11.5.sp, fontWeight = FontWeight.Medium)
                            }
                            "topic" -> if (inlineAct.status == "proposed") {
                                Button(
                                    onClick = { onScoutTopicAction("approve", inlineAct.id, "") },
                                    colors = ButtonDefaults.buttonColors(containerColor = CallGreen, contentColor = Color(0xFF041B0B)),
                                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
                                ) { Text(s.scoutTopicTrackBtn, fontSize = 12.sp, fontWeight = FontWeight.Bold) }
                                TextButton(onClick = { onScoutTopicAction("mute", inlineAct.id, "") }) {
                                    Text(if (en) "No" else "Не надо", color = TextSecondary, fontSize = 12.sp)
                                }
                            } else {
                                Text(
                                    when (inlineAct.status) {
                                        "approved" -> if (en) "Tracking" else "Отслеживаю"
                                        "muted" -> if (en) "Muted" else "Отключено"
                                        else -> inlineAct.status
                                    },
                                    color = if (inlineAct.status == "approved") CallGreen else TextSecondary,
                                    fontSize = 11.5.sp,
                                    fontWeight = FontWeight.Medium
                                )
                                if (inlineAct.status == "approved") {
                                    TextButton(onClick = { onScoutTopicAction("mute", inlineAct.id, "") }) {
                                        Text(s.scoutTopicMuteBtn, color = WarnAmber, fontSize = 11.5.sp)
                                    }
                                }
                            }
                        }
                    }
                }
                Spacer(Modifier.height(4.dp))
                Text(
                    text = timeText,
                    color = TextSecondary,
                    fontSize = 11.sp,
                    modifier = Modifier.align(Alignment.End)
                )
            }
        }
    }

    if (showVideoDialog && !msg.attachmentUrl.isNullOrBlank()) {
        TimelapsePlayerDialog(
            ctx = ctx,
            activeHost = activeHost,
            pairingToken = pairingToken,
            rawPath = msg.attachmentUrl,
            mediaType = msg.mediaType ?: "video/mp4",
            accentColor = actorColor,
            onDismiss = { showVideoDialog = false }
        )
    }

    previewImageAtt?.let { att ->
        val fullBmp by produceState<ImageBitmap?>(initialValue = null, att.url) {
            value = withContext(Dispatchers.IO) {
                runCatching {
                    val f = downloadMediaToCache(ctx, activeHost, pairingToken, att.url, "images", "jpg") ?: return@runCatching null
                    BitmapFactory.decodeFile(f.absolutePath)?.asImageBitmap()
                }.getOrNull()
            }
        }
        AlertDialog(
            onDismissRequest = { previewImageAtt = null },
            containerColor = Color(0xFF0E0E13),
            text = {
                val loadedBmp = fullBmp
                if (loadedBmp != null) {
                    Image(
                        bitmap = loadedBmp,
                        contentDescription = null,
                        contentScale = ContentScale.Fit,
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    )
                } else {
                    Box(Modifier.fillMaxWidth().height(160.dp), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = actorColor)
                    }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    scope.launch {
                        val f = withContext(Dispatchers.IO) {
                            downloadMediaToCache(ctx, activeHost, pairingToken, att.url, "images", "jpg")
                        }
                        if (f != null) shareCachedFileExternally(ctx, f, att.mediaType.ifBlank { "image/jpeg" })
                    }
                }) { Text(s.openExternal, color = actorColor) }
            },
            dismissButton = {
                TextButton(onClick = { previewImageAtt = null }) { Text(s.closeBtn, color = TextSecondary) }
            }
        )
    }
}
