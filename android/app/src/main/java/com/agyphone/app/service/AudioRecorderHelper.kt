package com.agyphone.app.service

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.os.Handler
import android.os.Looper
import android.util.Base64
import android.util.Log
import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import kotlin.math.min
import kotlin.math.sqrt

class AudioRecorderHelper {
    companion object {
        private const val TAG = "AudioRecorderHelper"
        private const val SAMPLE_RATE = 16000
        private const val FRAME_SAMPLES = 320 // 20 ms at 16 kHz
        private const val PRE_ROLL_FRAMES = 38 // ~760 ms pre-roll so soft initial consonants are NEVER clipped
        private const val SILENCE_END_MS = 1100L
        private const val MAX_SPEECH_MS = 32000L
        private const val MIN_SPEECH_MS = 260L
    }

    private val mainHandler = Handler(Looper.getMainLooper())

    @Volatile
    private var isRunning = false
    @Volatile
    private var forceFinishRequested = false
    @Volatile
    private var forceStartSpeechRequested = false
    private var recordThread: Thread? = null

    @SuppressLint("MissingPermission")
    fun startVoiceTurn(
        autoVad: Boolean = true,
        onReady: () -> Unit = {},
        onLevel: (Float) -> Unit = {},
        onSpeechStarted: () -> Unit = {},
        onAudioReady: (String) -> Unit,
        onError: (String) -> Unit = {}
    ) {
        stop()
        isRunning = true
        forceFinishRequested = false
        forceStartSpeechRequested = false

        recordThread = Thread({
            var recorder: AudioRecord? = null
            var aec: AcousticEchoCanceler? = null
            try {
                val minBuf = AudioRecord.getMinBufferSize(
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT
                )
                val bufSize = maxOf(minBuf * 2, FRAME_SAMPLES * 2 * 10)

                // Full normal mic gain (MIC) without NoiseSuppressor -> strong SNR on Pixel, soft starts preserved by 760ms pre-roll
                recorder = AudioRecord(
                    MediaRecorder.AudioSource.MIC,
                    SAMPLE_RATE,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT,
                    bufSize
                )

                if (recorder.state != AudioRecord.STATE_INITIALIZED) {
                    mainHandler.post { onError("Не удалось открыть микрофон") }
                    return@Thread
                }

                try {
                    if (AcousticEchoCanceler.isAvailable()) {
                        aec = AcousticEchoCanceler.create(recorder.audioSessionId)?.apply { enabled = true }
                    }
                } catch (e: Exception) {
                    Log.w(TAG, "Failed to enable AcousticEchoCanceler", e)
                }

                recorder.startRecording()
                mainHandler.post(onReady)

                val frame = ShortArray(FRAME_SAMPLES)
                val preRoll = ArrayDeque<ByteArray>(PRE_ROLL_FRAMES + 2)
                val pcmOut = ByteArrayOutputStream(96 * 1024)

                // Start with a sensitive low noise floor; fast downward tracking, ultra-slow upward drift, hard cap <= 360
                var noiseFloor = 110.0
                var warmupFrames = 0
                var speechStarted = !autoVad
                var speechHotFrames = 0
                var speechDurationMs = 0L
                var postOnsetSpeechMs = 0L
                var silenceMs = 0L
                var peakSpeechRms = 0.0
                var lastLevelEmit = 0L

                while (isRunning) {
                    val read = recorder.read(frame, 0, frame.size)
                    if (read <= 0) {
                        if (read < 0) {
                        if (isRunning) error("AudioRecord.read: $read")
                        break
                    }
                        continue
                    }

                    var sumSq = 0.0
                    for (i in 0 until read) {
                        val s = frame[i].toDouble()
                        sumSq += s * s
                    }
                    val rms = sqrt(sumSq / read)
                    val frameMs = (read * 1000L) / SAMPLE_RATE

                    val now = System.currentTimeMillis()
                    if (now - lastLevelEmit >= 55L) {
                        lastLevelEmit = now
                        val norm = min(1f, (rms / 1800.0).toFloat())
                        mainHandler.post { onLevel(norm) }
                    }

                    val frameBytes = shortsToLittleEndianBytes(frame, read)

                    if (!autoVad) {
                        pcmOut.write(frameBytes)
                        speechDurationMs += frameMs
                        if (forceFinishRequested || speechDurationMs >= MAX_SPEECH_MS) {
                            break
                        }
                        continue
                    }

                    if (!speechStarted) {
                        if (preRoll.size >= PRE_ROLL_FRAMES) preRoll.removeFirst()
                        preRoll.addLast(frameBytes)

                        // Ignore first 3 frames (~60ms) of ADC pop, seed noise floor only from genuinely quiet frames
                        if (warmupFrames < 5) {
                            warmupFrames++
                            if (rms < 320.0) {
                                noiseFloor = if (warmupFrames == 1) rms else (noiseFloor * 0.6 + rms * 0.4)
                            }
                            continue
                        }

                        // Fast drop when room gets quieter; almost never rise from speech/echo; hard cap at 360
                        if (rms < noiseFloor) {
                            noiseFloor = noiseFloor * 0.72 + rms * 0.28
                        } else if (rms < 420.0) {
                            noiseFloor = noiseFloor * 0.992 + rms * 0.008
                        }
                        noiseFloor = noiseFloor.coerceIn(45.0, 360.0)

                        // Hair-trigger onset: 150 in quiet room, max 680 even in noisy room
                        val startThreshold = (noiseFloor * 2.0).coerceIn(150.0, 680.0)

                        if (forceStartSpeechRequested || rms >= startThreshold) {
                            if (forceStartSpeechRequested) {
                                speechHotFrames = 2
                            } else {
                                speechHotFrames++
                            }
                            if (speechHotFrames >= 2) {
                                speechStarted = true
                                peakSpeechRms = maxOf(rms, startThreshold * 1.4)
                                for (chunk in preRoll) pcmOut.write(chunk)
                                preRoll.clear()
                                speechDurationMs = PRE_ROLL_FRAMES * 20L
                                postOnsetSpeechMs = 0L
                                silenceMs = 0L
                                mainHandler.post(onSpeechStarted)
                            }
                        } else {
                            speechHotFrames = 0
                        }

                        if (forceFinishRequested) {
                            break
                        }
                    } else {
                        pcmOut.write(frameBytes)
                        speechDurationMs += frameMs
                        postOnsetSpeechMs += frameMs
                        if (rms > peakSpeechRms) {
                            peakSpeechRms = peakSpeechRms * 0.4 + rms * 0.6
                        }

                        // Stop when energy drops back near noise floor OR well below peak speech (handles background music!)
                        val relativeFloor = (peakSpeechRms * 0.16).coerceAtMost(420.0)
                        val stopThreshold = maxOf(noiseFloor * 1.45, relativeFloor, 120.0)

                        if (rms < stopThreshold) {
                            silenceMs += frameMs
                        } else {
                            silenceMs = 0L
                        }

                        if (forceFinishRequested ||
                            (postOnsetSpeechMs >= MIN_SPEECH_MS && silenceMs >= SILENCE_END_MS) ||
                            speechDurationMs >= MAX_SPEECH_MS
                        ) {
                            break
                        }
                    }
                }

                val captured = pcmOut.toByteArray()
                val hasRealSpeech = !autoVad || postOnsetSpeechMs >= MIN_SPEECH_MS
                val shouldSend = (isRunning || forceFinishRequested) &&
                    hasRealSpeech &&
                    captured.size >= SAMPLE_RATE * 2 / 4
                mainHandler.post { onLevel(0f) }

                if (shouldSend) {
                    val wav = wrapPcmAsWav(captured, SAMPLE_RATE, 1, 16)
                    val b64 = Base64.encodeToString(wav, Base64.NO_WRAP)
                    mainHandler.post { onAudioReady(b64) }
                } else if (forceFinishRequested) {
                    mainHandler.post { onAudioReady("") }
                }
            } catch (e: Exception) {
                mainHandler.post { onError(e.message ?: "Ошибка записи микрофона") }
            } finally {
                isRunning = false
                try {
                    aec?.release()
                } catch (e: Exception) {
                    Log.w(TAG, "Failed to release AcousticEchoCanceler", e)
                }
                try {
                    recorder?.stop()
                } catch (e: Exception) {
                    Log.w(TAG, "Failed to stop AudioRecord", e)
                }
                try {
                    recorder?.release()
                } catch (e: Exception) {
                    Log.w(TAG, "Failed to release AudioRecord", e)
                }
                mainHandler.post { onLevel(0f) }
            }
        }, "AgyAudioRecorder").apply { start() }
    }

