package com.agyphone.app.data

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import androidx.core.content.pm.PackageInfoCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

enum class UpdateStatus {
    IDLE,
    CHECKING,
    UP_TO_DATE,
    AVAILABLE,
    DOWNLOADING,
    NEEDS_PERMISSION,
    READY_TO_INSTALL,
    ERROR
}

data class UpdateState(
    val status: UpdateStatus = UpdateStatus.IDLE,
    val currentVersionCode: Long = 0L,
    val currentVersionName: String = "",
    val remoteVersionCode: Long = 0L,
    val remoteVersionName: String = "",
    val remoteSizeBytes: Long = 0L,
    val remoteSha256: String = "",
    val progress: Float = 0f,
    val error: String = "",
    val manualCheck: Boolean = false
)

object AppUpdater {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val client = OkHttpClient.Builder()
        .addInterceptor(CleartextPolicy.okhttpInterceptor)
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(120, TimeUnit.SECONDS)
        .build()

    private val _state = MutableStateFlow(UpdateState())
    val state: StateFlow<UpdateState> = _state.asStateFlow()

    @Volatile
    private var pendingInstallFile: File? = null

    @Volatile
    private var waitingForPermission: Boolean = false

    @Volatile
    private var autoCheckedForHost: String = ""

    fun localVersion(context: Context): Pair<Long, String> {
        return try {
            val pi = context.packageManager.getPackageInfo(context.packageName, 0)
            PackageInfoCompat.getLongVersionCode(pi) to (pi.versionName ?: "")
        } catch (_: Exception) {
            0L to ""
        }
    }

    private fun normalizeBaseUrl(raw: String): String {
        val trimmed = raw.trim().trimEnd('/').replaceFirst(Regex("^wss://", RegexOption.IGNORE_CASE), "https://").replaceFirst(Regex("^ws://", RegexOption.IGNORE_CASE), "http://")
        if (trimmed.isEmpty()) return ""
        return if (trimmed.startsWith("http://", true) || trimmed.startsWith("https://", true)) {
            trimmed
        } else {
            "http://$trimmed"
        }
    }

    fun checkOnceForHost(context: Context, host: String, token: String) {
        val base = normalizeBaseUrl(host)
        if (base.isEmpty() || token.isBlank() || autoCheckedForHost == base) return
        checkForUpdates(context, base, token, manual = false)
    }

    @Volatile private var checkingHost = ""

