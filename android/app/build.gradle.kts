import java.util.Properties

plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.compose.compiler)
}

val keystorePropsFile = rootProject.file(
    providers.environmentVariable("AGYPHONE_SIGNING_PROPERTIES").orElse("keystore.properties").get()
)
val keystoreProps = Properties().apply {
    if (keystorePropsFile.exists()) {
        keystorePropsFile.inputStream().use { load(it) }
    }
}

val hasReleaseKeystore = keystorePropsFile.exists() &&
    listOf("storeFile", "storePassword", "keyAlias", "keyPassword").all {
        !keystoreProps.getProperty(it).isNullOrBlank()
    }

android {
    namespace = "com.agyphone.app"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.agyphone.app"
        minSdk = 26
        targetSdk = 35
        versionCode = 28
        versionName = "2.4.7"
    }

    signingConfigs {
        if (hasReleaseKeystore) {
            create("release") {
                storeFile = keystorePropsFile.parentFile.resolve(keystoreProps.getProperty("storeFile"))
                storePassword = keystoreProps.getProperty("storePassword")
                keyAlias = keystoreProps.getProperty("keyAlias")
                keyPassword = keystoreProps.getProperty("keyPassword")
            }
        }
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            signingConfig = if (hasReleaseKeystore) {
                signingConfigs.getByName("release")
            } else {
                null
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
    }
}

dependencies {
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.activity.compose)

    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.ui)
    implementation(libs.androidx.ui.graphics)
    implementation(libs.androidx.ui.tooling.preview)
    implementation(libs.androidx.material3)
    implementation(libs.androidx.material.icons.extended)

    implementation(libs.okhttp)
    implementation(libs.zxing.embedded)

    debugImplementation(libs.androidx.ui.tooling)
}

gradle.taskGraph.whenReady {
    val requestsReleaseArtifact = allTasks.any {
        it.project == project && it.name in setOf("packageRelease", "assembleRelease", "bundleRelease")
    }
    val allowUnsigned = providers.gradleProperty("agyphone.allowUnsignedRelease")
        .map { it.equals("true", ignoreCase = true) }
        .orElse(false)
        .get()
    if (requestsReleaseArtifact && !hasReleaseKeystore && !allowUnsigned) {
        throw GradleException(
            "Release signing config missing or incomplete (${keystorePropsFile.path}). " +
                "Provide keystore.properties (or set AGYPHONE_SIGNING_PROPERTIES) " +
                "or pass -Pagyphone.allowUnsignedRelease=true for an unsigned build."
        )
    }
}
