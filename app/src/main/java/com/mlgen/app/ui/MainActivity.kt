package com.mlgen.app.ui

import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mlgen.app.BuildConfig
import com.mlgen.app.bridge.AccessBridge
import com.mlgen.app.bridge.AccessMode
import com.mlgen.app.data.HeroEntry
import com.mlgen.app.data.MlgenRepository
import kotlinx.coroutines.Dispatchers
import rikka.shizuku.Shizuku

private val BgCanvas = Color(0xFF111315)
private val SurfaceCard = Color(0xFF1A1D21)
private val SurfaceElevated = Color(0xFF23282F)
private val BorderSubtle = Color(0xFF2E343D)
private val TextPrimary = Color(0xFFF1F3F5)
private val TextSecondary = Color(0xFFA8B0BC)
private val ActionPrimaryBg = Color(0xFFE6EDF3)
private val ActionPrimaryFg = Color(0xFF111315)
private val StatusOk = Color(0xFF4ADE80)
private val StatusWarn = Color(0xFFFBBF24)
private val StatusError = Color(0xFFF87171)

private val CardShape = RoundedCornerShape(10.dp)
private val ControlShape = RoundedCornerShape(8.dp)

class MainActivity : ComponentActivity() {

    private val bridge by lazy { AccessBridge(Dispatchers.IO) }
    private val viewModel: MainViewModel by viewModels {
        MainViewModel.Factory(MlgenRepository(applicationContext, bridge, Dispatchers.IO))
    }

    private val shizukuPermissionListener =
        Shizuku.OnRequestPermissionResultListener { _, grantResult ->
            viewModel.onShizukuPermissionResult(grantResult == PackageManager.PERMISSION_GRANTED)
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Shizuku.addRequestPermissionResultListener(shizukuPermissionListener)

        setContent {
            val scheme = darkColorScheme(
                primary = ActionPrimaryBg,
                onPrimary = ActionPrimaryFg,
                background = BgCanvas,
                surface = SurfaceCard,
                onBackground = TextPrimary,
                onSurface = TextPrimary
            )
            MaterialTheme(colorScheme = scheme) {
                val state by viewModel.uiState.collectAsStateWithLifecycle()
                val snackbarHostState = remember { SnackbarHostState() }

                LaunchedEffect(Unit) {
                    viewModel.uiEvent.collect { event ->
                        when (event) {
                            is MainUiEvent.ShowMessage -> snackbarHostState.showSnackbar(event.text)
                            MainUiEvent.RequestShizukuPermission -> {
                                if (bridge.isShizukuAlive() && !bridge.isShizukuGranted()) {
                                    Shizuku.requestPermission(1001)
                                }
                            }
                            MainUiEvent.RequestStoragePermission -> openStorageSettings()
                        }
                    }
                }

                MlgenScreen(
                    state = state,
                    snackbarHostState = snackbarHostState,
                    onSelectMode = viewModel::selectMode,
                    onRefresh = viewModel::refreshCurrentMode,
                    onRestore = viewModel::onRestoreBackups,
                    onRequestStorage = viewModel::requestStorageAccess,
                    onQueryChange = viewModel::onQueryChange,
                    onSelectHero = viewModel::onSelectHero,
                    onBuildSkin = viewModel::onBuildSkin
                )
            }
        }
    }

    private fun openStorageSettings() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                val intent = Intent(
                    Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                    Uri.parse("package:$packageName")
                )
                startActivity(intent)
            } catch (_: Exception) {
                startActivity(Intent(Settings.ACTION_MANAGE_ALL_FILES_ACCESS_PERMISSION))
            }
        }
    }

    override fun onDestroy() {
        Shizuku.removeRequestPermissionResultListener(shizukuPermissionListener)
        super.onDestroy()
    }
}

