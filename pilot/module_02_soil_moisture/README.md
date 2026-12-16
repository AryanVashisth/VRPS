# Pilot Module 2: Soil moisture (4-hour ahead, Android-ready)

Predicts Port 1 volumetric water content **4 hours ahead** from recent sensor lags.

Inference uses **ONNX Runtime only** (`onnxruntime-android` on phone). No bridge or tunnel for prediction.

## Honest result (v1.0.0)

**Persistence still wins on MAE.** The shipped Ridge ONNX model is available for the pipeline API, but `schema.json` sets `recommended_policy` to `prefer_persistence_for_4h`. `infer.py` returns both the model value and the persistence value.

| Model | MAE | RMSE | R2 |
| --- | --- | --- | --- |
| Persistence | 0.00214 | 0.00860 | 0.946 |
| Ridge (shipped ONNX) | 0.00249 | 0.00859 | 0.946 |
| Random forest | 0.00290 | 0.00906 | 0.940 |

## Quick start

```bash
cd pilot/module_02_soil_moisture
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.infer
```

## Ship to Android

- `artifacts/soil_moisture_4h_v1.onnx`
- `artifacts/schema.json`
- `artifacts/labels.json`

Input: `float32[1,9]` in schema feature order.

## Data

Zenodo `10.5281/zenodo.20665025`, Port 1, 15-minute series. Chronological 80/20 split. Rainfall/irrigation not joined in v1.

## v2.0.0 (16 Dec 2026): manual soil moisture log

There is no soil moisture sensor yet, so readings are typed in by hand. `src/manual_log.py` adds:

- **Only real observations are stored** (`source` = `manual` now, `sensor` later), in SQLite (`pilot/dashboard/data/moisture_log.db`). Duplicate times are rejected; values outside 0-100 % are rejected; sudden rises/falls are flagged for confirmation, never dropped.
- **4-hour monitoring log is derived, not stored.** Each slot (local 00/04/08/12/16/20 h) shows the latest real reading, or an **estimate** (carried forward, labelled, with an error band) when no reading arrived, or "no estimate" after 24 h. Estimates are never written back as data.
- **Forecast = persistence + error band**, capped at 24 h. Evidence: `python -m src.backtest_manual` sub-samples the real Zenodo series at a 4-hourly and an irregular (4-12 h, 15 % missed) schedule. Damped-trend extrapolation was tuned on the training period and the tuning chose zero trend at every horizon, i.e. persistence (`results/manual_backtest.json`).

| 30 cm, readings every 4 h, test period | 4 h | 8 h | 12 h | 24 h |
| --- | --- | --- | --- | --- |
| Persistence MAE (% VWC points) | 0.205 | 0.372 | 0.516 | 0.916 |
| Persistence RMSE | 0.856 | 1.265 | 1.569 | 2.242 |
| R2 | 0.947 | 0.883 | 0.819 | 0.639 |

- **Trend** is descriptive: least-squares slope of real readings in the last 24 h (3+ readings over 6+ h, restarted after irrigation/rain).
- **Status Low / Moderate / High** uses FAO-56 depletion: Low when more than p = 0.55 of available water is used (FAO-56 Table 22, millet); High at or above field capacity. Soil presets are only the FAO-56 values we could cite (loamy sand 15/6, silt 32/15, silty clay 35/23 % FC/WP); other soils take user-entered FC/WP.
- **Future sensor:** post readings with `source="sensor"` (`POST /api/moisture/readings`). With dense 15-minute sensor data, `sensor_features_v1()` builds the v1 ONNX inputs from real readings only (no gap filling).

Limits: error bands come from an Italian olive field at 30 cm, not a millet field; handheld meters need calibration to the soil; `src/train.py` for the v1 ONNX model is still a placeholder (the v1 model cannot be rebuilt from this repo).

Tests: `python -m pytest tests` (13).
