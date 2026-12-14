> **6 Dec 2026:** the engine now runs in **converted** mode (kg/ha references converted to mg/kg). The cases below were run in direct mode on 5 Dec 2026; the current expectations are in `tests/test_millet.py` (e.g. 18/4/7 mg/kg → pearl rainfed, 26.79/3.9/14.82 → pearl irrigated, 18/4/40 → proso/barnyard).

# MILLETIQ: NPK combination test report (milletiq-up-1.0.0, direct mg/kg comparison, 5 Dec 2026)

**There is no accuracy figure in this report.** MILLETIQ is a reference-matching engine with no training data, so an accuracy figure would be meaningless. What this report shows is how the engine responds to different NPK readings. Every row is a real run of `src/milletiq.py`.

**Common conditions:** pH 6.5, temperature 27 °C, humidity 65 %, no seasonal rainfall (rainfall not assessed), irrigation not specified, unless the case says otherwise.

**Columns:**
- **Match:** 0.9 × NPK similarity + 0.1 × cultivation suitability.
- **NPK sim.:** similarity of the sensor's mg/kg N, P, K to the published reference numbers, compared as written (comparison_mode "direct").
- **Cultivation:** FAO EcoCrop suitability of temperature, pH and rainfall.

| # | Case | N, P, K (mg/kg) | Best match (reference) | Match | NPK sim. | Cultivation | Status | 2nd, 3rd |
|---|---|---|---|---|---|---|---|---|
| 1 | Exactly 40:20:20 | 40, 20, 20 | Pearl millet (rainfed, 40:20:20) | 100.0 | 100.0 | 100% | recommended | Barnyard millet 100.0 (=NPK), Proso millet 100.0 (=NPK) |
| 2 | Brief example (close to 40:20:20) | 42, 22, 25 | Pearl millet (rainfed, 40:20:20) | 86.5 | 85.0 | 100% | recommended (evidence rule) | Barnyard millet 91.0, Proso millet 91.0 |
| 3 | Brief example (reasonable match) | 35, 18, 15 | Pearl millet (rainfed, 40:20:20) | 82.0 | 80.0 | 100% | recommended (evidence rule) | Barnyard millet 84.2, Proso millet 84.2 |
| 4 | Exactly 40:20:0 | 40, 20, 0 | Barnyard millet (not specified, 40:20:0) | 100.0 | 100.0 | 100% | recommended | Proso millet 100.0 (=NPK), Pearl millet 77.5 |
| 5 | 40:20:0 at 22 °C | 40, 20, 0 | Proso millet (not specified, 40:20:0) | 100.0 | 100.0 | 100% | recommended | Barnyard millet 97.1 (=NPK), Pearl millet 77.5 |
| 6 | 40/20 with K 35 (15 from pearl's 20) | 40, 20, 35 | Barnyard millet (not specified, 40:20:0) | 100.0 | 100.0 | 100% | recommended | Proso millet 100.0 (=NPK), Pearl millet 80.0 |
| 7 | Exactly 60:20:40 | 60, 20, 40 | Pearl millet (irrigated, 60:20:40) | 100.0 | 100.0 | 100% | recommended | Barnyard millet 66.3, Proso millet 66.3 |
| 8 | Close to 60:20:40 | 57, 23, 44 | Pearl millet (irrigated, 60:20:40) | 85.0 | 83.3 | 100% | recommended | Barnyard millet 61.5, Proso millet 61.5 |
| 9 | 80:40:40 (no such barnyard reference) | 80, 40, 40 | Pearl millet (irrigated, 60:20:40) | 55.0 | 50.0 | 100% | recommended | Barnyard millet 28.7, Proso millet 26.9 |
| 10 | Your sensor's last reading | 17, 24, 49 | Barnyard millet (not specified, 40:20:0) | 55.8 | 50.9 | 100% | recommended | Proso millet 55.8 (=NPK), Pearl millet 54.0 |
| 11 | Your earlier December reading | 20, 28, 56 | Barnyard millet (not specified, 40:20:0) | 48.2 | 42.5 | 100% | weak match | Proso millet 48.2 (=NPK), Pearl millet 41.1 |
| 12 | Very low | 5, 5, 5 | Pearl millet (rainfed, 40:20:20) | 34.3 | 27.0 | 100% | weak match | Barnyard millet 34.3 (=NPK), Proso millet 31.4 |
| 13 | Very high | 300, 200, 400 | Barnyard millet (not specified, 40:20:0) | 12.2 | 2.4 | 100% | weak match | Proso millet 12.2 (=NPK), Pearl millet 11.9 |
| 14 | 60:20:40, rainfed only | 60, 20, 40 | Barnyard millet (not specified, 40:20:0) | 66.3 | 62.5 | 100% | recommended | Proso millet 66.3 (=NPK), Pearl millet 55.0 |
| 15 | 60:20:40, freezing 3 °C | 60, 20, 40 | Pearl millet (irrigated, 60:20:40) | 90.0 | 100.0 | 0% | recommended | Barnyard millet 56.2, Proso millet 56.2 |
| 16 | 40:20:20, seasonal rain 450 mm | 40, 20, 20 | Pearl millet (rainfed, 40:20:20) | 100.0 | 100.0 | 100% | recommended | Barnyard millet 100.0 (=NPK), Proso millet 98.3 (=NPK) |
| 17 | All zero | 0, 0, 0 | rejected: N, P and K are all 0: the probe is not reading soil (not a valid soil observation) | — | — | — | invalid | — |

## What the cases show

1. **Readings at a published reference match it** (cases 1, 4 and 7, score 100). Readings within ±10 still match well (cases 2, 3 and 8).
2. **Your brief's examples.** 42/22/25 and 35/18/15 both give **Pearl millet (rainfed, 40:20:20)**, through the evidence rule (cases 2 and 3). They are as close to 40:20:0 on N and P, and their K is also within ±10 of pearl's K target of 20.
3. **K = 0 references are not penalised.** Proso and barnyard score 100 at 40/20 whether K is 0 or 35 (cases 4 and 6). At K 35, pearl's target of 20 is 15 away, so it gets no extra evidence.
4. **Proso and barnyard always tie on NPK** (identical UP dose, 40:20:0). The environment orders them: barnyard at 27 °C, proso at 22 °C (cases 4 and 5). Tied rows are marked "(=NPK)".
5. **NPK dominates.** Freezing (cultivation 0 %) keeps the best match and lowers its score by only 10 points (case 15). The dashboard adds a separate "not suitable for growing" warning.
6. **The irrigation setting changes which references compete** (case 14 against case 7).
7. **80:40:40** matches the nearest verified reference, pearl irrigated 60:20:40, at 55. No source gives barnyard 80:40:40 (case 9).
8. **Readings far from every reference** get "weak match", and the nearest reference is still named (cases 11–13).
9. **Invalid readings are rejected** (case 17).

## Automated tests

- `tests/test_millet.py`: 17 tests. They check the published values, direct mode as the default (with converted mode still available), the categories, the evidence rule, zero-K handling, NPK dominance, irrigation filtering, that only verified varieties are ranked, invalid readings, and that the final recommendation is always a millet.
- `pilot/dashboard/tests/test_automation.py`: 49 tests, including a CSV with 5 NPK combinations where no conventional crop may be recommended, and the history and export columns.
- `pilot/dashboard/tests/frontend_live_mode_check.js`: live and manual mode on the module pages.
