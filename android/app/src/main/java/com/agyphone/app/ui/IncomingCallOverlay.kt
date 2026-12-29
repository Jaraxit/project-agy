package com.agyphone.app.ui

import android.animation.AnimatorSet
import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.app.KeyguardManager
import android.content.Context
import android.graphics.Color
import android.graphics.PixelFormat
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.util.Log
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import com.agyphone.app.R
import com.agyphone.app.data.ActorId
import com.agyphone.app.data.PrefsStore

/**
 * Full-screen incoming call overlay drawn via TYPE_APPLICATION_OVERLAY when
 * SYSTEM_ALERT_WINDOW is granted and the device is unlocked.
 *
 * On Android 14–16, OS Background Activity Launch (BAL) restrictions and
 * full-screen intent policy block launching IncomingCallActivity over an
 * unlocked screen; this lightweight framework-View overlay renders the real
 * full-screen call prompt immediately with zero Compose/Lifecycle risk inside
 * the foreground Service.
 */
class IncomingCallOverlay(private val context: Context) {
    companion object {
        private const val TAG = "IncomingCallOverlay"
    }

    private val mainHandler = Handler(Looper.getMainLooper())
    private val windowManager = context.getSystemService(WindowManager::class.java)
    private var rootView: View? = null
    private var pulseAnim: AnimatorSet? = null

