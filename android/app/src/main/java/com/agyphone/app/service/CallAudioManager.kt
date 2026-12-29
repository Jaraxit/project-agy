package com.agyphone.app.service

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioDeviceInfo
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.media.MediaPlayer
import android.media.RingtoneManager
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.VibrationEffect
import android.os.Vibrator
import android.os.VibratorManager
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.Base64
import android.util.Log
import com.agyphone.app.data.BridgeRepository
import java.io.File
import java.util.Locale
import java.util.UUID

class CallAudioManager(private val context: Context) {
    companion object {
        private const val TAG = "CallAudioManager"
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val audioManager = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    private var ringPlayer: MediaPlayer? = null
    private var voicePlayer: MediaPlayer? = null
    private var currentTempAudio: File? = null
    private var ringFocusRequest: AudioFocusRequest? = null
    private var speechFocusRequest: AudioFocusRequest? = null
    private var tts: TextToSpeech? = null

    @Volatile
    private var ttsReady = false
    @Volatile
    private var speakerEnabled = true
    private var pendingTtsCallback: (() -> Unit)? = null

    init {
        try {
            tts = TextToSpeech(context.applicationContext) { status ->
                ttsReady = (status == TextToSpeech.SUCCESS)
                BridgeRepository.setTtsReady(ttsReady)
                if (ttsReady) {
                    try {
                        tts?.language = Locale.forLanguageTag("ru-RU")
                    } catch (e: Exception) {
                        Log.w(TAG, "Failed to set default TTS language", e)
                    }
                }
            }
            tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(utteranceId: String?) {}
                override fun onDone(utteranceId: String?) {
                    val cb = pendingTtsCallback
                    pendingTtsCallback = null
                    if (cb != null) mainHandler.post(cb)
                }

                @Deprecated("Deprecated in Java")
                override fun onError(utteranceId: String?) {
                    val cb = pendingTtsCallback
                    pendingTtsCallback = null
                    if (cb != null) mainHandler.post(cb)
                }
            })
        } catch (_: Exception) {
            BridgeRepository.setTtsReady(false)
        }
    }

    private fun getVibrator(): Vibrator? {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            val vm = context.getSystemService(Context.VIBRATOR_MANAGER_SERVICE) as? VibratorManager
            vm?.defaultVibrator
        } else {
            @Suppress("DEPRECATION")
            context.getSystemService(Context.VIBRATOR_SERVICE) as? Vibrator
        }
    }

    private fun requestRingFocus() {
        try {
            abandonRingFocus()
            val attrs = AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                .build()
            val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                .setAudioAttributes(attrs)
                .setAcceptsDelayedFocusGain(false)
                .setWillPauseWhenDucked(false)
                .setOnAudioFocusChangeListener {}
                .build()
            ringFocusRequest = req
            audioManager.requestAudioFocus(req)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to request ring audio focus", e)
        }
    }

    private fun abandonRingFocus() {
        try {
            ringFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to abandon ring audio focus", e)
        }
        ringFocusRequest = null
    }

    private fun requestSpeechFocus(usage: Int) {
        try {
            abandonSpeechFocus()
            val attrs = AudioAttributes.Builder()
                .setUsage(usage)
                .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                .build()
            val req = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                .setAudioAttributes(attrs)
                .setAcceptsDelayedFocusGain(false)
                .setOnAudioFocusChangeListener {}
                .build()
            speechFocusRequest = req
            audioManager.requestAudioFocus(req)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to request speech audio focus", e)
        }
    }

    private fun abandonSpeechFocus() {
        try {
            speechFocusRequest?.let { audioManager.abandonAudioFocusRequest(it) }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to abandon speech audio focus", e)
        }
        speechFocusRequest = null
    }

    fun startRinging() {
        stopRinging()
        requestRingFocus()
        try {
            val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
                ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
            ringPlayer = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_NOTIFICATION_RINGTONE)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build()
                )
                setDataSource(context, uri)
                isLooping = true
                prepare()
                start()
            }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to start ringtone MediaPlayer", e)
        }

        try {
            val vibrator = getVibrator()
            val pattern = longArrayOf(0, 750, 1050)
            vibrator?.vibrate(VibrationEffect.createWaveform(pattern, 0))
        } catch (e: Exception) {
            Log.w(TAG, "Failed to start ringtone vibration", e)
        }
    }

    fun stopRinging() {
        try {
            ringPlayer?.stop()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to stop ringPlayer", e)
        }
        try {
            ringPlayer?.release()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to release ringPlayer", e)
        }
        ringPlayer = null
        try {
            getVibrator()?.cancel()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to cancel vibrator", e)
        }
        abandonRingFocus()
    }

    fun enterCallAudioMode(speakerOn: Boolean) {
        setSpeakerphone(speakerOn)
    }

    fun setSpeakerphone(speakerOn: Boolean) {
        speakerEnabled = speakerOn
        try {
            if (speakerOn) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    audioManager.clearCommunicationDevice()
                } else {
                    @Suppress("DEPRECATION")
                    audioManager.isSpeakerphoneOn = true
                }
                audioManager.mode = AudioManager.MODE_NORMAL
            } else {
                audioManager.mode = AudioManager.MODE_IN_COMMUNICATION
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    val earpiece = audioManager.availableCommunicationDevices.firstOrNull {
                        it.type == AudioDeviceInfo.TYPE_BUILTIN_EARPIECE
                    }
                    if (earpiece != null) {
                        audioManager.setCommunicationDevice(earpiece)
                        return
                    }
                }
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = false
            }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to configure speakerphone=$speakerOn", e)
        }
    }

    fun prepareForListening() {
        abandonSpeechFocus()
    }

    fun exitCallAudioMode() {
        stopAiAudio()
        abandonSpeechFocus()
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                audioManager.clearCommunicationDevice()
            } else {
                @Suppress("DEPRECATION")
                audioManager.isSpeakerphoneOn = false
            }
            audioManager.mode = AudioManager.MODE_NORMAL
        } catch (e: Exception) {
            Log.w(TAG, "Failed to restore audio mode", e)
        }
    }

    fun playAiAudio(
        audioBase64: String?,
        mimeType: String = "audio/wav",
        fallbackText: String,
        languageTag: String = "ru-RU",
        onComplete: () -> Unit
    ) {
        stopAiAudio()
        setSpeakerphone(speakerEnabled)

        val usage = if (speakerEnabled) {
            AudioAttributes.USAGE_MEDIA
        } else {
            AudioAttributes.USAGE_VOICE_COMMUNICATION
        }
        requestSpeechFocus(usage)

        if (!audioBase64.isNullOrBlank()) {
            try {
                val bytes = Base64.decode(audioBase64, Base64.DEFAULT)
                val isRiffWav = bytes.size >= 4 &&
                    bytes[0] == 'R'.code.toByte() &&
                    bytes[1] == 'I'.code.toByte() &&
                    bytes[2] == 'F'.code.toByte() &&
                    bytes[3] == 'F'.code.toByte()
                val ext = when {
                    isRiffWav || mimeType.contains("wav", ignoreCase = true) -> "wav"
                    mimeType.contains("ogg", ignoreCase = true) -> "ogg"
                    mimeType.contains("mpeg", ignoreCase = true) || mimeType.contains("mp3", ignoreCase = true) -> "mp3"
                    else -> "wav"
                }
                val tmp = File(context.cacheDir, "agy_tts_${System.currentTimeMillis()}.$ext")
                tmp.writeBytes(bytes)
                currentTempAudio = tmp

                val player = MediaPlayer()
                voicePlayer = player
                player.setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(usage)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                player.setDataSource(tmp.absolutePath)
                player.setOnCompletionListener {
                    stopAiAudio()
                    mainHandler.post(onComplete)
                }
                player.setOnErrorListener { _, _, _ ->
                    stopAiAudio()
                    speakFallbackTts(fallbackText, languageTag, onComplete)
                    true
                }
                player.prepare()
                player.start()
                return
            } catch (_: Exception) {
                stopAiAudio()
            }
        }

        speakFallbackTts(fallbackText, languageTag, onComplete)
    }

    private fun speakFallbackTts(text: String, languageTag: String, onComplete: () -> Unit) {
        val clean = text.trim()
        if (clean.isEmpty() || !ttsReady || tts == null) {
            abandonSpeechFocus()
            mainHandler.postDelayed(onComplete, 300)
            return
        }
        try {
            tts?.language = Locale.forLanguageTag(languageTag)
            pendingTtsCallback = {
                abandonSpeechFocus()
                onComplete()
            }
            val id = UUID.randomUUID().toString()
            val res = tts?.speak(clean, TextToSpeech.QUEUE_FLUSH, null, id)
            if (res == TextToSpeech.ERROR) {
                pendingTtsCallback = null
                abandonSpeechFocus()
                mainHandler.post(onComplete)
            }
        } catch (_: Exception) {
            pendingTtsCallback = null
            abandonSpeechFocus()
            mainHandler.post(onComplete)
        }
    }

    fun stopAiAudio() {
        pendingTtsCallback = null
        try {
            voicePlayer?.stop()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to stop voicePlayer", e)
        }
        try {
            voicePlayer?.release()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to release voicePlayer", e)
        }
        voicePlayer = null
        try {
            currentTempAudio?.let { if (it.exists() && !it.delete()) Log.w(TAG, "Could not delete temp audio: ${it.name}") }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to delete temp audio file", e)
        }
        currentTempAudio = null
        try {
            tts?.stop()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to stop TTS", e)
        }
        abandonSpeechFocus()
    }

    fun release() {
        stopRinging()
        exitCallAudioMode()
        try {
            tts?.shutdown()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to shutdown TTS", e)
        }
        tts = null
        BridgeRepository.setTtsReady(false)
    }
}
