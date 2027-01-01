package org.vrps.modeltest

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.os.SystemClock
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.max

/**
 * Loads each pilot ONNX model from assets, runs the test cases from test_cases.json
 * and checks the phone gives the same answer as Python ONNX Runtime did.
 */
class ModelTests(private val ctx: Context, private val log: (String) -> Unit) {

    private val env = OrtEnvironment.getEnvironment()
    private val cases = JSONObject(ctx.assets.open("test_cases.json").bufferedReader().readText())
    private var passed = 0
    private var total = 0

    private val probTol = 1e-3       // tabular models: same graph, same runtime -> tiny float noise only
    private val imageProbTol = 0.05  // photo: JPEG decoder and resize code differ slightly from Python

    fun runAll(): Pair<Int, Int> {
        module("1 Soil fertility", "m1") { s, c -> classifyFloat(s, c, "m1") }
        module("2 Soil moisture", "m2") { s, c -> regressFloat(s, c) }
        module("3 Crop recommendation", "m3") { s, c -> classifyFloat(s, c, "m3") }
        module("4 Fertilizer", "m4") { s, c -> fertilizer(s, c) }
        module("5 Crop yield", "m5") { s, c -> cropYield(s, c) }
        module("6 Disease (photo)", "m6") { s, c -> disease(s, c) }
        return passed to total
    }

    private fun module(title: String, key: String, run: (OrtSession, JSONObject) -> String?) {
        log("")
        log("== Module $title")
        val t0 = SystemClock.elapsedRealtime()
        val session = try {
            env.createSession(ctx.assets.open("$key.onnx").readBytes(), OrtSession.SessionOptions())
        } catch (e: Exception) {
            total++
            log("FAIL  model did not load: ${e.message}")
            return
        }
        log("model loaded in ${SystemClock.elapsedRealtime() - t0} ms")
        session.use {
            val list = cases.getJSONObject(key).getJSONArray("cases")
            for (i in 0 until list.length()) {
                val c = list.getJSONObject(i)
                total++
                val t = SystemClock.elapsedRealtime()
                val problem = try { run(session, c) } catch (e: Exception) { "error: ${e.javaClass.simpleName}: ${e.message}" }
                val ms = SystemClock.elapsedRealtime() - t
                if (problem == null || problem.startsWith("ok")) {
                    passed++
                    log("PASS  case ${i + 1} (${ms} ms) ${problem?.removePrefix("ok") ?: ""}")
                } else {
                    log("FAIL  case ${i + 1}: $problem")
                }
            }
        }
    }

    // ---------------------------------------------------------------- helpers
    private fun floats(a: JSONArray) = FloatArray(a.length()) { a.getDouble(it).toFloat() }

    private fun labels(key: String): List<String> {
        val a = cases.getJSONObject(key).getJSONArray("labels")
        return List(a.length()) { a.getString(it) }
    }

    private fun maxDiff(got: FloatArray, want: JSONArray): Double {
        var d = 0.0
        for (i in got.indices) d = max(d, abs(got[i] - want.getDouble(i)))
        return d
    }

    /** sklearn classifiers exported with zipmap=False: output 0 = label (int64), output 1 = probabilities. */
    private fun checkClassifier(key: String, c: JSONObject, labelId: Int, probs: FloatArray, tol: Double): String? {
        val got = labels(key)[labelId]
        val want = c.getString("expected_label")
        val diff = maxDiff(probs, c.getJSONArray("expected_probs"))
        return when {
            got != want -> "label $got, Python said $want"
            diff > tol -> "probabilities differ from Python by $diff"
            else -> "ok $got (true ${c.optString("true")}, prob diff ${"%.1e".format(diff)})"
        }
    }

    // ---------------------------------------------------------------- modules
    private fun classifyFloat(s: OrtSession, c: JSONObject, key: String): String? {
        val x = floats(c.getJSONArray("input"))
        OnnxTensor.createTensor(env, arrayOf(x)).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                val id = (r.get(0).value as LongArray)[0].toInt()
                val probs = (r.get(1).value as Array<FloatArray>)[0]
                return checkClassifier(key, c, id, probs, probTol)
            }
        }
    }

    private fun regressFloat(s: OrtSession, c: JSONObject): String? =
        regress(s, floats(c.getJSONArray("input")), c)

    private fun regress(s: OrtSession, x: FloatArray, c: JSONObject): String? {
        OnnxTensor.createTensor(env, arrayOf(x)).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                val got = (r.get(0).value as Array<FloatArray>)[0][0].toDouble()
                val want = c.getDouble("expected_value")
                val diff = abs(got - want)
                return if (diff > 1e-4 * max(1.0, abs(want))) "got $got, Python said $want"
                else "ok ${"%.4f".format(got)} (true ${c.opt("true")}, diff ${"%.1e".format(diff)})"
            }
        }
    }

    /** Module 4: one [1,1] tensor per input, Soil Type / Crop Type are string tensors. */
    private fun fertilizer(s: OrtSession, c: JSONObject): String? {
        val specs = cases.getJSONObject("m4").getJSONArray("inputs")
        val input = c.getJSONObject("input")
        val feed = LinkedHashMap<String, OnnxTensor>()
        try {
            for (i in 0 until specs.length()) {
                val name = specs.getJSONObject(i).getString("onnx_input")
                feed[name] = if (specs.getJSONObject(i).getString("dtype") == "string")
                    OnnxTensor.createTensor(env, arrayOf(input.getString(name).trim()), longArrayOf(1, 1))
                else
                    OnnxTensor.createTensor(env, arrayOf(floatArrayOf(input.getDouble(name).toFloat())))
            }
            s.run(feed).use { r ->
                val id = (r.get(0).value as LongArray)[0].toInt()
                val probs = (r.get(1).value as Array<FloatArray>)[0]
                return checkClassifier("m4", c, id, probs, probTol)
            }
        } finally {
            feed.values.forEach { it.close() }
        }
    }

    /** Module 5: numeric features, then Crop/Season/State mapped to codes from schema.json (-1 if unknown). */
    private fun cropYield(s: OrtSession, c: JSONObject): String? {
        val m5 = cases.getJSONObject("m5")
        val input = c.getJSONObject("input")
        val maps = m5.getJSONObject("maps")
        val unknown = m5.getInt("unknown_code")
        val x = ArrayList<Float>()
        val num = m5.getJSONArray("numeric")
        for (i in 0 until num.length()) x += input.getDouble(num.getString(i)).toFloat()
        val cat = m5.getJSONArray("categorical")
        for (i in 0 until cat.length()) {
            val name = cat.getString(i)
            x += maps.getJSONObject(name).optInt(input.getString(name).trim(), unknown).toFloat()
        }
        return regress(s, x.toFloatArray(), c)
    }

    /** Module 6: photo -> float[1,3,224,224] in 0-1 (normalisation is inside the model). */
    private fun disease(s: OrtSession, c: JSONObject): String? {
        val size = cases.getJSONObject("m6").getInt("image_size")
        val data = LeafImage.toTensorData(ctx.assets.open(c.getString("image")).readBytes(), size)
        OnnxTensor.createTensor(env, data, longArrayOf(1, 3, size.toLong(), size.toLong())).use { t ->
            s.run(mapOf(s.inputNames.first() to t)).use { r ->
                val probs = (r.get(0).value as Array<FloatArray>)[0]
                val id = probs.indices.maxBy { probs[it] }
                return checkClassifier("m6", c, id, probs, imageProbTol)
            }
        }
    }
}
