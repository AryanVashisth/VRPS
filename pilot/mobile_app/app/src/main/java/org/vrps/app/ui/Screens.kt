package org.vrps.app.ui

import androidx.annotation.StringRes
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.Card
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.roundToInt
import org.vrps.app.R
import org.vrps.app.ml.ClassResult
import org.vrps.app.ml.DoseCalculator
import org.vrps.app.ml.DoseResult
import org.vrps.app.ml.InputError
import org.vrps.app.ml.MoistureResult
import org.vrps.app.ml.Vrps
import org.vrps.app.ml.YieldResult

enum class Screen(@StringRes val title: Int, @StringRes val desc: Int, val badge: String) {
    SoilFertility(R.string.m1_title, R.string.m1_desc, "1"),
    SoilMoisture(R.string.m2_title, R.string.m2_desc, "2"),
    CropRecommendation(R.string.m3_title, R.string.m3_desc, "3"),
    Fertilizer(R.string.m4_title, R.string.m4_desc, "4"),
    CropYield(R.string.m5_title, R.string.m5_desc, "5"),
    Disease(R.string.m6_title, R.string.m6_desc, "6"),
}

/** Runs model work off the main thread; keeps busy / error state for the screen. */
class Runner(private val scope: CoroutineScope, private val errorText: (String) -> String) {
    var busy by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)

    fun <T> run(work: () -> T, done: (T) -> Unit) {
        error = null
        busy = true
        scope.launch {
            try {
                done(withContext(Dispatchers.Default) { work() })
            } catch (e: InputError) {
                error = e.problems.joinToString("\n")
            } catch (e: Exception) {
                error = errorText(e.message ?: e.javaClass.simpleName)
            } finally {
                busy = false
            }
        }
    }
}

@Composable
fun rememberRunner(): Runner {
    val scope = rememberCoroutineScope()
    val ctx = LocalContext.current
    return remember { Runner(scope) { ctx.getString(R.string.error_generic, it) } }
}

// ------------------------------------------------------------------ label text
@Composable
fun fertilityText(label: String) = stringResource(
    when (label) {
        "Less Fertile" -> R.string.fert_less
        "Fertile" -> R.string.fert_fertile
        else -> R.string.fert_high
    },
)

@StringRes
fun fertilityAdvice(label: String) = when (label) {
    "Less Fertile" -> R.string.adv_fert_less
    "Fertile" -> R.string.adv_fert_fertile
    else -> R.string.adv_fert_high
}

fun titleCase(s: String) = s.replaceFirstChar { it.uppercase() }

/** Module 3 label -> crop name in the app language (always shows the Hindi name too). */
@Composable
fun cropText(label: String): String {
    val res = when (label) {
        "barnyard_millet" -> R.string.crop_barnyard
        "finger_millet" -> R.string.crop_finger
        "foxtail_millet" -> R.string.crop_foxtail
        "kodo_millet" -> R.string.crop_kodo
        "little_millet" -> R.string.crop_little
        "pearl_millet" -> R.string.crop_pearl
        "proso_millet" -> R.string.crop_proso
        else -> null
    }
    return if (res != null) stringResource(res) else titleCase(label.replace('_', ' '))
}

