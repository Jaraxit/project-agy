# Preserve line numbers and source file names for readable crash stack traces
-keepattributes SourceFile,LineNumberTable
-renamesourcefileattribute SourceFile

# OkHttp 4.x optional platform dependencies
-dontwarn okhttp3.**
-dontwarn okio.**
-dontwarn org.conscrypt.**
-dontwarn org.bouncycastle.**
-dontwarn org.openjsse.**
-dontwarn javax.annotation.**

# ZXing Android Embedded (QR scanner uses reflection for camera/layout helpers)
-keep class com.journeyapps.barcodescanner.** { *; }
-keep class com.google.zxing.** { *; }
-dontwarn com.google.zxing.**

# Kotlin Coroutines (debug probe helper is absent in release builds)
-dontwarn kotlinx.coroutines.debug.**

# Keep Android entry points (also kept by AGP-generated aapt_rules.txt)
-keep public class com.agyphone.app.AgyPhoneApp
-keep public class com.agyphone.app.MainActivity
-keep public class com.agyphone.app.ui.IncomingCallActivity
-keep public class com.agyphone.app.service.BridgeConnectionService
-keep public class com.agyphone.app.service.NotificationActionReceiver
-keep public class com.agyphone.app.service.BootCompletedReceiver
-keep public class com.agyphone.app.service.PendingPollReceiver