@Composable
private fun MlgenScreen(
    state: MainUiState,
    snackbarHostState: SnackbarHostState,
    onSelectMode: (AccessMode) -> Unit,
    onRefresh: () -> Unit,
    onRestore: () -> Unit,
    onRequestStorage: () -> Unit,
    onQueryChange: (String) -> Unit,
    onSelectHero: (HeroEntry?) -> Unit,
    onBuildSkin: (HeroEntry, com.mlgen.app.data.SkinOption, Boolean) -> Unit,
    modifier: Modifier = Modifier
) {
    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = BgCanvas,
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(horizontal = 16.dp, vertical = 12.dp)
        ) {
            // Header bar ringkas dengan target sentuh >= 48dp dan nol wrapping
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text(
                        text = "MLGen",
                        color = TextPrimary,
                        fontSize = 22.sp,
                        fontWeight = FontWeight.Bold,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier.semantics { heading() }
                    )
                    Text(
                        text = "Skin Patcher · v${BuildConfig.VERSION_NAME}",
                        color = TextSecondary,
                        fontSize = 12.sp,
                        fontFamily = FontFamily.Monospace,
                        maxLines = 1
                    )
                }
                Spacer(Modifier.width(12.dp))
                OutlinedButton(
                    onClick = onRefresh,
                    enabled = !state.isScanning && !state.isBuilding,
                    shape = ControlShape,
                    border = BorderStroke(1.dp, BorderSubtle),
                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 0.dp),
                    modifier = Modifier.heightIn(min = 48.dp)
                ) {
                    Text(
                        text = "Pindai",
                        color = TextPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.SemiBold,
                        maxLines = 1,
                        softWrap = false
                    )
                }
            }

            Spacer(Modifier.height(14.dp))

            // Pemilih Mode Akses 3-Tier (Root / Shizuku / Manual)
            AccessModeBar(
                activeMode = state.mode,
                enabled = !state.isScanning && !state.isBuilding,
                onSelectMode = onSelectMode
            )

            Spacer(Modifier.height(10.dp))

            // Strip status & tombol Restore bila ada cadangan
            StatusStrip(
                state = state,
                onRestore = onRestore
            )

            if (state.isScanning || state.isBuilding) {
                Spacer(Modifier.height(10.dp))
                LinearProgressIndicator(
                    color = ActionPrimaryBg,
                    trackColor = SurfaceElevated,
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(3.dp)
                        .clip(RoundedCornerShape(2.dp))
                )
            }

            Spacer(Modifier.height(14.dp))

            val selectedHero = state.selectedHero
            if (selectedHero == null) {
                if (state.heroes.isEmpty() && !state.isScanning) {
                    EmptyAccessCard(
                        state = state,
                        onSelectMode = onSelectMode,
                        onRequestStorage = onRequestStorage,
                        onRefresh = onRefresh
                    )
                } else {
                    OutlinedTextField(
                        value = state.query,
                        onValueChange = onQueryChange,
                        placeholder = {
                            Text(
                                text = "Cari nama hero...",
                                color = TextSecondary,
                                fontSize = 14.sp
                            )
                        },
                        singleLine = true,
                        shape = CardShape,
                        colors = OutlinedTextFieldDefaults.colors(
                            focusedBorderColor = ActionPrimaryBg,
                            unfocusedBorderColor = BorderSubtle,
                            focusedContainerColor = SurfaceCard,
                            unfocusedContainerColor = SurfaceCard,
                            focusedTextColor = TextPrimary,
                            unfocusedTextColor = TextPrimary
                        ),
                        modifier = Modifier.fillMaxWidth()
                    )

                    Spacer(Modifier.height(10.dp))

                    LazyColumn(
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                        contentPadding = PaddingValues(bottom = 16.dp),
                        modifier = Modifier.weight(1f)
                    ) {
                        items(state.filteredHeroes, key = { it.code }) { hero ->
                            HeroRow(
                                hero = hero,
                                onClick = { onSelectHero(hero) }
                            )
                        }
                    }
                }
            } else {
                HeroDetailSection(
                    hero = selectedHero,
                    mode = state.mode,
                    isBuilding = state.isBuilding,
                    onBack = { onSelectHero(null) },
                    onBuildSkin = onBuildSkin,
                    modifier = Modifier.weight(1f)
                )
            }
        }
    }
}