    fun forceStartSpeech() {
        forceStartSpeechRequested = true
    }

    fun finishNow() {
        forceFinishRequested = true
    }

    fun stop() {
        isRunning = false
        forceFinishRequested = false
        forceStartSpeechRequested = false
        val t = recordThread
        recordThread = null
        if (t != null && t !== Thread.currentThread()) {
            try {
                t.join(300)
            } catch (e: InterruptedException) {
                Thread.currentThread().interrupt()
                Log.w(TAG, "Interrupted waiting for recorder thread", e)
            }
        }
    }

    private fun shortsToLittleEndianBytes(samples: ShortArray, count: Int): ByteArray {
        val out = ByteArray(count * 2)
        for (i in 0 until count) {
            val v = samples[i].toInt()
            out[i * 2] = (v and 0xFF).toByte()
            out[i * 2 + 1] = ((v ushr 8) and 0xFF).toByte()
        }
        return out
    }

    private fun wrapPcmAsWav(pcm: ByteArray, sampleRate: Int, channels: Int, bitsPerSample: Int): ByteArray {
        val byteRate = sampleRate * channels * bitsPerSample / 8
        val blockAlign = channels * bitsPerSample / 8
        val totalDataLen = pcm.size + 36

        val header = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
        header.put("RIFF".toByteArray(Charsets.US_ASCII))
        header.putInt(totalDataLen)
        header.put("WAVE".toByteArray(Charsets.US_ASCII))
        header.put("fmt ".toByteArray(Charsets.US_ASCII))
        header.putInt(16)
        header.putShort(1) // PCM
        header.putShort(channels.toShort())
        header.putInt(sampleRate)
        header.putInt(byteRate)
        header.putShort(blockAlign.toShort())
        header.putShort(bitsPerSample.toShort())
        header.put("data".toByteArray(Charsets.US_ASCII))
        header.putInt(pcm.size)

        val wav = ByteArray(44 + pcm.size)
        System.arraycopy(header.array(), 0, wav, 0, 44)
        System.arraycopy(pcm, 0, wav, 44, pcm.size)
        return wav
    }
}
