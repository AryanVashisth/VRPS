# Pilot Module 5: Millet yield, district level

> **Update 18 Dec 2026: v5 is now the live model.** It estimates the **district yield (kg/ha) of Bajra, Jowar, Ragi and Small millets for any year** (records end in 2022-23; 2028, 2030 or 2035 work), copes with missing years, and says plainly when there is not enough data. v4 is kept as `src/train_v4.py` / `src/infer_v4.py` / `artifacts/schema_v4.json`; v2 (`*_v2`) is still used by the Android app.

## v5 (live)

**Read this first**

- Data: government district crop statistics (DES, 1997-98 to 2022-23; 35,273 rows, 693 districts, 33 states) and IMD gridded rain. Nothing is typed in by hand. `src/data_v5.py` flags rows instead of deleting them: `ok` 31,449, `small_area` (<10 ha) 3,500, `missing_production` 301 (kept as missing, never 0), `implausible` 23 (above 4x the district's own median and above 4,000 kg/ha with no same-year support from a neighbouring district, or above 12,000 kg/ha). 67 recorded zero yields are kept as zero. Audit: `results/v5/data_audit.json`.
- Missing years are never filled. The model is one pooled **multi-horizon** model: from the records up to an origin year T it predicts year T+h (h = 1-15) as a change from the series' recent mean (the last 5 usable records). Its inputs describe what is actually there: number of records, gap since the last record, recent level and spread, trend, the state's level and trend, area, and rain as % of normal.
- Evidence used (cases): **A** district with 10+ records in the 15 years before the origin and a recent record; **B** 3-9 records or a long gap; **C** 1-2 records (leans on state context); **D** no usable district record, so the same model is run on the state series (area-weighted from the state's district records) and labelled "state-level evidence"; **E** no usable record in the state either, so the answer is `status: "insufficient_data"` and no number.
- Years after 2022 are forecasts from the 2022 origin. Beyond 15 years the 15-year estimate is shown with a warning and no error figure. For years inside the records only earlier years are used, and the DES record for that year is shown beside the estimate.
- Rain: a value you give is used; otherwise normal rain (future rain is not known and is not invented). Known rain barely helps (MAE 356.1 vs 357.0).
- Production = shown yield x area (the area you give, else the last recorded district area; for case D you must give the area).

**Validation and test (chronological, district rows, forecast mode)**

| | MAE kg/ha | RMSE | R² | WAPE % | MAPE % (non-zero) |
|---|---|---|---|---|---|
| Model (Extra Trees) | **357.0** | **530.0** | **0.556** | **27.9** | 54.4 |
| Recent mean (last 5 records) | 367.8 | 546.8 | 0.528 | 28.8 | 45.7 |
| Last usable record | 386.5 | 582.6 | 0.464 | 30.2 | 48.7 |
| Historical mean | 397.5 | 581.6 | 0.466 | 31.1 | 45.1 |
| Historical linear trend | 469.9 | 760.5 | 0.086 | 36.8 | 57.4 |

Test: rolling origins 2007, 2011, 2014, 2018, each refit on earlier targets, scored on targets 2012-2022 (36,160 predictions). The model was chosen on a separate validation (origin 2005, targets 2006-2011): Extra Trees 261.3, Random Forest 262.8, XGBoost 265.1, HistGradientBoosting 268.8, Ridge 285.9; best baseline 287.3.

- By horizon (model / recent mean): 1 yr 260 / 264, 2-3 yrs 328 / 333, 4-6 yrs 353 / 351, 7-10 yrs 391 / 395, 11-15 yrs 398 / 453.
- By evidence: 10+ records 328 / 336, 3-9 records 397 / 424, **1-2 records 477 / 462 (recent mean better)**; case D (state evidence predicting district actuals) 407 vs 357 with the district's own records.
- By crop: Bajra 398 / 449, Small millets 216 / 237, **Jowar 425 / 411 and Ragi 335 / 317 (recent mean better)**.
- MAPE is higher for the model than for the means: it is trained for absolute error in kg/ha, so low-yield series get larger relative errors. Use MAE / WAPE as the headline.
- The dashboard shows, for each answer, the typical error and an 80% range measured on these test predictions for the same evidence level and horizon (`artifacts/schema.json` -> `reliability`).

```python
from src.infer import CropYieldModel
m = CropYieldModel()
m.predict_one({"Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan", "District": "Jaipur", "Crop_Year": 2028})
# {status: "ok", yield_pred: 2062.7, case: "A", historical_mean_kg_ha: 1331.2, persistence_kg_ha: 1778.3,
#  horizon: {years_ahead: 6, ...}, reliability: {typical_abs_error_kg_ha: 329.7, range_80pct_kg_ha: [1128, 2913]},
#  history: [...DES rows with flags...], messages: [...], production_tonnes_estimate: ..., ...}
```

**Rebuild v5**

```bash
python -m src.fetch_des_millets                     # DES district APY -> data/raw/des_millets_district.csv (needs truststore for the DES certificate)
python -m src.build_dataset_millets --geocode       # district coordinates (+ data/raw/des_district_coords_manual.csv)
python -m src.build_dataset_millets --imd DIR       # DIR = IMD 0.25 deg yearly .grd files 1991-2023 (not in the repo)
python -m src.data_v5                               # flags + audit -> data/processed/millets_district_v5.csv
python -m src.train                                  # validation, rolling test, ONNX export (~10 min)
python -m pytest tests -q                            # v5 + v4 + v2/v1 tests
```

**Files:** `artifacts/yield_v5.onnx` (42 MB, 21 float32 inputs + `crop_season`; output = change from the recent mean), `artifacts/history_v5.json` (every DES row per series with its flag, normal rain, state series), `artifacts/schema.json`, `results/v5/` (validation, test report, reliability, test table, data audit), `src/features_v5.py` (shared by training and inference; ONNX agrees with scikit-learn to 0.00025 kg/ha).

**Limits:** district averages, not farms. Long-range forecasts carry forward the 1997-2022 pattern (mostly rising yields), so 10-15-year values climb; they were better than the baselines on 2012-2022 but the future may differ. No soil, irrigation, price or variety inputs. Jowar, Ragi and very sparse series: the recent mean (shown beside the estimate) did slightly better. The ONNX file is 42 MB, so the Android app stays on v2.

---

## v4 (legacy, 18 Dec 2026)
**Read this first**

- Millets only, one model for all four (it beat one model per crop on validation). District averages, not farms.
- Inputs a user gives: crop, season, state, district, year. Area and season rain are optional (blank = last recorded area, normal rain). The district's past yields come from `artifacts/history_v4.json`.
- The model predicts the change from the district's 5-year average. The answer always shows the 5-year average and last year's yield beside it.
- Test 2019-2022 (2,423 district-seasons, never used for choosing): **MAE 250.6 kg/ha** vs 5-year average 269.4 and last year's yield 284.7 (bootstrap by district: -18.8 kg/ha vs the 5-year average, 95% CI -23.5 to -14.1).
- By crop (model / 5-year average): Bajra 271 / 292, Jowar 295 / 323, Ragi 193 / 195 (no real gain), Small millets 160 / 169.
- Seasonal rain barely helps (the same accuracy with normal rain), so the estimate is usable at sowing. Needs 3 of the previous 5 years recorded. Records end in 2022-23: later years use the latest recorded years (flagged).

```python
from src.infer_v4 import CropYieldModel
m = CropYieldModel()
m.predict_one({"Crop": "Bajra", "Season": "Kharif", "State": "Rajasthan", "District": "Jaipur", "Crop_Year": 2023})
# {yield_pred: 1950.4, unit: "kg/ha", avg5_kg_ha: 1852.0, persistence_kg_ha: 1778.3, persistence_year: 2022, ...}
m.options()   # crops, seasons per crop, districts per state
```

Misspelt names get suggestions ("Tumakuru" -> "Did you mean: Tumkur?").

**Rebuild v4**

```bash
python -m src.fetch_des_millets                     # DES district APY, 4 millets -> data/raw/des_millets_district.csv
python -m src.build_dataset_millets --geocode       # district coordinates (+ data/raw/des_district_coords_manual.csv)
python -m src.build_dataset_millets --imd DIR       # DIR = IMD 0.25 deg yearly .grd files 1991-2023 (not in the repo)
python -m src.train_v4                               # v4 model choice, test, ONNX export (schema_v4.json, results/v4/)
python3 -m unittest discover -s tests -v             # v4 + legacy v2/v1 tests
```

IMD files: https://www.imdpune.gov.in/cmpg/Griddata/Rainfall_25_Bin.html (POST `rain=<year>` to `rainfall.php`, ~25 MB per year).

**Files:** `artifacts/yield_v4.onnx` (0.36 MB; inputs: 9 float32 features + `crop_season` string, output: change from the 5-year average), `artifacts/history_v4.json` (1.2 MB, 3,225 crop-season-district series), `artifacts/schema.json`, `results/metrics.json` (summary), `results/v4/metrics.json` and `results/v4/model_table.csv` (all models, by crop, year and rain), `src/features_v4.py` (shared by training and inference; ONNX agrees with scikit-learn to 0.0001 kg/ha).

**Data:** 14,636 district-seasons used (area >= 500 ha, yield <= 6,000 kg/ha), 476 districts in 28 states; DES agrees with ICRISAT within 0.5% (median) where they overlap (1997-2017).

---

## v2 (legacy, 14 Dec 2026): Bajra, ICRISAT district data

**Read this first**

- Bajra (pearl millet) only. Other crops are no longer predicted (use v1 if needed).
- Last year's yield and the year (the long-term upward trend) carry the skill; district and area add little (`results/v2_analysis.json`). On its own ("persistence") it is almost as good as the model: test MAE 313.7 vs 311.2 kg/ha. `infer.py` returns both and the dashboard shows both.
- District averages, not farms. No rainfall, soil, irrigation or management inputs.
- Data ends in 2017. Use the district's latest known yield as `Previous_Yield_kg_ha`.

## Quick start

```bash
cd pilot/module_05_crop_yield
python3 -m venv .venv && source .venv/bin/activate   # do not commit .venv
pip install -r requirements.txt
python -m src.infer_v2                                # legacy v2 demo: Jaipur, Agra and an unknown district
```

```python
from src.infer_v2 import CropYieldModel
m = CropYieldModel()
m.predict_one({"District": "Jaipur", "Crop_Year": 2018, "Area_ha": 449220, "Previous_Yield_kg_ha": 1454.3})
# {yield_pred: 1362.0, unit: "kg/ha", yield_t_ha, persistence_kg_ha: 1454.3, known_district: True, ...}
m.last_observed("Jaipur")   # latest year, yield and area in the data for that district
```

Unknown district names still run (the district one-hot is all zeros) and come back with `known_district: False` and a warning.

## Ship to Android

Copy `artifacts/yield_v2.onnx` (0.46 MB) and `schema_v2.json` (the app build script reads `schema_v2.json`). Inputs: `District` as `string[1,1]`; `Crop_Year`, `Area_ha`, `Previous_Yield_kg_ha` as `float32[1,1]` each. The district one-hot is inside the ONNX graph. Output: one float, kg/ha.

## Rebuild

```bash
python -m src.train_v2         # legacy v2: writes yield_v2.onnx, schema_v2.json, manifest_v2.json, results/v2/metrics.json
python -m src.compare_v1_v2    # old vs new on both datasets -> results/v1_vs_v2_comparison.json
python -m src.analysis_v2       # ablation, error by year and by yield level -> results/v2_analysis.json
python -m src.train_v1         # legacy v1 only (yield_v1.onnx, schema_v1.json, results/v1/)
python3 -m unittest discover -s tests -v
```

## Data

`data/raw/bajra_district_icrisat.csv`: the 10,246 pearl millet rows of the ICRISAT district-level database, as reshaped in the RI-01 "Yield Prediction" project (area in ha, yield in kg/ha, one row per district and year). 9,979 rows have a previous year. 300 rows with yield 0 are kept as recorded. `production_tonnes` is never used as an input (it leaks yield).

## Results (v2.0.0, test years 2007-2017 = latest 20%, 2,001 rows)

Model chosen on validation years 1999-2006 (Gradient Boosting 254 < Extra Trees 260 < Random Forest 266 kg/ha), not on the test years.

| Model | MAE kg/ha | RMSE | R² |
| --- | --- | --- | --- |
| **v2 Gradient Boosting (shipped)** | **311.2** | **468.9** | **0.530** |
| Persistence (last year's yield) | 313.7 | 527.8 | 0.405 |
| Random Forest | 325.5 | 484.8 | 0.498 |
| Extra Trees | 329.1 | 488.6 | 0.490 |
| v1-style forest (no previous year) | 503.7 | 684.2 | 0.000 |
| District mean | 582.5 | 764.3 | -0.248 |

The model makes fewer large errors than persistence (RMSE 469 vs 528), but persistence is closer on 54% of rows. ONNX agrees with scikit-learn to 0.0005 kg/ha.

## v1 vs v2

Same test on v1's own table (`crop_yield.csv`, test 2017-2020, 83 Bajra rows with a previous year; t/ha):

| Model | MAE | MAE without 3 Chhattisgarh rows of ~17 t/ha |
| --- | --- | --- |
| v1 all-crop forest | 0.670 | 0.473 |
| v2 method, Random Forest | 0.664 | 0.341 |
| v2 method, Extra Trees | 0.580 | n/a |
| Persistence | 0.335 | 0.272 |

On that small state table (408 training rows) Gradient Boosting does badly (MAE 1.91), which is why v2 is trained on the district table, where it wins on validation. Full numbers: `results/v1_vs_v2_comparison.json`, `results/model_comparison_v2.csv`, `docs/MODULE_05_PILOT.md`.
