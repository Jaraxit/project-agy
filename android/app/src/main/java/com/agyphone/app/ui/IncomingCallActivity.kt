package com.agyphone.app.ui

import android.app.KeyguardManager
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Call
import androidx.compose.material.icons.rounded.CallEnd
import androidx.compose.material3.FloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.scale
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.agyphone.app.MainActivity
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.BridgeRepository
import com.agyphone.app.data.CallPhase
import com.agyphone.app.data.PrefsStore
import com.agyphone.app.service.BridgeConnectionService
import com.agyphone.app.ui.theme.AgyPhoneTheme
import com.agyphone.app.ui.theme.CallGreen
import com.agyphone.app.ui.theme.HangupRed
import com.agyphone.app.ui.theme.TextPrimary
import com.agyphone.app.ui.theme.TextSecondary
import com.agyphone.app.ui.theme.accentColor

class IncomingCallActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            )
        }
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)

        val fallbackCallId = intent.getStringExtra("callId").orEmpty()
        val fallbackReason = intent.getStringExtra("reason").orEmpty()
        val fallbackActor = ActorId.fromWire(intent.getStringExtra("actor"))
        val fallbackChain = intent.getStringExtra("chainLabel").orEmpty()

        val savedPrefs = PrefsStore(this).load()
        setContent {
            AgyPhoneTheme(appTheme = savedPrefs.appTheme, appLanguage = savedPrefs.appLanguage) {
                val s = LocalStrings.current
                val call by BridgeRepository.activeCall.collectAsStateWithLifecycle()
                val callId = call.callId.ifEmpty { fallbackCallId }
                val reason = call.reason.ifEmpty { fallbackReason.ifEmpty { s.incomingFallbackReason } }
                val actor = if (call.callId.isNotEmpty()) call.effectiveActor else fallbackActor
                val chain = if (call.callId.isNotEmpty()) call.displayChain else fallbackChain.ifBlank { actor.badgeLabel }

                LaunchedEffect(call.phase) {
                    when (call.phase) {
                        CallPhase.IDLE -> finish()
                        CallPhase.CONNECTING,
                        CallPhase.AI_SPEAKING,
                        CallPhase.LISTENING,
                        CallPhase.AI_THINKING -> {
                            openActiveCallScreen(callId)
                        }
                        CallPhase.RINGING_INCOMING -> Unit
                    }
                }

                IncomingCallContent(
                    actor = actor,
                    chainLabel = chain,
                    reason = reason,
                    onAccept = {
                        acceptWithKeyguardDismiss(callId)
                    },
                    onDecline = {
                        BridgeConnectionService.declineIncomingCall(this@IncomingCallActivity, callId)
                        finish()
                    }
                )
            }
        }
    }

    private fun acceptWithKeyguardDismiss(callId: String) {
        val proceed = {
            BridgeConnectionService.acceptIncomingCall(this, callId)
            openActiveCallScreen(callId)
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val km = getSystemService(KeyguardManager::class.java)
            if (km != null && km.isKeyguardLocked) {
                km.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
                    override fun onDismissSucceeded() = proceed()
                    override fun onDismissCancelled() = proceed()
                    override fun onDismissError() = proceed()
                })
                return
            }
        }
        proceed()
    }

    private fun openActiveCallScreen(callId: String) {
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
        finish()
    }
}

