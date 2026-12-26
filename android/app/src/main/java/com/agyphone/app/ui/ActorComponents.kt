package com.agyphone.app.ui

import android.graphics.BitmapFactory
import android.util.Base64
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeOff
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.Bolt
import androidx.compose.material.icons.rounded.Close
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.MicOff
import androidx.compose.material.icons.rounded.NearMe
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.ActorIdentity
import com.agyphone.app.data.AgyDiveStepCard
import com.agyphone.app.data.ConnectionState
import com.agyphone.app.data.ServerRuntimeSettings
import com.agyphone.app.ui.theme.AgyDiveColor
import com.agyphone.app.ui.theme.BorderSubtle
import com.agyphone.app.ui.theme.CallGreen
import com.agyphone.app.ui.theme.HangupRed
import com.agyphone.app.ui.theme.SurfaceCard
import com.agyphone.app.ui.theme.SurfaceDark
import com.agyphone.app.ui.theme.TextPrimary
import com.agyphone.app.ui.theme.TextSecondary
import com.agyphone.app.ui.theme.WarnAmber
import com.agyphone.app.ui.theme.accentColor

fun actorIcon(actor: ActorId): ImageVector = when (actor) {
    ActorId.ANTIGRAVITY -> Icons.Rounded.Bolt
    ActorId.NEVADA -> Icons.Rounded.Mic
    ActorId.NEVADA_SILENT -> Icons.Rounded.MicOff
    ActorId.AGYDIVE -> Icons.Rounded.NearMe
}

@Composable
fun GlobalActorBanner(
    identity: ActorIdentity,
    connectionState: ConnectionState,
    connectionError: String,
    activeHost: String,
    runtimeSettings: ServerRuntimeSettings,
    agentStatus: String = "",
    modifier: Modifier = Modifier
) {
    val activeActor = identity.effectiveActor
    val accent by animateColorAsState(
        targetValue = activeActor.accentColor(),
        animationSpec = tween(320),
        label = "bannerAccent"
    )
    val dotColor = when (connectionState) {
        ConnectionState.CONNECTED -> CallGreen
        ConnectionState.CONNECTING -> WarnAmber
        else -> HangupRed
    }
    val liveStatus = when (connectionState) {
        ConnectionState.CONNECTED -> agentStatus.ifBlank {
            identity.state.ifBlank {
                identity.task.ifBlank { "В сети · готов" }
            }
        }
        ConnectionState.CONNECTING -> "Подключаюсь${if (activeHost.isNotBlank()) " · ${activeHost.removePrefix("http://").removePrefix("https://")}" else "..."}"
        ConnectionState.AUTH_ERROR -> "Нужна привязка по QR"
        ConnectionState.DISCONNECTED -> connectionError.ifBlank { "Нет связи с ПК" }
    }

    Box(
        modifier = modifier
            .fillMaxWidth()
            .background(
                Brush.horizontalGradient(
                    listOf(
                        accent.copy(alpha = 0.24f),
                        SurfaceDark,
                        accent.copy(alpha = 0.08f)
                    )
                )
            )
            .border(width = 0.5.dp, color = accent.copy(alpha = 0.35f))
            .padding(horizontal = 12.dp, vertical = 7.dp)
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Box(
                modifier = Modifier
                    .size(28.dp)
                    .clip(CircleShape)
                    .background(accent.copy(alpha = 0.28f))
                    .border(1.dp, accent.copy(alpha = 0.8f), CircleShape),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = actorIcon(activeActor),
                    contentDescription = null,
                    tint = accent,
                    modifier = Modifier.size(16.dp)
                )
            }

            Column(modifier = Modifier.weight(1f)) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp)
                ) {
                    Text(
                        text = identity.displayChain,
                        color = accent,
                        fontSize = 12.sp,
                        fontWeight = FontWeight.ExtraBold,
                        letterSpacing = 0.6.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                    if (runtimeSettings.pcSilent) {
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = Color(0xFF64748B).copy(alpha = 0.3f)
                        ) {
                            Text(
                                text = "ПК ТИХО",
                                color = Color(0xFFCBD5E1),
                                fontSize = 9.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                            )
                        }
                    }
                    if (runtimeSettings.gamingMode) {
                        Surface(
                            shape = RoundedCornerShape(999.dp),
                            color = WarnAmber.copy(alpha = 0.24f)
                        ) {
                            Text(
                                text = "GAME",
                                color = WarnAmber,
                                fontSize = 9.sp,
                                fontWeight = FontWeight.Bold,
                                modifier = Modifier.padding(horizontal = 6.dp, vertical = 2.dp)
                            )
                        }
                    }
                }
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        modifier = Modifier
                            .size(6.dp)
                            .clip(CircleShape)
                            .background(dotColor)
                    )
                    Spacer(Modifier.width(5.dp))
                    Text(
                        text = liveStatus,
                        color = TextSecondary,
                        fontSize = 11.sp,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis
                    )
                }
            }
        }
    }
}

