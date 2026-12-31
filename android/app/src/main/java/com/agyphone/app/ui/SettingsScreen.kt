package com.agyphone.app.ui

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.PhoneInTalk
import androidx.compose.material.icons.rounded.QrCodeScanner
import androidx.compose.material.icons.rounded.Visibility
import androidx.compose.material.icons.rounded.VisibilityOff
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.agyphone.app.R
import com.agyphone.app.data.AppIconManager
import com.agyphone.app.data.AppIconOption
import com.agyphone.app.data.AppSettings
import com.agyphone.app.data.CleartextPolicy
import com.agyphone.app.data.ReadinessItem
import com.agyphone.app.data.ReadinessLevel
import com.agyphone.app.data.ServerRuntimeSettings
import com.agyphone.app.data.UpdateState
import com.agyphone.app.data.UpdateStatus
import com.agyphone.app.data.VoiceOption
import com.agyphone.app.ui.theme.AgySignalRed
import com.agyphone.app.ui.theme.AgyStormPurple
import com.agyphone.app.ui.theme.AntigravityColor
import com.agyphone.app.ui.theme.BorderSubtle
import com.agyphone.app.ui.theme.CallGreen
import com.agyphone.app.ui.theme.HangupRed
import com.agyphone.app.ui.theme.SurfaceCard
import com.agyphone.app.ui.theme.SurfaceDark
import com.agyphone.app.ui.theme.TextPrimary
import com.agyphone.app.ui.theme.TextSecondary
import com.agyphone.app.ui.theme.WarnAmber

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(
    settings: AppSettings,
    runtimeSettings: ServerRuntimeSettings,
    readinessItems: List<ReadinessItem>,
    activeHost: String,
    updateState: UpdateState,
    onCheckUpdate: () -> Unit,
    onInstallUpdate: () -> Unit,
    onBack: () -> Unit,
    onScanQr: () -> Unit,
    onSave: (AppSettings, Boolean) -> Unit,
    onFixReadinessItem: (String) -> Unit,
    onTestCall: () -> Unit
) {
    var serverUrl by remember(settings.serverUrl) { mutableStateOf(settings.serverUrl) }
    var extraHostsText by remember(settings.candidateHosts) {
        mutableStateOf(
            settings.candidateHosts
                .filter { !it.equals(settings.serverUrl, ignoreCase = true) }
                .joinToString("\n")
        )
    }
    var token by remember(settings.pairingToken) { mutableStateOf(settings.pairingToken) }
    var showToken by remember { mutableStateOf(false) }
    val effectiveVoice = remember(settings.voiceName, runtimeSettings.voiceName) {
        runtimeSettings.voiceName.takeIf { VoiceOption.find(it) != null } ?: settings.voiceName
    }
    var voiceName by remember(effectiveVoice) { mutableStateOf(effectiveVoice) }
    var voiceLang by remember(effectiveVoice, settings.voiceLanguage) {
        mutableStateOf(VoiceOption.find(effectiveVoice)?.language ?: settings.voiceLanguage)
    }
    var voiceEdited by remember { mutableStateOf(false) }
    var autoSpeaker by remember(settings.autoSpeaker) { mutableStateOf(settings.autoSpeaker) }
    var assistantNameInput by remember(runtimeSettings.assistantName, settings.assistantName) {
        mutableStateOf(
            runtimeSettings.assistantName.ifBlank { settings.assistantName.ifBlank { "Nevada" } }
        )
    }
    var assistantNameEdited by remember { mutableStateOf(false) }
    val s = LocalStrings.current
    val context = LocalContext.current
    var selectedIcon by remember { mutableStateOf(AppIconManager.getCurrentIcon(context)) }
    var selectedTheme by remember(settings.appTheme) { mutableStateOf(settings.appTheme) }
    var selectedLang by remember(settings.appLanguage) { mutableStateOf(settings.appLanguage) }
    val activeAccent = if (selectedTheme.equals("agystorm", ignoreCase = true)) AgyStormPurple else AgySignalRed
    val activeBg = MaterialTheme.colorScheme.background
    val activeSurface = MaterialTheme.colorScheme.surface
    val activeCard = MaterialTheme.colorScheme.surfaceVariant
    val activeBorder = activeAccent.copy(alpha = 0.42f)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(activeBg)
            .statusBarsPadding()
            .navigationBarsPadding()
    ) {
        Surface(color = activeSurface, modifier = Modifier.fillMaxWidth()) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 8.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                IconButton(onClick = onBack) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Rounded.ArrowBack,
                        contentDescription = s.backCd,
                        tint = TextPrimary
                    )
                }
                Text(
                    text = s.settingsTitle,
                    color = TextPrimary,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold
                )
            }
        }

        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp)
        ) {
            // QR pairing primary action
            Button(
                onClick = onScanQr,
                colors = ButtonDefaults.buttonColors(
                    containerColor = CallGreen,
                    contentColor = Color(0xFF041B0B)
                ),
                shape = RoundedCornerShape(14.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(50.dp)
            ) {
                Icon(Icons.Rounded.QrCodeScanner, contentDescription = null)
                Spacer(Modifier.width(10.dp))
                Text(s.scanQrPc, fontWeight = FontWeight.Bold, fontSize = 15.sp)
            }

            // Call Readiness Diagnostics Card
            Surface(
                color = SurfaceDark,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.8.dp, BorderSubtle, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column {
                            Text(
                                text = s.callReadiness,
                                color = TextPrimary,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.Bold
                            )
                            val okCount = readinessItems.count { it.level == ReadinessLevel.OK }
                            Text(
                                text = s.checksPassed(okCount, readinessItems.size),
                                color = if (okCount == readinessItems.size) CallGreen else WarnAmber,
                                fontSize = 12.sp
                            )
                        }
                        OutlinedButton(
                            onClick = onTestCall,
                            shape = RoundedCornerShape(10.dp)
                        ) {
                            Icon(
                                Icons.Rounded.PhoneInTalk,
                                contentDescription = null,
                                modifier = Modifier.size(16.dp)
                            )
                            Spacer(Modifier.width(6.dp))
                            Text(s.testCall, fontSize = 12.sp)
                        }
                    }

                    readinessItems.forEach { item ->
                        val color = when (item.level) {
                            ReadinessLevel.OK -> CallGreen
                            ReadinessLevel.WARN -> WarnAmber
                            ReadinessLevel.ERROR -> HangupRed
                        }
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clip(RoundedCornerShape(10.dp))
                                .background(SurfaceCard)
                                .padding(horizontal = 10.dp, vertical = 8.dp),
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Box(
                                modifier = Modifier
                                    .size(9.dp)
                                    .clip(CircleShape)
                                    .background(color)
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = item.title,
                                    color = TextPrimary,
                                    fontSize = 13.sp,
                                    fontWeight = FontWeight.SemiBold
                                )
                                Text(
                                    text = item.detail,
                                    color = TextSecondary,
                                    fontSize = 11.sp
                                )
                            }
                            if (item.level != ReadinessLevel.OK && item.fixable) {
                                Column(horizontalAlignment = Alignment.End) {
                                    TextButton(onClick = { onFixReadinessItem(item.id) }) {
                                        Text(
                                            text = s.fix,
                                            color = color,
                                            fontSize = 12.sp,
                                            fontWeight = FontWeight.Bold
                                        )
                                    }
                                    if (item.id == "overlay") {
                                        TextButton(onClick = { onFixReadinessItem("app_info") }) {
                                            Text(
                                                text = s.appInfoBtn,
                                                color = TextSecondary,
                                                fontSize = 10.5.sp
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }

            // Server connection & failover hosts
            Surface(
                color = SurfaceDark,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.8.dp, BorderSubtle, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(s.serverHosts, color = TextPrimary, fontWeight = FontWeight.Bold)
                    if (activeHost.isNotBlank()) {
                        Text(
                            text = s.activeHost(activeHost),
                            color = CallGreen,
                            fontSize = 12.sp
                        )
                    }
                    OutlinedTextField(
                        value = serverUrl,
                        onValueChange = { serverUrl = it },
                        label = { Text(s.primaryUrlLabel) },
                        singleLine = true,
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = AntigravityColor,
                            unfocusedBorderColor = BorderSubtle,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )

                    OutlinedTextField(
                        value = extraHostsText,
                        onValueChange = { extraHostsText = it },
                        label = { Text(s.backupHostsLabel) },
                        minLines = 2,
                        maxLines = 4,
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = AntigravityColor,
                            unfocusedBorderColor = BorderSubtle,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )

                    OutlinedTextField(
                        value = token,
                        onValueChange = { token = it },
                        label = { Text(s.tokenLabel) },
                        singleLine = true,
                        visualTransformation = if (showToken) VisualTransformation.None else PasswordVisualTransformation(),
                        trailingIcon = {
                            IconButton(onClick = { showToken = !showToken }) {
                                Icon(
                                    imageVector = if (showToken) Icons.Rounded.VisibilityOff else Icons.Rounded.Visibility,
                                    contentDescription = s.showTokenCd,
                                    tint = TextSecondary
                                )
                            }
                        },
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = AntigravityColor,
                            unfocusedBorderColor = BorderSubtle,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )

                    Button(
                        onClick = {
                            val extras = extraHostsText
                                .lines()
                                .map { AppSettings.normalizeHost(it) }
                                .filter { it.isNotBlank() }
                            val primary = AppSettings.normalizeHost(serverUrl)
                            val merged = LinkedHashSet<String>()
                            if (primary.isNotBlank()) merged.add(primary)
                            merged.addAll(extras)
                            onSave(
                                settings.copy(
                                    serverUrl = primary,
                                    candidateHosts = merged.toList(),
                                    pairingToken = token.trim(),
                                    voiceLanguage = if (voiceEdited) voiceLang else settings.voiceLanguage,
                                    autoSpeaker = autoSpeaker,
                                    voiceName = if (voiceEdited) voiceName else settings.voiceName,
                                    appTheme = selectedTheme,
                                    appLanguage = selectedLang,
                                    assistantName = if (assistantNameEdited) assistantNameInput.trim().ifEmpty { "Nevada" } else runtimeSettings.assistantName.ifBlank { settings.assistantName }
                                ),
                                voiceEdited
                            )
                        },
                        shape = RoundedCornerShape(12.dp),
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Text(s.saveReconnect, fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            // Voice & runtime info
            Surface(
                color = activeSurface,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.9.dp, activeBorder, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(s.voiceCard, color = TextPrimary, fontWeight = FontWeight.Bold)
                    Text(
                        text = "${runtimeSettings.sttEngine} · ${runtimeSettings.ttsProvider} · ${runtimeSettings.voiceName}",
                        color = TextSecondary,
                        fontSize = 11.sp
                    )
                    OutlinedTextField(
                        value = assistantNameInput,
                        onValueChange = {
                            if (it.length <= 32) {
                                assistantNameInput = it
                                assistantNameEdited = true
                            }
                        },
                        label = { Text(s.assistantNameLabel) },
                        placeholder = { Text("Nevada") },
                        singleLine = true,
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = activeAccent,
                            unfocusedBorderColor = activeBorder,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary,
                            focusedLabelColor = activeAccent,
                            unfocusedLabelColor = TextSecondary
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )

                    FlowRow(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp)
                    ) {
                        VoiceOption.ALL.forEach { opt ->
                            FilterChip(
                                selected = voiceName.equals(opt.id, ignoreCase = true),
                                onClick = {
                                    voiceName = opt.id
                                    voiceLang = opt.language
                                    voiceEdited = true
                                },
                                label = { Text(opt.label, fontSize = 12.sp) }
                            )
                        }
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(s.autoSpeaker, color = TextPrimary, fontSize = 14.sp)
                            Text(s.autoSpeakerSub, color = TextSecondary, fontSize = 12.sp)
                        }
                        Switch(checked = autoSpeaker, onCheckedChange = { autoSpeaker = it })
                    }
                }
            }

            // Language switcher card (RU / EN)
            Surface(
                color = activeSurface,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.9.dp, activeBorder, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(s.languageTitle, color = TextPrimary, fontWeight = FontWeight.Bold)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        listOf("ru" to "Русский", "en" to "English").forEach { (code, label) ->
                            val isSelected = selectedLang.equals(code, ignoreCase = true)
                            Surface(
                                shape = RoundedCornerShape(12.dp),
                                color = if (isSelected) activeAccent.copy(alpha = 0.22f) else activeCard,
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(12.dp))
                                    .border(
                                        width = if (isSelected) 2.dp else 0.8.dp,
                                        color = if (isSelected) activeAccent else BorderSubtle,
                                        shape = RoundedCornerShape(12.dp)
                                    )
                                    .clickable {
                                        selectedLang = code
                                        if (code != settings.appLanguage) onSave(settings.copy(appLanguage = code), false)
                                    }
                            ) {
                                Box(
                                    modifier = Modifier.padding(vertical = 12.dp),
                                    contentAlignment = Alignment.Center
                                ) {
                                    Text(
                                        text = label,
                                        color = if (isSelected) TextPrimary else TextSecondary,
                                        fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium,
                                        fontSize = 14.sp
                                    )
                                }
                            }
                        }
                    }
                }
            }

            // Theme switcher card (AGY vs AGYstorm)
            Surface(
                color = activeSurface,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.9.dp, activeBorder, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(s.themeTitle, color = TextPrimary, fontWeight = FontWeight.Bold)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        val themeItems = listOf(
                            Triple("agy", "AGY", AgySignalRed),
                            Triple("agystorm", "AGYstorm", AgyStormPurple)
                        )
                        themeItems.forEach { (id, label, accent) ->
                            val isSelected = selectedTheme.equals(id, ignoreCase = true)
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .background(if (isSelected) accent.copy(alpha = 0.20f) else activeCard)
                                    .border(
                                        width = if (isSelected) 2.dp else 0.8.dp,
                                        color = if (isSelected) accent else BorderSubtle,
                                        shape = RoundedCornerShape(14.dp)
                                    )
                                    .clickable {
                                        selectedTheme = id
                                        if (id != settings.appTheme) onSave(settings.copy(appTheme = id), false)
                                    }
                                    .padding(vertical = 12.dp, horizontal = 8.dp)
                            ) {
                                Box(
                                    modifier = Modifier
                                        .size(28.dp)
                                        .clip(CircleShape)
                                        .background(accent)
                                        .border(2.dp, Color.Black, CircleShape)
                                )
                                Spacer(Modifier.height(6.dp))
                                Text(
                                    text = label,
                                    color = if (isSelected) TextPrimary else TextSecondary,
                                    fontSize = 13.sp,
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium
                                )
                                Text(
                                    text = if (id == "agystorm") s.themeStormSub else s.themeAgySub,
                                    color = TextSecondary,
                                    fontSize = 10.sp
                                )
                            }
                        }
                    }
                }
            }

            // App Icon switcher card
            Surface(
                color = activeSurface,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.9.dp, activeBorder, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp)
                ) {
                    Text(s.iconTitle, color = TextPrimary, fontWeight = FontWeight.Bold)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        val iconItems = listOf(
                            Triple(AppIconOption.DEFAULT, R.drawable.ic_icon_preview_default, s.iconDefault),
                            Triple(AppIconOption.FANCY, R.drawable.ic_icon_preview_fancy, s.iconFancy),
                            Triple(AppIconOption.STORM, R.drawable.ic_icon_preview_storm, s.iconStorm)
                        )
                        iconItems.forEach { (option, previewRes, optLabel) ->
                            val isSelected = selectedIcon == option
                            val cardAccent = if (option == AppIconOption.STORM) AgyStormPurple else activeAccent
                            Column(
                                horizontalAlignment = Alignment.CenterHorizontally,
                                modifier = Modifier
                                    .weight(1f)
                                    .clip(RoundedCornerShape(14.dp))
                                    .background(if (isSelected) cardAccent.copy(alpha = 0.18f) else activeCard)
                                    .border(
                                        width = if (isSelected) 2.dp else 0.8.dp,
                                        color = if (isSelected) cardAccent else BorderSubtle,
                                        shape = RoundedCornerShape(14.dp)
                                    )
                                    .clickable {
                                        if (selectedIcon != option) {
                                            AppIconManager.setIcon(context, option)
                                            selectedIcon = option
                                        }
                                    }
                                    .padding(vertical = 10.dp, horizontal = 4.dp)
                            ) {
                                Image(
                                    painter = painterResource(previewRes),
                                    contentDescription = optLabel,
                                    modifier = Modifier
                                        .size(56.dp)
                                        .clip(RoundedCornerShape(12.dp))
                                )
                                Spacer(Modifier.height(6.dp))
                                Text(
                                    text = optLabel,
                                    color = if (isSelected) TextPrimary else TextSecondary,
                                    fontSize = 11.5.sp,
                                    fontWeight = if (isSelected) FontWeight.Bold else FontWeight.Medium
                                )
                            }
                        }
                    }
                    Text(
                        text = s.iconNote,
                        color = TextSecondary,
                        fontSize = 11.sp
                    )
                }
            }

            // Antigravity Limits Card
            AntigravityLimitsCard(
                baseUrlRaw = activeHost.ifBlank { settings.serverUrl },
                token = settings.pairingToken,
                isRu = settings.appLanguage != "en",
                surfaceColor = activeSurface,
                borderColor = activeBorder,
                accentColor = activeAccent
            )

            // App Updates Card
            Surface(
                color = activeSurface,
                shape = RoundedCornerShape(16.dp),
                modifier = Modifier
                    .fillMaxWidth()
                    .border(0.9.dp, activeBorder, RoundedCornerShape(16.dp))
            ) {
                Column(
                    modifier = Modifier.padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp)
                ) {
                    Text(s.updatesTitle, color = TextPrimary, fontWeight = FontWeight.Bold)
                    val verName = updateState.currentVersionName.ifBlank { "2.4.7" }
                    val verCode = if (updateState.currentVersionCode > 0L) updateState.currentVersionCode else 28L
                    Text(
                        text = s.updateCurrentVersion(verName, verCode),
                        color = TextSecondary,
                        fontSize = 12.sp
                    )
                    val pct = (updateState.progress * 100).toInt().coerceIn(0, 100)
                    val statusLine = when (updateState.status) {
                        UpdateStatus.CHECKING -> s.updateChecking
                        UpdateStatus.UP_TO_DATE -> s.updateUpToDate
                        UpdateStatus.AVAILABLE -> s.updateAvailable(updateState.remoteVersionName.ifBlank { "v${updateState.remoteVersionCode}" })
                        UpdateStatus.DOWNLOADING -> s.updateDownloading(pct)
                        UpdateStatus.NEEDS_PERMISSION -> s.updateNeedsPerm
                        UpdateStatus.READY_TO_INSTALL -> s.updateAvailable(updateState.remoteVersionName.ifBlank { "APK" })
                        UpdateStatus.ERROR -> s.updateError(updateState.error.ifBlank { "?" })
                        UpdateStatus.IDLE -> ""
                    }
                    if (statusLine.isNotEmpty()) {
                        val lineColor = when (updateState.status) {
                            UpdateStatus.AVAILABLE, UpdateStatus.READY_TO_INSTALL -> CallGreen
                            UpdateStatus.NEEDS_PERMISSION -> WarnAmber
                            UpdateStatus.ERROR -> HangupRed
                            else -> TextSecondary
                        }
                        Text(text = statusLine, color = lineColor, fontSize = 12.sp)
                    }
                    if (updateState.status == UpdateStatus.DOWNLOADING) {
                        LinearProgressIndicator(
                            progress = { updateState.progress },
                            color = activeAccent,
                            trackColor = Color.White.copy(alpha = 0.14f),
                            modifier = Modifier.fillMaxWidth().height(5.dp).clip(RoundedCornerShape(3.dp))
                        )
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        OutlinedButton(
                            onClick = onCheckUpdate,
                            enabled = updateState.status != UpdateStatus.CHECKING && updateState.status != UpdateStatus.DOWNLOADING,
                            modifier = Modifier.weight(1f),
                            shape = RoundedCornerShape(10.dp)
                        ) {
                            Text(s.updateCheckBtn, color = TextPrimary, fontSize = 12.5.sp)
                        }
                        if (updateState.status in setOf(
                                UpdateStatus.AVAILABLE,
                                UpdateStatus.NEEDS_PERMISSION,
                                UpdateStatus.READY_TO_INSTALL
                            )
                        ) {
                            val installLabel = when (updateState.status) {
                                UpdateStatus.NEEDS_PERMISSION -> s.updateAllowBtn
                                UpdateStatus.READY_TO_INSTALL -> s.updateReadyBtn
                                else -> s.updateInstallBtn
                            }
                            Button(
                                onClick = onInstallUpdate,
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = activeAccent,
                                    contentColor = Color.White
                                ),
                                modifier = Modifier.weight(1f),
                                shape = RoundedCornerShape(10.dp)
                            ) {
                                Text(installLabel, fontWeight = FontWeight.Bold, fontSize = 12.5.sp)
                            }
                        }
                    }
                }
            }

            Text(
                text = s.footer,
                color = TextSecondary,
                fontSize = 11.sp,
                modifier = Modifier.align(Alignment.CenterHorizontally)
            )
            Spacer(Modifier.height(8.dp))
        }
    }
}

