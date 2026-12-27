package com.agyphone.app.data

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

object BridgeRepository {
    private val _connectionState = MutableStateFlow(ConnectionState.DISCONNECTED)
    val connectionState: StateFlow<ConnectionState> = _connectionState.asStateFlow()

    private val _connectionError = MutableStateFlow("")
    val connectionError: StateFlow<String> = _connectionError.asStateFlow()

    private val _activeHost = MutableStateFlow("")
    val activeHost: StateFlow<String> = _activeHost.asStateFlow()

    private val _messages = MutableStateFlow<List<ChatMessage>>(emptyList())
    val messages: StateFlow<List<ChatMessage>> = _messages.asStateFlow()

    private val _streamingText = MutableStateFlow("")
    val streamingText: StateFlow<String> = _streamingText.asStateFlow()

    private val _agentStatus = MutableStateFlow("")
    val agentStatus: StateFlow<String> = _agentStatus.asStateFlow()

    private val _activeCall = MutableStateFlow(ActiveCallState())
    val activeCall: StateFlow<ActiveCallState> = _activeCall.asStateFlow()

    private val _settings = MutableStateFlow(AppSettings())
    val settings: StateFlow<AppSettings> = _settings.asStateFlow()

    private val _identity = MutableStateFlow(ActorIdentity())
    val identity: StateFlow<ActorIdentity> = _identity.asStateFlow()

    private val _runtimeSettings = MutableStateFlow(ServerRuntimeSettings())
    val runtimeSettings: StateFlow<ServerRuntimeSettings> = _runtimeSettings.asStateFlow()

    private val _ttsReady = MutableStateFlow(false)
    val ttsReady: StateFlow<Boolean> = _ttsReady.asStateFlow()

    private val _lastPollError = MutableStateFlow("")
    val lastPollError: StateFlow<String> = _lastPollError.asStateFlow()

    private val _scoutLogs = MutableStateFlow<List<ScoutLogEntry>>(emptyList())
    val scoutLogs: StateFlow<List<ScoutLogEntry>> = _scoutLogs.asStateFlow()

    private val _scoutDelegations = MutableStateFlow<List<ScoutDelegation>>(emptyList())
    val scoutDelegations: StateFlow<List<ScoutDelegation>> = _scoutDelegations.asStateFlow()

    private val _scoutTopics = MutableStateFlow<List<ScoutTopic>>(emptyList())
    val scoutTopics: StateFlow<List<ScoutTopic>> = _scoutTopics.asStateFlow()

    private val _scoutPcSummary = MutableStateFlow(ScoutPcSummary())
    val scoutPcSummary: StateFlow<ScoutPcSummary> = _scoutPcSummary.asStateFlow()

    @Volatile
    var isAppInForeground: Boolean = false

    fun updateSettings(newSettings: AppSettings) {
        _settings.value = newSettings
    }

    fun updateRuntimeSettings(transform: (ServerRuntimeSettings) -> ServerRuntimeSettings) {
        _runtimeSettings.update(transform)
    }

    fun setTtsReady(ready: Boolean) {
        _ttsReady.value = ready
    }

    fun setActiveHost(host: String) {
        _activeHost.value = host
    }

    fun setLastPollError(error: String) {
        _lastPollError.value = error
    }

    fun setConnection(state: ConnectionState, error: String = "") {
        _connectionState.value = state
        _connectionError.value = error
    }

    fun updateIdentity(newIdentity: ActorIdentity) {
        _identity.value = newIdentity
    }

    fun setHistory(list: List<ChatMessage>) {
        _messages.value = list
    }

    fun setScoutHistory(list: List<ChatMessage>) {
        _messages.update { current -> current.filterNot { it.actor == ActorId.AGYSCOUT } + list }
    }

    fun setScoutLogs(list: List<ScoutLogEntry>) {
        _scoutLogs.value = list.takeLast(300)
    }

    fun appendScoutLog(entry: ScoutLogEntry) {
        _scoutLogs.update { cur ->
            if (cur.any { it.id == entry.id }) cur
            else (cur + entry).takeLast(300)
        }
    }

    fun setScoutDelegations(list: List<ScoutDelegation>) {
        _scoutDelegations.value = list
    }

    fun setScoutTopics(list: List<ScoutTopic>) {
        _scoutTopics.value = list
    }

    fun setScoutPcSummary(summary: ScoutPcSummary) {
        _scoutPcSummary.value = summary
    }

    fun clearHistory() {
        _messages.value = emptyList()
        _scoutLogs.value = emptyList()
        _scoutDelegations.value = emptyList()
        _scoutTopics.value = emptyList()
        _scoutPcSummary.value = ScoutPcSummary()
        _streamingText.value = ""
        _agentStatus.value = ""
    }

    fun addOrUpdateMessage(msg: ChatMessage) {
        _messages.update { current ->
            val existingIdx = current.indexOfFirst { it.id == msg.id }
            if (existingIdx >= 0) {
                current.toMutableList().apply { set(existingIdx, msg) }
            } else {
                val next = current + msg
                val scout = msg.actor == ActorId.AGYSCOUT
                val sameChat = next.filter { (it.actor == ActorId.AGYSCOUT) == scout }
                if (sameChat.size > 200) next - sameChat.first() else next
            }
        }
        if (msg.role == "agent" && msg.actor != ActorId.AGYSCOUT) {
            _streamingText.value = ""
            _agentStatus.value = ""
        }
    }

    fun addOrUpdateDiveStep(step: AgyDiveStepCard) {
        val msg = ChatMessage(
            id = step.id,
            role = "dive_step",
            sender = step.chainLabel.ifBlank { step.actor.badgeLabel },
            text = step.say.ifBlank { step.action },
            timestamp = step.timestamp,
            actor = step.actor,
            parent = step.parent,
            silent = step.silent,
            chainLabel = step.chainLabel,
            screenshotBase64 = step.screenshotBase64,
            diveStep = step
        )
        addOrUpdateMessage(msg)
        _activeCall.update { call ->
            if (call.phase != CallPhase.IDLE) {
                call.copy(
                    latestDiveStep = step,
                    statusText = if (step.totalSteps > 0) {
                        "Шаг ${step.step}/${step.totalSteps}: ${step.action.ifBlank { step.say }}"
                    } else {
                        step.say.ifBlank { step.action }
                    },
                    actor = step.actor,
                    parent = step.parent,
                    silent = step.silent,
                    chainLabel = step.chainLabel.ifBlank { call.chainLabel }
                )
            } else {
                call
            }
        }
    }

    fun setStreaming(text: String, status: String? = null) {
        _streamingText.value = text
        if (status != null) _agentStatus.value = status
    }

    fun setAgentStatus(status: String) {
        _agentStatus.value = status
    }

    fun clearStreaming() {
        _streamingText.value = ""
        _agentStatus.value = ""
    }

    fun updateCall(transform: (ActiveCallState) -> ActiveCallState) {
        _activeCall.update(transform)
    }

    fun resetCall() {
        _activeCall.value = ActiveCallState()
    }
}