@Composable
private fun IncomingCallContent(
    actor: ActorId,
    chainLabel: String,
    reason: String,
    onAccept: () -> Unit,
    onDecline: () -> Unit
) {
    val s = LocalStrings.current
    val accent = actor.accentColor()
    val transition = rememberInfiniteTransition(label = "ring")
    val pulse by transition.animateFloat(
        initialValue = 1f,
        targetValue = 1.42f,
        animationSpec = infiniteRepeatable(
            animation = tween(1050, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "pulse"
    )
    val alpha by transition.animateFloat(
        initialValue = 0.5f,
        targetValue = 0.0f,
        animationSpec = infiniteRepeatable(
            animation = tween(1050, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Restart
        ),
        label = "alpha"
    )

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(
                Brush.verticalGradient(
                    listOf(accent.copy(alpha = 0.30f), MaterialTheme.colorScheme.background, Color(0xFF05040A))
                )
            )
            .systemBarsPadding()
            .padding(horizontal = 28.dp, vertical = 24.dp)
    ) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState()),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween
        ) {
            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                Surface(
                    shape = RoundedCornerShape(999.dp),
                    color = accent.copy(alpha = 0.2f),
                    modifier = Modifier.border(1.dp, accent.copy(alpha = 0.65f), RoundedCornerShape(999.dp))
                ) {
                    Text(
                        text = s.incomingBadge(chainLabel),
                        color = accent,
                        fontSize = 11.sp,
                        fontWeight = FontWeight.ExtraBold,
                        letterSpacing = 0.6.sp,
                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 7.dp)
                    )
                }

                Spacer(Modifier.height(34.dp))

                Box(contentAlignment = Alignment.Center) {
                    Box(
                        modifier = Modifier
                            .size(138.dp)
                            .scale(pulse)
                            .clip(CircleShape)
                            .background(accent.copy(alpha = alpha))
                    )
                    Box(
                        modifier = Modifier
                            .size(116.dp)
                            .clip(CircleShape)
                            .background(
                                Brush.linearGradient(listOf(accent, CallGreen))
                            ),
                        contentAlignment = Alignment.Center
                    ) {
                        Icon(
                            imageVector = actorIcon(actor),
                            contentDescription = null,
                            tint = Color.White,
                            modifier = Modifier.size(56.dp)
                        )
                    }
                }

                Spacer(Modifier.height(28.dp))

                Text(
                    text = chainLabel.ifBlank { actor.displayName },
                    color = TextPrimary,
                    fontSize = 30.sp,
                    fontWeight = FontWeight.Bold,
                    textAlign = TextAlign.Center
                )
                Spacer(Modifier.height(6.dp))
                Text(
                    text = s.incomingSub,
                    color = TextSecondary,
                    fontSize = 15.sp
                )

                Spacer(Modifier.height(24.dp))

                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = MaterialTheme.colorScheme.surfaceVariant.copy(alpha = 0.92f),
                    modifier = Modifier
                        .fillMaxWidth()
                        .border(0.8.dp, accent.copy(alpha = 0.35f), RoundedCornerShape(18.dp))
                ) {
                    Text(
                        text = reason,
                        color = TextPrimary,
                        fontSize = 16.sp,
                        lineHeight = 22.sp,
                        textAlign = TextAlign.Center,
                        modifier = Modifier.padding(horizontal = 20.dp, vertical = 16.dp)
                    )
                }
            }

            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    FloatingActionButton(
                        onClick = onDecline,
                        shape = CircleShape,
                        containerColor = HangupRed,
                        contentColor = Color.White,
                        modifier = Modifier.size(74.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.CallEnd,
                            contentDescription = s.decline,
                            modifier = Modifier.size(34.dp)
                        )
                    }
                    Spacer(Modifier.height(10.dp))
                    Text(s.decline, color = TextSecondary, fontSize = 14.sp)
                }

                Column(horizontalAlignment = Alignment.CenterHorizontally) {
                    FloatingActionButton(
                        onClick = onAccept,
                        shape = CircleShape,
                        containerColor = CallGreen,
                        contentColor = Color.White,
                        modifier = Modifier.size(74.dp)
                    ) {
                        Icon(
                            imageVector = Icons.Rounded.Call,
                            contentDescription = s.accept,
                            modifier = Modifier.size(34.dp)
                        )
                    }
                    Spacer(Modifier.height(10.dp))
                    Text(s.accept, color = CallGreen, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}
