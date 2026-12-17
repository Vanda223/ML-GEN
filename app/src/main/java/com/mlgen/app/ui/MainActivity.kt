package com.mlgen.app.ui

import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.mlgen.app.bridge.AccessBridge
import com.mlgen.app.bridge.AccessMode
import com.mlgen.app.data.HeroEntry
import com.mlgen.app.data.MlgenRepository
import kotlinx.coroutines.Dispatchers
import rikka.shizuku.Shizuku

class MainActivity : ComponentActivity() {

    private val bridge by lazy { AccessBridge(Dispatchers.IO) }
    private val viewModel: MainViewModel by viewModels {
        MainViewModel.Factory(MlgenRepository(applicationContext, bridge, Dispatchers.IO))
    }

    private val shizukuPermissionListener =
        Shizuku.OnRequestPermissionResultListener { _, grantResult ->
            if (grantResult == PackageManager.PERMISSION_GRANTED) {
                viewModel.refreshEnvironment()
            }
        }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        Shizuku.addRequestPermissionResultListener(shizukuPermissionListener)

        setContent {
            val colors = darkColorScheme(
                primary = Color(0xFFD4FF00),
                onPrimary = Color(0xFF0A0A0A),
                background = Color(0xFF0D0D0D),
                surface = Color(0xFF161616),
                onBackground = Color(0xFFF5F5F5),
                onSurface = Color(0xFFF5F5F5)
            )
            MaterialTheme(colorScheme = colors) {
                val state by viewModel.uiState.collectAsStateWithLifecycle()
                val snackbarHostState = remember { SnackbarHostState() }

                LaunchedEffect(Unit) {
                    viewModel.uiEvent.collect { event ->
                        when (event) {
                            is MainUiEvent.ShowMessage -> snackbarHostState.showSnackbar(event.text)
                        }
                    }
                }

                MlgenScreen(
                    state = state,
                    snackbarHostState = snackbarHostState,
                    onRefresh = viewModel::refreshEnvironment,
                    onRequestShizuku = {
                        if (bridge.isShizukuAlive() && !bridge.isShizukuGranted()) {
                            Shizuku.requestPermission(1001)
                        } else {
                            viewModel.refreshEnvironment()
                        }
                    },
                    onQueryChange = viewModel::onQueryChange,
                    onSelectHero = viewModel::onSelectHero,
                    onBuildSkin = viewModel::onBuildSkin
                )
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
    onRefresh: () -> Unit,
    onRequestShizuku: () -> Unit,
    onQueryChange: (String) -> Unit,
    onSelectHero: (HeroEntry?) -> Unit,
    onBuildSkin: (HeroEntry, String, Boolean) -> Unit,
    modifier: Modifier = Modifier
) {
    Scaffold(
        modifier = modifier.fillMaxSize(),
        containerColor = MaterialTheme.colorScheme.background,
        snackbarHost = { SnackbarHost(snackbarHostState) }
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(16.dp)
        ) {
            Text(
                text = "MLGEN // UNIVERSAL",
                fontFamily = FontFamily.Monospace,
                fontWeight = FontWeight.Black,
                fontSize = 22.sp,
                color = MaterialTheme.colorScheme.primary
            )
            Spacer(Modifier.height(8.dp))

            // Kartu Status Akses 3-Tier
            Surface(
                shape = RoundedCornerShape(4.dp),
                color = MaterialTheme.colorScheme.surface,
                border = BorderStroke(1.5.dp, Color(0xFF333333)),
                modifier = Modifier.fillMaxWidth()
            ) {
                Column(Modifier.padding(12.dp)) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            text = "MODE: ${state.mode.label}",
                            fontFamily = FontFamily.Monospace,
                            fontWeight = FontWeight.Bold,
                            fontSize = 13.sp,
                            color = MaterialTheme.colorScheme.primary
                        )
                        OutlinedButton(onClick = onRefresh) {
                            Text("SCAN", fontFamily = FontFamily.Monospace, fontSize = 12.sp)
                        }
                    }
                    Text(
                        text = state.lastStatus,
                        fontSize = 12.sp,
                        color = Color(0xFFBDBDBD)
                    )
                    if (state.mode == AccessMode.MANUAL) {
                        Spacer(Modifier.height(8.dp))
                        Button(
                            onClick = onRequestShizuku,
                            shape = RoundedCornerShape(4.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = MaterialTheme.colorScheme.primary,
                                contentColor = MaterialTheme.colorScheme.onPrimary
                            )
                        ) {
                            Text("IZINKAN SHIZUKU (NON-ROOT)", fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }

            if (state.isScanning || state.isBuilding) {
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            }

            Spacer(Modifier.height(12.dp))

            val hero = state.selectedHero
            if (hero == null) {
                OutlinedTextField(
                    value = state.query,
                    onValueChange = onQueryChange,
                    label = { Text("Cari hero...") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth()
                )
                Spacer(Modifier.height(10.dp))
                LazyColumn(
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f)
                ) {
                    items(state.filteredHeroes, key = { it.code }) { item ->
                        Surface(
                            shape = RoundedCornerShape(4.dp),
                            color = MaterialTheme.colorScheme.surface,
                            border = BorderStroke(1.dp, Color(0xFF2C2C2C)),
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable { onSelectHero(item) }
                        ) {
                            Row(
                                modifier = Modifier.padding(14.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = item.displayName,
                                    fontWeight = FontWeight.Bold,
                                    fontSize = 15.sp
                                )
                                Text(
                                    text = "${item.skins.size} skin",
                                    fontFamily = FontFamily.Monospace,
                                    fontSize = 12.sp,
                                    color = MaterialTheme.colorScheme.primary
                                )
                            }
                        }
                    }
                }
            } else {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Text(
                        text = hero.displayName.uppercase(),
                        fontFamily = FontFamily.Monospace,
                        fontWeight = FontWeight.Black,
                        fontSize = 18.sp
                    )
                    OutlinedButton(onClick = { onSelectHero(null) }) {
                        Text("KEMBALI")
                    }
                }
                Spacer(Modifier.height(10.dp))
                LazyColumn(
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.weight(1f)
                ) {
                    items(hero.skins, key = { "${hero.code}_$it" }) { slot ->
                        Surface(
                            shape = RoundedCornerShape(4.dp),
                            color = MaterialTheme.colorScheme.surface,
                            border = BorderStroke(1.dp, Color(0xFF2C2C2C)),
                            modifier = Modifier.fillMaxWidth()
                        ) {
                            Row(
                                modifier = Modifier.padding(12.dp),
                                horizontalArrangement = Arrangement.SpaceBetween,
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Text(
                                    text = slot.uppercase(),
                                    fontFamily = FontFamily.Monospace,
                                    fontWeight = FontWeight.Bold
                                )
                                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                    OutlinedButton(
                                        enabled = !state.isBuilding,
                                        onClick = { onBuildSkin(hero, slot, false) }
                                    ) {
                                        Text("ZIP", fontSize = 12.sp)
                                    }
                                    if (state.mode != AccessMode.MANUAL) {
                                        Button(
                                            enabled = !state.isBuilding,
                                            onClick = { onBuildSkin(hero, slot, true) }
                                        ) {
                                            Text("PASANG", fontSize = 12.sp, fontWeight = FontWeight.Bold)
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
