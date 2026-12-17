package com.mlgen.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.mlgen.app.bridge.AccessMode
import com.mlgen.app.data.HeroEntry
import com.mlgen.app.data.MlgenRepository
import com.mlgen.app.data.SkinOption
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asSharedFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class MainUiState(
    val mode: AccessMode = AccessMode.MANUAL,
    val isScanning: Boolean = false,
    val isBuilding: Boolean = false,
    val hasAllFilesAccess: Boolean = true,
    val backupCount: Int = 0,
    val query: String = "",
    val heroes: List<HeroEntry> = emptyList(),
    val selectedHero: HeroEntry? = null,
    val statusText: String = "Memeriksa akses Root dan Shizuku...",
    val statusIsError: Boolean = false
) {
    val filteredHeroes: List<HeroEntry>
        get() = if (query.isBlank()) heroes else heroes.filter {
            it.displayName.contains(query, ignoreCase = true) ||
                it.code.contains(query, ignoreCase = true)
        }
}

sealed interface MainUiEvent {
    data class ShowMessage(val text: String) : MainUiEvent
    data object RequestShizukuPermission : MainUiEvent
    data object RequestStoragePermission : MainUiEvent
}

class MainViewModel(
    private val repository: MlgenRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(MainUiState())
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    private val _uiEvent = MutableSharedFlow<MainUiEvent>(replay = 0, extraBufferCapacity = 2)
    val uiEvent: SharedFlow<MainUiEvent> = _uiEvent.asSharedFlow()

    init {
        autoDetectAndScan()
    }

    fun autoDetectAndScan() {
        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    isScanning = true,
                    statusText = "Mendeteksi akses Root dan Shizuku...",
                    statusIsError = false
                )
            }
            val detected = repository.detectBestMode()
            scanWithMode(detected)
        }
    }

    fun selectMode(target: AccessMode) {
        if (_uiState.value.isScanning || _uiState.value.isBuilding) return
        viewModelScope.launch {
            when (target) {
                AccessMode.ROOT -> {
                    _uiState.update {
                        it.copy(
                            isScanning = true,
                            statusText = "Meminta akses Root (su)...",
                            statusIsError = false
                        )
                    }
                    val rootCheck = repository.checkRoot(forceRefresh = true)
                    if (!rootCheck.granted) {
                        _uiState.update {
                            it.copy(
                                isScanning = false,
                                mode = AccessMode.ROOT,
                                heroes = emptyList(),
                                selectedHero = null,
                                statusText = rootCheck.message,
                                statusIsError = true
                            )
                        }
                        _uiEvent.emit(MainUiEvent.ShowMessage(rootCheck.message))
                        return@launch
                    }
                    scanWithMode(AccessMode.ROOT)
                }

                AccessMode.SHIZUKU -> {
                    if (!repository.isShizukuAlive()) {
                        val msg = "Layanan Shizuku belum aktif. Buka aplikasi Shizuku lalu jalankan terlebih dahulu."
                        _uiState.update {
                            it.copy(
                                mode = AccessMode.SHIZUKU,
                                heroes = emptyList(),
                                selectedHero = null,
                                statusText = msg,
                                statusIsError = true
                            )
                        }
                        _uiEvent.emit(MainUiEvent.ShowMessage(msg))
                        return@launch
                    }
                    if (!repository.isShizukuGranted()) {
                        _uiState.update {
                            it.copy(
                                mode = AccessMode.SHIZUKU,
                                statusText = "Menunggu izin Shizuku...",
                                statusIsError = false
                            )
                        }
                        _uiEvent.emit(MainUiEvent.RequestShizukuPermission)
                        return@launch
                    }
                    _uiState.update {
                        it.copy(
                            isScanning = true,
                            statusText = "Menghubungkan layanan Shizuku...",
                            statusIsError = false
                        )
                    }
                    if (!repository.bindShizuku()) {
                        val msg = "Gagal terhubung ke layanan Shizuku. Coba restart Shizuku."
                        _uiState.update {
                            it.copy(
                                isScanning = false,
                                mode = AccessMode.SHIZUKU,
                                statusText = msg,
                                statusIsError = true
                            )
                        }
                        return@launch
                    }
                    scanWithMode(AccessMode.SHIZUKU)
                }

                AccessMode.MANUAL -> {
                    _uiState.update {
                        it.copy(
                            isScanning = true,
                            statusText = "Memindai Download/MLBB_Assets...",
                            statusIsError = false
                        )
                    }
                    scanWithMode(AccessMode.MANUAL)
                }
            }
        }
    }

    fun refreshCurrentMode() {
        selectMode(_uiState.value.mode)
    }

    fun onShizukuPermissionResult(granted: Boolean) {
        if (granted) {
            selectMode(AccessMode.SHIZUKU)
        } else {
            val msg = "Izin Shizuku ditolak."
            _uiState.update {
                it.copy(statusText = msg, statusIsError = true)
            }
            _uiEvent.tryEmit(MainUiEvent.ShowMessage(msg))
        }
    }

    fun requestStorageAccess() {
        _uiEvent.tryEmit(MainUiEvent.RequestStoragePermission)
    }

    fun onQueryChange(value: String) {
        _uiState.update { it.copy(query = value) }
    }

    fun onSelectHero(hero: HeroEntry?) {
        _uiState.update { it.copy(selectedHero = hero) }
    }

    fun onBuildSkin(hero: HeroEntry, skin: SkinOption, directInstall: Boolean) {
        if (_uiState.value.isBuilding) return
        viewModelScope.launch {
            _uiState.update {
                it.copy(
                    isBuilding = true,
                    statusText = "Memasang ${hero.displayName} - ${skin.title}...",
                    statusIsError = false
                )
            }
            val mode = _uiState.value.mode
            val result = repository.buildAndInstall(
                mode = mode,
                hero = hero,
                skin = skin,
                directInstall = directInstall
            )
            val backups = if (mode != AccessMode.MANUAL) repository.countBackups(mode) else 0
            _uiState.update {
                it.copy(
                    isBuilding = false,
                    backupCount = backups,
                    statusText = result.message,
                    statusIsError = !result.ok
                )
            }
            _uiEvent.emit(MainUiEvent.ShowMessage(result.message))
        }
    }

    fun onRestoreBackups() {
        if (_uiState.value.isBuilding || _uiState.value.isScanning) return
        viewModelScope.launch {
            val mode = _uiState.value.mode
            _uiState.update {
                it.copy(
                    isBuilding = true,
                    statusText = "Memulihkan file asli MLBB...",
                    statusIsError = false
                )
            }
            val result = repository.restoreOriginalFiles(mode)
            val backups = if (mode != AccessMode.MANUAL) repository.countBackups(mode) else 0
            _uiState.update {
                it.copy(
                    isBuilding = false,
                    backupCount = backups,
                    statusText = result.message,
                    statusIsError = !result.ok
                )
            }
            _uiEvent.emit(MainUiEvent.ShowMessage(result.message))
        }
    }

    private suspend fun scanWithMode(mode: AccessMode) {
        val storageOk = repository.hasAllFilesAccess()
        val scan = repository.scanHeroes(mode)
        val heroes = scan.heroes
        val backups = if (mode != AccessMode.MANUAL) repository.countBackups(mode) else 0
        val emptyMsg = when (mode) {
            AccessMode.ROOT -> "Akses Root aktif, tetapi folder aset MLBB tidak ditemukan di penyimpanan."
            AccessMode.SHIZUKU -> "Shizuku aktif, tetapi aset MLBB belum terbaca. Pastikan MLBB terpasang dan data sudah diunduh."
            AccessMode.MANUAL -> if (!storageOk) {
                "Izin akses semua file belum aktif. Berikan izin penyimpanan untuk membaca Download/MLBB_Assets."
            } else {
                "Folder Download/MLBB_Assets/Art/android/h masih kosong atau belum dibuat."
            }
        }
        _uiState.update {
            it.copy(
                mode = mode,
                isScanning = false,
                hasAllFilesAccess = storageOk,
                backupCount = backups,
                heroes = heroes,
                selectedHero = null,
                statusText = when {
                    scan.error != null -> scan.error
                    heroes.isNotEmpty() -> "${heroes.size} hero siap dipatch via ${mode.fullLabel}."
                    else -> emptyMsg
                },
                statusIsError = scan.error != null || heroes.isEmpty()
            )
        }
    }

    class Factory(private val repository: MlgenRepository) : ViewModelProvider.Factory {
        @Suppress("UNCHECKED_CAST")
        override fun <T : ViewModel> create(modelClass: Class<T>): T = MainViewModel(repository) as T
    }
}
