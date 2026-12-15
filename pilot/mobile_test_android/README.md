# VRPS model test app (Android)

A small Android app that loads all six pilot ONNX models on the phone, runs test
inputs through them, and checks each answer against what Python ONNX Runtime
gives for the same input. It proves the models run on-device; it is not the
farmer app.

## Run it

1. From the `pilot` folder, copy the models and write the test cases into the app:
   ```
   python mobile_test_android/tools/make_test_cases.py
   ```
   Re-run this after any model is retrained.
2. Open `mobile_test_android` in Android Studio and press Run, or from this folder:
   ```
   gradlew assembleDebug
   adb install -r app/build/outputs/apk/debug/app-debug.apk
   ```
3. The app runs every test on start and ends with `SUMMARY: n/n passed`.
   The same lines go to logcat: `adb logcat -s VRPS_TEST`.

Gradle 8.14 needs JDK 17-24 (Android Studio's bundled JDK 25 is too new for it;
set Gradle JDK to 21 in Android Studio settings if the sync fails).

## What an app has to do per module

| Module | Input to the ONNX model | App-side work |
|---|---|---|
| 1 Soil fertility | float[1,4] N, P, K, pH | none |
| 2 Soil moisture | float[1,9] lags and stats | build features from the sensor history; port input checks from `infer.py` |
| 3 Crop recommendation | float[1,7] | none |
| 4 Fertilizer | 6 float[1,1] + 2 string[1,1] (Soil Type, Crop Type) | needs string tensor support (native Android has it) |
| 5 Crop yield | float[1,6] | map Crop / Season / State to codes from `schema.json`, unknown = -1 |
| 6 Disease | float[1,3,224,224], 0-1 | EXIF-rotate, Pillow-style bilinear resize, /255, CHW (see `LeafImage.kt`) |

Use the full `onnxruntime-android` package: models 1-5 use `ai.onnx.ml` operators
that the reduced mobile build leaves out.

`LeafImage.kt` copies Pillow's resize. `Bitmap.createScaledBitmap` gives
different pixels when shrinking a large photo, and so slightly different
probabilities from what the model was trained on.
