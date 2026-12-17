package com.mlgen.app.ui

import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.mlgen.app.bridge.AccessMode
import com.mlgen.app.data.HeroEntry
import com.mlgen.app.data.MlgenRepository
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
    val query: String = "",
    val heroes: List<HeroEntry> = emptyList(),
    val selectedHero: HeroEntry? = null,
    val lastStatus: String = "Siap memindai aset MLBB"
) {
    val filteredHeroes: List<HeroEntry>
        get() = if (query.isBlank()) heroes else heroes.filter {
            it.displayName.contains(query, ignoreCase = true) ||
                it.code.contains(query, ignoreCase = true)
        }
}

sealed interface MainUiEvent {
    data class ShowMessage(val text: String) : MainUiEvent
}

class MainViewModel(
    private val repository: MlgenRepository
) : ViewModel() {

    private val _uiState = MutableStateFlow(MainUiState())
    val uiState: StateFlow<MainUiState> = _uiState.asStateFlow()

    private val _uiEvent = MutableSharedFlow<MainUiEvent>(replay = 0, extraBufferCapacity = 1)
    val uiEvent: SharedFlow<MainUiEvent> = _uiEvent.asSharedFlow()

    init {
        refreshEnvironment()
    }

    fun refreshEnvironment() {
        viewModelScope.launch {
            _uiState.update { it.copy(isScanning = true, lastStatus = "Mendeteksi akses Root / Shizuku...") }
            val mode = repository.detectMode()
            val heroes = repository.scanHeroes(mode)
            _uiState.update {
                it.copy(
                    mode = mode,
                    isScanning = false,
                    heroes = heroes,
                    lastStatus = if (heroes.isNotEmpty()) {
                        "${heroes.size} hero terdeteksi via ${mode.label}"
                    } else {
                        "Aset belum terbaca via ${mode.label}. Aktifkan Root/Shizuku atau salin ke Download/MLBB_Assets."
                    }
                )
            }
        }
    }

    fun onQueryChange(value: String) {
        _uiState.update { it.copy(query = value) }
    }

    fun onSelectHero(hero: HeroEntry?) {
        _uiState.update { it.copy(selectedHero = hero) }
    }

    fun onBuildSkin(hero: HeroEntry, skinSlot: String, directInstall: Boolean) {
        if (_uiState.value.isBuilding) return
        viewModelScope.launch {
            _uiState.update {
                it.copy(isBuilding = true, lastStatus = "Memproses ${hero.displayName} ($skinSlot)...")
            }
            val result = repository.buildAndInstall(
                mode = _uiState.value.mode,
                hero = hero,
                skinSlot = skinSlot,
                directInstall = directInstall
            )
            _uiState.update { it.copy(isBuilding = false, lastStatus = result.message) }
            _uiEvent.emit(MainUiEvent.ShowMessage(result.message))
        }
    }

    class Factory(private val repository: MlgenRepository) : ViewModelProvider.Factory {
        @Suppress("UNCHECKED_CAST")
        override fun <T : ViewModel> create(modelClass: Class<T>): T = MainViewModel(repository) as T
    }
}
