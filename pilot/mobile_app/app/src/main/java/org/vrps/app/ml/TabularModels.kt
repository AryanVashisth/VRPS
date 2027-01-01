package org.vrps.app.ml

import ai.onnxruntime.OnnxTensor
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.sqrt

/**
 * Module 1. The model works in kg/ha (Soil Health Card unit); sensor values in mg/kg are converted
 * here, with the factors from schema.json (same as infer.py). Ranges are the training data's, in kg/ha.
 */
class SoilFertilityModel(private val store: ModelStore) {
    private val labels = store.labels("m1")
    val ranges = listOf(
        FeatureRange("N", 0.04, 1050.0), FeatureRange("P", 0.03, 125.0),
        FeatureRange("K", 1.27, 1056.0), FeatureRange("ph", 3.86, 10.05),
    )
    private val factors = store.schema("m1").getJSONObject("npk_units").getJSONObject("to_model")
    val units: List<String> = factors.keys().asSequence().toList()

    fun predict(nIn: Double, pIn: Double, kIn: Double, ph: Double, unit: String = "kg/ha"): ClassResult {
        if (nIn < 0 || pIn < 0 || kIn < 0) throw InputError(listOf("N, P, K cannot be negative"))
        if (nIn == 0.0 && pIn == 0.0 && kIn == 0.0) throw InputError(listOf("N, P, K are all 0"))
        val f = factors.getDouble(unit)
        val n = nIn * f
        val p = pIn * f
        val k = kIn * f
        val probs = store.runRow("m1", floatArrayOf(n.toFloat(), p.toFloat(), k.toFloat(), ph.toFloat()), outputIndex = 1)
        return ClassResult(store.rank(labels, probs), outOfRange(mapOf("N" to n, "P" to p, "K" to k, "ph" to ph), ranges))
    }
}

/**
 * Module 3. Feature order from schema.json: N, P, K, pH, Temperature, Humidity, Rainfall.
 * N, P, K are the recommended fertilizer dose in kg/ha. Values above the largest dose (soil readings)
 * are skipped inside the model. Weather is the June-September mean, rainfall the June-September total.
 */
class CropRecommendationModel(private val store: ModelStore) {
    private val labels = store.labels("m3")
    private val largestDose = store.schema("m3").getJSONObject("npk_units").getJSONObject("largest_dose")
    private val checks = store.schema("m3").getJSONObject("input_checks")
    private val limits = checks.getJSONObject("limits").pairs()
    /** Dose limits, and the pH and weather of 99% of the training rows. */
    val ranges = listOf("N", "P", "K").map { FeatureRange(it, 0.0, largestDose.getDouble(it)) } +
        checks.getJSONObject("seen").pairs().map { (name, r) -> FeatureRange(name, r.first, r.second) }

    fun predict(n: Double, p: Double, k: Double, ph: Double, temp: Double, humidity: Double, rain: Double): ClassResult {
        val row = doubleArrayOf(n, p, k, ph, temp, humidity, rain)
        val values = listOf("N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall").zip(row.toList()).toMap()
        requireInLimits(values, limits)
        val probs = store.runRow("m3", FloatArray(7) { row[it].toFloat() }, outputIndex = 1)
        return ClassResult(store.rank(labels, probs), outOfRange(values, ranges))
    }
}

/**
 * From a soil reading to what the crop needs at sowing. Same rules and same table (dose_table.json) as
 * module_04 .../src/need.py: rate the soil Low / Medium / High, change the crop's dose by 25%, half of N at sowing.
 */
class SoilNeed(table: JSONObject) {
    private val rules = table.getJSONObject("soil_test")
    private val calculator = DoseCalculator(table)

    private fun level(nutrient: String, kgPerHa: Double): String {
        val limits = rules.getJSONObject("limits_kg_per_ha").getJSONArray(nutrient)
        return if (kgPerHa < limits.getDouble(0)) "Low" else if (kgPerHa < limits.getDouble(1)) "Medium" else "High"
    }

