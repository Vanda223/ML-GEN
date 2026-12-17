package com.mlgen.app.bridge

import android.content.ComponentName
import android.content.ServiceConnection
import android.content.pm.PackageManager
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

enum class AccessMode(val label: String) {
    ROOT("ROOT (su)"),
    SHIZUKU("SHIZUKU (Non-Root)"),
    MANUAL("MANUAL (MLBB_Assets / ZIP)")
}

class AccessBridge(
    private val ioDispatcher: CoroutineDispatcher
) {
    companion object {
        const val MLBB_ASSETS = "/storage/emulated/0/Android/data/com.mobile.legends/files/dragon2017/assets"
        const val MANUAL_ASSETS = "/storage/emulated/0/Download/MLBB_Assets"
        const val DOWNLOAD_DIR = "/storage/emulated/0/Download"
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

    suspend fun detectMode(): AccessMode = withContext(ioDispatcher) {
        if (Shell.getShell().isRoot) return@withContext AccessMode.ROOT
        if (isShizukuGranted()) {
            if (ensureShizukuBound() != null) return@withContext AccessMode.SHIZUKU
        }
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

    suspend fun listFiles(mode: AccessMode, dirPath: String): List<String> = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val res = Shell.cmd("ls -1 \"${dirPath.replace("\"", "\\\"")}\" 2>/dev/null").exec()
                if (res.isSuccess) res.out.filter { it.isNotBlank() }.sorted() else emptyList()
            }
            AccessMode.SHIZUKU -> ensureShizukuBound()?.listFiles(dirPath) ?: emptyList()
            AccessMode.MANUAL -> File(dirPath).list()?.sorted() ?: emptyList()
        }
    }

    suspend fun copyFile(mode: AccessMode, src: String, dst: String): Boolean = withContext(ioDispatcher) {
        when (mode) {
            AccessMode.ROOT -> {
                val parent = File(dst).parent ?: return@withContext false
                val res = Shell.cmd(
                    "mkdir -p \"${parent.replace("\"", "\\\"")}\" && cp -f \"${src.replace("\"", "\\\"")}\" \"${dst.replace("\"", "\\\"")}\""
                ).exec()
                res.isSuccess
            }
            AccessMode.SHIZUKU -> ensureShizukuBound()?.copyFile(src, dst) ?: false
            AccessMode.MANUAL -> try {
                val s = File(src)
                val d = File(dst)
                if (!s.exists()) return@withContext false
                d.parentFile?.mkdirs()
                s.copyTo(d, overwrite = true)
                true
            } catch (_: Exception) {
                false
            }
        }
    }

    fun resolveSourceRoot(mode: AccessMode): String =
        if (mode == AccessMode.MANUAL) MANUAL_ASSETS else MLBB_ASSETS
}
