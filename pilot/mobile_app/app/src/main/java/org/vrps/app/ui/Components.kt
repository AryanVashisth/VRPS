package org.vrps.app.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.ArrowDropDown
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.MutableState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import org.vrps.app.R
import org.vrps.app.ml.Ranked
import kotlin.math.roundToInt

private val Green = Color(0xFF2E7D32)

@Composable
fun VrpsTheme(content: @Composable () -> Unit) {
    val scheme = if (isSystemInDarkTheme()) {
        darkColorScheme(primary = Color(0xFF81C784), secondary = Color(0xFFC5E1A5))
    } else {
        lightColorScheme(primary = Green, secondary = Color(0xFF558B2F), primaryContainer = Color(0xFFC8E6C9))
    }
    MaterialTheme(colorScheme = scheme, content = content)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ModuleScaffold(title: String, onBack: (() -> Unit)?, content: @Composable () -> Unit) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(title) },
                navigationIcon = {
                    if (onBack != null) IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.back))
                    }
                },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.primary,
                    titleContentColor = MaterialTheme.colorScheme.onPrimary,
                    navigationIconContentColor = MaterialTheme.colorScheme.onPrimary,
                ),
            )
        },
    ) { pad ->
        Column(
            Modifier
                .padding(pad)
                .fillMaxSize()
                .imePadding()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) { content() }
    }
}

/** Text state for one numeric field; survives rotation. */
@Composable
fun rememberField(initial: String = ""): MutableState<String> = rememberSaveable { mutableStateOf(initial) }

fun MutableState<String>.number(): Double? = value.trim().replace(',', '.').toDoubleOrNull()

@Composable
fun NumberField(@StringRes label: Int, state: MutableState<String>, showError: Boolean, modifier: Modifier = Modifier) {
    val bad = showError && state.number() == null
    OutlinedTextField(
        value = state.value,
        onValueChange = { state.value = it },
        label = { Text(stringResource(label)) },
        singleLine = true,
        isError = bad,
        supportingText = if (bad) ({ Text(stringResource(R.string.field_required)) }) else null,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
        modifier = modifier.fillMaxWidth(),
    )
}

/** Two number fields side by side. */
@Composable
fun NumberRow(
    @StringRes a: Int, sa: MutableState<String>,
    @StringRes b: Int, sb: MutableState<String>,
    showError: Boolean,
) {
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        NumberField(a, sa, showError, Modifier.weight(1f))
        NumberField(b, sb, showError, Modifier.weight(1f))
    }
}

@Composable
fun Dropdown(@StringRes label: Int, options: List<String>, state: MutableState<String>, display: (String) -> String = { it }) {
    var open by remember { mutableStateOf(false) }
    Box {
        OutlinedTextField(
            value = if (state.value.isEmpty()) "" else display(state.value),
            onValueChange = {},
            readOnly = true,
            label = { Text(stringResource(label)) },
            placeholder = { Text(stringResource(R.string.choose)) },
            trailingIcon = { Icon(Icons.Filled.ArrowDropDown, null) },
            modifier = Modifier.fillMaxWidth(),
        )
        // transparent layer on top so a tap anywhere opens the menu
        Box(
            Modifier
                .matchParentSize()
                .clickable { open = true },
        )
        DropdownMenu(expanded = open, onDismissRequest = { open = false }) {
            options.forEach { o ->
                DropdownMenuItem(text = { Text(display(o)) }, onClick = { state.value = o; open = false })
            }
        }
    }
}

@Composable
fun Hint(@StringRes text: Int) {
    Text(stringResource(text), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
}

@Composable
fun ActionButtons(busy: Boolean, onRun: () -> Unit, onClear: () -> Unit) {
    val focus = LocalFocusManager.current
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
        Button(onClick = { focus.clearFocus(); onRun() }, enabled = !busy, modifier = Modifier.weight(1f)) {
            Text(stringResource(if (busy) R.string.working else R.string.get_result))
        }
        OutlinedButton(onClick = onClear, enabled = !busy) { Text(stringResource(R.string.clear)) }
    }
    if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
}

@Composable
fun ResultCard(content: @Composable () -> Unit) {
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.result), style = MaterialTheme.typography.labelLarge)
            content()
        }
    }
}

@Composable
fun BigAnswer(text: String) {
    Text(text, style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
}

/** Best class large, then the next few as bars. [match]: the score only compares the choices, it is not a chance of being right. */
@Composable
fun RankedResult(ranked: List<Ranked>, show: Int = 3, match: Boolean = false, display: @Composable (String) -> String = { it }) {
    val best = ranked.first()
    BigAnswer(display(best.label))
    Text(stringResource(if (match) R.string.match else R.string.confidence, (best.prob * 100).roundToInt()))
    val rest = ranked.drop(1).take(show - 1).filter { it.prob >= 0.01f }
    if (rest.isNotEmpty()) {
        Spacer(Modifier.height(4.dp))
        Text(stringResource(R.string.other_possibilities), style = MaterialTheme.typography.labelMedium)
        rest.forEach { r ->
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(display(r.label), Modifier.width(140.dp))
                LinearProgressIndicator(progress = { r.prob }, modifier = Modifier.weight(1f))
                Text(" ${(r.prob * 100).roundToInt()}%")
            }
        }
    }
}

@Composable
fun InfoCard(@StringRes title: Int, body: String, warning: Boolean = false) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = if (warning) Color(0xFFFFF3E0) else MaterialTheme.colorScheme.surfaceVariant,
            contentColor = if (warning) Color(0xFF5D4037) else MaterialTheme.colorScheme.onSurfaceVariant,
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(12.dp)) {
            Text(stringResource(title), style = MaterialTheme.typography.labelLarge)
            Text(body, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun AccuracyNote(@StringRes body: Int) = InfoCard(R.string.how_accurate, stringResource(body))

@Composable
fun OutOfRangeNote(fields: List<String>) {
    if (fields.isNotEmpty()) {
        val names = fields.map { fieldLabel(it)?.let { id -> stringResource(id) } ?: it }
        Text(
            stringResource(R.string.out_of_range, names.joinToString()),
            color = Color(0xFFE65100), style = MaterialTheme.typography.bodyMedium,
        )
    }
}

@Composable
fun ErrorText(message: String?) {
    if (message != null) Text(message, color = MaterialTheme.colorScheme.error)
}

@Composable
fun Busy() = Box(Modifier.fillMaxWidth(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }

/** Screen label for a model feature name used in range warnings. */
@StringRes
fun fieldLabel(feature: String): Int? = when (feature) {
    "N" -> R.string.f_n
    "P" -> R.string.f_p
    "K" -> R.string.f_k
    "ph", "pH" -> R.string.f_ph
    "Temperature" -> R.string.f_temp
    "Humidity" -> R.string.f_humidity
    "Rainfall" -> R.string.f_rain
    "Moisture" -> R.string.f_moisture
    "Nitrogen" -> R.string.f_nitrogen
    "Potassium" -> R.string.f_potassium
    "Phosphorous" -> R.string.f_phosphorous
    "Crop_Year" -> R.string.f_year
    "Area" -> R.string.f_area
    "Annual_Rainfall" -> R.string.f_annual_rain
    else -> null
}
