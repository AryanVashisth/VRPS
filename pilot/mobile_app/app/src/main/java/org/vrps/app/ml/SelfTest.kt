package org.vrps.app.ml

import android.content.Context
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import kotlin.math.abs
import kotlin.math.max

/**
 * Runs assets/selftest/test_cases.json (made by tools/make_self_test.py) through the app's own
 * model classes and checks each answer against what Python ONNX Runtime gave.
 * This tests the app's input building as well as the models. Lines also go to logcat, tag VRPS_SELFTEST.
 */
class SelfTest(private val ctx: Context, private val vrps: Vrps, private val log: (String) -> Unit) {

    fun available(): Boolean = ctx.assets.list("selftest")?.contains("test_cases.json") == true

    fun run(): Pair<Int, Int> {
        val all = JSONObject(ctx.assets.open("selftest/test_cases.json").bufferedReader().readText())
        var ok = 0
        var total = 0
        fun section(title: String, key: String, check: (JSONObject, JSONObject) -> String) {
            emit("== $title")
            val block = all.getJSONObject(key)
            val cases = block.getJSONArray("cases")
            for (i in 0 until cases.length()) {
                total++
                val msg = try { check(block, cases.getJSONObject(i)) } catch (e: Exception) { "FAIL ${e.javaClass.simpleName}: ${e.message}" }
                if (msg.startsWith("PASS")) ok++
                emit("  ${i + 1}. $msg")
            }
        }

        section("1 Soil fertility", "m1") { b, c ->
            val x = doubles(c.getJSONArray("input"))
            classCheck(vrps.soilFertility.predict(x[0], x[1], x[2], x[3]), b, c, 1e-3)
        }
        section("2 Soil moisture", "m2") { b, c ->
            val order = b.getJSONArray("feature_order")
            val x = doubles(c.getJSONArray("input"))
            val f = (0 until order.length()).associate { order.getString(it) to x[it] }
            valueCheck(vrps.soilMoisture.predict(f).modelPrediction, c)
        }
        section("3 Crop recommendation", "m3") { b, c ->
            val x = doubles(c.getJSONArray("input"))
            classCheck(vrps.cropRecommendation.predict(x[0], x[1], x[2], x[3], x[4], x[5], x[6]), b, c, 1e-3)
        }
        section("4 Fertilizer", "m4") { b, c ->
            val inp = c.getJSONObject("input")
            val nums = listOf("Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous")
                .associateWith { inp.getDouble(it) }
            classCheck(vrps.fertilizer.predict(nums, inp.getString("Soil_Type"), inp.getString("Crop_Type")), b, c, 1e-3)
        }
        section("4b Fertilizer from a soil reading", "m4_soil") { b, c ->
            val inp = c.getJSONObject("input")
            val nums = listOf("Temperature", "Humidity", "Moisture", "Nitrogen", "Potassium", "Phosphorous")
                .associateWith { inp.getDouble(it) }
            val r = vrps.fertilizer.predict(nums, inp.getString("Soil Type"), inp.getString("Crop Type"), inp.getString("npk_unit"))
            if (r.soilLevels != levels(c)) "FAIL levels ${r.soilLevels}, Python ${levels(c)}" else classCheck(r, b, c, 1e-3)
        }
        section("4c Dose calculator", "dose") { _, c -> doseCheck(c) }
        section("3b Impossible crop inputs are refused", "m3_bad") { _, c ->
            val x = doubles(c.getJSONArray("input"))
            try {
                "FAIL answered ${vrps.cropRecommendation.predict(x[0], x[1], x[2], x[3], x[4], x[5], x[6]).best.label}"
            } catch (e: InputError) { "PASS ${e.message}" }
        }
        section("5 Crop yield", "m5") { _, c ->
            val i = c.getJSONObject("input")
            val r = vrps.cropYield.predict(
                i.getDouble("Crop_Year"), i.getDouble("Area"), i.getDouble("Annual_Rainfall"),
                i.getString("Crop"), i.getString("Season"), i.getString("State"),
            )
            valueCheck(r.yieldPerHa, c)
        }
        section("6 Leaf disease", "m6") { b, c ->
            val bytes = ctx.assets.open("selftest/" + c.getString("image")).use { it.readBytes() }
            val t = System.currentTimeMillis()
            val r = vrps.disease.predict(bytes)
            classCheck(r, b, c, 0.05) + " ${System.currentTimeMillis() - t} ms"
        }
        emit("SUMMARY: $ok/$total passed")
        return ok to total
    }

    private fun levels(c: JSONObject): Map<String, String>? =
        c.optJSONObject("levels")?.let { l -> l.keys().asSequence().associateWith { l.getString(it) } }

    private fun doseCheck(c: JSONObject): String {
        val d = vrps.dose.calculate(c.getString("fertilizer"), c.getString("crop"), c.getDouble("area"), c.getString("unit"), levels(c))
        val names = listOf(d.fertilizer) + d.topUps.map { it.fertilizer }
        val kg = listOf(d.splits.map { it.kg }) + d.topUps.map { u -> u.splits.map { it.kg } }
        val cost = listOf(d.costInr) + d.topUps.map { it.costInr }
        fun same(got: Any, key: String) = JSONArray(got.toString()).toString() == JSONArray(c.getJSONArray(key).toString()).toString()
        val ok = JSONArray(names).toString() == c.getJSONArray("names").toString() && same(kg, "kg") && same(cost, "cost") &&
            d.timingEn == c.getString("timing") && d.pGap == c.getBoolean("p_gap")
        return if (ok) "PASS ${d.crop}: $names $kg kg" else "FAIL ${d.crop}: $names $kg $cost, Python ${c.getJSONArray("names")} ${c.getJSONArray("kg")} ${c.getJSONArray("cost")}"
    }

    private fun emit(line: String) {
        Log.i("VRPS_SELFTEST", line)
        log(line)
    }

    private fun doubles(a: JSONArray) = DoubleArray(a.length()) { a.getDouble(it) }

    private fun classCheck(r: ClassResult, block: JSONObject, c: JSONObject, tol: Double): String {
        val labels = block.getJSONArray("labels")
        val want = c.getJSONArray("expected_probs")
        val byLabel = r.ranked.associate { it.label to it.prob }
        var diff = 0.0
        for (i in 0 until labels.length()) diff = max(diff, abs((byLabel[labels.getString(i)] ?: -1f) - want.getDouble(i)))
        val expected = c.getString("expected_label")
        return when {
            r.best.label != expected -> "FAIL got ${r.best.label}, Python ${expected}"
            diff > tol -> "FAIL probabilities off by $diff"
            else -> "PASS ${r.best.label} (diff ${"%.1e".format(diff)})"
        }
    }

    private fun valueCheck(got: Double, c: JSONObject): String {
        val want = c.getDouble("expected_value")
        val diff = abs(got - want)
        return if (diff > 1e-4 * max(1.0, abs(want))) "FAIL got $got, Python $want"
        else "PASS ${"%.4f".format(got)} (diff ${"%.1e".format(diff)})"
    }
}
