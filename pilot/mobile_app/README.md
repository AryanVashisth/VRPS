# VRPS: Android app (pilot)

Offline Android app for the six pilot models. Every model runs on the phone
with ONNX Runtime; no internet or server is needed. English and Hindi (follows
the phone's language, or the per-app language setting on Android 13+).

| Screen | Model | Farmer enters |
|---|---|---|
| Soil fertility | Module 1 | N, P, K, pH from the Soil Health Card |
| Soil moisture | Module 2 | 5 sensor readings in % (now, 15 min, 1 h, 4 h, 24 h ago) |
| Crop recommendation | Module 3 | N, P, K, pH, temperature, humidity, rainfall |
| Fertilizer | Module 4 | crop, soil type, temperature, humidity, moisture, N, P, K |
| Crop yield | Module 5 | crop, season, state, year, area, annual rainfall |
| Leaf disease | Module 6 | photo from camera or gallery |

Each screen shows the result, short advice where it applies, a warning when an
input is outside the range the model was trained on, and a "How accurate is
this?" note taken from `tests/MODEL_ACCURACY_REPORT.md`.

## Build and run

1. (Once, and after any retrain) write the self-test data, from the `pilot` folder:
   ```
   python mobile_app/tools/make_self_test.py
   ```
2. Open `pilot/mobile_app` in Android Studio, wait for Gradle sync, press Run.
   If sync fails with a JDK error, set Settings > Build Tools > Gradle > Gradle JDK to 21
   (Gradle 8.14 does not run on JDK 25).

The ONNX models are **not copied by hand**: each build copies `*.onnx`,
`schema.json` and `labels.json` from `../module_0N_*/artifacts/` into the APK
(see `syncModels` in `app/build.gradle.kts`). Retrain, rebuild, done.

## Self-test

Home > "Model self-test" runs saved inputs through the app's own model code
and compares with Python ONNX Runtime. It should end with `SUMMARY: 129/129 passed`.
From a computer:
```
adb shell am start -n org.vrps.app/.MainActivity --ez selftest true
adb logcat -s VRPS_SELFTEST
```

## Code map

```
app/src/main/java/org/vrps/app/
  MainActivity.kt          screen switching
  ml/Models.kt             model loading (ModelStore), shared result types
  ml/TabularModels.kt      modules 1-5: input building, range checks, module 2 input checks
  ml/DoseCalculator.kt     module 4 dose, top-ups and cost (same rules as src/dose.py)
  ml/Disease.kt            module 6 + LeafImage (Pillow-identical resize)
  ml/SelfTest.kt           on-device comparison with Python outputs
  ui/                      Compose screens and shared components
res/values/strings.xml     English text      res/values-hi/strings.xml  Hindi text
```

## Known limits (pilot)

- Module 2 needs 16 readings for its mean/std features; the screen asks for 5 and
  estimates the rest by straight lines. A sensor integration should pass the real
  readings to `SoilMoistureModel.predict`.
- Module 5 was trained on years up to 2016 (data to 2020), so every current year
  triggers the out-of-range note. Rajasthan is not in its training data.
- Debug APK is about 120 MB because it carries ONNX Runtime for four CPU types.
  Publish as an App Bundle (.aab) so each phone downloads only its own (~55-60 MB).
- Tested on the Android 17 emulator (x86_64). Not yet tested on a real phone.
