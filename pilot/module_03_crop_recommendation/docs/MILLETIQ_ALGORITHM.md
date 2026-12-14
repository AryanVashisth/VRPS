# MILLETIQ recommendation algorithm (milletiq-up-1.0.0)

**MILLETIQ is a reference-matching engine, not a trained model.** It has no training data, uses no synthetic samples, and makes no accuracy claims. The code is in `src/milletiq.py`; every number it uses is in `data/millet/up_npk_reference_v1.json`, so you can change them without touching code.

## Inputs

| Input | Source on the dashboard | Unit |
|---|---|---|
| N, P, K | Arduino sensor (NPK Automation), CSV upload or manual entry | mg/kg |
| Soil pH | Sensor if it sends pH, otherwise the 6.5 default | pH |
| Temperature, humidity | Weather API (Open-Meteo) for the farm location | °C, % |
| Seasonal rainfall | `millet_config.json`, `VRPS_SEASONAL_RAINFALL_MM`, a CSV column or the form. The weather API's 30-day total is **not** used, because it is not a seasonal figure. | mm |
| Irrigated | Form, config or `VRPS_IRRIGATED`: yes / no / not specified | — |

There is no state input. Uttar Pradesh is the only reference context.

## Step 1: Check the reading

The reading is rejected, and nothing is recommended, if:
- N, P and K are all 0 (the probe isn't in soil);
- any value is missing, not a number or negative;
- pH is outside 3–10, or temperature is outside −20 to 60 °C.

## Step 2: Reference targets (mg/kg)

| `comparison_mode` | Target |
|---|---|
| `converted` (default since 6 Dec 2026) | The published kg/ha doses converted to mg/kg: N ÷ 2.24, P2O5 × 0.4364 ÷ 2.24, K2O × 0.8301 ÷ 2.24. 40:20:20 becomes 17.86 / 3.90 / 7.41 mg/kg. |
| `direct` (used on 5 Dec 2026) | The published numbers as written, without conversion: 40:20:0 becomes N 40, P 20, no K target. |

A reference value of **0** means "no target". It is not a soil requirement of zero.

## Step 3: Score each nutrient

For each nutrient with a target, take the difference `d = |reading − reference|`. With tolerance `T` (default 10 mg/kg, set in the config):

| Difference | Category (engineering label) | Similarity |
|---|---|---|
| 0–3 | very close match | 1 − 0.5·d/T (1.00 → 0.85) |
| over 3–7 | good match | (0.85 → 0.65) |
| over 7–10 | within tolerance | (0.65 → 0.50) |
| more than 10 | outside tolerance (reduced similarity) | 0.5·T/d (e.g. 0.25 at d = 20) |

The score falls smoothly with distance; there is no hard cut-off. A reading outside ±10 is still compared with the nearest reference, just with a lower score. The categories scale with T: the boundaries are 0.3T, 0.7T and T.

**For a 0 kg/ha reference** (for example K2O in proso and barnyard 40:20:0):
- no interval is built;
- the reading is not penalised;
- the dashboard shows "no target".

That nutrient's 30 % weight is shared out over the nutrients that do have a target, so N and P count 45 % each and the NPK part stays at 90 % overall.

## Step 4: Combine the scores

```
NPK similarity  = Σ(weight × similarity) / Σ(weights of compared nutrients)      (0-100)
Environment     = FAO EcoCrop cultivation suitability                             (0-100)
Match score     = 0.90 × NPK similarity + 0.10 × Environment
```

| Component | Weight |
|---|---|
| N | 30 % |
| P | 30 % |
| K | 30 % |
| Environment (pH, temperature, rainfall; humidity recorded) | 10 % |

All weights can be changed in the config.

**Environment = cultivation suitability.** Each factor is scored 1 inside the variety's optimum range and 0 outside its absolute limits, linear in between. The suitability is the weakest of temperature, soil pH and seasonal rainfall (rainfall only when a seasonal value is known). The ranges come from `millet_consolidated_v1.csv` (ICAR-IIMR first, then FAO ECOCROP). Humidity is recorded but not scored, because the sources give no numeric humidity requirement for the verified varieties.

**Rainfall and temperature can move the match score by at most 10 points**, so they never override the NPK assessment. When conditions make a crop impossible to grow (cultivation suitability below 20 %), the dashboard says so in a separate warning instead of changing the NPK result.

## Step 5: Rank

1. Every verified profile that fits the irrigation setting is scored:
   - "no" removes the irrigated profiles;
   - "yes" removes the rainfed ones;
   - "not specified" keeps both.
2. Each variety keeps its best-scoring profile.
3. Varieties are ranked by match score, then NPK similarity, then cultivation suitability.
4. **Evidence rule.** Suppose two references are equally close on the nutrients they share, and one of them also has a target (e.g. K) that the reading meets within ±T. Then that reference ranks first, even if its score is a few points lower. Example: 18/4/7 mg/kg gives pearl rainfed (40:20:20 kg/ha = 17.86/3.90/7.41 mg/kg, K 7 within ±10 of 7.41) above proso/barnyard (40:20:0). A no-target nutrient is never penalised; it simply gives no evidence. On a complete tie, an uncontested reference ranks above a contested one (barnyard 40:20:20 conflicts with three sources that give 40:20:0).
5. Proso and barnyard have the **same** UP dose (40:20:0), so their NPK similarity is always identical. The 10 % environment part orders them, and the explanation says so. If the environment is also equal, they are ordered alphabetically.

## Output

Each result contains:

- best match, top 3, and status:
  - `recommended`;
  - `weak_match` (match score below 50: far from every verified reference);
  - `invalid_input`;
- match score, NPK similarity and cultivation suitability;
- the actual readings next to each reference in kg/ha and mg/kg, with the ±T interval, difference and category;
- the environmental factors;
- an explanation;
- the source, page and verification status of the reference;
- the varieties not ranked, with the reason "UP-specific NPK reference not yet verified";
- caveats:
  - units are provisional;
  - rainfall not assessed (when no seasonal figure is given);
  - humidity not scored.

## What the score means and does not mean

- **It means:** how close the sensor's N, P and K (mg/kg) are to the published Uttar Pradesh reference numbers for each millet.
- **It does not mean:** that the soil is proven suitable, or that the crop will yield well. A soil-test value and a fertilizer dose measure different things, which is why the engine is labelled **provisional** and cultivation suitability is shown separately.
- **The old 22-crop classifier is unchanged** (`artifacts/crop_recommendation_v1.onnx`). It no longer decides or displays the recommendation. Its output is kept in `predict_one()["legacy_general_model"]` for audit only.