    fun canShow(): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M && !Settings.canDrawOverlays(context)) {
            return false
        }
        return true
    }

    fun show(
        callId: String,
        actor: ActorId,
        chainLabel: String,
        reason: String,
        onAccept: () -> Unit,
        onDecline: () -> Unit
    ) {
        if (!canShow()) return
        mainHandler.post {
            dismissNow()
            // When locked / screen off, IncomingCallActivity via setFullScreenIntent owns the lock screen.
            val km = context.getSystemService(KeyguardManager::class.java)
            val pm = context.getSystemService(PowerManager::class.java)
            if (km?.isKeyguardLocked == true || pm?.isInteractive == false) {
                return@post
            }

            try {
                val prefs = PrefsStore(context).load()
                val isEn = prefs.appLanguage.startsWith("en", ignoreCase = true)
                val isStorm = prefs.isStormTheme
                val brandAccent = if (isStorm) Color.parseColor("#7A14FF") else Color.parseColor("#E61C1D")
                val bgTop = Color.argb(
                    255,
                    (Color.red(brandAccent) * 0.24f).toInt(),
                    (Color.green(brandAccent) * 0.24f).toInt(),
                    (Color.blue(brandAccent) * 0.24f).toInt()
                )
                val bgBottom = Color.parseColor("#050408")
                val green = Color.parseColor("#22C55E")
                val red = Color.parseColor("#E61C1D")
                val titleText = chainLabel.ifBlank { actor.displayName }
                val badgeText = if (isEn) "INCOMING · $titleText" else "ВХОДЯЩИЙ · $titleText"
                val subText = if (isEn) "Project AGY voice call" else "Голосовой звонок Project AGY"
                val acceptLabel = if (isEn) "Accept" else "Принять"
                val declineLabel = if (isEn) "Decline" else "Отклонить"
                val cardReason = reason.ifBlank { if (isEn) "Incoming AI call" else "Входящий звонок от агента" }

                val root = FrameLayout(context).apply {
                    background = GradientDrawable(
                        GradientDrawable.Orientation.TOP_BOTTOM,
                        intArrayOf(bgTop, Color.parseColor("#0B0A10"), bgBottom)
                    )
                    isClickable = true
                    isFocusable = true
                }

                val column = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER_HORIZONTAL
                    setPadding(dp(28), dp(72), dp(28), dp(64))
                }

                // Top section
                val topGroup = LinearLayout(context).apply {
                    orientation = LinearLayout.VERTICAL
                    gravity = Gravity.CENTER_HORIZONTAL
                }

                val badge = TextView(context).apply {
                    text = badgeText.uppercase()
                    setTextColor(brandAccent)
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f)
                    typeface = Typeface.DEFAULT_BOLD
                    letterSpacing = 0.08f
                    setPadding(dp(16), dp(7), dp(16), dp(7))
                    background = GradientDrawable().apply {
                        cornerRadius = dp(999).toFloat()
                        setColor(Color.argb(46, Color.red(brandAccent), Color.green(brandAccent), Color.blue(brandAccent)))
                        setStroke(dp(1), Color.argb(170, Color.red(brandAccent), Color.green(brandAccent), Color.blue(brandAccent)))
                    }
                }
                topGroup.addView(badge)

                topGroup.addView(space(36))

                // Pulsing avatar ring
                val avatarWrap = FrameLayout(context).apply {
                    layoutParams = LinearLayout.LayoutParams(dp(164), dp(164)).apply {
                        gravity = Gravity.CENTER_HORIZONTAL
                    }
                }
                val halo = View(context).apply {
                    layoutParams = FrameLayout.LayoutParams(dp(136), dp(136), Gravity.CENTER)
                    background = GradientDrawable().apply {
                        shape = GradientDrawable.OVAL
                        setColor(Color.argb(120, Color.red(brandAccent), Color.green(brandAccent), Color.blue(brandAccent)))
                    }
                }
                val circle = FrameLayout(context).apply {
                    layoutParams = FrameLayout.LayoutParams(dp(112), dp(112), Gravity.CENTER)
                    background = GradientDrawable(
                        GradientDrawable.Orientation.TL_BR,
                        intArrayOf(brandAccent, green)
                    ).apply { shape = GradientDrawable.OVAL }
                }
                val iconView = ImageView(context).apply {
                    setImageResource(R.drawable.ic_phone_notif)
                    setColorFilter(Color.WHITE)
                    layoutParams = FrameLayout.LayoutParams(dp(50), dp(50), Gravity.CENTER)
                }
                circle.addView(iconView)
                avatarWrap.addView(halo)
                avatarWrap.addView(circle)
                topGroup.addView(avatarWrap)

                topGroup.addView(space(28))

                val nameTv = TextView(context).apply {
                    text = titleText
                    setTextColor(Color.WHITE)
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 30f)
                    typeface = Typeface.DEFAULT_BOLD
                    gravity = Gravity.CENTER
                }
                topGroup.addView(nameTv)

                topGroup.addView(space(6))

                val subTv = TextView(context).apply {
                    text = subText
                    setTextColor(Color.parseColor("#A5A0AC"))
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
                    gravity = Gravity.CENTER
                }
                topGroup.addView(subTv)

                topGroup.addView(space(26))

                val reasonCard = TextView(context).apply {
                    text = cardReason
                    setTextColor(Color.parseColor("#F5F3F7"))
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
                    gravity = Gravity.CENTER
                    setPadding(dp(20), dp(16), dp(20), dp(16))
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    )
                    background = GradientDrawable().apply {
                        cornerRadius = dp(18).toFloat()
                        setColor(Color.parseColor("#181620"))
                        setStroke(dp(1), Color.argb(95, Color.red(brandAccent), Color.green(brandAccent), Color.blue(brandAccent)))
                    }
                }
                topGroup.addView(reasonCard)

                column.addView(
                    topGroup,
                    LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        0,
                        1f
                    )
                )

                // Bottom action row
                val actionsRow = LinearLayout(context).apply {
                    orientation = LinearLayout.HORIZONTAL
                    gravity = Gravity.CENTER
                    layoutParams = LinearLayout.LayoutParams(
                        LinearLayout.LayoutParams.MATCH_PARENT,
                        LinearLayout.LayoutParams.WRAP_CONTENT
                    ).apply { setMargins(dp(16), dp(12), dp(16), dp(8)) }
                }

                actionsRow.addView(
                    buildCallButton(
                        label = declineLabel,
                        bgColor = red,
                        labelColor = Color.parseColor("#B5B0BC"),
                        boldLabel = false,
                        iconRotation = 135f
                    ) {
                        dismiss()
                        onDecline()
                    }
                )
                actionsRow.addView(View(context).apply {
                    layoutParams = LinearLayout.LayoutParams(0, 1, 1f)
                })
                actionsRow.addView(
                    buildCallButton(
                        label = acceptLabel,
                        bgColor = green,
                        labelColor = green,
                        boldLabel = true,
                        iconRotation = 0f
                    ) {
                        dismiss()
                        onAccept()
                    }
                )

                column.addView(actionsRow)
                root.addView(
                    column,
                    FrameLayout.LayoutParams(
                        FrameLayout.LayoutParams.MATCH_PARENT,
                        FrameLayout.LayoutParams.MATCH_PARENT
                    )
                )

                val params = WindowManager.LayoutParams(
                    WindowManager.LayoutParams.MATCH_PARENT,
                    WindowManager.LayoutParams.MATCH_PARENT,
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN or
                        WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON,
                    PixelFormat.TRANSLUCENT
                ).apply {
                    gravity = Gravity.CENTER
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                        layoutInDisplayCutoutMode =
                            WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES
                    }
                }

                windowManager?.addView(root, params)
                rootView = root

                val sx = ObjectAnimator.ofFloat(halo, View.SCALE_X, 1f, 1.42f).apply {
                    duration = 1050
                    repeatCount = ValueAnimator.INFINITE
                    repeatMode = ValueAnimator.RESTART
                }
                val sy = ObjectAnimator.ofFloat(halo, View.SCALE_Y, 1f, 1.42f).apply {
                    duration = 1050
                    repeatCount = ValueAnimator.INFINITE
                    repeatMode = ValueAnimator.RESTART
                }
                val al = ObjectAnimator.ofFloat(halo, View.ALPHA, 0.55f, 0f).apply {
                    duration = 1050
                    repeatCount = ValueAnimator.INFINITE
                    repeatMode = ValueAnimator.RESTART
                }
                pulseAnim = AnimatorSet().apply {
                    playTogether(sx, sy, al)
                    start()
                }
            } catch (e: Exception) {
                Log.w(TAG, "Failed to display incoming call overlay", e)
                dismissNow()
            }
        }
    }

    fun dismiss() {
        mainHandler.post { dismissNow() }
    }

    private fun dismissNow() {
        try {
            pulseAnim?.cancel()
        } catch (e: Exception) {
            Log.w(TAG, "Failed to cancel overlay pulse animation", e)
        }
        pulseAnim = null
        val v = rootView
        rootView = null
        if (v != null) {
            try {
                windowManager?.removeView(v)
            } catch (e: Exception) {
                Log.w(TAG, "Failed to remove incoming call overlay view", e)
            }
        }
    }

    private fun buildCallButton(
        label: String,
        bgColor: Int,
        labelColor: Int,
        boldLabel: Boolean,
        iconRotation: Float,
        onClick: () -> Unit
    ): LinearLayout {
        return LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_HORIZONTAL
            val circle = FrameLayout(context).apply {
                layoutParams = LinearLayout.LayoutParams(dp(74), dp(74))
                background = GradientDrawable().apply {
                    shape = GradientDrawable.OVAL
                    setColor(bgColor)
                }
                elevation = dp(8).toFloat()
                isClickable = true
                isFocusable = true
                setOnClickListener { onClick() }
                val iv = ImageView(context).apply {
                    setImageResource(R.drawable.ic_phone_notif)
                    setColorFilter(Color.WHITE)
                    rotation = iconRotation
                    layoutParams = FrameLayout.LayoutParams(dp(34), dp(34), Gravity.CENTER)
                }
                addView(iv)
            }
            addView(circle)
            addView(space(10))
            addView(TextView(context).apply {
                text = label
                setTextColor(labelColor)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, 14f)
                if (boldLabel) typeface = Typeface.DEFAULT_BOLD
            })
        }
    }

    private fun space(heightDp: Int): View = View(context).apply {
        layoutParams = LinearLayout.LayoutParams(1, dp(heightDp))
    }

    private fun dp(value: Int): Int =
        TypedValue.applyDimension(
            TypedValue.COMPLEX_UNIT_DIP,
            value.toFloat(),
            context.resources.displayMetrics
        ).toInt()
}
