package com.mlgen.app.bridge

import android.content.Context
import androidx.annotation.Keep
import com.mlgen.app.IFileBridge
import java.io.File
import kotlin.system.exitProcess

class ShizukuFileService @Keep constructor() : IFileBridge.Stub() {

    @Keep
    constructor(@Suppress("UNUSED_PARAMETER") context: Context) : this()

    override fun listFiles(dirPath: String): List<String> {
        val dir = File(dirPath)
        if (!dir.exists() || !dir.isDirectory) return emptyList()
        return dir.list()?.sorted() ?: emptyList()
    }

    override fun exists(path: String): Boolean = File(path).exists()

    override fun copyFile(srcPath: String, dstPath: String): Boolean {
        return try {
            val src = File(srcPath)
            val dst = File(dstPath)
            if (!src.exists() || !src.isFile) return false
            dst.parentFile?.mkdirs()
            src.inputStream().use { input ->
                dst.outputStream().use { output ->
                    input.copyTo(output, bufferSize = 64 * 1024)
                }
            }
            true
        } catch (_: Exception) {
            false
        }
    }

    override fun deleteFile(path: String): Boolean {
        return try {
            val target = File(path)
            if (!target.exists()) true else target.delete()
        } catch (_: Exception) {
            false
        }
    }

    override fun destroy() {
        exitProcess(0)
    }
}
