package com.mlgen.app

import android.app.Application
import com.chaquo.python.Python
import com.chaquo.python.android.AndroidPlatform
import com.topjohnwu.superuser.Shell

class MlgenApp : Application() {
    override fun onCreate() {
        super.onCreate()
        Shell.enableVerboseLogging = BuildConfig.DEBUG
        Shell.setDefaultBuilder(
            Shell.Builder.create()
                .setTimeout(10)
        )
        if (!Python.isStarted()) {
            Python.start(AndroidPlatform(this))
        }
    }
}
