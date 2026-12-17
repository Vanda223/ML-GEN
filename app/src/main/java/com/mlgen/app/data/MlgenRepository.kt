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

data class SkinOption(
    val slot: String,
    val title: String
)

data class HeroEntry(
    val code: String,
    val displayName: String,
    val skins: List<SkinOption>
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
                    val skins = buildList(skArr.length()) {
                        for (idx in 0 until skArr.length()) {
                            val item = skArr.get(idx)
                            if (item is JSONObject) {
                                val slot = item.optString("slot")
                                val title = item.optString("title", slot.uppercase())
                                if (slot.isNotBlank()) add(SkinOption(slot = slot, title = title))
                            } else {
                                val slot = item.toString()
                                if (slot.isNotBlank()) add(SkinOption(slot = slot, title = slot.uppercase()))
                            }
                        }
                    }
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
        skin: SkinOption,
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

            val shouldCreateZip = !directInstall || mode == AccessMode.MANUAL
            val safeHeroName = hero.displayName.replace(Regex("[^A-Za-z0-9._-]"), "_")
            val zipFileName = "${safeHeroName}_${skin.slot}.zip"
            val tempZip = File(workDir, zipFileName).apply { delete() }

            val srcRoot = bridge.resolveSourceRoot(mode)
            val neededRelFiles = collectNeededAssets(mode, srcRoot, hero.code, skin.slot)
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
                skin.slot,
                if (shouldCreateZip) tempZip.absolutePath else ""
            ).toString()

            val res = JSONObject(resStr)
            if (!res.optBoolean("ok", false)) {
                return@withContext BuildOutcome(false, res.optString("error", "Patch gagal dijalankan."))
            }

            if (directInstall && mode != AccessMode.MANUAL) {
                val patchedFiles = stageOut.walkTopDown().filter { it.isFile }.toList()
                val backupRoot = bridge.backupDirFor(mode)
                var installedCount = 0
                for (pf in patchedFiles) {
                    val rel = pf.relativeTo(stageOut).invariantSeparatorsPath
                    val target = "$srcRoot/$rel"
                    val backupTarget = "$backupRoot/$rel"
                    if (bridge.exists(mode, target) && !bridge.exists(mode, backupTarget)) {
                        bridge.copyFile(mode, target, backupTarget)
                    }
                    if (bridge.installToAssets(mode, pf.absolutePath, target)) {
                        installedCount++
                    }
                }
                val stopped = if (mode == AccessMode.ROOT) bridge.forceStopMlbb(mode) else false
                stageAssets.deleteRecursively()
                stageOut.deleteRecursively()
                tempZip.delete()

                if (installedCount == 0) {
                    return@withContext BuildOutcome(
                        false,
                        "Tidak ada file yang berhasil ditulis ke folder assets MLBB."
                    )
                }
                val restartNote = if (stopped) "MLBB ditutup paksa agar aset termuat ulang." else "Buka ulang MLBB untuk melihat hasil."
                return@withContext BuildOutcome(
                    true,
                    "Terpasang $installedCount file (${skin.title}) via ${mode.shortLabel}. $restartNote",
                    null
                )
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

            stageAssets.deleteRecursively()
            stageOut.deleteRecursively()
            tempZip.delete()
            BuildOutcome(true, "ZIP selesai dibuat di $displayZipPath.", displayZipPath)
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
                if (bridge.installToAssets(mode, "$backupRoot/$rel", "$targetRoot/$rel")) {
                    restored++
                }
            }
            bridge.removeDirectory(mode, backupRoot)
            if (mode == AccessMode.ROOT) {
                bridge.forceStopMlbb(mode)
            }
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
        val codeLow = heroCode.lowercase()
        val slotLow = skinSlot.lowercase()
        val hFiles = bridge.listFiles(mode, "$srcRoot/Art/android/h")
        val prefix = "hero_${codeLow}_"
        val baseModelRe = Regex("^hero_${Regex.escape(codeLow)}_(?:shou_)?skin(?![0-9]).*\\.unity3d$", RegexOption.IGNORE_CASE)
        val targetModelRe = Regex("^hero_${Regex.escape(codeLow)}_(?:shou_)?${Regex.escape(slotLow)}(?:[._]).*\\.unity3d$", RegexOption.IGNORE_CASE)
        hFiles.filter { fn ->
            fn.lowercase().startsWith(prefix) && (baseModelRe.matches(fn) || targetModelRe.matches(fn))
        }.forEach { out += "Art/android/h/$it" }

        val firstChar = codeLow.firstOrNull() ?: 'a'
        val targetFxRe = Regex("_${Regex.escape(slotLow)}(?:[._])", RegexOption.IGNORE_CASE)
        val numberedSkinRe = Regex("_skin\\d+", RegexOption.IGNORE_CASE)
        for (sub in listOf("$firstChar", "zzp1_$firstChar", "zzp2_$firstChar")) {
            val fxFiles = bridge.listFiles(mode, "$srcRoot/Art/android/$sub")
            fxFiles.filter { fn ->
                val low = fn.lowercase()
                low.contains(codeLow) && (!numberedSkinRe.containsMatchIn(low) || targetFxRe.containsMatchIn(low))
            }.forEach { out += "Art/android/$sub/$it" }
        }
        return out
    }
}
