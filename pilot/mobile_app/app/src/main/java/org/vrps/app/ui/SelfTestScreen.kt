package org.vrps.app.ui

import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontFamily
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.vrps.app.R
import org.vrps.app.ml.SelfTest
import org.vrps.app.ml.Vrps

@Composable
fun SelfTestScreen(vrps: Vrps, onBack: () -> Unit, autoStart: Boolean = false) {
    val ctx = LocalContext.current
    val scope = rememberCoroutineScope()
    val lines = remember { mutableStateListOf<String>() }
    var running by remember { mutableStateOf(false) }
    val test = remember { SelfTest(ctx, vrps) { line -> scope.launch { lines += line } } }

    fun start() {
        if (running) return
        lines.clear()
        running = true
        scope.launch {
            try { withContext(Dispatchers.Default) { test.run() } }
            catch (e: Exception) { lines += "CRASH ${e.javaClass.simpleName}: ${e.message}" }
            finally { running = false }
        }
    }
    LaunchedEffect(Unit) { if (autoStart && test.available()) start() }

    ModuleScaffold(stringResource(R.string.self_test), onBack) {
        Text(stringResource(R.string.self_test_desc))
        if (!test.available()) {
            ErrorText(stringResource(R.string.self_test_missing))
        } else {
            Button(onClick = { start() }, enabled = !running) {
                Text(stringResource(if (running) R.string.working else R.string.self_test_run))
            }
        }
        lines.forEach { Text(it, fontFamily = FontFamily.Monospace, style = MaterialTheme.typography.bodySmall) }
    }
}
