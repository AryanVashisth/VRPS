package org.vrps.app.ml

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import org.json.JSONObject

/** One class and its probability. */
data class Ranked(val label: String, val prob: Float)

/** Classifier output: best class first. [soilLevels]: N, P, K as Low / Medium / High when module 4 got a soil test. */
data class ClassResult(
    val ranked: List<Ranked>,
    val outOfRange: List<String> = emptyList(),
    val soilLevels: Map<String, String>? = null,
) {
    val best: Ranked get() = ranked.first()
}

/** Thrown for input that must not reach the model. Messages are shown to the user. */
class InputError(val problems: List<String>) : Exception(problems.joinToString("; "))

/** Range of a feature seen in training. Values outside still run but get a warning. */
data class FeatureRange(val name: String, val min: Double, val max: Double)

/** Refuses values that cannot be true. [limits]: feature name -> [lowest, highest], from schema.json. */
fun requireInLimits(values: Map<String, Double>, limits: Map<String, Pair<Double, Double>>) {
    val problems = values.mapNotNull { (name, v) ->
        val (low, high) = limits[name] ?: (-Double.MAX_VALUE to Double.MAX_VALUE)
        if (v.isFinite() && v in low..high) null else "$name = ${short(v)} cannot be right (allowed: ${short(low)} to ${short(high)})"
    }
    if (problems.isNotEmpty()) throw InputError(problems)
}

/** 5000.0 -> "5000", 6.5 -> "6.5" */
private fun short(v: Double) = v.toString().removeSuffix(".0")

fun JSONObject.pairs(): Map<String, Pair<Double, Double>> =
    keys().asSequence().associateWith { getJSONArray(it).let { a -> a.getDouble(0) to a.getDouble(1) } }

fun outOfRange(values: Map<String, Double>, ranges: List<FeatureRange>): List<String> =
    ranges.filter { r -> values[r.name]?.let { it < r.min || it > r.max } == true }.map { it.name }

/**
 * Loads models from assets/models/mN/ (copied from each module's artifacts folder at build time).
 * Sessions are created on first use and kept for the life of the app.
 */
class ModelStore(private val context: Context) {
    val env: OrtEnvironment = OrtEnvironment.getEnvironment()
    private val sessions = HashMap<String, OrtSession>()

    @Synchronized
    fun session(key: String): OrtSession = sessions.getOrPut(key) {
        val dir = "models/$key"
        val file = context.assets.list(dir)?.firstOrNull { it.endsWith(".onnx") }
            ?: error("No ONNX model in assets/$dir")
        env.createSession(context.assets.open("$dir/$file").readBytes(), OrtSession.SessionOptions())
    }

    fun schema(key: String) = json("models/$key/schema.json")

    /** Module 4 dose rules (dose_table.json from the module's artifacts folder). */
    fun doseTable() = json("models/m4/dose_table.json")

    fun labels(key: String): List<String> {
        val o = json("models/$key/labels.json")
        return List(o.length()) { o.getString(it.toString()) }
    }

    private fun json(path: String) = JSONObject(context.assets.open(path).bufferedReader().readText())

    /** sklearn classifier exported with zipmap=False: output 0 = label id, output 1 = probabilities. */
    fun runClassifier(key: String, feed: Map<String, OnnxTensor>): FloatArray {
        try {
            session(key).run(feed).use { r ->
                @Suppress("UNCHECKED_CAST")
                return (r.get(1).value as Array<FloatArray>)[0]
            }
        } finally {
            feed.values.forEach { it.close() }
        }
    }

    /** One float row [1, n] into a single-input model; returns output 0 as a flat array. */
    fun runRow(key: String, row: FloatArray, outputIndex: Int = 0): FloatArray {
        val s = session(key)
        OnnxTensor.createTensor(env, arrayOf(row)).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                @Suppress("UNCHECKED_CAST")
                return (r.get(outputIndex).value as Array<FloatArray>)[0]
            }
        }
    }

    fun rank(labels: List<String>, probs: FloatArray): List<Ranked> =
        labels.indices.map { Ranked(labels[it], probs[it]) }.sortedByDescending { it.prob }
}

/** All six models behind one object; create once per app. */
class Vrps(context: Context) {
    val store = ModelStore(context.applicationContext)
    val soilFertility by lazy { SoilFertilityModel(store) }
    val soilMoisture by lazy { SoilMoistureModel(store) }
    val cropRecommendation by lazy { CropRecommendationModel(store) }
    val fertilizer by lazy { FertilizerModel(store) }
    val dose by lazy { DoseCalculator(store.doseTable()) }
    val cropYield by lazy { CropYieldModel(store) }
    val disease by lazy { DiseaseModel(store) }
}
