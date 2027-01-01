package org.vrps.app.ml

import org.json.JSONObject
import kotlin.math.roundToLong

/** One application of the fertilizer: when (English / Hindi) and how many kg. */
data class DoseSplit(val whenEn: String, val whenHi: String, val kg: Int)

/** What the crop needs in the season, kg/ha. */
data class CropNeed(val n: Double, val p2o5: Double, val k2o: Double) {
    fun of(nutrient: String): Double = when (nutrient) { "N" -> n; "P2O5" -> p2o5; else -> k2o }
}

/** Urea or MOP for the nitrogen or potash that the main product does not cover. */
data class TopUp(
    val fertilizer: String, val nameEn: String, val nameHi: String,
    val nutrient: String,
    val kgPerAcre: Int,
    val totalKg: Int,
    val splits: List<DoseSplit>,
    val costInr: Int,
)

data class DoseResult(
    val fertilizer: String,
    val grade: String,
    val crop: String,
    val area: Double,
    val unit: String,
    val doseBy: String,
    val need: CropNeed,
    /** True: the need was raised or lowered by the farmer's soil test. */
    val soilAdjusted: Boolean,
    val kgPerAcre: Int,
    val totalKg: Int,
    val splits: List<DoseSplit>,
    val timingEn: String, val timingHi: String,
    val cropNoteEn: String, val cropNoteHi: String,
    val bagKg: Int,
    val fullBags: Int,
    val extraKg: Int,
    val pricePerBag: Int,
    val costInr: Int,
    val topUps: List<TopUp>,
    /** The product gives no phosphorus although the crop needs it (Urea). */
    val pGap: Boolean,
    val priceNoteEn: String, val priceNoteHi: String,
    val unitNoteEn: String, val unitNoteHi: String,
) {
    val totalCostInr: Int get() = costInr + topUps.sumOf { it.costInr }
}

/**
 * Module 4 dose calculator. Same rules and same table (dose_table.json, shipped from
 * module_04 .../artifacts) as the dashboard's src/dose.py:
 * the crop's dose is changed by the soil test; Urea is dosed to meet the N need and split in two; every other
 * product is dosed to meet the P2O5 need and goes in at sowing; missing N and K2O come as Urea and MOP.
 * kg/ha = need / (nutrient % / 100).
 */
class DoseCalculator(private val table: JSONObject) {
    val units: List<String> = table.getJSONObject("area_units").keys().asSequence().toList()
    private val soilRules = table.getJSONObject("soil_test")

    /** Need in the season. [soilLevels]: "N", "P", "K" -> Low / Medium / High, or null without a soil test. */
    fun cropNeed(crop: String, soilLevels: Map<String, String>?): CropNeed {
        val usual = table.getJSONObject("crop_need_kg_per_ha").optJSONObject(crop)
            ?: throw InputError(listOf("Unknown crop: $crop"))
        if (soilLevels == null) return CropNeed(usual.getDouble("N"), usual.getDouble("P2O5"), usual.getDouble("K2O"))
        val factor = soilRules.getJSONObject("dose_factor")
        var k2o = usual.getDouble("K2O") * factor.getDouble(soilLevels.getValue("K"))
        if (k2o == 0.0 && soilLevels["K"] == "Low") k2o = table.getJSONObject("k2o_when_soil_is_low").optDouble(crop, 0.0)
        return CropNeed(
            usual.getDouble("N") * factor.getDouble(soilLevels.getValue("N")),
            usual.getDouble("P2O5") * factor.getDouble(soilLevels.getValue("P")), k2o,
        )
    }