private data class LimitBucketUi(
    val label: String,
    val percent: Double,
    val resetsIn: String
)

private data class AntigravityLimitsUi(
    val ok: Boolean = false,
    val strategy: String = "",
    val gemini5h: LimitBucketUi? = null,
    val geminiWeekly: LimitBucketUi? = null,
    val claude5h: LimitBucketUi? = null,
    val claudeWeekly: LimitBucketUi? = null,
    val error: String = ""
)

private fun normalizeHttpBaseForLimits(raw: String): String {
    var base = raw.trim().trimEnd('/')
    if (base.isEmpty()) return ""
    if (base.startsWith("ws://", ignoreCase = true)) base = "http://" + base.substring(5)
    else if (base.startsWith("wss://", ignoreCase = true)) base = "https://" + base.substring(6)
    else if (!base.startsWith("http://", ignoreCase = true) && !base.startsWith("https://", ignoreCase = true)) {
        base = "http://$base"
    }
    return base.removeSuffix("/ws")
}

private suspend fun fetchAntigravityLimits(baseUrlRaw: String, token: String, forceRefresh: Boolean): AntigravityLimitsUi =
    withContext(Dispatchers.IO) {
        val base = normalizeHttpBaseForLimits(baseUrlRaw)
        if (base.isEmpty()) return@withContext AntigravityLimitsUi(ok = false, error = "no_host")
        try {
            val url = URL("$base/api/limits" + if (forceRefresh) "?refresh=1" else "")
            CleartextPolicy.enforce(url.protocol, url.host)
            val conn = (url.openConnection() as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = 5000
                readTimeout = 10000
                if (token.isNotBlank()) setRequestProperty("Authorization", "Bearer $token")
            }
            val code = conn.responseCode
            val stream = if (code in 200..299) conn.inputStream else conn.errorStream
            val body = stream?.bufferedReader()?.use { it.readText() } ?: ""
            conn.disconnect()
            if (code !in 200..299) {
                return@withContext AntigravityLimitsUi(ok = false, error = "HTTP $code")
            }
            val root = JSONObject(body)
            if (!root.optBoolean("ok", false)) {
                return@withContext AntigravityLimitsUi(ok = false, error = root.optString("error", "Unavailable"))
            }
            val groups = root.optJSONObject("groups")
            fun parseBucket(groupKey: String, bucketKey: String, label: String): LimitBucketUi? {
                val b = groups?.optJSONObject(groupKey)?.optJSONObject("buckets")?.optJSONObject(bucketKey) ?: return null
                if (!b.has("remainingPercent") || b.isNull("remainingPercent")) return null
                return LimitBucketUi(
                    label = label,
                    percent = b.optDouble("remainingPercent", 0.0).coerceIn(0.0, 100.0),
                    resetsIn = if (b.isNull("resetsIn")) "" else b.optString("resetsIn", "")
                )
            }
            AntigravityLimitsUi(
                ok = true,
                strategy = root.optString("strategy", ""),
                gemini5h = parseBucket("gemini", "5h", "Gemini 5h"),
                geminiWeekly = parseBucket("gemini", "weekly", "Gemini Weekly"),
                claude5h = parseBucket("claude_gpt", "5h", "Claude/GPT 5h"),
                claudeWeekly = parseBucket("claude_gpt", "weekly", "Claude/GPT Weekly")
            )
        } catch (e: Exception) {
            AntigravityLimitsUi(ok = false, error = e.message ?: "Error")
        }
    }

