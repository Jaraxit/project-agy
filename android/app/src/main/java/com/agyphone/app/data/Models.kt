package com.agyphone.app.data

enum class ActorId(
    val wireId: String,
    val badgeLabel: String,
    val shortLabel: String,
    val displayName: String,
    val colorHex: Long,
    val silent: Boolean = false
) {
    ANTIGRAVITY(
        wireId = "antigravity",
        badgeLabel = "ANTIGRAVITY",
        shortLabel = "Antigravity",
        displayName = "Antigravity",
        colorHex = 0xFF7C5CFCL,
        silent = false
    ),
    NEVADA(
        wireId = "nevada",
        badgeLabel = "AGYQUICKTASK",
        shortLabel = "AgyQuickTask",
        displayName = "AgyQuickTask",
        colorHex = 0xFF64748BL,
        silent = true
    ),
    NEVADA_SILENT(
        wireId = "nevada_silent",
        badgeLabel = "AGYQUICKTASK",
        shortLabel = "AgyQuickTask",
        displayName = "AgyQuickTask",
        colorHex = 0xFF64748BL,
        silent = true
    ),
    AGYSCOUT("agyscout", "AgyScout", "AgyScout", "AgyScout", 0xFF25C5A3L),
    AGYDIVE(
        wireId = "agydive",
        badgeLabel = "AGYDIVE",
        shortLabel = "AgyDive",
        displayName = "AgyDive",
        colorHex = 0xFFE61C1DL,
        silent = false
    );

    companion object {
        fun fromWire(raw: String?, silent: Boolean = false): ActorId {
            val v = raw?.trim()?.lowercase().orEmpty()
            return when {
                v == "nevada_silent" || v == "silent_nevada" || v == "agyquicktask" || v == "nevada" -> NEVADA_SILENT
                v == "agyscout" -> AGYSCOUT
                v == "agydive" || v == "dive" || v == "agy_dive" -> AGYDIVE
                v == "antigravity" || v == "agy" -> ANTIGRAVITY
                else -> if (silent) NEVADA_SILENT else ANTIGRAVITY
            }
        }
    }
}

data class ActorIdentity(
    val actor: ActorId = ActorId.ANTIGRAVITY,
    val parent: ActorId? = null,
    val silent: Boolean = false,
    val chainLabel: String = ActorId.ANTIGRAVITY.badgeLabel,
    val state: String = "",
    val task: String = "",
    val updatedAt: Long = System.currentTimeMillis()
) {
    val effectiveActor: ActorId
        get() = if (actor == ActorId.NEVADA && silent) ActorId.NEVADA_SILENT else actor

    val displayChain: String
        get() {
            val clean = chainLabel.trim()
            if (clean.isNotEmpty()) return clean
            return if (parent != null && parent != effectiveActor) {
                "${parent.badgeLabel} → ${effectiveActor.badgeLabel}"
            } else {
                effectiveActor.badgeLabel
            }
        }
}

data class AgyDiveStepCard(
    val id: String,
    val step: Int,
    val totalSteps: Int,
    val action: String,
    val say: String,
    val screenshotBase64: String? = null,
    val actor: ActorId = ActorId.AGYDIVE,
    val parent: ActorId? = null,
    val silent: Boolean = false,
    val chainLabel: String = "AGYDIVE",
    val timestamp: Long = System.currentTimeMillis()
)

data class ChatAttachment(
    val url: String,
    val mediaType: String = "image/jpeg",
    val filename: String = ""
)

data class PendingImage(
    val id: String,
    val bytes: ByteArray,
    val base64: String,
    val mime: String = "image/jpeg"
)

data class ChatMessageAction(
    val type: String, // "delegation" or "topic"
    val id: String,
    val label: String = "",
    val status: String = ""
)

data class ChatMessage(
    val id: String,
    val role: String, // "user" or "agent" or "dive_step"
    val sender: String,
    val text: String,
    val timestamp: Long,
    val urgent: Boolean = false,
    val fromVoice: Boolean = false,
    val isQuestion: Boolean = false,
    val actor: ActorId = ActorId.ANTIGRAVITY,
    val parent: ActorId? = null,
    val silent: Boolean = false,
    val chainLabel: String = "",
    val screenshotBase64: String? = null,
    val diveStep: AgyDiveStepCard? = null,
    val attachmentUrl: String? = null,
    val mediaType: String? = null,
    val durationS: Float = 0f,
    val attachmentSteps: Int = 0,
    val attachments: List<ChatAttachment> = emptyList(),
    val action: ChatMessageAction? = null
)

data class TranscriptLine(
    val role: String, // "user" or "agent"
    val text: String,
    val timestamp: Long = System.currentTimeMillis(),
    val actor: ActorId = ActorId.ANTIGRAVITY,
    val chainLabel: String = ""
)

enum class ConnectionState {
    DISCONNECTED,
    CONNECTING,
    CONNECTED,
    AUTH_ERROR
}

enum class CallPhase {
    IDLE,
    RINGING_INCOMING,
    CONNECTING,
    AI_SPEAKING,
    LISTENING,
    AI_THINKING
}

data class ActiveCallState(
    val callId: String = "",
    val direction: String = "", // "agent_to_user" or "user_to_agent"
    val phase: CallPhase = CallPhase.IDLE,
    val reason: String = "",
    val openingMessage: String = "",
    val statusText: String = "",
    val partialSpeech: String = "",
    val micLevel: Float = 0f,
    val isSpeechDetected: Boolean = false,
    val startedAt: Long = 0L,
    val isMuted: Boolean = false,
    val isSpeakerOn: Boolean = true,
    val actor: ActorId = ActorId.ANTIGRAVITY,
    val parent: ActorId? = null,
    val silent: Boolean = false,
    val chainLabel: String = "ANTIGRAVITY",
    val transcript: List<TranscriptLine> = emptyList(),
    val latestDiveStep: AgyDiveStepCard? = null
) {
    val effectiveActor: ActorId
        get() = if (actor == ActorId.NEVADA && silent) ActorId.NEVADA_SILENT else actor

    val displayChain: String
        get() = chainLabel.ifBlank {
            if (parent != null && parent != effectiveActor) {
                "${parent.badgeLabel} → ${effectiveActor.badgeLabel}"
            } else {
                effectiveActor.badgeLabel
            }
        }
}