    @Synchronized fun checkForUpdates(context: Context, rawHost: String, token: String, manual: Boolean = true) {
        val base = normalizeBaseUrl(rawHost)
        val (curCode, curName) = localVersion(context)
        if (base.isEmpty() || token.isBlank()) {
            if (manual) {
                _state.value = UpdateState(
                    status = UpdateStatus.ERROR,
                    currentVersionCode = curCode,
                    currentVersionName = curName,
                    error = "PC offline",
                    manualCheck = true
                )
            }
            return
        }
        val st = _state.value.status
        if (st == UpdateStatus.DOWNLOADING || (st == UpdateStatus.CHECKING && checkingHost == base)) return
        checkingHost = base
        autoCheckedForHost = base

        val appCtx = context.applicationContext
        _state.value = _state.value.copy(
            status = UpdateStatus.CHECKING,
            currentVersionCode = curCode,
            currentVersionName = curName,
            error = "",
            manualCheck = manual
        )

        scope.launch {
            try {
                val req = Request.Builder()
                    .url("$base/api/apk/info")
                    .header("Authorization", "Bearer $token")
                    .get()
                    .build()
                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        throw IllegalStateException("HTTP ${resp.code}")
                    }
                    val body = resp.body?.string().orEmpty()
                    val json = JSONObject(body)
                    val available = json.optBoolean("available", false)
                    val remCode = json.optLong("versionCode", 0L)
                    val remName = json.optString("versionName", "")
                    val remSize = json.optLong("sizeBytes", 0L)
                    val remSha = json.optString("sha256", "").lowercase()
                    if (checkingHost != base) return@launch
                    if (!available || remCode <= 0L) {
                        _state.value = UpdateState(
                            status = UpdateStatus.ERROR,
                            error = "APK unavailable",
                            currentVersionCode = curCode,
                            currentVersionName = curName,
                            manualCheck = manual
                        )
                        return@launch
                    }
                    val hasNewer = remCode > curCode
                    _state.value = UpdateState(
                        status = if (hasNewer) UpdateStatus.AVAILABLE else UpdateStatus.UP_TO_DATE,
                        currentVersionCode = curCode,
                        currentVersionName = curName,
                        remoteVersionCode = remCode,
                        remoteVersionName = remName,
                        remoteSizeBytes = remSize,
                        remoteSha256 = remSha,
                        manualCheck = manual
                    )
                    // Clean cached APK when already up to date
                    if (!hasNewer) {
                        pendingInstallFile = null
                        runCatching { File(appCtx.cacheDir, "updates/AgyPhone-update.apk").delete() }
                    }
                }
            } catch (e: Exception) {
                if (checkingHost != base) return@launch
                _state.value = _state.value.copy(
                    status = if (manual) UpdateStatus.ERROR else UpdateStatus.IDLE,
                    currentVersionCode = curCode,
                    currentVersionName = curName,
                    error = e.message ?: "Error",
                    manualCheck = manual
                )
            }
        }
    }

    fun downloadAndInstall(context: Context, rawHost: String, token: String) {
        val base = normalizeBaseUrl(rawHost)
        val (curCode, curName) = localVersion(context)
        if (base.isEmpty() || token.isBlank()) return
        if (_state.value.status == UpdateStatus.DOWNLOADING) return

        val appCtx = context.applicationContext
        val expectedSha = _state.value.remoteSha256.lowercase()
        _state.value = _state.value.copy(
            status = UpdateStatus.DOWNLOADING,
            currentVersionCode = curCode,
            currentVersionName = curName,
            progress = 0f,
            error = ""
        )

        scope.launch {
            try {
                val updatesDir = File(appCtx.cacheDir, "updates").apply { mkdirs() }
                val outFile = File(updatesDir, "AgyPhone-update.apk")
                val tmpFile = File(updatesDir, "AgyPhone-update.apk.part")

                val req = Request.Builder()
                    .url("$base/api/apk")
                    .header("Authorization", "Bearer $token")
                    .get()
                    .build()

                client.newCall(req).execute().use { resp ->
                    if (!resp.isSuccessful) {
                        throw IllegalStateException("HTTP ${resp.code}")
                    }
                    val body = resp.body ?: throw IllegalStateException("Empty APK body")
                    val total = body.contentLength().takeIf { it > 0 } ?: _state.value.remoteSizeBytes
                    val digest = MessageDigest.getInstance("SHA-256")
                    var readTotal = 0L
                    var lastReport = 0L

                    body.byteStream().use { input ->
                        FileOutputStream(tmpFile).use { output ->
                            val buf = ByteArray(64 * 1024)
                            while (true) {
                                val n = input.read(buf)
                                if (n <= 0) break
                                output.write(buf, 0, n)
                                digest.update(buf, 0, n)
                                readTotal += n
                                val now = System.currentTimeMillis()
                                if (total > 0 && now - lastReport >= 80L) {
                                    lastReport = now
                                    val p = (readTotal.toFloat() / total.toFloat()).coerceIn(0f, 1f)
                                    _state.value = _state.value.copy(progress = p)
                                }
                            }
                        }
                    }

                    val actualSha = digest.digest().joinToString("") { "%02x".format(it) }
                    if (expectedSha.isEmpty()) {
                        tmpFile.delete()
                        throw IllegalStateException("Missing server SHA-256 checksum")
                    }
                    if (!actualSha.equals(expectedSha, ignoreCase = true)) {
                        tmpFile.delete()
                        throw IllegalStateException("SHA-256 mismatch")
                    }
                    if (outFile.exists()) outFile.delete()
                    if (!tmpFile.renameTo(outFile)) {
                        tmpFile.copyTo(outFile, overwrite = true)
                        tmpFile.delete()
                    }
                }

                _state.value = _state.value.copy(progress = 1f, status = UpdateStatus.READY_TO_INSTALL)
                pendingInstallFile = outFile
                launchInstaller(appCtx, outFile)
            } catch (e: Exception) {
                _state.value = _state.value.copy(
                    status = UpdateStatus.ERROR,
                    error = e.message ?: "Download failed"
                )
            }
        }
    }

    fun resumePendingInstall(context: Context) {
        if (!waitingForPermission) return
        val file = pendingInstallFile ?: run {
            waitingForPermission = false
            return
        }
        if (!file.exists()) {
            waitingForPermission = false
            pendingInstallFile = null
            return
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !context.packageManager.canRequestPackageInstalls()) {
            return
        }
        waitingForPermission = false
        launchInstaller(context.applicationContext, file)
    }

    fun triggerInstallOrPermission(context: Context): Boolean {
        val file = pendingInstallFile
        if (file != null && file.exists()) {
            launchInstaller(context.applicationContext, file)
            return true
        }
        pendingInstallFile = null
        waitingForPermission = false
        _state.value = _state.value.copy(status = UpdateStatus.AVAILABLE)
        return false
    }

    private fun launchInstaller(context: Context, file: File) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O && !context.packageManager.canRequestPackageInstalls()) {
            waitingForPermission = true
            _state.value = _state.value.copy(status = UpdateStatus.NEEDS_PERMISSION)
            val intent = Intent(
                Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                Uri.parse("package:${context.packageName}")
            ).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            runCatching { context.startActivity(intent) }
            return
        }

        waitingForPermission = false
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.fileprovider", file)
        val installIntent = Intent(Intent.ACTION_VIEW).apply {
            setDataAndType(uri, "application/vnd.android.package-archive")
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        }
        _state.value = _state.value.copy(status = UpdateStatus.READY_TO_INSTALL)
        pendingInstallFile = file
        runCatching { context.startActivity(installIntent) }.onFailure { err ->
            _state.value = _state.value.copy(
                status = UpdateStatus.ERROR,
                error = err.message ?: "Installer launch failed"
            )
        }
    }
}
