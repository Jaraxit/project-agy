package com.agyphone.app.data

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager

enum class AppIconOption(
    val id: String,
    val label: String,
    val aliasClassName: String
) {
    DEFAULT(
        id = "default",
        label = "Обычная",
        aliasClassName = "com.agyphone.app.MainActivityDefault"
    ),
    FANCY(
        id = "fancy",
        label = "Fancy",
        aliasClassName = "com.agyphone.app.MainActivityFancy"
    ),
    STORM(
        id = "storm",
        label = "AGYstorm",
        aliasClassName = "com.agyphone.app.MainActivityStorm"
    )
}

object AppIconManager {
    fun getCurrentIcon(context: Context): AppIconOption {
        val pm = context.packageManager
        val stormState = pm.getComponentEnabledSetting(
            ComponentName(context.packageName, AppIconOption.STORM.aliasClassName)
        )
        if (stormState == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) {
            return AppIconOption.STORM
        }
        val fancyState = pm.getComponentEnabledSetting(
            ComponentName(context.packageName, AppIconOption.FANCY.aliasClassName)
        )
        return if (fancyState == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) {
            AppIconOption.FANCY
        } else {
            AppIconOption.DEFAULT
        }
    }

    fun setIcon(context: Context, target: AppIconOption) {
        val pm = context.packageManager
        val enableName = ComponentName(context.packageName, target.aliasClassName)
        // Enable the target alias FIRST so Android never briefly sees 0 launcher activities
        pm.setComponentEnabledSetting(
            enableName,
            PackageManager.COMPONENT_ENABLED_STATE_ENABLED,
            PackageManager.DONT_KILL_APP
        )
        AppIconOption.entries.forEach { opt ->
            if (opt != target) {
                pm.setComponentEnabledSetting(
                    ComponentName(context.packageName, opt.aliasClassName),
                    PackageManager.COMPONENT_ENABLED_STATE_DISABLED,
                    PackageManager.DONT_KILL_APP
                )
            }
        }
    }
}
