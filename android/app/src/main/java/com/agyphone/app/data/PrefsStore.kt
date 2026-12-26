package com.agyphone.app.data

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray

class PrefsStore(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences("agy_phone_prefs", Context.MODE_PRIVATE)

    fun load(): AppSettings {
        val primary = prefs.getString("server_url", AppSettings.DEFAULT_SERVER_URL)
            ?.trim()?.trimEnd('/')
            ?: AppSettings.DEFAULT_SERVER_URL
        val token = prefs.getString("pairing_token", AppSettings.DEFAULT_PAIRING_TOKEN)
            ?.trim()
            ?: AppSettings.DEFAULT_PAIRING_TOKEN
        val hosts = loadHosts()
        val rawTarget = prefs.getString("selected_target", ActorId.ANTIGRAVITY.wireId)
            ?.trim()?.ifEmpty { ActorId.ANTIGRAVITY.wireId }
            ?: ActorId.ANTIGRAVITY.wireId
        val target = if (rawTarget.equals("nevada", ignoreCase = true)) ActorId.NEVADA_SILENT.wireId else rawTarget
        val voice = prefs.getString("voice_name", AppSettings.DEFAULT_VOICE_NAME)
            ?.trim()?.ifEmpty { AppSettings.DEFAULT_VOICE_NAME }
            ?: AppSettings.DEFAULT_VOICE_NAME
        val appTheme = prefs.getString("app_theme", AppSettings.DEFAULT_APP_THEME)
            ?.trim()?.lowercase()?.let { if (it == "agystorm") "agystorm" else "agy" }
            ?: AppSettings.DEFAULT_APP_THEME
        val appLanguage = prefs.getString("app_language", AppSettings.DEFAULT_APP_LANGUAGE)
            ?.trim()?.lowercase()?.let { if (it.startsWith("en")) "en" else "ru" }
            ?: AppSettings.DEFAULT_APP_LANGUAGE
        val assistantName = prefs.getString("assistant_name", "Nevada")
            ?.trim()?.ifEmpty { "Nevada" }
            ?: "Nevada"

        return AppSettings(
            serverUrl = primary,
            candidateHosts = hosts,
            pairingToken = token,
            voiceLanguage = prefs.getString("voice_language", "ru-RU") ?: "ru-RU",
            autoSpeaker = prefs.getBoolean("auto_speaker", true),
            voiceName = voice,
            selectedTarget = target,
            appTheme = appTheme,
            appLanguage = appLanguage,
            assistantName = assistantName
        )
    }

    fun save(settings: AppSettings) {
        val primary = AppSettings.normalizeHost(settings.serverUrl)
        val merged = LinkedHashSet<String>()
        if (primary.isNotBlank()) merged.add(primary)
        settings.candidateHosts.forEach {
            val n = AppSettings.normalizeHost(it)
            if (n.isNotBlank()) merged.add(n)
        }
        val arr = JSONArray()
        merged.forEach { arr.put(it) }

        prefs.edit()
            .putString("server_url", primary)
            .putString("candidate_hosts", arr.toString())
            .putString("pairing_token", settings.pairingToken.trim())
            .putString("voice_language", settings.voiceLanguage)
            .putBoolean("auto_speaker", settings.autoSpeaker)
            .putString("voice_name", settings.voiceName)
            .putString("selected_target", settings.selectedTarget)
            .putString("app_theme", if (settings.appTheme.equals("agystorm", ignoreCase = true)) "agystorm" else "agy")
            .putString("app_language", if (settings.appLanguage.lowercase().startsWith("en")) "en" else "ru")
            .putString("assistant_name", settings.assistantName.trim().ifEmpty { "Nevada" })
            .apply()
    }

    fun addCandidateHosts(newHosts: List<String>): AppSettings {
        val current = load()
        val merged = LinkedHashSet<String>()
        current.allHosts().forEach { merged.add(it) }
        newHosts.forEach {
            val n = AppSettings.normalizeHost(it)
            if (n.isNotBlank()) merged.add(n)
        }
        val primary = current.serverUrl.ifBlank { merged.firstOrNull().orEmpty() }
        val updated = current.copy(serverUrl = primary, candidateHosts = merged.toList())
        save(updated)
        return updated
    }

    fun updateTarget(target: String): AppSettings {
        val updated = load().copy(selectedTarget = target)
        prefs.edit().putString("selected_target", target).apply()
        return updated
    }

    private fun loadHosts(): List<String> {
        val raw = prefs.getString("candidate_hosts", null) ?: return emptyList()
        return try {
            val arr = JSONArray(raw)
            buildList {
                for (i in 0 until arr.length()) {
                    val h = AppSettings.normalizeHost(arr.optString(i))
                    if (h.isNotBlank()) add(h)
                }
            }
        } catch (_: Exception) {
            emptyList()
        }
    }
}
