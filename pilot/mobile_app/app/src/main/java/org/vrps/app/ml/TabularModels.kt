package org.vrps.app.ml

import ai.onnxruntime.OnnxTensor
import kotlin.math.abs
import kotlin.math.sqrt

/** Module 1. Inputs as on a Soil Health Card. Ranges are what the training data covered. */
class SoilFertilityModel(private val store: ModelStore) {
    private val labels = store.labels("m1")
    val ranges = listOf(
        FeatureRange("N", 0.0, 1050.0), FeatureRange("P", 0.0, 1074.0),
        FeatureRange("K", 0.0, 5872.0), FeatureRange("ph", 3.5, 10.05),
    )

    fun predict(n: Double, p: Double, k: Double, ph: Double): ClassResult {
        val probs = store.runRow("m1", floatArrayOf(n.toFloat(), p.toFloat(), k.toFloat(), ph.toFloat()), outputIndex = 1)
        return ClassResult(store.rank(labels, probs), outOfRange(mapOf("N" to n, "P" to p, "K" to k, "ph" to ph), ranges))
    }
}

/** Module 3. Feature order from schema.json: N, P, K, pH, Temperature, Humidity, Rainfall. */
class CropRecommendationModel(private val store: ModelStore) {
    private val labels = store.labels("m3")
    val ranges = listOf(
        // min/max of the v1.2 training data (8 millets + sorghum, 2,400 rows)
        FeatureRange("N", 11.0, 90.0), FeatureRange("P", 8.0, 48.0), FeatureRange("K", 5.0, 50.0),
        FeatureRange("pH", 4.6, 8.44), FeatureRange("Temperature", 17.6, 35.4),
        FeatureRange("Humidity", 31.0, 90.2), FeatureRange("Rainfall", 176.0, 1293.0),
    )

    fun predict(n: Double, p: Double, k: Double, ph: Double, temp: Double, humidity: Double, rain: Double): ClassResult {
        val row = doubleArrayOf(n, p, k, ph, temp, humidity, rain)
        val probs = store.runRow("m3", FloatArray(7) { row[it].toFloat() }, outputIndex = 1)
        val values = ranges.map { it.name }.zip(row.toList()).toMap()
        return ClassResult(store.rank(labels, probs), outOfRange(values, ranges))
    }
}

/** Module 4. Six numbers plus Soil Type and Crop Type as strings; allowed values come from schema.json. */
class FertilizerModel(private val store: ModelStore) {
    private val labels = store.labels("m4")
    private val inputs = store.schema("m4").getJSONArray("inputs")
    val soilTypes: List<String> = allowed("Soil Type")
    val cropTypes: List<String> = allowed("Crop Type")
    val ranges = listOf(
        FeatureRange("Temperature", 20.0, 42.0), FeatureRange("Humidity", 35.0, 80.0),
        FeatureRange("Moisture", 20.0, 70.0), FeatureRange("Nitrogen", 0.0, 53.0),
        FeatureRange("Potassium", 0.0, 24.0), FeatureRange("Phosphorous", 0.0, 24.0),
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

    /** [numbers] keyed by schema name (Temperature, Humidity, Moisture, Nitrogen, Potassium, Phosphorous). */
    fun predict(numbers: Map<String, Double>, soilType: String, cropType: String): ClassResult {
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
        return ClassResult(store.rank(labels, probs), outOfRange(numbers, ranges))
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
