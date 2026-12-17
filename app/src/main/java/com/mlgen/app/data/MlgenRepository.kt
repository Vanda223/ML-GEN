package com.mlgen.app.data

import android.content.Context
import com.chaquo.python.Python
import com.mlgen.app.bridge.AccessBridge
import com.mlgen.app.bridge.AccessMode
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File

data class HeroEntry(
    val code: String,
    val displayName: String,
    val skins: List<String>
)

data class BuildOutcome(
    val ok: Boolean,
    val message: String,
    val zipPath: String? = null
)

class MlgenRepository(
    private val appContext: Context,
    private val bridge: AccessBridge,
    private val ioDispatcher: CoroutineDispatcher
) {
    private val workDir: File
        get() = File(appContext.cacheDir, "mlgen_stage").apply { mkdirs() }

    suspend fun detectMode(): AccessMode = bridge.detectMode()

    suspend fun scanHeroes(mode: AccessMode): List<HeroEntry> = withContext(ioDispatcher) {
        val hDir = "${bridge.resolveSourceRoot(mode)}/Art/android/h"
        val files = bridge.listFiles(mode, hDir)
        if (files.isEmpty()) return@withContext emptyList()

        val py = Python.getInstance().getModule("bridge_api")
        val jsonStr = py.callAttr("parse_hero_list", JSONArray(files).toString()).toString()
        val arr = JSONArray(jsonStr)
        buildList(arr.length()) {
            for (i in 0 until arr.length()) {
                val o = arr.getJSONObject(i)
                val skArr = o.getJSONArray("skins")
                val skins = List(skArr.length()) { idx -> skArr.getString(idx) }
                add(
                    HeroEntry(
                        code = o.getString("code"),
                        displayName = o.getString("name"),
                        skins = skins
                    )
                )
            }
        }
    }

    suspend fun buildAndInstall(
        mode: AccessMode,
        hero: HeroEntry,
        skinSlot: String,
        directInstall: Boolean
    ): BuildOutcome = withContext(ioDispatcher) {
        try {
            val stageAssets = File(workDir, "assets").apply {
                deleteRecursively()
                mkdirs()
            }
            val stageOut = File(workDir, "out").apply {
                deleteRecursively()
                mkdirs()
            }

            // Pull on-demand khusus hero terpilih agar hemat storage pada mode Shizuku/Root
            val srcRoot = bridge.resolveSourceRoot(mode)
            val neededRelFiles = collectNeededAssets(mode, srcRoot, hero.code, skinSlot)
            for (rel in neededRelFiles) {
                bridge.copyFile(mode, "$srcRoot/$rel", File(stageAssets, rel).absolutePath)
            }

            val py = Python.getInstance().getModule("bridge_api")
            val resStr = py.callAttr(
                "build_skin_pack",
                stageAssets.absolutePath,
                stageOut.absolutePath,
                hero.code,
                skinSlot,
                "${AccessBridge.DOWNLOAD_DIR}/${hero.displayName}_${skinSlot}.zip"
            ).toString()

            val res = JSONObject(resStr)
            if (!res.optBoolean("ok", false)) {
                return@withContext BuildOutcome(false, res.optString("error", "Patch gagal"))
            }

            var installedCount = 0
            if (directInstall && mode != AccessMode.MANUAL) {
                val patchedFiles = stageOut.walkTopDown().filter { it.isFile }.toList()
                val backupDir = File(AccessBridge.DOWNLOAD_DIR, ".mlgen_orig_backup")
                for (pf in patchedFiles) {
                    val rel = pf.relativeTo(stageOut).invariantSeparatorsPath
                    val target = "${AccessBridge.MLBB_ASSETS}/$rel"
                    val backupTarget = File(backupDir, rel)
                    if (!backupTarget.exists()) {
                        bridge.copyFile(mode, target, backupTarget.absolutePath)
                    }
                    if (bridge.copyFile(mode, pf.absolutePath, target)) {
                        installedCount++
                    }
                }
            }

            val zipPath = res.optString("zip_path", "")
            val msg = if (directInstall && mode != AccessMode.MANUAL) {
                "Terpasang $installedCount file via ${mode.label} + ZIP tersimpan"
            } else {
                "ZIP siap ekstrak tersimpan di $zipPath"
            }
            BuildOutcome(true, msg, zipPath.ifBlank { null })
        } catch (e: Exception) {
            BuildOutcome(false, e.message ?: "Terjadi kesalahan saat build skin")
        }
    }

    private suspend fun collectNeededAssets(
        mode: AccessMode,
        srcRoot: String,
        heroCode: String,
        skinSlot: String
    ): List<String> {
        val out = mutableListOf<String>()
        // 1. Tabel GameResAlternative untuk peta efek & HIRC audio
        out += "Document/android/GameResAlternative.unity3d"

        // 2. Model 3D default + target skin
        val hFiles = bridge.listFiles(mode, "$srcRoot/Art/android/h")
        val prefix = "hero_${heroCode.lowercase()}_"
        hFiles.filter { fn ->
            val low = fn.lowercase()
            low.startsWith(prefix) && (low.contains("_skin.") || low.contains("_skin_") || low.contains("_${skinSlot.lowercase()}"))
        }.forEach { out += "Art/android/h/$it" }

        // 3. Efek skill di folder huruf awal hero + zzp1/zzp2
        val firstChar = heroCode.firstOrNull()?.lowercaseChar() ?: 'a'
        for (sub in listOf("$firstChar", "zzp1_$firstChar", "zzp2_$firstChar")) {
            val fxFiles = bridge.listFiles(mode, "$srcRoot/Art/android/$sub")
            fxFiles.filter { fn ->
                val low = fn.lowercase()
                low.contains(heroCode.lowercase()) && (!low.contains("_skin") || low.contains("_${skinSlot.lowercase()}"))
            }.forEach { out += "Art/android/$sub/$it" }
        }
        return out
    }
}