    /** N, P, K of the soil as Low, Medium or High. */
    fun levels(n: Double, p: Double, k: Double, unit: String): Map<String, String> {
        val f = rules.getJSONObject("to_kg_per_ha").getDouble(unit)
        val largest = 0.0 to rules.getDouble("largest_soil_kg_per_ha") / f
        requireInLimits(mapOf("N" to n, "P" to p, "K" to k), mapOf("N" to largest, "P" to largest, "K" to largest))
        return mapOf("N" to level("N", n * f), "P" to level("P", p * f), "K" to level("K", k * f))
    }

    /** Need of N, P2O5 and K2O at sowing in kg/ha, keyed by the model's input names. */
    fun need(levels: Map<String, String>, crop: String): Map<String, Double> {
        val need = calculator.cropNeed(crop, levels)
        return mapOf("Nitrogen" to need.n * rules.getDouble("n_share_at_sowing"), "Phosphorous" to need.p2o5, "Potassium" to need.k2o)
    }

    /** Larger values cannot be a crop's need: they are a soil reading. */
    fun largestNeed(nutrient: String): Double = rules.getJSONObject("largest_need_kg_per_ha").getDouble(nutrient)
}

/**
 * Module 4. Six numbers plus Soil Type and Crop Type as strings; allowed values come from schema.json.
 * The model takes the crop's need of N, P2O5 and K2O ("need"). Soil Health Card (kg/ha) and sensor (mg/kg)
 * readings are turned into that need first.
 */
class FertilizerModel(private val store: ModelStore) {
    private val labels = store.labels("m4")
    private val inputs = store.schema("m4").getJSONArray("inputs")
    val soilTypes: List<String> = allowed("Soil Type")
    val cropTypes: List<String> = allowed("Crop Type")
    val units: List<String> =
        store.schema("m4").getJSONObject("npk_units").getJSONObject("to_model").keys().asSequence().toList()
    private val soilNeed = SoilNeed(store.doseTable())
    val ranges = listOf(
        FeatureRange("Temperature", 20.0, 42.0), FeatureRange("Humidity", 35.0, 80.0), FeatureRange("Moisture", 20.0, 70.0),
    )

    private fun allowed(name: String): List<String> {
        for (i in 0 until inputs.length()) {
            val o = inputs.getJSONObject(i)
            if (o.getString("name") == name) {
                val a = o.getJSONArray("allowed")
                return List(a.length()) { a.getString(it) }
            }
        }
        return emptyList()
    }

    private val limits: Map<String, Pair<Double, Double>> = (0 until inputs.length()).map { inputs.getJSONObject(it) }
        .filter { it.has("limits") }
        .associate { it.getString("name") to it.getJSONArray("limits").let { a -> a.getDouble(0) to a.getDouble(1) } }

    /** Soil levels (null for a typed need) and what the crop needs of N, P2O5 and K2O, from the typed values and their [unit]. */
    private fun need(numbers: Map<String, Double>, cropType: String, unit: String): Pair<Map<String, String>?, Map<String, Double>> {
        val n = numbers.getValue("Nitrogen")
        val p = numbers.getValue("Phosphorous")
        val k = numbers.getValue("Potassium")
        if (n < 0 || p < 0 || k < 0) throw InputError(listOf("N, P, K cannot be negative"))
        if (n == 0.0 && p == 0.0 && k == 0.0) throw InputError(listOf("N, P, K are all 0"))
        if (unit != "need") return soilNeed.levels(n, p, k, unit).let { it to soilNeed.need(it, cropType.trim()) }
        if (n > soilNeed.largestNeed("N") || p > soilNeed.largestNeed("P2O5") || k > soilNeed.largestNeed("K2O")) {
            throw InputError(listOf("These N, P, K values look like a soil test. Choose kg/ha (Soil Health Card) or mg/kg (sensor) as the unit."))
        }
        return null to mapOf("Nitrogen" to n, "Phosphorous" to p, "Potassium" to k)
    }

