package org.vrps.app.ml

import org.json.JSONObject
import kotlin.math.roundToInt
import kotlin.math.roundToLong

/** One application of the fertilizer: when (English / Hindi) and how many kg. */
data class DoseSplit(val whenEn: String, val whenHi: String, val kg: Int)

data class DoseResult(
    val fertilizer: String,
    val grade: String,
    val crop: String,
    val area: Double,
    val unit: String,
    val doseBy: String,
    val needN: Int, val needP: Int, val needK: Int,
    val kgPerAcre: Int,
    val totalKg: Int,
    val splits: List<DoseSplit>,
    val timingEn: String, val timingHi: String,
    val bagKg: Int,
    val fullBags: Int,
    val extraKg: Int,
    val pricePerBag: Int,
    val costInr: Int,
    /** Non-Urea product that gives under 90 % of the crop's N need. */
    val nGap: Boolean,
    val nSharePercent: Int,
    val priceNoteEn: String, val priceNoteHi: String,
    val unitNoteEn: String, val unitNoteHi: String,
)

/**
 * Module 4 dose calculator. Same rules and same table (dose_table.json, shipped from
 * module_04 .../artifacts) as the dashboard's src/dose.py:
 * Urea is dosed to meet the crop's N need and split in two; every other product is dosed
 * to meet the crop's P2O5 need and goes in at sowing. kg/ha = need / (nutrient % / 100).
 */
class DoseCalculator(private val table: JSONObject) {
    val units: List<String> = table.getJSONObject("area_units").keys().asSequence().toList()

    fun calculate(fertilizer: String, crop: String, area: Double, unit: String): DoseResult {
        val fert = table.getJSONObject("fertilizers").optJSONObject(fertilizer)
            ?: throw InputError(listOf("Unknown fertilizer: $fertilizer"))
        val need = table.getJSONObject("crop_need_kg_per_ha").optJSONObject(crop)
            ?: throw InputError(listOf("Unknown crop: $crop"))
        val u = table.getJSONObject("area_units").optJSONObject(unit)
            ?: throw InputError(listOf("Unknown area unit: $unit"))
        val acres = area * u.getDouble("acres")
        if (!(acres > 0 && acres <= MAX_ACRES)) throw InputError(listOf("Field size must be more than 0 and at most 1000 acres"))

        val by = fert.getString("dose_by")
        val kgPerHa = need.getDouble(by) / (fert.getDouble(by) / 100.0)
        val kgPerAcre = kgPerHa * table.getDouble("hectare_per_acre")
        val total = kgPerAcre * acres
        val totalKg = maxOf(1, pyRound(total))

        val timing = table.getJSONObject("timing")
        val split = fert.getBoolean("split")
        val splits = if (split) {
            val first = pyRound(totalKg / 2.0)
            listOf(
                DoseSplit("At sowing (basal)", "बुवाई के समय (बेसल)", first),
                DoseSplit("25-30 days after sowing (top dressing)", "बुवाई के 25-30 दिन बाद (टॉप ड्रेसिंग)", totalKg - first),
            )
        } else {
            listOf(DoseSplit("At sowing (basal)", "बुवाई के समय (बेसल)", totalKg))
        }

        val needN = need.getInt("N")
        val suppliedN = kgPerHa * fert.getDouble("N") / 100.0
        val bagKg = fert.getInt("bag_kg")
        val price = fert.getInt("price_per_bag")
        val cost = maxOf(10, pyRound(total / bagKg * price / 10.0) * 10)
        return DoseResult(
            fertilizer = fertilizer, grade = fert.getString("grade"), crop = crop, area = area, unit = unit,
            doseBy = by, needN = needN, needP = need.getInt("P2O5"), needK = need.getInt("K2O"),
            kgPerAcre = pyRound(kgPerAcre), totalKg = totalKg, splits = splits,
            timingEn = timing.getString(if (split) "split_en" else "basal_en"),
            timingHi = timing.getString(if (split) "split_hi" else "basal_hi"),
            bagKg = bagKg, fullBags = totalKg / bagKg, extraKg = totalKg % bagKg,
            pricePerBag = price, costInr = cost,
            nGap = fertilizer != "Urea" && needN > 0 && (suppliedN * 10).roundToLong() / 10.0 < N_GAP_SHARE * needN,
            nSharePercent = if (needN > 0) (suppliedN / needN * 100).roundToInt() else 0,
            priceNoteEn = table.getString("price_note_en"), priceNoteHi = table.getString("price_note_hi"),
            unitNoteEn = u.optString("note_en"), unitNoteHi = u.optString("note_hi"),
        )
    }

    companion object {
        const val MAX_ACRES = 1000.0
        const val N_GAP_SHARE = 0.9

        /** Round half to even, like Python's round(), so the app and dashboard show the same kg. */
        fun pyRound(x: Double): Int = Math.rint(x).toInt()
    }
}
