# Millet data: sources, preprocessing and limits

> **Update (milletiq-up-1.0.0, 5 Dec 2026):** the recommendation now ranks millets by NPK similarity to **verified Uttar Pradesh fertilizer references**. These are in `up_npk_reference_v1.json` and documented in `UP_NPK_REFERENCES.md`; the method is in `../../docs/MILLETIQ_ALGORITHM.md`. The ranges below are still used for the 10 % environmental part and for cultivation suitability. The synthetic data and the multi-state fertilizer table were moved to `../../backup/retired_synthetic_ml_2026-12-05/`, and nothing in the project uses them.

This folder holds the data behind the millet recommendation.

| File | What it is | Real or synthetic |
|---|---|---|
| `millet_consolidated_v1.csv` | **Consolidated millet dataset.** One row per variety (8): optimum and absolute ranges for temperature, seasonal rainfall and soil pH; suitable and unsuitable soils; water and humidity notes; crop duration; IIMR fertilizer doses. Every value has its source and page. | Real (published requirements) |
| `up_npk_reference_v1.json` | **MILLETIQ Uttar Pradesh NPK references** (verified doses, tolerance, weights, unit conversion). See `UP_NPK_REFERENCES.md`. | Real (published) + settings |
| `sources/ecocrop_millets_extract.csv` | The unmodified FAO ECOCROP rows for the 8 species (plus sweet sorghum). | Real (database extract) |
| `millet_config.json` | Site settings: seasonal rainfall, soil type, state, irrigated. Empty by default. | Settings |
| `synthetic/millet_npk_synthetic_v1.csv` | **Synthetic** millet NPK dataset (16 Dec 2026): 3,000 rows generated from the verified UP doses and the ranges above, for training a model later. Not used by MILLETIQ. See `synthetic/README.md`. | **Synthetic** |

## Why there is no "real observations" table

No public dataset gives per-sample N, P, K, pH, temperature, humidity and rainfall for these 8 millet varieties. I searched ICAR, IIMR, FAO and Kaggle on 5 Dec 2026.

- The widely used Kaggle "Crop Recommendation" set (the one this module was trained on) has 22 crops and **no millet**.
- Other Kaggle sets treat "millet" as a single label.
- The Crop Yield data in `module_05_crop_yield` has real Bajra, Jowar, Ragi and "Small millets" records. It has only state-level annual rainfall, no soil values, and the small millets are not split by variety.

What does exist is each variety's published **requirement ranges**. These are what the engine uses. No observations were invented, and no rows were duplicated.

## Sources

| Key | Source | Used for |
|---|---|---|
| S1 | ICAR-IIMR (2024). *Latest Millet Production and Processing Technologies.* https://www.millets.res.in/farmer/2024/1Latest-Millet-Production-and-Process-Tech.pdf (link provided by the project owner) | Climate, soils and fertilizer doses (general and state-wise) for all 8 crops |
| S2 | ICAR-IIMR. *Recommended Package of Practices: Foxtail Millet.* https://www.millets.res.in/technologies/2-Recommended_Package_of_Practices-Foxtail_Millet.pdf (link provided by the project owner) | Foxtail state-wise fertilizer doses, split N application, sowing seasons |
| S3 | Gangaiah, B. and C. Tara Satyavathi, ICAR-IIMR (2025; ISBN 978-93-94673-53-3; earlier notes said 2026 because of the web address). *Good Agricultural Practices (GAP) Manual for Sustainable Millets Production in India.* https://www.millets.res.in/pub/2026/GAP-English.pdf | Climate, soil and pH requirements per crop; fertilizer doses |
| S4 | ICAR-IIMR (2020). *Latest Millets Production and Processing Technologies.* https://www.millets.res.in/farmer/Latest_Millet_English_Full_Book_2020.pdf | Foxtail rainfall (cross-check) |
| S5 | FAO ECOCROP database (2,568 species), OpenCLIM copy `EcoCrop_DB.csv`, commit ea43ecd: https://github.com/OpenCLIM/ecocrop. Catalogue: https://cgiar-climate-data-hub.github.io/catalog/ecocrop/ | Absolute (tolerable) limits for all 8 crops; values the IIMR documents do not give |
| S6 | University of Florida IFAS Extension, *SS-AGR-337 / AG347: Pearl Millet (Pennisetum glaucum): Overview and Management.* https://ask.ifas.ufl.edu/publication/AG347 | Pearl millet optimum pH (6.0–7.0) |
| S7 | USDA Soil Survey Manual, soil reaction (pH) classes | pH class names; "neutral" = 6.6–7.3 |
| S8 | Muhr et al. (1965), Indian soil test ratings for available N, P, K (kg/ha) | NPK low/medium/high ratings |

