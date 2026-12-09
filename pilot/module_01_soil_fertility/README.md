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

Input: `float32[1,4]` in `schema.json` feature order. Output: class id + probabilities.

## Rebuild

```bash
python -m src.train
```

## Results (v2.0.0, N P K pH only)

| Metric | Value |
| --- | --- |
| Holdout accuracy | 0.981 |
| Holdout macro F1 | 0.910 |
| 5-fold CV macro F1 | 0.868 +/- 0.024 |
| ONNX vs sklearn agreement | 0.999 |

v1.0.0 also used EC, OC, S, Zn, Fe, Cu, Mn and B (macro F1 0.979). Those were dropped because the field kit does not measure them. Highly Fertile is the weak class (F1 0.77, 15 test rows).

Details: `results/metrics.json`, `docs/MODULE_01_PILOT.md`.
