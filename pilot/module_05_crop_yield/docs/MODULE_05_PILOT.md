# Module 5 pilot: crop yield

> **18 Dec 2026:** v5 is the live model: millet district yield for any year (multi-horizon pooled Extra Trees on DES 1997-2022, missing years kept as gaps, cases A-E with a state-level fallback and an explicit "insufficient data" answer). Full description, metrics and limits: module README "v5 (live)" and `results/v5/`. v4 (same data, needed 3 of the previous 5 years) is kept as `*_v4`. The notes below describe v1/v2.

## Version 2.0.0 (14 December 2026): Bajra district yield (active)

Path: `pilot/module_05_crop_yield/`. Code: `src/train.py`, `src/infer.py`, `src/compare_v1_v2.py`. Tests: `tests/test_yield_v2.py` (7).

**Why it changed.** The RI-01 "Yield Prediction" project (Streamlit, district Bajra yield) was compared with v1 on both datasets. On v1's own Bajra test rows the v1 forest had MAE 0.670 t/ha; the v2 method had 0.664 (Random Forest) and 0.580 (Extra Trees), and 0.341 vs 0.473 once three implausible ~17 t/ha rows are left out. On the district table the v2 model has MAE 311 kg/ha against 504 for a v1-style forest without the previous-year input. v2 is clearly better for Bajra, the crop that matters for this project.

**What carries the skill.** Last year's yield. Persistence alone scores MAE 0.335 t/ha on v1's table and 313.7 kg/ha on the district table, nearly the same as the model (311.2). So, as in Module 2, persistence is kept as the reference: `recommended_policy` is `report_model_with_persistence` and `infer.py` returns both values.

**Data.** ICRISAT district-level database, pearl millet rows (10,246; 260 districts with a previous year; 1967-2017), reshaped in the RI-01 project to area in ha and yield in kg/ha. One row per district and year (season "Total").

**Split.** Test = latest 20% of years (2007-2017, 2,001 rows). Model chosen on validation years 1999-2006 inside the training years. Shipped model refit on all rows afterwards, for forecasting years after 2017.

**Model.** One-hot District + Crop_Year + Area_ha + Previous_Yield_kg_ha into HistGradientBoostingRegressor (200 iterations, learning rate 0.06, L2 1.0, seed 42), the same settings as the RI-01 app. ONNX 0.46 MB with the one-hot inside the graph (v1 was 9.6 MB). The training script works around an skl2onnx 1.20 / scikit-learn 1.9 issue (a boolean tree flag) by passing it as 0/1.

**Limits.** Bajra only. District averages, not farms. No weather, soil, irrigation or management inputs. Data ends in 2017. Unknown districts still run but are flagged. 300 zero-yield rows are kept as recorded.

---

# Legacy: version 1.0.0 (all crops, state level)

Files now: `src/train_v1.py`, `src/infer_v1.py`, `artifacts/yield_v1.onnx`, `artifacts/schema_v1.json`, `results/v1/`.


## Data and split

Source: `data/raw/crop_yield.csv` (19,689 rows, all used after checks; whitespace in Crop/Season/State is stripped).

Chronological split: train `Crop_Year <= 2016` (16,440 rows), test 2017-2020 (3,249 rows; 2020 has only 37).

## Features

Crop_Year, Area, Annual_Rainfall, Crop, Season, State.

Left out: `Production` (it reconstructs Yield), `Fertilizer` and `Pesticide` (year-level rates times area, not soil or farm measurements).

Categoricals are integer codes from maps fit on the train split only, stored in `schema.json`. Unknown values get `-1`. This keeps the ONNX file at 9.6 MB instead of a wide one-hot tree model. All test rows had categories seen in training, so the unknown path is untested on real data.

## Model

`RandomForestRegressor` (100 trees, `max_depth=16`, `min_samples_leaf=5`, seed 42). Shipped model is trained on the train split only, so reported metrics match the file.

## Metrics (test 2017-2020)

| Slice | n | RF MAE | RF median AE | Crop-mean MAE |
| --- | --- | --- | --- | --- |
| All rows | 3,249 | 11.74 | 0.29 | 22.84 |
| Excluding coconut | 3,224 | 1.46 | 0.29 | 2.48 |
| Bajra (pearl millet) | 85 | 0.67 | 0.42 | 1.65 |

ONNX vs sklearn on the test set: max absolute difference 0.0013 (float32 rounding on large coconut values), relative about 2e-7.

## Honest limits

- Coconut yields are orders of magnitude above grains and account for about 88% of total absolute error. The all-rows MAE mostly measures coconut. Use the non-coconut and Bajra rows for grain use.
- Crop identity explains most of the model (importance about 0.85), then state (0.11). Year, area and rainfall add little, so this is closer to a crop/state average than a weather-responsive forecast.
- Persistence was not evaluated at the time. Evaluated on 14 Dec 2026 for Bajra (state + season lag): MAE 0.335, half of v1's 0.670.
- The Bajra slice is 85 rows. Do not read fine differences into it.
- Rainfall is a state-year figure, not field-level. Not validated on campus or farm records.

## Android

Add `onnxruntime-android`, load `model.onnx`, apply the code maps from `schema.json`, feed `float32[1,6]`, read one float. No network call is involved.