    /**
     * [typed] keyed by schema name (Temperature, Humidity, Moisture, Nitrogen, Potassium, Phosphorous).
     * [unit] says what N, P, K are: "need", "kg/ha" or "mg/kg".
     */
    fun predict(typed: Map<String, Double>, soilType: String, cropType: String, unit: String = "need"): ClassResult {
        requireInLimits(typed, limits)
        val (levels, need) = need(typed, cropType, unit)
        val numbers = typed + need
        val feed = LinkedHashMap<String, OnnxTensor>()
        for (i in 0 until inputs.length()) {
            val spec = inputs.getJSONObject(i)
            val name = spec.getString("name")
            feed[spec.getString("onnx_input")] = when (name) {
                "Soil Type" -> OnnxTensor.createTensor(store.env, arrayOf(soilType.trim()), longArrayOf(1, 1))
                "Crop Type" -> OnnxTensor.createTensor(store.env, arrayOf(cropType.trim()), longArrayOf(1, 1))
                else -> OnnxTensor.createTensor(
                    store.env, arrayOf(floatArrayOf((numbers[name] ?: error("missing $name")).toFloat())),
                )
            }
        }
        val probs = store.runClassifier("m4", feed)
        return ClassResult(store.rank(labels, probs), outOfRange(numbers, ranges), levels)
    }
}

data class YieldResult(val yieldPerHa: Double, val knownCrop: Boolean, val outOfRange: List<String>)

/** Module 5. Crop / Season / State are mapped to the integer codes in schema.json (-1 = not seen in training). */
class CropYieldModel(private val store: ModelStore) {
    private val schema = store.schema("m5")
    private val numeric = schema.getJSONArray("numeric_features").let { a -> List(a.length()) { a.getString(it) } }
    private val categorical = schema.getJSONArray("categorical_features").let { a -> List(a.length()) { a.getString(it) } }
    private val maps = schema.getJSONObject("categorical_encoding").getJSONObject("maps")
    private val unknown = schema.getJSONObject("categorical_encoding").getInt("unknown_code")
    val crops = keys("Crop")
    val seasons = keys("Season")
    val states = keys("State")
    val ranges = listOf(
        FeatureRange("Crop_Year", 1997.0, 2020.0), FeatureRange("Area", 0.5, 5.1e7),
        FeatureRange("Annual_Rainfall", 301.0, 6553.0),
    )

    private fun keys(name: String): List<String> = maps.getJSONObject(name).keys().asSequence().toList().sorted()

    fun predict(year: Double, areaHa: Double, rainMm: Double, crop: String, season: String, state: String): YieldResult {
        val nums = mapOf("Crop_Year" to year, "Area" to areaHa, "Annual_Rainfall" to rainMm)
        val cats = mapOf("Crop" to crop, "Season" to season, "State" to state)
        val row = numeric.map { nums.getValue(it).toFloat() } +
            categorical.map { maps.getJSONObject(it).optInt(cats.getValue(it).trim(), unknown).toFloat() }
        val y = store.runRow("m5", row.toFloatArray())[0].toDouble()
        return YieldResult(y, maps.getJSONObject("Crop").has(crop.trim()), outOfRange(nums, ranges))
    }
}

data class MoistureResult(
    val modelPrediction: Double,   // 0-1 volumetric water content in 4 h
    val persistence: Double,       // "same as now"
    val recommended: Double,       // what to show, per schema.recommended_policy
    val usesModel: Boolean,
    val warnings: List<String>,
)

/**
 * Module 2: soil moisture 4 h ahead from 15-minute sensor readings.
 * Input checks are ported from module_02_soil_moisture/src/infer.py.
 */
class SoilMoistureModel(private val store: ModelStore) {
    private val schema = store.schema("m2")
    val featureOrder = schema.getJSONArray("feature_order").let { a -> List(a.length()) { a.getString(it) } }
    private val shipModel = schema.optBoolean("ship_model_beats_persistence", false)

    companion object {
        val LEVELS = listOf("lag_0", "lag_1", "lag_4", "lag_16", "lag_96", "mean_last_4h")
        val DELTAS = mapOf("delta_1" to "lag_1", "delta_4" to "lag_4")
        const val TRAIN_LO = 0.142
        const val TRAIN_HI = 0.327
        const val TRAIN_STD_MAX = 0.055
        val TRAIN_DELTA = mapOf("delta_1" to (-0.003 to 0.099), "delta_4" to (-0.011 to 0.167))
        const val DELTA_TOL = 0.0015
        const val MAX_STD = 0.6
    }