@Composable
private fun AccessModeBar(
    activeMode: AccessMode,
    enabled: Boolean,
    onSelectMode: (AccessMode) -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = CardShape,
        color = SurfaceCard,
        border = BorderStroke(1.dp, BorderSubtle),
        modifier = modifier.fillMaxWidth()
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(4.dp),
            horizontalArrangement = Arrangement.spacedBy(4.dp)
        ) {
            AccessMode.entries.forEach { mode ->
                val selected = mode == activeMode
                Surface(
                    shape = ControlShape,
                    color = if (selected) ActionPrimaryBg else Color.Transparent,
                    modifier = Modifier
                        .weight(1f)
                        .heightIn(min = 48.dp)
                        .clip(ControlShape)
                        .clickable(enabled = enabled) { onSelectMode(mode) }
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Text(
                            text = mode.shortLabel,
                            color = if (selected) ActionPrimaryFg else TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = if (selected) FontWeight.Bold else FontWeight.Medium,
                            maxLines = 1,
                            softWrap = false,
                            overflow = TextOverflow.Ellipsis
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun StatusStrip(
    state: MainUiState,
    onRestore: () -> Unit,
    modifier: Modifier = Modifier
) {
    val dotColor = when {
        state.isScanning || state.isBuilding -> StatusWarn
        state.statusIsError -> StatusError
        else -> StatusOk
    }

    Surface(
        shape = CardShape,
        color = SurfaceCard,
        border = BorderStroke(1.dp, BorderSubtle),
        modifier = modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(12.dp)) {
            Row(
                verticalAlignment = Alignment.CenterVertically,
                modifier = Modifier.fillMaxWidth()
            ) {
                Box(
                    modifier = Modifier
                        .size(8.dp)
                        .clip(CircleShape)
                        .background(dotColor)
                )
                Spacer(Modifier.width(10.dp))
                Text(
                    text = state.statusText,
                    color = TextPrimary,
                    fontSize = 13.sp,
                    lineHeight = 18.sp,
                    modifier = Modifier.weight(1f)
                )
            }
            if (state.backupCount > 0 && state.mode != AccessMode.MANUAL) {
                Spacer(Modifier.height(10.dp))
                HorizontalDivider(color = BorderSubtle, thickness = 1.dp)
                Spacer(Modifier.height(10.dp))
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = "${state.backupCount} file cadangan tersimpan",
                        color = TextSecondary,
                        fontSize = 12.sp,
                        style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                        modifier = Modifier.weight(1f)
                    )
                    Spacer(Modifier.width(8.dp))
                    OutlinedButton(
                        onClick = onRestore,
                        enabled = !state.isBuilding && !state.isScanning,
                        shape = ControlShape,
                        border = BorderStroke(1.dp, BorderSubtle),
                        contentPadding = PaddingValues(horizontal = 14.dp, vertical = 0.dp),
                        modifier = Modifier.heightIn(min = 48.dp)
                    ) {
                        Text(
                            text = "Restore",
                            color = TextPrimary,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.SemiBold,
                            maxLines = 1,
                            softWrap = false
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun EmptyAccessCard(
    state: MainUiState,
    onSelectMode: (AccessMode) -> Unit,
    onRequestStorage: () -> Unit,
    onRefresh: () -> Unit,
    modifier: Modifier = Modifier
) {
    val title = when (state.mode) {
        AccessMode.ROOT -> "Akses Root dibutuhkan"
        AccessMode.SHIZUKU -> "Hubungkan layanan Shizuku"
        AccessMode.MANUAL -> "Siapkan folder MLBB_Assets"
    }
    val guidance = when (state.mode) {
        AccessMode.ROOT -> "Beri izin Superuser untuk MLGen di Magisk atau KernelSU Manager, lalu ketuk tombol di bawah untuk memindai aset MLBB."
        AccessMode.SHIZUKU -> "Buka aplikasi Shizuku dan pastikan statusnya berjalan, lalu ketuk tombol di bawah untuk menyetujui izin akses Android/data."
        AccessMode.MANUAL -> "Salin folder Art, UI, Audio, dan Document dari dragon2017/assets ke Download/MLBB_Assets, atau pilih tab Root/Shizuku di atas."
    }
    val primaryLabel = when (state.mode) {
        AccessMode.ROOT -> "Minta Akses Root"
        AccessMode.SHIZUKU -> "Izinkan Shizuku"
        AccessMode.MANUAL -> if (!state.hasAllFilesAccess) "Buka Izin Penyimpanan" else "Pindai Ulang"
    }

    Surface(
        shape = CardShape,
        color = SurfaceCard,
        border = BorderStroke(1.dp, BorderSubtle),
        modifier = modifier.fillMaxWidth()
    ) {
        Column(modifier = Modifier.padding(16.dp)) {
            Text(
                text = title,
                color = TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.SemiBold
            )
            Spacer(Modifier.height(6.dp))
            Text(
                text = guidance,
                color = TextSecondary,
                fontSize = 13.sp,
                lineHeight = 19.sp
            )
            Spacer(Modifier.height(14.dp))
            Button(
                onClick = {
                    when (state.mode) {
                        AccessMode.ROOT -> onSelectMode(AccessMode.ROOT)
                        AccessMode.SHIZUKU -> onSelectMode(AccessMode.SHIZUKU)
                        AccessMode.MANUAL -> if (!state.hasAllFilesAccess) onRequestStorage() else onRefresh()
                    }
                },
                shape = ControlShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = ActionPrimaryBg,
                    contentColor = ActionPrimaryFg
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .heightIn(min = 48.dp)
            ) {
                Text(
                    text = primaryLabel,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    softWrap = false
                )
            }
        }
    }
}

@Composable
private fun HeroRow(
    hero: HeroEntry,
    onClick: () -> Unit,
    modifier: Modifier = Modifier
) {
    Surface(
        shape = CardShape,
        color = SurfaceCard,
        border = BorderStroke(1.dp, BorderSubtle),
        modifier = modifier
            .fillMaxWidth()
            .heightIn(min = 56.dp)
            .clip(CardShape)
            .semantics(mergeDescendants = true) {}
            .clickable(onClick = onClick)
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 14.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Text(
                text = hero.displayName,
                color = TextPrimary,
                fontSize = 15.sp,
                fontWeight = FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
                modifier = Modifier.weight(1f)
            )
            Spacer(Modifier.width(12.dp))
            Text(
                text = "${hero.skins.size} skin",
                color = TextSecondary,
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
                style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum"),
                maxLines = 1,
                softWrap = false
            )
        }
    }
}

@Composable
private fun HeroDetailSection(
    hero: HeroEntry,
    mode: AccessMode,
    isBuilding: Boolean,
    onBack: () -> Unit,
    onBuildSkin: (HeroEntry, com.mlgen.app.data.SkinOption, Boolean) -> Unit,
    modifier: Modifier = Modifier
) {
    Column(modifier = modifier.fillMaxWidth()) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = hero.displayName,
                    color = TextPrimary,
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.semantics { heading() }
                )
                Text(
                    text = "${hero.skins.size} slot skin tersedia",
                    color = TextSecondary,
                    fontSize = 12.sp,
                    style = MaterialTheme.typography.bodySmall.copy(fontFeatureSettings = "tnum")
                )
            }
            Spacer(Modifier.width(12.dp))
            OutlinedButton(
                onClick = onBack,
                shape = ControlShape,
                border = BorderStroke(1.dp, BorderSubtle),
                contentPadding = PaddingValues(horizontal = 16.dp, vertical = 0.dp),
                modifier = Modifier.heightIn(min = 48.dp)
            ) {
                Text(
                    text = "Kembali",
                    color = TextPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                    softWrap = false
                )
            }
        }

        Spacer(Modifier.height(12.dp))

        LazyColumn(
            verticalArrangement = Arrangement.spacedBy(8.dp),
            contentPadding = PaddingValues(bottom = 16.dp),
            modifier = Modifier.weight(1f)
        ) {
            items(hero.skins, key = { "${hero.code}_${it.slot}" }) { skinOpt ->
                Surface(
                    shape = CardShape,
                    color = SurfaceCard,
                    border = BorderStroke(1.dp, BorderSubtle),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 14.dp, vertical = 10.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = skinOpt.title,
                                color = TextPrimary,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.SemiBold,
                                maxLines = 1,
                                overflow = TextOverflow.Ellipsis
                            )
                            Text(
                                text = skinOpt.slot.uppercase(),
                                color = TextSecondary,
                                fontSize = 11.sp,
                                fontFamily = FontFamily.Monospace,
                                maxLines = 1
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (mode == AccessMode.SHIZUKU) {
                                OutlinedButton(
                                    enabled = !isBuilding,
                                    onClick = { onBuildSkin(hero, skinOpt, false) },
                                    shape = ControlShape,
                                    border = BorderStroke(1.dp, BorderSubtle),
                                    contentPadding = PaddingValues(horizontal = 14.dp, vertical = 0.dp),
                                    modifier = Modifier.heightIn(min = 48.dp)
                                ) {
                                    Text(
                                        text = "ZIP",
                                        color = TextPrimary,
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        maxLines = 1,
                                        softWrap = false
                                    )
                                }
                            }
                            if (mode == AccessMode.MANUAL) {
                                Button(
                                    enabled = !isBuilding,
                                    onClick = { onBuildSkin(hero, skinOpt, false) },
                                    shape = ControlShape,
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = ActionPrimaryBg,
                                        contentColor = ActionPrimaryFg
                                    ),
                                    contentPadding = PaddingValues(horizontal = 16.dp, vertical = 0.dp),
                                    modifier = Modifier.heightIn(min = 48.dp)
                                ) {
                                    Text(
                                        text = "ZIP",
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Bold,
                                        maxLines = 1,
                                        softWrap = false
                                    )
                                }
                            } else {
                                Button(
                                    enabled = !isBuilding,
                                    onClick = { onBuildSkin(hero, skinOpt, true) },
                                    shape = ControlShape,
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = ActionPrimaryBg,
                                        contentColor = ActionPrimaryFg
                                    ),
                                    contentPadding = PaddingValues(horizontal = 18.dp, vertical = 0.dp),
                                    modifier = Modifier.heightIn(min = 48.dp)
                                ) {
                                    Text(
                                        text = "Pasang",
                                        fontSize = 13.sp,
                                        fontWeight = FontWeight.Bold,
                                        maxLines = 1,
                                        softWrap = false
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