data class ServerRuntimeSettings(
    val pcSilent: Boolean = false,
    val gamingMode: Boolean = false,
    val sttEngine: String = "smart",
    val ttsProvider: String = "silero",
    val voiceName: String = AppSettings.DEFAULT_VOICE_NAME,
    val activeActor: ActorId = ActorId.ANTIGRAVITY,
    val assistantName: String = "Nevada",
    val agyDiveEnabled: Boolean = true,
    val agyPhoneEnabled: Boolean = true,
    val agyConsoleEnabled: Boolean = true,
    val scoutBusy: Boolean = false,
    val scoutPendingDelegations: Int = 0,
    val agyScoutEnabled: Boolean = false,
    val agyQuickTaskEnabled: Boolean = true
)

data class ScoutLogEntry(
    val id: String,
    val ts: Long,
    val kind: String,
    val status: String,
    val summary: String,
    val detail: String = "",
    val target: String = "",
    val model: String = ""
)

data class ScoutDelegation(
    val id: String,
    val title: String,
    val prompt: String,
    val reason: String = "",
    val source: String = "scout",
    val status: String = "pending",
    val createdAt: Long = 0L,
    val updatedAt: Long = 0L,
    val decidedBy: String = "",
    val result: String = ""
)

data class ScoutTopic(
    val id: String,
    val name: String,
    val query: String = "",
    val reason: String = "",
    val source: String = "scout",
    val status: String = "proposed"
)

data class ScoutPcSummary(
    val diskText: String = "",
    val ramCpuText: String = "",
    val storageText: String = "",
    val registryText: String = ""
)

data class VoiceOption(
    val id: String,
    val label: String,
    val provider: String,
    val language: String
) {
    companion object {
        val ALL = listOf(
            VoiceOption("baya", "Baya (Silero v5 RU · F)", "silero", "ru-RU"),
            VoiceOption("kseniya", "Kseniya (Silero v5 RU · F)", "silero", "ru-RU"),
            VoiceOption("xenia", "Xenia (Silero v5 RU · F)", "silero", "ru-RU"),
            VoiceOption("aidar", "Aidar (Silero v5 RU · M)", "silero", "ru-RU"),
            VoiceOption("eugene", "Eugene (Silero v5 RU · M)", "silero", "ru-RU"),
            VoiceOption("ru_RU-irina-medium", "Irina (Piper RU · F)", "local_piper", "ru-RU"),
            VoiceOption("ru_RU-dmitri-medium", "Dmitri (Piper RU · M)", "local_piper", "ru-RU"),
            VoiceOption("en_US-amy-medium", "Amy (Piper EN · F)", "local_piper", "en-US"),
            VoiceOption("en_US-ryan-medium", "Ryan (Piper EN · M)", "local_piper", "en-US")
        )

        fun find(voiceName: String): VoiceOption? =
            ALL.firstOrNull { it.id.equals(voiceName, ignoreCase = true) }
    }
}

data class AppSettings(
    val serverUrl: String = DEFAULT_SERVER_URL,
    val candidateHosts: List<String> = emptyList(),
    val pairingToken: String = DEFAULT_PAIRING_TOKEN,
    val voiceLanguage: String = "ru-RU",
    val autoSpeaker: Boolean = true,
    val voiceName: String = DEFAULT_VOICE_NAME,
    val selectedTarget: String = ActorId.ANTIGRAVITY.wireId,
    val appTheme: String = DEFAULT_APP_THEME,
    val appLanguage: String = DEFAULT_APP_LANGUAGE,
    val assistantName: String = ""
) {
    val isStormTheme: Boolean
        get() = appTheme.equals("agystorm", ignoreCase = true)

    val isPaired: Boolean
        get() = pairingToken.isNotBlank() && allHosts().isNotEmpty()

    fun allHosts(): List<String> {
        val seen = LinkedHashSet<String>()
        if (serverUrl.isNotBlank()) seen.add(normalizeHost(serverUrl))
        candidateHosts.forEach { h ->
            if (h.isNotBlank()) seen.add(normalizeHost(h))
        }
        return seen.filter { it.isNotBlank() }.toList()
    }

    companion object {
        const val DEFAULT_SERVER_URL = ""
        const val DEFAULT_PAIRING_TOKEN = ""
        const val DEFAULT_VOICE_NAME = "baya"
        const val DEFAULT_APP_THEME = "agy"
        const val DEFAULT_APP_LANGUAGE = "ru"

        fun normalizeHost(raw: String): String {
            val trimmed = raw.trim().trimEnd('/')
            if (trimmed.isEmpty()) return ""
            return when {
                trimmed.startsWith("http://", ignoreCase = true) ||
                    trimmed.startsWith("https://", ignoreCase = true) ||
                    trimmed.startsWith("ws://", ignoreCase = true) ||
                    trimmed.startsWith("wss://", ignoreCase = true) -> trimmed
                else -> "http://$trimmed"
            }
        }
    }
}

enum class ReadinessLevel {
    OK, WARN, ERROR
}

data class ReadinessItem(
    val id: String,
    val title: String,
    val detail: String,
    val level: ReadinessLevel,
    val fixable: Boolean = false
)