@Composable
fun QuickModeSwitcherBar(
    selectedTarget: String,
    pcSilent: Boolean,
    onSelectTarget: (ActorId) -> Unit,
    onTogglePcSilent: () -> Unit,
    modifier: Modifier = Modifier
) {
    val haptic = LocalHapticFeedback.current
    val items = listOf(
        ActorId.ANTIGRAVITY,
        ActorId.NEVADA,
        ActorId.NEVADA_SILENT,
        ActorId.AGYDIVE
    )

    Row(
        modifier = modifier
            .fillMaxWidth()
            .background(SurfaceDark.copy(alpha = 0.92f))
            .horizontalScroll(rememberScrollState())
            .padding(horizontal = 10.dp, vertical = 7.dp),
        horizontalArrangement = Arrangement.spacedBy(7.dp),
        verticalAlignment = Alignment.CenterVertically
    ) {
        items.forEach { actor ->
            val selected = selectedTarget.equals(actor.wireId, ignoreCase = true)
            val color = actor.accentColor()
            val bg by animateColorAsState(
                targetValue = if (selected) color.copy(alpha = 0.26f) else SurfaceCard,
                animationSpec = tween(220),
                label = "pillBg"
            )
            val border by animateColorAsState(
                targetValue = if (selected) color else BorderSubtle,
                animationSpec = tween(220),
                label = "pillBorder"
            )
            Surface(
                shape = RoundedCornerShape(999.dp),
                color = bg,
                modifier = Modifier
                    .clip(RoundedCornerShape(999.dp))
                    .border(if (selected) 1.3.dp else 0.7.dp, border, RoundedCornerShape(999.dp))
                    .clickable {
                        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                        onSelectTarget(actor)
                    }
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 11.dp, vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    Icon(
                        imageVector = actorIcon(actor),
                        contentDescription = null,
                        tint = if (selected) color else TextSecondary,
                        modifier = Modifier.size(14.dp)
                    )
                    Text(
                        text = actor.shortLabel,
                        color = if (selected) TextPrimary else TextSecondary,
                        fontSize = 12.sp,
                        fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                        maxLines = 1
                    )
                }
            }
        }

        // Compact PC Silent toggle pill
        Surface(
            shape = RoundedCornerShape(999.dp),
            color = if (pcSilent) Color(0xFF64748B).copy(alpha = 0.34f) else SurfaceCard,
            modifier = Modifier
                .clip(RoundedCornerShape(999.dp))
                .border(
                    width = 0.8.dp,
                    color = if (pcSilent) Color(0xFF94A3B8) else BorderSubtle,
                    shape = RoundedCornerShape(999.dp)
                )
                .clickable {
                    haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
                    onTogglePcSilent()
                }
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(4.dp)
            ) {
                Icon(
                    imageVector = if (pcSilent) Icons.AutoMirrored.Rounded.VolumeOff else Icons.AutoMirrored.Rounded.VolumeUp,
                    contentDescription = "Тихий режим ПК",
                    tint = if (pcSilent) Color(0xFFE2E8F0) else TextSecondary,
                    modifier = Modifier.size(14.dp)
                )
                Text(
                    text = if (pcSilent) "ПК тихо" else "ПК звук",
                    color = if (pcSilent) Color(0xFFE2E8F0) else TextSecondary,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Medium
                )
            }
        }
    }
}