@Composable
private fun AntigravityLimitsCard(
    baseUrlRaw: String,
    token: String,
    isRu: Boolean,
    surfaceColor: Color,
    borderColor: Color,
    accentColor: Color
) {
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<AntigravityLimitsUi?>(null) }
    var loading by remember { mutableStateOf(false) }

    fun load(force: Boolean) {
        if (loading) return
        loading = true
        scope.launch {
            state = fetchAntigravityLimits(baseUrlRaw, token, force)
            loading = false
        }
    }

    LaunchedEffect(baseUrlRaw, token) {
        if (baseUrlRaw.isNotBlank()) load(false)
    }

    Surface(
        color = surfaceColor,
        shape = RoundedCornerShape(16.dp),
        modifier = Modifier
            .fillMaxWidth()
            .border(0.9.dp, borderColor, RoundedCornerShape(16.dp))
    ) {
        Column(
            modifier = Modifier.padding(14.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = if (isRu) "Лимиты Antigravity" else "Antigravity Limits",
                    color = TextPrimary,
                    fontWeight = FontWeight.Bold
                )
                TextButton(onClick = { load(true) }, enabled = !loading && baseUrlRaw.isNotBlank()) {
                    Text(
                        text = if (loading) "..." else (if (isRu) "Обновить" else "Refresh"),
                        color = accentColor,
                        fontSize = 12.sp
                    )
                }
            }

            val s = state
            when {
                baseUrlRaw.isBlank() -> {
                    Text(
                        text = if (isRu) "Подключитесь к ПК, чтобы видеть лимиты." else "Connect to PC to view limits.",
                        color = TextSecondary,
                        fontSize = 12.sp
                    )
                }
                s == null && loading -> {
                    Text(
                        text = if (isRu) "Загрузка..." else "Loading...",
                        color = TextSecondary,
                        fontSize = 12.sp
                    )
                }
                s != null && !s.ok -> {
                    Text(
                        text = if (isRu) "Не удалось загрузить: ${s.error}" else "Failed to load: ${s.error}",
                        color = WarnAmber,
                        fontSize = 12.sp
                    )
                }
                s != null && s.ok -> {
                    val items = listOfNotNull(s.gemini5h, s.geminiWeekly, s.claude5h, s.claudeWeekly)
                    items.forEach { b ->
                        val pctColor = when {
                            b.percent < 10.0 -> HangupRed
                            b.percent < 25.0 -> WarnAmber
                            else -> CallGreen
                        }
                        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.SpaceBetween
                            ) {
                                Text(text = b.label, color = TextSecondary, fontSize = 12.sp)
                                val suffix = if (b.resetsIn.isNotBlank()) " · ${b.resetsIn}" else ""
                                Text(
                                    text = "${"%.1f".format(b.percent)}%$suffix",
                                    color = pctColor,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.SemiBold
                                )
                            }
                            LinearProgressIndicator(
                                progress = { (b.percent / 100.0).toFloat() },
                                color = pctColor,
                                trackColor = Color.White.copy(alpha = 0.12f),
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(5.dp)
                                    .clip(RoundedCornerShape(3.dp))
                            )
                        }
                    }
                    if (s.strategy.isNotBlank()) {
                        Text(
                            text = (if (isRu) "Режим: " else "Strategy: ") + s.strategy,
                            color = TextSecondary,
                            fontSize = 11.sp
                        )
                    }
                }
            }
        }
    }
}
