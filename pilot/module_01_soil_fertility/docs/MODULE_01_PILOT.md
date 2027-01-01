# Module 1 pilot: design and deployment notes

Date: 14 November 2026  
Version: 3.0.0 (25 December 2026: kg/ha only, unit conversion, false zeros removed)  
Path: `pilot/module_01_soil_fertility/`

## Goal

Deliver a soil-fertility classifier that can run on an Android phone offline, and that fits the first slot of the end-to-end VRPS pipeline (sensors/forms -> model -> farmer-readable result).

## Why ONNX (not sklearn pickle, not Torch)

| Option | On Android without a bridge? |
| --- | --- |
| scikit-learn `.joblib` | No native runtime |
| PyTorch | Heavy; needs conversion |
| TensorFlow Lite | Possible, but RF export is awkward |
| **ONNX + onnxruntime-android** | Yes. Small CPU runtime, same file on phone and laptop |

Training stays in scikit-learn. The shipped artifact is ONNX. The Python `src/infer.py` API mirrors what the Android app should call.

## Data (India-first)

Combined processed file: `data/processed/soil_fertility_india_v1.csv` (3,133 rows after cleaning, N, P, K in kg/ha).

1. **India Soil Health Card, Ahmedpur, Latur, Maharashtra** (project-mitti public export)  
   Parsed N, P, K, pH. Fertility labels from SHC L/M/H status on N, P, K.
2. **Public labeled soil fertility table** (deduplicated; original Module 1 labels 0/1/2).
   Its unit is not stated. Kept as kg/ha because its ranges look like the card data (median N 257, K 475). Confirm with the original source.

Removed in v3.0.0:

- **600 crop-recommendation rows**: a different, undocumented scale (median N 37, K 32), labelled with their own bands.
- **Rows with N, P or K = 0**: 0 means "not measured". The N = 0 card rows do have organic carbon, so N cannot be zero, and their label came from that false "low".
- **2 card rows with P above 200 kg/ha** (up to 1074): typing errors.

### Important honesty note

Most India SHC labels are **derived from nutrient status codes**, not a separate lab fertility grade. The model is strong at recovering that structure. Pilot use is valid for nutrient-status style fertility. Campus sensor validation is still required before claiming field accuracy.

## Features (fixed order)

`N, P, K, ph`

N, P, K come live from the USB NPK sensor (dashboard serial reader) in mg/kg and are converted to kg/ha (x 2.24) inside `infer.py`; factors in `schema.json`. pH is entered by hand. EC, OC, S, Zn, Fe, Cu, Mn and B were removed in v2.0.0.

Do not reorder. Android and Python must use `schema.json`.

## Model

Pipeline inside ONNX:

1. Median imputer  
2. Standard scaler  
3. RandomForestClassifier (200 trees, max_depth=12, min_samples_leaf=3, class_weight=balanced, seed=42)

## Metrics

Holdout (20%, stratified, seed 42):

- Accuracy 0.955  
- Macro F1 0.847  
- Highly Fertile: F1 0.62 on 13 test rows (weakest class)  
- Lab-labelled rows only: 84.8% of 164

5-fold CV macro F1: 0.846 +/- 0.027  
ONNX label agreement with sklearn on the holdout: 100%

## End-to-end pipeline slot

```
USB NPK sensor (N, P, K in mg/kg) + manual pH  -> x 2.24 to kg/ha -> 4 floats
        |
        v
schema.json feature order
        |
        v
soil_fertility_v1.onnx  (on-device)
        |
        v
{fertility_id, fertility, confidence, probabilities}
        |
        v
Later: decision engine (other modules attach here)
```

## Android integration sketch

1. Add `onnxruntime-android` dependency.  
2. Load `soil_fertility_v1.onnx` from assets.  
3. Build `float[1][4]` in schema order (use NaN for missing; imputer is in-graph).  
4. Read label output and probability output.  
5. Map id through `labels.json`.

No HTTP call is required for inference.

## Limits / next hardening

- Add more Indian districts (full SHC extracts when open download is available).  
- Compare campus sensor readings with lab tests of the same soil; 2.24 is an average factor.  
- Keep Highly Fertile monitoring: still the smallest class.  
- Do not reintroduce server-side inference for the pilot phone path.
