# Android on-device inference (Module 2)

Dependency: `com.microsoft.onnxruntime:onnxruntime-android`

Bundle:

- `soil_moisture_4h_v1.onnx`
- `schema.json`
- `labels.json`

Build `float[1][9]` in schema order. Read float output.

If `recommended_policy` is `prefer_persistence_for_4h`, display or act on `lag_0` unless you intentionally show the model value for debugging.

## Input checks (same rules as `src/infer.py`)

The ONNX model does not check its input. Do these checks in the app before calling it.

Reject, do not predict:

- Any feature missing, empty, not a number, NaN or infinite (sensor read failed).
- `lag_0, lag_1, lag_4, lag_16, lag_96, mean_last_4h` outside 0-1. A value between 1 and 100 is percent: divide by 100 at the sensor step.
- `std_last_4h` below 0 or above 0.6.
- `delta_1`, `delta_4` outside -1..1.
- All six moisture levels exactly 0 (sensor disconnected).

Predict, but show "low confidence":

- Any moisture level outside the training range 0.142-0.327.
- `delta_1` not equal to `lag_0 - lag_1` (or `delta_4` to `lag_0 - lag_4`) within 0.0015.
- `delta_1` outside -0.003..0.099, or `delta_4` outside -0.011..0.167 (training range).
- `std_last_4h` above 0.055.
- Model output outside 0-1: clip it.