    fun calculate(fertilizer: String, crop: String, area: Double, unit: String, soilLevels: Map<String, String>? = null): DoseResult {
        val fert = table.getJSONObject("fertilizers").optJSONObject(fertilizer)
            ?: throw InputError(listOf("Unknown fertilizer: $fertilizer"))
        val need = cropNeed(crop, soilLevels)
        val u = table.getJSONObject("area_units").optJSONObject(unit)
            ?: throw InputError(listOf("Unknown area unit: $unit"))
        val acres = area * u.getDouble("acres")
        if (!(acres > 0 && acres <= MAX_ACRES)) throw InputError(listOf("Field size must be more than 0 and at most 1000 acres"))

        val by = fert.getString("dose_by")
        val kgPerHa = need.of(by) / (fert.getDouble(by) / 100.0)
        val kgPerAcre = kgPerHa * table.getDouble("hectare_per_acre")
        val total = kgPerAcre * acres
        val totalKg = maxOf(1, pyRound(total))

        val timing = table.getJSONObject("timing")
        val allDays = table.getJSONObject("top_dressing_days")
        val days = allDays.optString(crop).ifEmpty { allDays.getString("default") }
        fun sowing(kg: Int) = DoseSplit("At sowing (basal)", "बुवाई के समय (बेसल)", kg)
        fun later(kg: Int) = DoseSplit("$days days after sowing (top dressing)", "बुवाई के $days दिन बाद (टॉप ड्रेसिंग)", kg)
        val split = fert.getBoolean("split")
        val first = if (split) pyRound(totalKg / 2.0) else totalKg
        val splits = if (split) listOf(sowing(first), later(totalKg - first)) else listOf(sowing(totalKg))

        fun topUp(name: String, product: JSONObject, nutrient: String, missing: Double, missingAtSowing: Double): TopUp {
            val perAcre = missing / (product.getDouble(nutrient) / 100.0) * table.getDouble("hectare_per_acre")
            val kg = maxOf(1, pyRound(perAcre * acres))
            val basal = pyRound(kg * missingAtSowing / missing)
            return TopUp(
                name, product.optString("name_en").ifEmpty { name }, product.optString("name_hi").ifEmpty { name }, nutrient,
                pyRound(perAcre), kg, listOf(sowing(basal), later(kg - basal)).filter { it.kg > 0 }, cost(perAcre * acres, product),
            )
        }
        fun supplied(nutrient: String) = kgPerHa * fert.getDouble(nutrient) / 100.0
        fun gap(nutrient: String) = (supplied(nutrient) * 10).roundToLong() / 10.0 < GAP_SHARE * need.of(nutrient)
        val topUps = ArrayList<TopUp>()
        if (gap("N")) {
            val atSowing = maxOf(0.0, need.n * soilRules.getDouble("n_share_at_sowing") - supplied("N"))
            topUps += topUp("Urea", table.getJSONObject("fertilizers").getJSONObject("Urea"), "N", need.n - supplied("N"), atSowing)
        }
        if (gap("K2O")) {
            val missing = need.k2o - supplied("K2O")
            topUps += topUp("MOP", table.getJSONObject("top_up_fertilizers").getJSONObject("MOP"), "K2O", missing, missing)
        }

        val bagKg = fert.getInt("bag_kg")
        val note = table.getJSONObject("crop_notes").optJSONObject(crop)
        return DoseResult(
            fertilizer = fertilizer, grade = fert.getString("grade"), crop = crop, area = area, unit = unit,
            doseBy = by, need = need, soilAdjusted = soilLevels != null,
            kgPerAcre = pyRound(kgPerAcre), totalKg = totalKg, splits = splits,
            timingEn = timing.getString(if (split) "split_en" else "basal_en").replace("{days}", days),
            timingHi = timing.getString(if (split) "split_hi" else "basal_hi").replace("{days}", days),
            cropNoteEn = note?.optString("en").orEmpty(), cropNoteHi = note?.optString("hi").orEmpty(),
            bagKg = bagKg, fullBags = totalKg / bagKg, extraKg = totalKg % bagKg,
            pricePerBag = fert.getInt("price_per_bag"), costInr = cost(total, fert),
            topUps = topUps, pGap = gap("P2O5"),
            priceNoteEn = table.getString("price_note_en"), priceNoteHi = table.getString("price_note_hi"),
            unitNoteEn = u.optString("note_en"), unitNoteHi = u.optString("note_hi"),
        )
    }

    private fun cost(kg: Double, product: JSONObject): Int =
        maxOf(10, pyRound(kg / product.getInt("bag_kg") * product.getInt("price_per_bag") / 10.0) * 10)

    companion object {
        const val MAX_ACRES = 1000.0
        const val GAP_SHARE = 0.9

        /** Round half to even, like Python's round(), so the app and dashboard show the same kg. */
        fun pyRound(x: Double): Int = Math.rint(x).toInt()
    }
}