// ------------------------------------------------------------------ home
@Composable
fun HomeScreen(onOpen: (Screen) -> Unit, onSelfTest: () -> Unit) {
    ModuleScaffold(stringResource(R.string.app_name), onBack = null) {
        Text(stringResource(R.string.home_subtitle), style = MaterialTheme.typography.titleMedium)
        InfoCard(R.string.pilot_title, stringResource(R.string.pilot_banner), warning = true)
        Screen.entries.forEach { s ->
            Card(Modifier.fillMaxWidth().clickable { onOpen(s) }) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    Box(
                        Modifier.size(40.dp).background(MaterialTheme.colorScheme.primary, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) { Text(s.badge, color = MaterialTheme.colorScheme.onPrimary, fontWeight = FontWeight.Bold) }
                    Column(Modifier.padding(start = 16.dp)) {
                        Text(stringResource(s.title), style = MaterialTheme.typography.titleMedium)
                        Text(stringResource(s.desc), style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
        }
        TextButton(onClick = onSelfTest) { Text(stringResource(R.string.self_test)) }
    }
}

// ------------------------------------------------------------------ module 1
@Composable
fun SoilFertilityScreen(vrps: Vrps, onBack: () -> Unit) {
    val n = rememberField(); val p = rememberField(); val k = rememberField(); val ph = rememberField()
    val unit = rememberField("kg/ha")
    val cardUnit = stringResource(R.string.npk_unit_card)
    val sensorUnit = stringResource(R.string.npk_unit_sensor)
    var showErr by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<ClassResult?>(null) }
    val runner = rememberRunner()
    ModuleScaffold(stringResource(R.string.m1_title), onBack) {
        Hint(R.string.m1_hint)
        Dropdown(R.string.npk_unit, vrps.soilFertility.units, unit) { if (it == "mg/kg") sensorUnit else cardUnit }
        NumberRow(R.string.f_n, n, R.string.f_p, p, showErr)
        NumberRow(R.string.f_k, k, R.string.f_ph, ph, showErr)
        ActionButtons(runner.busy, onRun = {
            showErr = true
            val v = listOf(n, p, k, ph).map { it.number() }
            if (v.all { it != null }) runner.run({ vrps.soilFertility.predict(v[0]!!, v[1]!!, v[2]!!, v[3]!!, unit.value) }) { result = it }
        }, onClear = { listOf(n, p, k, ph).forEach { it.value = "" }; result = null; showErr = false })
        ErrorText(runner.error)
        result?.let { r ->
            ResultCard {
                RankedResult(r.ranked) { fertilityText(it) }
                OutOfRangeNote(r.outOfRange)
            }
            InfoCard(R.string.advice, stringResource(fertilityAdvice(r.best.label)))
        }
        AccuracyNote(R.string.m1_acc)
    }
}

// ------------------------------------------------------------------ module 2
@Composable
fun SoilMoistureScreen(vrps: Vrps, onBack: () -> Unit) {
    val now = rememberField(); val m15 = rememberField(); val h1 = rememberField()
    val h4 = rememberField(); val h24 = rememberField()
    val fields = listOf(now, m15, h1, h4, h24)
    var showErr by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<MoistureResult?>(null) }
    val runner = rememberRunner()
    ModuleScaffold(stringResource(R.string.m2_title), onBack) {
        Hint(R.string.m2_hint)
        NumberRow(R.string.f_now, now, R.string.f_15m, m15, showErr)
        NumberRow(R.string.f_1h, h1, R.string.f_4h, h4, showErr)
        NumberField(R.string.f_24h, h24, showErr)
        ActionButtons(runner.busy, onRun = {
            showErr = true
            val v = fields.map { it.number() }
            if (v.all { it != null }) {
                val f = v.map { it!! / 100.0 }  // farmer types percent, model wants a 0-1 fraction
                runner.run({ vrps.soilMoisture.predictFromReadings(f[0], f[1], f[2], f[3], f[4]) }) { result = it }
            }
        }, onClear = { fields.forEach { it.value = "" }; result = null; showErr = false })
        ErrorText(runner.error)
        result?.let { r ->
            ResultCard {
                BigAnswer(stringResource(R.string.m2_expected, r.recommended * 100))
                Text(stringResource(R.string.m2_model, r.modelPrediction * 100))
                Text(stringResource(R.string.m2_same, r.persistence * 100))
                if (!r.usesModel) Text(stringResource(R.string.m2_policy), style = MaterialTheme.typography.bodySmall)
            }
            if (r.warnings.isNotEmpty()) InfoCard(R.string.m2_warnings, r.warnings.joinToString("\n"), warning = true)
        }
        AccuracyNote(R.string.m2_acc)
    }
}

// ------------------------------------------------------------------ module 3
@Composable
fun CropRecommendationScreen(vrps: Vrps, onBack: () -> Unit) {
    val n = rememberField(); val p = rememberField(); val k = rememberField(); val ph = rememberField()
    val t = rememberField(); val hum = rememberField(); val rain = rememberField()
    val fields = listOf(n, p, k, ph, t, hum, rain)
    var showErr by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<ClassResult?>(null) }
    val runner = rememberRunner()
    ModuleScaffold(stringResource(R.string.m3_title), onBack) {
        Hint(R.string.m3_hint)
        NumberRow(R.string.f_n, n, R.string.f_p, p, showErr)
        NumberRow(R.string.f_k, k, R.string.f_ph, ph, showErr)
        NumberRow(R.string.f_temp, t, R.string.f_humidity, hum, showErr)
        NumberField(R.string.f_rain, rain, showErr)
        ActionButtons(runner.busy, onRun = {
            showErr = true
            val v = fields.map { it.number() }
            if (v.all { it != null }) runner.run({
                vrps.cropRecommendation.predict(v[0]!!, v[1]!!, v[2]!!, v[3]!!, v[4]!!, v[5]!!, v[6]!!)
            }) { result = it }
        }, onClear = { fields.forEach { it.value = "" }; result = null; showErr = false })
        ErrorText(runner.error)
        result?.let { r ->
            ResultCard {
                Text(stringResource(R.string.m3_best), style = MaterialTheme.typography.labelMedium)
                RankedResult(r.ranked, match = true) { cropText(it) }
                OutOfRangeNote(r.outOfRange)
            }
        }
        AccuracyNote(R.string.m3_acc)
    }
}

