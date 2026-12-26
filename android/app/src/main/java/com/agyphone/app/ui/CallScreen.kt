package com.agyphone.app.ui

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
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
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.VolumeUp
import androidx.compose.material.icons.rounded.CallEnd
import androidx.compose.material.icons.rounded.GraphicEq
import androidx.compose.material.icons.rounded.Hearing
import androidx.compose.material.icons.rounded.Mic
import androidx.compose.material.icons.rounded.MicOff
import androidx.compose.material.icons.rounded.RecordVoiceOver
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.agyphone.app.data.ActiveCallState
import com.agyphone.app.data.CallPhase
import com.agyphone.app.ui.theme.BgDark
import com.agyphone.app.ui.theme.CallGreen
import com.agyphone.app.ui.theme.HangupRed
import com.agyphone.app.ui.theme.SurfaceCard
import com.agyphone.app.ui.theme.TextPrimary
import com.agyphone.app.ui.theme.TextSecondary
import com.agyphone.app.ui.theme.UserBubble
import com.agyphone.app.ui.theme.WarnAmber
import com.agyphone.app.ui.theme.accentColor
import kotlinx.coroutines.delay

@Composable
fun CallScreen(
    call: ActiveCallState,
    onToggleMute: () -> Unit,
    onToggleSpeaker: () -> Unit,
    onInterruptListen: () -> Unit,
    onEndCall: () -> Unit
) {
    val s = LocalStrings.current
    var elapsedSec by remember(call.callId) { mutableLongStateOf(0L) }
    LaunchedEffect(call.callId, call.startedAt) {
        while (true) {
            val base = if (call.startedAt > 0L) call.startedAt else System.currentTimeMillis()
            elapsedSec = ((System.currentTimeMillis() - base) / 1000L).coerceAtLeast(0L)
            delay(1000)
        }
    }

    val listState = rememberLazyListState()
    LaunchedEffect(call.transcript.size, call.partialSpeech) {
        if (call.transcript.isNotEmpty()) {
            listState.animateScrollToItem(call.transcript.lastIndex)
        }
    }

    val actor = call.effectiveActor
    val actorAccent by animateColorAsState(
        targetValue = actor.accentColor(),
        animationSpec = tween(300),
        label = "callActorAccent"
    )
    val orbColor = when (call.phase) {
        CallPhase.LISTENING -> CallGreen
        CallPhase.AI_SPEAKING -> actorAccent
        CallPhase.AI_THINKING -> WarnAmber
        else -> actorAccent.copy(alpha = 0.8f)
    }

    val transition = rememberInfiniteTransition(label = "callOrb")
    val pulse by transition.animateFloat(
        initialValue = 0.96f,
        targetValue = if (call.phase == CallPhase.LISTENING || call.phase == CallPhase.AI_SPEAKING) 1.26f else 1.08f,
        animationSpec = infiniteRepeatable(
            animation = tween(900, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Reverse
        ),
        label = "orbPulse"
    )

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(actorAccent.copy(alpha = 0.28f), MaterialTheme.colorScheme.background, Color(0xFF040307))
                )
            )
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 20.dp, vertical = 14.dp),
        horizontalAlignment = Alignment.CenterHorizontally
    ) {
        // Live Actor Chain Pill
        Surface(
            shape = RoundedCornerShape(999.dp),
            color = actorAccent.copy(alpha = 0.2f),
            modifier = Modifier.border(1.dp, actorAccent.copy(alpha = 0.6f), RoundedCornerShape(999.dp))
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 14.dp, vertical = 6.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)
            ) {
                Icon(
                    imageVector = actorIcon(actor),
                    contentDescription = null,
                    tint = actorAccent,
                    modifier = Modifier.size(15.dp)
                )
                Text(
                    text = call.displayChain,
                    color = actorAccent,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.ExtraBold,
                    letterSpacing = 0.7.sp
                )
            }
        }

        Spacer(Modifier.height(10.dp))

        Text(
            text = actor.displayName,
            color = TextPrimary,
            fontSize = 23.sp,
            fontWeight = FontWeight.Bold
        )
        Spacer(Modifier.height(4.dp))
        Text(
            text = String.format("%02d:%02d  ·  %s", elapsedSec / 60, elapsedSec % 60, call.statusText.ifEmpty { s.connectedFallback }),
            color = orbColor,
            fontSize = 13.sp,
            fontWeight = FontWeight.Medium
        )

        Spacer(Modifier.height(20.dp))

        // Animated actor-colored voice orb
        val liveScale = if (call.phase == CallPhase.LISTENING && call.micLevel > 0.02f) {
            1.02f + (call.micLevel * 0.42f)
        } else {
            pulse
        }
        Box(
            contentAlignment = Alignment.Center,
            modifier = Modifier
                .size(142.dp)
                .clip(CircleShape)
                .clickable { onInterruptListen() }
        ) {
            Box(
                modifier = Modifier
                    .size(116.dp)
                    .scale(liveScale)
                    .clip(CircleShape)
                    .background(orbColor.copy(alpha = if (call.isSpeechDetected) 0.40f else 0.24f))
            )
            Box(
                modifier = Modifier
                    .size(88.dp)
                    .clip(CircleShape)
                    .background(orbColor.copy(alpha = 0.94f)),
                contentAlignment = Alignment.Center
            ) {
                Icon(
                    imageVector = when (call.phase) {
                        CallPhase.LISTENING -> Icons.Rounded.Mic
                        CallPhase.AI_SPEAKING -> Icons.Rounded.GraphicEq
                        else -> actorIcon(actor)
                    },
                    contentDescription = null,
                    tint = Color.White,
                    modifier = Modifier.size(40.dp)
                )
            }
        }

        if (call.partialSpeech.isNotBlank()) {
            Spacer(Modifier.height(10.dp))
            Surface(
                shape = RoundedCornerShape(14.dp),
                color = CallGreen.copy(alpha = 0.16f)
            ) {
                Text(
                    text = "🎙️ ${call.partialSpeech}",
                    color = TextPrimary,
                    fontSize = 14.sp,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp)
                )
            }
        }

        // Optional live AgyDive screenshot/step card during active call!
        call.latestDiveStep?.let { step ->
            Spacer(Modifier.height(12.dp))
            AgyDiveStepCardView(step = step, defaultExpanded = false)
        }

        Spacer(Modifier.height(12.dp))

        // Live mini-transcript
        LazyColumn(
            state = listState,
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
            contentPadding = PaddingValues(vertical = 6.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            items(call.transcript) { line ->
                val isUser = line.role == "user"
                val lineColor = line.actor.accentColor()
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start
                ) {
                    Surface(
                        shape = RoundedCornerShape(16.dp),
                        color = if (isUser) MaterialTheme.colorScheme.primary.copy(alpha = 0.38f) else MaterialTheme.colorScheme.surfaceVariant,
                        modifier = Modifier
                            .fillMaxWidth(0.86f)
                            .then(
                                if (!isUser) Modifier.border(0.7.dp, lineColor.copy(alpha = 0.35f), RoundedCornerShape(16.dp))
                                else Modifier
                            )
                    ) {
                        Column(modifier = Modifier.padding(horizontal = 13.dp, vertical = 9.dp)) {
                            if (!isUser && line.chainLabel.isNotBlank()) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Box(
                                        modifier = Modifier
                                            .size(6.dp)
                                            .clip(CircleShape)
                                            .background(lineColor)
                                    )
                                    Spacer(Modifier.width(5.dp))
                                    Text(
                                        text = line.chainLabel,
                                        color = lineColor,
                                        fontSize = 10.sp,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                                Spacer(Modifier.height(3.dp))
                            }
                            Text(
                                text = line.text,
                                color = TextPrimary,
                                fontSize = 14.sp,
                                lineHeight = 19.sp
                            )
                        }
                    }
                }
            }
        }

        Spacer(Modifier.height(12.dp))

        // Call controls
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(bottom = 10.dp),
            horizontalArrangement = Arrangement.SpaceEvenly,
            verticalAlignment = Alignment.CenterVertically
        ) {
            CallControlButton(
                icon = if (call.isMuted) Icons.Rounded.MicOff else Icons.Rounded.Mic,
                label = if (call.isMuted) s.micMute else s.micOn,
                containerColor = if (call.isMuted) Color.White else MaterialTheme.colorScheme.surfaceVariant,
                contentColor = if (call.isMuted) MaterialTheme.colorScheme.background else TextPrimary,
                onClick = onToggleMute
            )

            CallControlButton(
                icon = if (call.isSpeakerOn) Icons.AutoMirrored.Rounded.VolumeUp else Icons.Rounded.Hearing,
                label = if (call.isSpeakerOn) s.speakerOn else s.earpiece,
                containerColor = if (call.isSpeakerOn) actorAccent else MaterialTheme.colorScheme.surfaceVariant,
                contentColor = Color.White,
                onClick = onToggleSpeaker
            )

            CallControlButton(
                icon = Icons.Rounded.RecordVoiceOver,
                label = if (call.phase == CallPhase.LISTENING && call.isSpeechDetected) s.sendSpeech else s.talk,
                containerColor = CallGreen.copy(alpha = 0.24f),
                contentColor = CallGreen,
                onClick = onInterruptListen
            )

            CallControlButton(
                icon = Icons.Rounded.CallEnd,
                label = s.hangup,
                containerColor = HangupRed,
                contentColor = Color.White,
                onClick = onEndCall
            )
        }
    }
}

@Composable
private fun CallControlButton(
    icon: ImageVector,
    label: String,
    containerColor: Color,
    contentColor: Color,
    onClick: () -> Unit
) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        FilledIconButton(
            onClick = onClick,
            shape = CircleShape,
            colors = IconButtonDefaults.filledIconButtonColors(
                containerColor = containerColor,
                contentColor = contentColor
            ),
            modifier = Modifier.size(62.dp)
        ) {
            Icon(imageVector = icon, contentDescription = label, modifier = Modifier.size(28.dp))
        }
        Spacer(Modifier.height(6.dp))
        Text(text = label, color = TextSecondary, fontSize = 12.sp)
    }
}