    /**
     * From five readings (0-1 fractions): now, 15 min, 1 h, 4 h and 24 h ago.
     * The model also wants the mean and std of the last 16 readings; with only these points
     * they are estimated by straight lines between them.
     */
    fun predictFromReadings(now: Double, min15: Double, h1: Double, h4: Double, h24: Double): MoistureResult {
        val pts = listOf(0 to now, 1 to min15, 4 to h1, 16 to h4)
        val series = (0 until 16).map { step ->
            val (a, b) = pts.zipWithNext().first { step <= it.second.first }
            val t = (step - a.first).toDouble() / (b.first - a.first)
            a.second + t * (b.second - a.second)
        }
        val mean = series.average()
        val std = sqrt(series.sumOf { (it - mean) * (it - mean) } / (series.size - 1))
        return predict(
            mapOf(
                "lag_0" to now, "lag_1" to min15, "lag_4" to h1, "lag_16" to h4, "lag_96" to h24,
                "mean_last_4h" to mean, "std_last_4h" to std, "delta_1" to now - min15, "delta_4" to now - h1,
            ),
        )
    }

    fun predict(f: Map<String, Double>): MoistureResult {
        val warnings = validate(f)
        var pred = store.runRow("m2", FloatArray(featureOrder.size) { f.getValue(featureOrder[it]).toFloat() })[0].toDouble()
        if (pred !in 0.0..1.0) {
            warnings += "model output %.4f clipped to 0-1".format(pred)
            pred = pred.coerceIn(0.0, 1.0)
        }
        val persistence = f.getValue("lag_0")
        return MoistureResult(pred, persistence, if (shipModel) pred else persistence, shipModel, warnings)
    }

    /** Throws InputError for unusable input; returns warnings for unusual input. */
    fun validate(f: Map<String, Double>): MutableList<String> {
        val errors = ArrayList<String>()
        for (name in featureOrder) {
            val v = f[name]
            if (v == null) errors += "$name: no value" else if (!v.isFinite()) errors += "$name: $v (sensor read failed?)"
        }
        if (errors.isNotEmpty()) throw InputError(errors)
        for (name in LEVELS) {
            val v = f.getValue(name)
            if (v > 1 && v <= 100) errors += "$name=$v looks like percent; send a 0-1 fraction (${v / 100})"
            else if (v < 0 || v > 1) errors += "$name=$v outside 0-1"
        }
        val std = f.getValue("std_last_4h")
        if (std < 0 || std > MAX_STD) errors += "std_last_4h=$std must be between 0 and $MAX_STD"
        for (name in DELTAS.keys) {
            val v = f.getValue(name)
            if (v < -1 || v > 1) errors += "$name=$v outside -1..1"
        }
        if (LEVELS.all { f.getValue(it) == 0.0 }) errors += "all moisture readings are 0 (sensor disconnected?)"
        if (errors.isNotEmpty()) throw InputError(errors)

        val warnings = ArrayList<String>()
        val out = LEVELS.filter { f.getValue(it) !in TRAIN_LO..TRAIN_HI }
        if (out.isNotEmpty()) warnings += "outside training range $TRAIN_LO-$TRAIN_HI: ${out.joinToString()}"
        for ((name, lag) in DELTAS) {
            val expect = f.getValue("lag_0") - f.getValue(lag)
            if (abs(f.getValue(name) - expect) > DELTA_TOL) warnings += "$name does not match lag_0 - $lag"
            val (lo, hi) = TRAIN_DELTA.getValue(name)
            if (f.getValue(name) !in (lo - DELTA_TOL)..(hi + DELTA_TOL)) warnings += "$name outside training range $lo..$hi"
        }
        if (std > TRAIN_STD_MAX) warnings += "4 h swing larger than any in training ($TRAIN_STD_MAX)"
        return warnings
    }
}