// ------------------------------------------------------------------ module 4
@Composable
fun FertilizerScreen(vrps: Vrps, onBack: () -> Unit) {
    val model = vrps.fertilizer
    val t = rememberField(); val hum = rememberField(); val moist = rememberField()
    val nit = rememberField(); val pot = rememberField(); val pho = rememberField()
    val soil = rememberField(); val crop = rememberField()
    val unit = rememberField("kg/ha")
    val unitNames = mapOf(
        "need" to stringResource(R.string.npk_unit_need),
        "kg/ha" to stringResource(R.string.npk_unit_card),
        "mg/kg" to stringResource(R.string.npk_unit_sensor),
    )
    val nums = listOf(t, hum, moist, nit, pot, pho)
    var showErr by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<ClassResult?>(null) }
    val runner = rememberRunner()
    ModuleScaffold(stringResource(R.string.m4_title), onBack) {
        Dropdown(R.string.f_crop_type, model.cropTypes, crop)
        Dropdown(R.string.f_soil_type, model.soilTypes, soil)
        NumberRow(R.string.f_temp, t, R.string.f_humidity, hum, showErr)
        NumberField(R.string.f_moisture, moist, showErr)
        Dropdown(R.string.npk_unit, model.units, unit) { unitNames.getValue(it) }
        NumberRow(R.string.f_nitrogen, nit, R.string.f_phosphorous, pho, showErr)
        NumberField(R.string.f_potassium, pot, showErr)
        ActionButtons(runner.busy, onRun = {
            showErr = true
            val v = nums.map { it.number() }
            if (v.all { it != null } && soil.value.isNotEmpty() && crop.value.isNotEmpty()) {
                val names = listOf("Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous")
                val m = names.zip(v.map { it!! }).toMap()
                runner.run({ model.predict(m, soil.value, crop.value, unit.value) }) { result = it }
            }
        }, onClear = { (nums + soil + crop).forEach { it.value = "" }; result = null; showErr = false })
        ErrorText(runner.error)
        result?.let { r ->
            ResultCard {
                RankedResult(r.ranked, match = true)
                OutOfRangeNote(r.outOfRange)
            }
            DoseCard(vrps.dose, r.best.label, crop.value, r.soilLevels)
        }
        AccuracyNote(R.string.m4_acc)
    }
}

/** Module 4: field size in; kg to buy, when to apply it and rough cost out (rules in dose_table.json). */
@Composable
fun DoseCard(calc: DoseCalculator, fertilizer: String, crop: String, soilLevels: Map<String, String>?) {
    val area = rememberField()
    val unit = rememberField("acre")
    val acreLabel = stringResource(R.string.unit_acre)
    val bighaLabel = stringResource(R.string.unit_bigha)
    Card(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.dose_title), style = MaterialTheme.typography.labelLarge)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                NumberField(R.string.dose_field_size, area, showError = false, modifier = Modifier.weight(1f))
                Box(Modifier.weight(1f)) {
                    Dropdown(R.string.dose_unit, calc.units, unit) { if (it == "bigha") bighaLabel else acreLabel }
                }
            }
            val a = area.number()
            if (a == null || a <= 0 || crop.isEmpty()) {
                Text(stringResource(R.string.dose_hint), style = MaterialTheme.typography.bodySmall)
            } else {
                runCatching { calc.calculate(fertilizer, crop, a, unit.value, soilLevels) }
                    .onSuccess { DoseLines(it, area.value.trim()) }
                    .onFailure { ErrorText(it.message) }
            }
        }
    }
}

