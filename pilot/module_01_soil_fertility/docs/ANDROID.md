# Android on-device inference

Dependency: `com.microsoft.onnxruntime:onnxruntime-android`

Assets to bundle:

- `soil_fertility_v1.onnx`
- `schema.json` (feature order)
- `labels.json`

Input shape: `float32[1][4]` (N, P, K, ph) in schema order, N, P, K in **kg/ha**. For sensor values in mg/kg, multiply N, P, K by `npk_units.to_model["mg/kg"]` from `schema.json` (2.24). Missing values: `Float.NaN` (imputer is inside ONNX).

Outputs: class label + probability vector. Map label id with `labels.json`.

No HTTP, tunnel, or desktop bridge is required for prediction.