@Composable
fun AgyDiveStepCardView(
    step: AgyDiveStepCard,
    modifier: Modifier = Modifier,
    defaultExpanded: Boolean = false
) {
    var expanded by remember(step.id) { mutableStateOf(defaultExpanded) }
    var fullscreenImage by remember { mutableStateOf(false) }

    val bitmap = remember(step.screenshotBase64) {
        val raw = step.screenshotBase64 ?: return@remember null
        try {
            val clean = raw.substringAfter("base64,", raw)
            val bytes = Base64.decode(clean, Base64.DEFAULT)
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)?.asImageBitmap()
        } catch (_: Exception) {
            null
        }
    }

    val progress = if (step.totalSteps > 0) {
        (step.step.toFloat() / step.totalSteps.toFloat()).coerceIn(0f, 1f)
    } else 0f

    Surface(
        shape = RoundedCornerShape(16.dp),
        color = Color(0xFF1E1A16),
        modifier = modifier
            .fillMaxWidth()
            .border(1.dp, AgyDiveColor.copy(alpha = 0.45f), RoundedCornerShape(16.dp))
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .clickable(enabled = bitmap != null) { expanded = !expanded },
                verticalAlignment = Alignment.CenterVertically
            ) {
                Box(
                    modifier = Modifier
                        .size(26.dp)
                        .clip(CircleShape)
                        .background(AgyDiveColor.copy(alpha = 0.22f)),
                    contentAlignment = Alignment.Center
                ) {
                    Icon(
                        imageVector = Icons.Rounded.NearMe,
                        contentDescription = null,
                        tint = AgyDiveColor,
                        modifier = Modifier.size(14.dp)
                    )
                }
                Spacer(Modifier.width(8.dp))
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = buildString {
                            append(step.chainLabel.ifBlank { "AGYDIVE" })
                            if (step.totalSteps > 0) append(" · Шаг ${step.step}/${step.totalSteps}")
                            else if (step.step > 0) append(" · Шаг ${step.step}")
                        },
                        color = AgyDiveColor,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.Bold
                    )
                    if (step.action.isNotBlank()) {
                        Text(
                            text = step.action,
                            color = TextPrimary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
                if (bitmap != null) {
                    Icon(
                        imageVector = if (expanded) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
                        contentDescription = "Скриншот",
                        tint = AgyDiveColor
                    )
                }
            }

            if (step.totalSteps > 0) {
                Spacer(Modifier.height(6.dp))
                LinearProgressIndicator(
                    progress = { progress },
                    color = AgyDiveColor,
                    trackColor = AgyDiveColor.copy(alpha = 0.16f),
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .clip(RoundedCornerShape(999.dp))
                )
            }

            if (step.say.isNotBlank()) {
                Spacer(Modifier.height(6.dp))
                Text(
                    text = step.say,
                    color = TextSecondary,
                    fontSize = 12.sp,
                    lineHeight = 17.sp
                )
            }

            AnimatedVisibility(visible = expanded && bitmap != null) {
                if (bitmap != null) {
                    Column {
                        Spacer(Modifier.height(8.dp))
                        Image(
                            bitmap = bitmap,
                            contentDescription = "Скриншот экрана ПК",
                            contentScale = ContentScale.FillWidth,
                            modifier = Modifier
                                .fillMaxWidth()
                                .heightIn(max = 220.dp)
                                .clip(RoundedCornerShape(10.dp))
                                .border(0.7.dp, BorderSubtle, RoundedCornerShape(10.dp))
                                .clickable { fullscreenImage = true }
                        )
                        Text(
                            text = "Нажми на скриншот для увеличения",
                            color = TextSecondary,
                            fontSize = 10.sp,
                            modifier = Modifier.padding(top = 4.dp)
                        )
                    }
                }
            }
        }
    }

    if (fullscreenImage && bitmap != null) {
        Dialog(
            onDismissRequest = { fullscreenImage = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .background(Color.Black.copy(alpha = 0.94f))
                    .padding(12.dp)
            ) {
                Image(
                    bitmap = bitmap,
                    contentDescription = "Скриншот ПК",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { fullscreenImage = false }
                )
                IconButton(
                    onClick = { fullscreenImage = false },
                    modifier = Modifier
                        .align(Alignment.TopEnd)
                        .background(SurfaceDark.copy(alpha = 0.8f), CircleShape)
                ) {
                    Icon(Icons.Rounded.Close, contentDescription = "Закрыть", tint = Color.White)
                }
            }
        }
    }
}