@Composable
private fun DoseLines(d: DoseResult, areaText: String) {
    val hi = stringResource(R.string.dose_lang) == "hi"
    val rupees = NumberFormat.getNumberInstance(Locale("en", "IN"))
    val unitName = stringResource(
        when {
            d.unit == "bigha" -> R.string.unit_bigha
            d.area == 1.0 -> R.string.unit_acre
            else -> R.string.unit_acres
        }
    )
    Text(
        stringResource(R.string.dose_per_acre, d.fertilizer, d.kgPerAcre),
        style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.Bold,
    )
    Text(stringResource(R.string.dose_total, areaText, unitName, d.totalKg), style = MaterialTheme.typography.titleMedium)
    val bags = if (d.fullBags > 0) {
        stringResource(R.string.dose_bags, d.fullBags, d.bagKg) +
            (if (d.extraKg > 0) stringResource(R.string.dose_bags_extra, d.extraKg) else "")
    } else {
        stringResource(R.string.dose_less_bag, d.bagKg)
    }
    Text(bags, style = MaterialTheme.typography.bodySmall)

    Text(stringResource(R.string.dose_when), style = MaterialTheme.typography.labelLarge)
    Text(if (hi) d.timingHi else d.timingEn)
    if (d.splits.size > 1) d.splits.forEach { s ->
        Text("• " + stringResource(R.string.dose_split_line, if (hi) s.whenHi else s.whenEn, s.kg))
    }

    val cropNote = if (hi) d.cropNoteHi else d.cropNoteEn
    if (cropNote.isNotEmpty()) Text(cropNote, style = MaterialTheme.typography.bodySmall)

    // What the product does not cover: Urea for nitrogen, MOP for potash
    d.topUps.forEach { u ->
        val nutrient = stringResource(if (u.nutrient == "N") R.string.f_nitrogen else R.string.f_potassium)
        val lines = listOf(
            stringResource(R.string.dose_top_up, if (hi) u.nameHi else u.nameEn, u.totalKg, u.kgPerAcre, rupees.format(u.costInr), d.fertilizer, nutrient),
        ) + u.splits.map { "• " + stringResource(R.string.dose_split_line, if (hi) it.whenHi else it.whenEn, it.kg) }
        InfoCard(R.string.dose_also, lines.joinToString("\n"), warning = true)
    }
    if (d.pGap) InfoCard(R.string.advice, stringResource(R.string.dose_p_gap, d.fertilizer), warning = true)

    Text(stringResource(R.string.dose_cost, rupees.format(d.totalCostInr)), style = MaterialTheme.typography.labelLarge)
    Text(
        stringResource(R.string.dose_ref_price, rupees.format(d.pricePerBag), d.bagKg) + " " +
            (if (hi) d.priceNoteHi else d.priceNoteEn),
        style = MaterialTheme.typography.bodySmall,
    )
    val basis = stringResource(
        R.string.dose_basis, d.crop, d.need.n.roundToInt(), d.need.p2o5.roundToInt(), d.need.k2o.roundToInt(), d.fertilizer, d.grade,
        if (d.doseBy == "N") "N" else "P₂O₅",
    )
    val unitNote = if (hi) d.unitNoteHi else d.unitNoteEn
    val soilNote = stringResource(if (d.soilAdjusted) R.string.dose_soil_yes else R.string.dose_soil_no)
    Text(listOf(soilNote, basis, unitNote).filter { it.isNotEmpty() }.joinToString(" "), style = MaterialTheme.typography.bodySmall)
}

// ------------------------------------------------------------------ module 5
@Composable
fun CropYieldScreen(vrps: Vrps, onBack: () -> Unit) {
    val model = vrps.cropYield
    val crop = rememberField("Bajra"); val season = rememberField("Kharif"); val state = rememberField()
    val year = rememberField("2024"); val area = rememberField(); val rain = rememberField()
    val nums = listOf(year, area, rain)
    var showErr by remember { mutableStateOf(false) }
    var result by remember { mutableStateOf<YieldResult?>(null) }
    val runner = rememberRunner()
    ModuleScaffold(stringResource(R.string.m5_title), onBack) {
        Dropdown(R.string.f_crop, model.crops, crop)
        Dropdown(R.string.f_season, model.seasons, season)
        Dropdown(R.string.f_state, model.states, state)
        NumberRow(R.string.f_year, year, R.string.f_area, area, showErr)
        NumberField(R.string.f_annual_rain, rain, showErr)
        ActionButtons(runner.busy, onRun = {
            showErr = true
            val v = nums.map { it.number() }
            if (v.all { it != null } && state.value.isNotEmpty()) runner.run({
                model.predict(v[0]!!, v[1]!!, v[2]!!, crop.value, season.value, state.value)
            }) { result = it }
        }, onClear = { (nums + state).forEach { it.value = "" }; result = null; showErr = false })
        ErrorText(runner.error)
        result?.let { r ->
            ResultCard {
                BigAnswer(stringResource(R.string.m5_expected, r.yieldPerHa))
                Text(stringResource(R.string.m5_unit), style = MaterialTheme.typography.bodySmall)
                if (!r.knownCrop) Text(stringResource(R.string.m5_unknown))
                OutOfRangeNote(r.outOfRange)
            }
        }
        InfoCard(R.string.how_accurate, stringResource(R.string.m5_acc), warning = true)
    }
}

