package com.agyphone.app.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.graphics.Color
import com.agyphone.app.data.ActorId
import com.agyphone.app.ui.LocalStrings
import com.agyphone.app.ui.stringsForLang

val BgDark = Color(0xFF050507)
val BgElevated = Color(0xFF0B0A0E)
val SurfaceDark = Color(0xFF100E12)
val SurfaceCard = Color(0xFF181216)
val SurfaceGlass = Color(0xCC120D10)
val BorderSubtle = Color(0xFF3E191B)
val CallGreen = Color(0xFF22C55E)
val HangupRed = Color(0xFFE61C1D)
val WarnAmber = Color(0xFFF59E0B)
val TextPrimary = Color(0xFFF6F4F2)
val TextSecondary = Color(0xFFB3A5A8)
val TextMuted = Color(0xFF7A6D72)
val UserBubble = Color(0xFF5A0B0D)

// Brand Identity Colors (Strong Black + Signal Red #E61C1D + AGYstorm Purple #7A14FF)
val AgySignalRed = Color(0xFFE61C1D)
val AgyStormPurple = Color(0xFF7A14FF)

// Actor Identity Colors
val AntigravityColor = AgySignalRed
val NevadaColor = Color(0xFF64748B)
val NevadaSilentColor = Color(0xFF64748B)
val AgyDiveColor = AgySignalRed

fun ActorId.accentColor(): Color = when (this) {
    ActorId.ANTIGRAVITY -> AntigravityColor
    ActorId.NEVADA -> NevadaColor
    ActorId.NEVADA_SILENT -> NevadaSilentColor
    ActorId.AGYSCOUT -> Color(0xFF25C5A3)
    ActorId.AGYDIVE -> AgyDiveColor
}

// Legacy alias kept so any reused refs stay consistent
val AccentBlue = AntigravityColor

private val AgyDarkColors = darkColorScheme(
    primary = AgySignalRed,
    onPrimary = Color.White,
    secondary = NevadaColor,
    onSecondary = Color(0xFF031A17),
    tertiary = AgyDiveColor,
    onTertiary = Color(0xFF1D0D00),
    background = Color(0xFF050507),
    onBackground = TextPrimary,
    surface = Color(0xFF100D0F),
    onSurface = TextPrimary,
    surfaceVariant = Color(0xFF1B1214),
    onSurfaceVariant = TextSecondary,
    error = HangupRed
)

private val AgyStormDarkColors = darkColorScheme(
    primary = AgyStormPurple,
    onPrimary = Color.White,
    secondary = AgySignalRed,
    onSecondary = Color.White,
    tertiary = NevadaColor,
    onTertiary = Color(0xFF031A17),
    background = Color(0xFF06050A),
    onBackground = Color(0xFFF6F3FF),
    surface = Color(0xFF110C1A),
    onSurface = Color(0xFFF6F3FF),
    surfaceVariant = Color(0xFF1C1329),
    onSurfaceVariant = Color(0xFFB5A7CE),
    error = AgySignalRed
)

@Composable
fun AgyPhoneTheme(
    appTheme: String = "agy",
    appLanguage: String = "ru",
    content: @Composable () -> Unit
) {
    val scheme = if (appTheme.equals("agystorm", ignoreCase = true)) AgyStormDarkColors else AgyDarkColors
    CompositionLocalProvider(LocalStrings provides stringsForLang(appLanguage)) {
        MaterialTheme(
            colorScheme = scheme,
            content = content
        )
    }
}
