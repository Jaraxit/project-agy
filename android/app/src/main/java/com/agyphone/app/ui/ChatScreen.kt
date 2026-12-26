package com.agyphone.app.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Send
import androidx.compose.material.icons.rounded.AddComment
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.DeleteSweep
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Settings
import androidx.compose.material.icons.rounded.Stop
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.ActorIdentity
import com.agyphone.app.data.ChatMessage
import com.agyphone.app.data.ConnectionState
import com.agyphone.app.data.ServerRuntimeSettings
import com.agyphone.app.data.UpdateState
import com.agyphone.app.data.UpdateStatus
import com.agyphone.app.ui.theme.BgDark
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
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun ChatScreen(
    connectionState: ConnectionState,
    connectionError: String,
    activeHost: String,
    isPaired: Boolean,
    identity: ActorIdentity,
    runtimeSettings: ServerRuntimeSettings,
    selectedTarget: String,
    messages: List<ChatMessage>,
    streamingText: String,
    agentStatus: String,
    isDictating: Boolean,
    needsCallReadinessFix: Boolean,
    updateState: UpdateState,
    onInstallUpdate: () -> Unit,
    onSelectTarget: (ActorId) -> Unit,
    onTogglePcSilent: () -> Unit,
    onSendMessage: (String) -> Unit,
    onToggleDictation: () -> Unit,
    onStartCall: () -> Unit,
    onNewConversation: () -> Unit,
    onClearAgyPhone: () -> Unit,
    onOpenSettings: () -> Unit,
    onScanQr: () -> Unit
) {
    val s = LocalStrings.current
    var inputText by remember { mutableStateOf("") }
    var showClearDialog by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val visibleMessages = remember(messages, runtimeSettings.agyDiveEnabled, runtimeSettings.agyQuickTaskEnabled) {
        messages.filter { msg ->
            val isDive = msg.actor == ActorId.AGYDIVE || msg.diveStep != null || msg.chainLabel.contains("AGYDIVE", ignoreCase = true)
            val isQt = msg.actor == ActorId.NEVADA || msg.actor == ActorId.NEVADA_SILENT || msg.chainLabel.contains("AGYQUICKTASK", ignoreCase = true)
            when {
                isDive && !runtimeSettings.agyDiveEnabled -> false
                isQt && !isDive && !runtimeSettings.agyQuickTaskEnabled -> false
                else -> true
            }
        }
    }
    val targetActor = ActorId.fromWire(selectedTarget, selectedTarget == "nevada_silent")
    val targetAccent by animateColorAsState(
        targetValue = targetActor.accentColor(),
        animationSpec = tween(250),
        label = "targetAccent"
    )

    LaunchedEffect(visibleMessages.size, streamingText.length) {
        val total = visibleMessages.size + (if (streamingText.isNotEmpty() || agentStatus.isNotEmpty()) 1 else 0)
        if (total > 0) {
            listState.animateScrollToItem(total - 1)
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

                FilledIconButton(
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

                IconButton(onClick = onNewConversation) {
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
            onSelectTarget = onSelectTarget,
            onTogglePcSilent = onTogglePcSilent
        )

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
        if (messages.isEmpty() && streamingText.isEmpty()) {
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
                        ChatBubble(msg = msg)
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
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 10.dp, vertical = 8.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(
                    onClick = onToggleDictation,
                    modifier = Modifier
                        .size(44.dp)
                        .clip(CircleShape)
                        .background(if (isDictating) HangupRed.copy(alpha = 0.25f) else MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Icon(
                        imageVector = if (isDictating) Icons.Rounded.Stop else Icons.Rounded.Mic,
                        contentDescription = s.voiceInputCd,
                        tint = if (isDictating) HangupRed else targetAccent
                    )
                }

                Spacer(Modifier.width(8.dp))

                OutlinedTextField(
                    value = inputText,
                    onValueChange = { inputText = it },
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
                        val t = inputText.trim()
                        if (t.isNotEmpty()) {
                            onSendMessage(t)
                            inputText = ""
                        }
                    }),
                    modifier = Modifier.weight(1f)
                )

                Spacer(Modifier.width(8.dp))

                FilledIconButton(
                    onClick = {
                        val t = inputText.trim()
                        if (t.isNotEmpty()) {
                            onSendMessage(t)
                            inputText = ""
                        }
                    },
                    enabled = inputText.isNotBlank() && connectionState == ConnectionState.CONNECTED,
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
}

@Composable
private fun ChatBubble(msg: ChatMessage) {
    val isUser = msg.role == "user"
    val timeText = remember(msg.timestamp) {
        SimpleDateFormat("HH:mm", Locale.getDefault()).format(Date(msg.timestamp))
    }
    val actorColor = msg.actor.accentColor()
    val bubbleShape = if (isUser) {
        RoundedCornerShape(18.dp, 18.dp, 4.dp, 18.dp)
    } else {
        RoundedCornerShape(18.dp, 18.dp, 18.dp, 4.dp)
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
                .fillMaxWidth(0.84f)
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
                Text(
                    text = msg.text,
                    color = TextPrimary,
                    fontSize = 15.sp,
                    lineHeight = 21.sp
                )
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
}
