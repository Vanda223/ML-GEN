package com.mlgen.app.data

import android.content.Context
import com.chaquo.python.Python
import com.mlgen.app.bridge.AccessBridge
import com.mlgen.app.bridge.AccessMode
import com.mlgen.app.bridge.RootCheckResult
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

data class ScanOutcome(
    val heroes: List<HeroEntry>,
    val error: String? = null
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

    suspend fun detectBestMode(): AccessMode = bridge.detectBestMode()

    suspend fun checkRoot(forceRefresh: Boolean): RootCheckResult =
        bridge.checkRootAccess(forceRefresh = forceRefresh)

    fun isShizukuAlive(): Boolean = bridge.isShizukuAlive()

    fun isShizukuGranted(): Boolean = bridge.isShizukuGranted()

    suspend fun bindShizuku(): Boolean = bridge.ensureShizukuBound() != null

    fun hasAllFilesAccess(): Boolean = bridge.hasAllFilesAccess()

    suspend fun countBackups(mode: AccessMode): Int = withContext(ioDispatcher) {
        try {
            bridge.listRelativeFiles(mode, bridge.backupDirFor(mode)).size
        } catch (_: Throwable) {
            0
        }
    }

    suspend fun scanHeroes(mode: AccessMode): ScanOutcome = withContext(ioDispatcher) {
        try {
            val srcRoot = bridge.resolveSourceRoot(mode)
            val hDir = "$srcRoot/Art/android/h"
            val files = bridge.listFiles(mode, hDir)
            if (files.isEmpty()) return@withContext ScanOutcome(emptyList())

            val py = Python.getInstance().getModule("bridge_api")
            val jsonStr = py.callAttr("parse_hero_list", JSONArray(files).toString()).toString()
            val arr = JSONArray(jsonStr)
            val list = buildList(arr.length()) {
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
            ScanOutcome(list)
        } catch (t: Throwable) {
            ScanOutcome(emptyList(), "Gagal memindai hero: ${t.message ?: t.javaClass.simpleName}")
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
            val zipFileName = "${hero.displayName}_${skinSlot}.zip"
            val tempZip = File(workDir, zipFileName).apply { delete() }

            val srcRoot = bridge.resolveSourceRoot(mode)
            val neededRelFiles = collectNeededAssets(mode, srcRoot, hero.code, skinSlot)
            for (rel in neededRelFiles) {
                bridge.copyFile(
                    mode = mode,
                    src = "$srcRoot/$rel",
                    dst = File(stageAssets, rel).absolutePath,
                    readableByApp = true
                )
            }
            if (mode == AccessMode.ROOT) {
                bridge.makeTreeReadableForApp(stageAssets.absolutePath)
            }

            val py = Python.getInstance().getModule("bridge_api")
            val resStr = py.callAttr(
                "build_skin_pack",
                stageAssets.absolutePath,
                stageOut.absolutePath,
                hero.code,
                skinSlot,
                tempZip.absolutePath
            ).toString()

            val res = JSONObject(resStr)
            if (!res.optBoolean("ok", false)) {
                return@withContext BuildOutcome(false, res.optString("error", "Patch gagal dijalankan."))
            }

            val finalZipTarget = "${bridge.downloadDirFor(mode)}/$zipFileName"
            val zipSaved = if (mode == AccessMode.MANUAL && !bridge.hasAllFilesAccess()) {
                val fallback = File(appContext.getExternalFilesDir(null), zipFileName)
                tempZip.copyTo(fallback, overwrite = true)
                false
            } else {
                bridge.copyFile(mode, tempZip.absolutePath, finalZipTarget)
            }

            val displayZipPath = if (zipSaved) {
                "/sdcard/Download/$zipFileName"
            } else {
                File(appContext.getExternalFilesDir(null), zipFileName).absolutePath
            }

            var installedCount = 0
            if (directInstall && mode != AccessMode.MANUAL) {
                val patchedFiles = stageOut.walkTopDown().filter { it.isFile }.toList()
                val backupRoot = bridge.backupDirFor(mode)
                for (pf in patchedFiles) {
                    val rel = pf.relativeTo(stageOut).invariantSeparatorsPath
                    val target = "$srcRoot/$rel"
                    val backupTarget = "$backupRoot/$rel"
                    if (!bridge.exists(mode, backupTarget)) {
                        bridge.copyFile(mode, target, backupTarget)
                    }
                    if (bridge.copyFile(mode, pf.absolutePath, target)) {
                        installedCount++
                    }
                }
            }

            stageAssets.deleteRecursively()
            stageOut.deleteRecursively()
            tempZip.delete()

            val msg = if (directInstall && mode != AccessMode.MANUAL) {
                "Terpasang $installedCount file via ${mode.shortLabel}. ZIP disimpan di $displayZipPath."
            } else {
                "ZIP selesai dibuat di $displayZipPath."
            }
            BuildOutcome(true, msg, displayZipPath)
        } catch (t: Throwable) {
            BuildOutcome(false, t.message ?: "Terjadi kesalahan saat memproses skin.")
        }
    }

    suspend fun restoreOriginalFiles(mode: AccessMode): BuildOutcome = withContext(ioDispatcher) {
        if (mode == AccessMode.MANUAL) {
            return@withContext BuildOutcome(false, "Restore langsung hanya tersedia di mode Root atau Shizuku.")
        }
        try {
            val backupRoot = bridge.backupDirFor(mode)
            val relFiles = bridge.listRelativeFiles(mode, backupRoot)
            if (relFiles.isEmpty()) {
                return@withContext BuildOutcome(false, "Tidak ada file cadangan untuk dipulihkan.")
            }
            val targetRoot = bridge.resolveSourceRoot(mode)
            var restored = 0
            for (rel in relFiles) {
                if (bridge.copyFile(mode, "$backupRoot/$rel", "$targetRoot/$rel")) {
                    restored++
                }
            }
            bridge.removeDirectory(mode, backupRoot)
            BuildOutcome(true, "$restored file asli MLBB berhasil dipulihkan.")
        } catch (t: Throwable) {
            BuildOutcome(false, t.message ?: "Gagal memulihkan cadangan.")
        }
    }

    private suspend fun collectNeededAssets(
        mode: AccessMode,
        srcRoot: String,
        heroCode: String,
        skinSlot: String
    ): List<String> {
        val out = mutableListOf<String>()
        out += "Document/android/GameResAlternative.unity3d"

        val hFiles = bridge.listFiles(mode, "$srcRoot/Art/android/h")
        val prefix = "hero_${heroCode.lowercase()}_"
        hFiles.filter { fn ->
            val low = fn.lowercase()
            low.startsWith(prefix) && (
                low.contains("_skin.") ||
                    low.contains("_skin_") ||
                    low.contains("_${skinSlot.lowercase()}")
                )
        }.forEach { out += "Art/android/h/$it" }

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