"pdf p.N" in the CSV means the page number of the PDF file, which differs from the printed page number.

## Preprocessing and rules

1. **Units.** Temperature in °C (growing-season air temperature). Rainfall in mm per growing season or year, as the sources state it. Soil pH in pH units. Fertilizer in N:P2O5:K2O kg/ha.
2. **Which value is used.** For the optimum ranges, IIMR documents come first (S1 and S2, the project owner's links, then S3 and S4), then ECOCROP (S5). Absolute limits come from ECOCROP unless an IIMR document states a cultivable limit.
3. **When IIMR documents disagree, the optimum covers both stated ranges.** Examples:
   - pearl millet rainfall: S1 says 350–500 mm, S3 says 500–600 mm, so 350–600 mm is used;
   - pearl millet temperature: 20–28 °C and 25–30 °C, so 20–30 °C;
   - finger millet temperature: S1 gives both 26–30 °C and 28–32 °C, so 26–32 °C;
   - foxtail rainfall: 350–500 mm and 500–750 mm, so 350–750 mm.

   For barnyard rainfall, the IIMR range (300–400 mm) and the ECOCROP range (500–750 mm) are joined the same way.
4. **ECOCROP values that contradict IIMR are not used:**
   - kodo millet: ECOCROP gives optimum rainfall of 1000–1600 mm with an absolute minimum of 800 mm, while IIMR says kodo thrives on 400–500 mm. The 400 mm optimum edge is used as a hard limit.
   - kodo millet: ECOCROP's maximum temperature of 33 °C is below IIMR's 25–35 °C optimum. 40 °C (from IIMR) is used.
   - barnyard millet: ECOCROP's absolute rainfall minimum of 450 mm is above the IIMR optimum. The 300 mm edge is used as a hard limit.
   - pearl millet: ECOCROP's pH optimum of 5.0–6.5 conflicts with IIMR ("sensitive to acidic soils"), so S6 is used instead.
5. **Hard limits.** Where no credible absolute limit exists, the optimum edge is used as a hard limit. Below or above it the score is 0, so no tolerance is invented.
6. **Humidity and soil type are not scored.** The sources give numbers only for sorghum (RH 80–85 %, S1). Soil type is shown as a match against the IIMR soil lists.
7. **NPK.** Sensor readings are assumed to be mg/kg and converted to kg/ha (× 2.24, 0–15 cm soil layer, bulk density 1.5 g/cm³). They are then rated low/medium/high (S8). N, P and K never reduce suitability, because fertilizer can correct them. They adjust the IIMR fertilizer dose instead: low +25 %, medium unchanged, high −25 %. This is the common soil-test adjustment rule; check it against the local Soil Health Card. **The sensor's units are unconfirmed**, so the ratings are indicative.

## Synthetic data (retired 5 Dec 2026, no longer used)

- **Generator** (`src/train_millet.py`, `trapezoid-rejection-v1`, seed 42): for each variety and each factor (pH, temperature, seasonal rainfall), values are drawn so their density follows that variety's suitability trapezoid: flat over the optimum, falling linearly to zero at the absolute limits. ECOCROP's very long rainfall tails are capped at 2,500 mm for sampling.
- **Not included:** N, P, K and humidity, because the sources give no per-variety values for them.
- **Kept separate:** the synthetic samples were never mixed with the real 22-crop dataset. They are now archived in `../../backup/retired_synthetic_ml_2026-12-05/data/millet/synthetic/`.
- **What the metrics mean:** a model trained on these samples learns the documented ranges, nothing more. Its test metrics measure consistency with those ranges, not accuracy on real farms.

## Known limitations

- **Pearl millet pH is from non-Indian sources.** The only numeric pH optimums for pearl millet are S6 (USA, 6.0–7.0) and S5 (5.0–6.5). Alkaline Indian bajra soils (pH 7.8–8.3) therefore score lower than farmers' experience suggests. This should be checked against Indian field data.
- **Little millet, kodo and barnyard pH, and little millet climate, rely on ECOCROP.** IIMR gives no numbers for these. IIMR does say little millet tolerates some salinity and alkalinity, so ECOCROP's pH maximum of 7.0 for little millet may be conservative.
- **The current temperature is only a proxy for the growing season.** A December reading does not describe the kharif season.
- **Rainfall needs a seasonal figure.** The weather API's 30-day total cannot be compared with seasonal requirements. Without a seasonal value, rainfall is reported as "not assessed".
