# Pilot Module 1: Soil fertility (Android-ready)

Classifies soil as **Less Fertile / Fertile / Highly Fertile** from 4 features: **N, P, K** (live from the USB NPK sensor) and **pH** (entered by hand).

Inference uses **ONNX Runtime only** (on Android: `onnxruntime-android`). No server, bridge, or tunnel is required for prediction. Preprocessing is inside the ONNX graph.

## Quick start

```bash
cd pilot/module_01_soil_fertility
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.infer
```

## Ship to Android

Copy these files into the app assets:

- `artifacts/soil_fertility_v1.onnx`
- `artifacts/schema.json`
- `artifacts/labels.json`

Input: `float32[1,4]` in `schema.json` feature order, with N, P, K in kg/ha. Output: class id + probabilities.

## Rebuild

```bash
python -m src.train
```

## Units

The model works in **kg/ha**, the Soil Health Card unit. NPK sensors report **mg/kg**. Send the raw values with their unit and the module converts them once:

```python
model.predict_one({"N": 130, "P": 10, "K": 150, "ph": 7.0, "npk_unit": "mg/kg"})  # -> 291, 22, 336 kg/ha
```

- kg/ha = mg/kg x 2.24 (top 15 cm of soil at normal bulk density; sandy or heavy soils differ a little). pH is never converted.
- `npk_unit` defaults to `kg/ha`. The factors live only in `artifacts/schema.json` (`npk_units`); `infer.py` and the Android app both read them there.
- Do not convert before calling the module. Negative values, an unknown unit, or N = P = K = 0 raise `ValueError`.

## Results (v3.0.0)

| Metric | Value |
| --- | --- |
| Holdout accuracy | 0.955 |
| Holdout macro F1 | 0.847 |
| 5-fold CV macro F1 | 0.846 +/- 0.027 |
| ONNX vs sklearn agreement | 1.000 |

v2.0.0 scored higher (accuracy 0.981), but on easier, partly wrong data: 2,157 card rows had N = 0 because N was not measured, and 600 crop-table rows were on a different scale. Both are gone in v3, so the two scores are not comparable. Highly Fertile is the weak class (8 of 13 test rows right).

Details: `results/metrics.json`, `docs/MODULE_01_PILOT.md`.
