package com.mlgen.app.bridge

import android.content.ComponentName
import android.content.ServiceConnection
import android.content.pm.PackageManager
import android.os.Build
import android.os.Environment
import android.os.IBinder
import com.mlgen.app.BuildConfig
import com.mlgen.app.IFileBridge
import com.topjohnwu.superuser.Shell
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineDispatcher
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import rikka.shizuku.Shizuku
import java.io.File

enum class AccessMode(val shortLabel: String, val fullLabel: String) {
    ROOT("Root", "Root (su)"),
    SHIZUKU("Shizuku", "Shizuku (Non-Root)"),
    MANUAL("Manual", "Manual (MLBB_Assets)")
}

data class RootCheckResult(
    val granted: Boolean,
    val message: String
)

class AccessBridge(
    private val ioDispatcher: CoroutineDispatcher
) {
    companion object {
        const val MLBB_PKG_NAME = "com.mobile.legends"
        const val MLBB_PKG_ROOT = "/data/media/0/Android/data/com.mobile.legends"
        const val MLBB_ASSETS_ROOT = "$MLBB_PKG_ROOT/files/dragon2017/assets"
        const val MLBB_ASSETS_STD = "/storage/emulated/0/Android/data/com.mobile.legends/files/dragon2017/assets"
        const val MANUAL_ASSETS = "/storage/emulated/0/Download/MLBB_Assets"
        const val DOWNLOAD_DIR_STD = "/storage/emulated/0/Download"
        const val DOWNLOAD_DIR_ROOT = "/data/media/0/Download"
        const val BACKUP_NAME = ".mlgen_orig_backup"
    }

    @Volatile
    private var shizukuService: IFileBridge? = null

    private val userServiceArgs by lazy {
        Shizuku.UserServiceArgs(
            ComponentName(BuildConfig.APPLICATION_ID, ShizukuFileService::class.java.name)
        )
            .daemon(false)
            .processNameSuffix("file_bridge")
            .debuggable(BuildConfig.DEBUG)
            .version(BuildConfig.VERSION_CODE)
    }

    private fun esc(path: String): String =
        path.replace("\\", "\\\\")
            .replace("\"", "\\\"")
            .replace("$", "\\$")
            .replace("`", "\\`")

    private fun detectMlbbOwner(): String {
        val res = Shell.cmd("stat -c '%u:%g' \"${esc(MLBB_PKG_ROOT)}\" 2>/dev/null").exec()
        val raw = res.out.firstOrNull()?.trim().orEmpty()
        return if (raw.matches(Regex("^\\d+:\\d+$"))) raw else ""
    }

    fun hasAllFilesAccess(): Boolean =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Environment.isExternalStorageManager()
        } else {
            true
        }

    suspend fun checkRootAccess(forceRefresh: Boolean = false): RootCheckResult = withContext(ioDispatcher) {
        if (forceRefresh) {
            try {
                Shell.getCachedShell()?.close()
            } catch (_: Throwable) {
            }
        }
        val shell = try {
            Shell.getShell()
        } catch (_: Throwable) {
            return@withContext RootCheckResult(
                granted = false,
                message = "Gagal memanggil su. Pastikan perangkat sudah di-root."
            )
        }
        if (shell.isRoot) {
            RootCheckResult(granted = true, message = "Akses Root aktif.")
        } else {
            RootCheckResult(
                granted = false,
                message = "Izin Root belum aktif untuk MLGen. Aktifkan Superuser MLGen di manager root lalu ketuk Root lagi."
            )
        }
    }

    suspend fun detectBestMode(): AccessMode = withContext(ioDispatcher) {
        if (checkRootAccess(forceRefresh = true).granted) return@withContext AccessMode.ROOT
        if (isShizukuGranted() && ensureShizukuBound() != null) return@withContext AccessMode.SHIZUKU
        AccessMode.MANUAL
    }

    fun isShizukuAlive(): Boolean = try {
        Shizuku.pingBinder()
    } catch (_: Throwable) {
        false
    }

    fun isShizukuGranted(): Boolean = try {
        isShizukuAlive() && Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED
    } catch (_: Throwable) {
        false
    }

    suspend fun ensureShizukuBound(): IFileBridge? = withContext(ioDispatcher) {
        shizukuService?.let { svc ->
            if (svc.asBinder().isBinderAlive) return@withContext svc
        }
        if (!isShizukuGranted()) return@withContext null

        val deferred = CompletableDeferred<IFileBridge?>()
        val conn = object : ServiceConnection {
            override fun onServiceConnected(name: ComponentName?, binder: IBinder?) {
                val svc = IFileBridge.Stub.asInterface(binder)
                shizukuService = svc
                if (!deferred.isCompleted) deferred.complete(svc)
            }

            override fun onServiceDisconnected(name: ComponentName?) {
                shizukuService = null
            }
        }
        try {
            Shizuku.bindUserService(userServiceArgs, conn)
        } catch (_: Throwable) {
            return@withContext null
        }
        withTimeoutOrNull(4_000L) { deferred.await() }
    }

    suspend fun resolveSourceRoot(mode: AccessMode): String = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val r1 = Shell.cmd("[ -d \"${esc(MLBB_ASSETS_ROOT)}/Art\" ]").exec()
                if (r1.isSuccess) return@withContext MLBB_ASSETS_ROOT
                val r2 = Shell.cmd("[ -d \"${esc(MLBB_ASSETS_STD)}/Art\" ]").exec()
                if (r2.isSuccess) return@withContext MLBB_ASSETS_STD
                MLBB_ASSETS_ROOT
            }
            AccessMode.SHIZUKU -> MLBB_ASSETS_STD
            AccessMode.MANUAL -> MANUAL_ASSETS
        }
    }

    fun downloadDirFor(mode: AccessMode): String =
        if (mode == AccessMode.ROOT) DOWNLOAD_DIR_ROOT else DOWNLOAD_DIR_STD

    fun backupDirFor(mode: AccessMode): String =
        "${downloadDirFor(mode)}/$BACKUP_NAME"

    suspend fun listFiles(mode: AccessMode, dirPath: String): List<String> = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val res = Shell.cmd("ls -1 \"${esc(dirPath)}\" 2>/dev/null").exec()
                if (res.isSuccess) res.out.filter { it.isNotBlank() }.sorted() else emptyList()
            }
            AccessMode.SHIZUKU -> ensureShizukuBound()?.listFiles(dirPath) ?: emptyList()
            AccessMode.MANUAL -> File(dirPath).list()?.sorted() ?: emptyList()
        }
    }

    suspend fun exists(mode: AccessMode, path: String): Boolean = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> Shell.cmd("[ -e \"${esc(path)}\" ]").exec().isSuccess
            AccessMode.SHIZUKU -> ensureShizukuBound()?.exists(path) ?: false
            AccessMode.MANUAL -> File(path).exists()
        }
    }

    suspend fun copyFile(
        mode: AccessMode,
        src: String,
        dst: String,
        readableByApp: Boolean = false
    ): Boolean = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val parent = File(dst).parent ?: return@withContext false
                val tail = if (readableByApp) " && chmod 0644 \"${esc(dst)}\"" else ""
                val res = Shell.cmd(
                    "mkdir -p \"${esc(parent)}\" && cp -f \"${esc(src)}\" \"${esc(dst)}\"$tail"
                ).exec()
                res.isSuccess
            }
            AccessMode.SHIZUKU -> ensureShizukuBound()?.copyFile(src, dst) ?: false
            AccessMode.MANUAL -> try {
                val s = File(src)
                val d = File(dst)
                if (!s.exists() || !s.isFile) return@withContext false
                d.parentFile?.mkdirs()
                s.copyTo(d, overwrite = true)
                true
            } catch (_: Exception) {
                false
            }
        }
    }

    suspend fun installToAssets(mode: AccessMode, src: String, dst: String): Boolean = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val parent = File(dst).parent ?: return@withContext false
                val owner = detectMlbbOwner()
                val writeStep =
                    "if [ -f \"${esc(dst)}\" ]; then cat \"${esc(src)}\" > \"${esc(dst)}\"; else cp -f \"${esc(src)}\" \"${esc(dst)}\"; fi"
                val fixOwner = if (owner.isNotEmpty()) {
                    "(chown $owner \"${esc(dst)}\" 2>/dev/null || true)"
                } else {
                    "true"
                }
                val fixMode = "(chmod 0664 \"${esc(dst)}\" 2>/dev/null || true)"
                val fixCtx = "(restorecon \"${esc(dst)}\" 2>/dev/null || true)"
                val cmd = "mkdir -p \"${esc(parent)}\" && $writeStep && $fixOwner && $fixMode && $fixCtx && [ -s \"${esc(dst)}\" ]"
                Shell.cmd(cmd).exec().isSuccess
            }
            AccessMode.SHIZUKU -> ensureShizukuBound()?.copyFile(src, dst) ?: false
            AccessMode.MANUAL -> false
        }
    }

    suspend fun forceStopMlbb(mode: AccessMode): Boolean = withContext(ioDispatcher) {
        if (mode != AccessMode.ROOT) return@withContext false
        Shell.cmd("am force-stop $MLBB_PKG_NAME 2>/dev/null").exec().isSuccess
    }

    suspend fun makeTreeReadableForApp(dirPath: String) = withContext(ioDispatcher) {
        Shell.cmd("chmod -R a+rX \"${esc(dirPath)}\"").exec()
    }

    suspend fun listRelativeFiles(mode: AccessMode, rootDir: String): List<String> = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val res = Shell.cmd(
                    "if [ -d \"${esc(rootDir)}\" ]; then cd \"${esc(rootDir)}\" && find . -type f | sed 's|^\\./||'; fi"
                ).exec()
                if (res.isSuccess) res.out.filter { it.isNotBlank() }.sorted() else emptyList()
            }
            AccessMode.SHIZUKU -> {
                val svc = ensureShizukuBound() ?: return@withContext emptyList()
                val collected = mutableListOf<String>()
                fun walk(currAbs: String, relPrefix: String) {
                    val entries = svc.listFiles(currAbs)
                    for (name in entries) {
                        val abs = "$currAbs/$name"
                        val rel = if (relPrefix.isEmpty()) name else "$relPrefix/$name"
                        val sub = svc.listFiles(abs)
                        if (sub.isNotEmpty()) {
                            walk(abs, rel)
                        } else {
                            collected += rel
                        }
                    }
                }
                if (svc.exists(rootDir)) walk(rootDir, "")
                collected.sorted()
            }
            AccessMode.MANUAL -> {
                val base = File(rootDir)
                if (!base.exists()) return@withContext emptyList()
                base.walkTopDown()
                    .filter { it.isFile }
                    .map { it.relativeTo(base).invariantSeparatorsPath }
                    .sorted()
                    .toList()
            }
        }
    }

    suspend fun removeDirectory(mode: AccessMode, dirPath: String): Boolean = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> Shell.cmd("rm -rf \"${esc(dirPath)}\"").exec().isSuccess
            AccessMode.SHIZUKU -> {
                val files = listRelativeFiles(AccessMode.SHIZUKU, dirPath)
                val svc = ensureShizukuBound() ?: return@withContext false
                files.forEach { rel -> svc.deleteFile("$dirPath/$rel") }
                svc.deleteFile(dirPath)
                true
            }
            AccessMode.MANUAL -> File(dirPath).deleteRecursively()
        }
    }
}
