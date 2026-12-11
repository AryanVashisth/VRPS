package org.vrps.modeltest

import android.app.Activity
import android.graphics.Typeface
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.widget.ScrollView
import android.widget.TextView

/** Runs every model test on start and shows the log. Results also go to logcat, tag VRPS_TEST. */
class MainActivity : Activity() {

    private lateinit var text: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        text = TextView(this).apply {
            typeface = Typeface.MONOSPACE
            textSize = 12f
            setPadding(24, 48, 24, 24)
        }
        val scroll = ScrollView(this).apply { addView(text) }
        setContentView(scroll)

        Thread {
            log("VRPS model test on ${Build.MANUFACTURER} ${Build.MODEL}, Android ${Build.VERSION.RELEASE}, ${Build.SUPPORTED_ABIS.first()}")
            val (ok, total) = try {
                ModelTests(this) { log(it) }.runAll()
            } catch (e: Exception) {
                log("CRASH ${e.javaClass.simpleName}: ${e.message}")
                0 to 1
            }
            log("")
            log("SUMMARY: $ok/$total passed" + if (ok == total) "  ALL MODELS WORK ON THIS PHONE" else "")
            runOnUiThread { scroll.post { scroll.fullScroll(ScrollView.FOCUS_DOWN) } }
        }.start()
    }

    private fun log(line: String) {
        Log.i("VRPS_TEST", line)
        runOnUiThread { text.append(line + "\n") }
    }
}
