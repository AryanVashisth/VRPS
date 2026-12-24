# VRPS Field App

## Version 1.2.0 (16 Dec 2026): a better leaf-disease answer

Four additions to the disease tool. The model itself is unchanged (module 6 v2.1.0); everything here runs on the phone, offline, and sends nothing anywhere.

- **The photo is checked before the model runs.** Sharpness, brightness, glare and how much of the frame the leaf fills are measured on the same 224x224 the model sees. A photo that fails gets one clear instruction ("तेज़ धूप की चमक पत्ती पर पड़ रही है...", "पत्ती के पास जाकर फ़ोटो लें...") instead of a disease name. The limits come from `artifacts/quality.json`, calibrated on the 11,532 training photos; a leaf that is too far away is never allowed through, because that is the case where the model quietly says "no millet". Reasoning and measurements: `module_06_pearl_millet_disease/README.md`.
- **"Where the app looked".** A Grad-CAM heatmap is drawn over the photo, computed in the browser from `models/cam_weights.f32` and the model's third output. No extra network pass: the 224x224 is prepared once and reused for the model, the quality check and the overlay.
- **Advice after the answer.** What the disease is, what weather favours it and what to do, in Hindi and English, from `artifacts/disease_advice.json`. Every treatment line names its source (TNAU Agritech, the TNAU December 2026 forecast, the TNAU monsoon alert, ICRISAT Information Bulletin 89), the sources are listed in the app, and a line asks the farmer to confirm doses with the local KVK.
- **Disease risk from the weather, no photo needed.** "रोग का खतरा देखें" counts the forecast hours that fall inside each disease's published weather window and reports low / moderate / high for the next 7 days, with the window shown. It needs a saved farm location; without one it says so. It always says the weather suits the disease, never that the disease is present.

## Version 1.1.0 (16 Dec 2026): farmer design

- **Hindi first, English one tap away.** The first launch asks for the language; the header button and Settings switch it. Model labels (millets, fertilizers, soils, crops, diseases) are shown in Hindi; detailed engine notes stay in English under "More details".
- **Question tiles on the home screen** ("कौन सा मिलेट बोएं?", "क्या पत्ती में रोग है?", ...), large inputs with a number keypad, one main button per screen, and one big answer card per result. Technical numbers are folded under "और जानकारी / More details".
- **Fertilizer:** Amazon India and Flipkart *search* links for the predicted grade (from `module_04_fertilizer_recommendation/data/buy_links.json`). No prices are shown because none can be verified. Links open in the phone's browser and are disabled offline.
- **Soil moisture:** enter only today's reading in %. Readings can be saved on the phone; one from about 4 h or 24 h ago is used automatically, and the model fills the rest (the same ONNX imputer as the dashboard). Watering advice uses the FAO-56 soil limits from `module_02_soil_moisture/src/manual_log.py`.
- **Leaf disease:** separate "Take photo" (camera) and "Choose from gallery" buttons.
- Font: Mukta (Ek Type, SIL Open Font License, `www/fonts/OFL.txt`), bundled so it works offline.
- The bottom bar hides while the keyboard is open.

A mobile version of the VRPS dashboard. All six pilot models run on the phone, with no server:

| Module | Model on phone |
|---|---|
| M1 Soil fertility | `soil_fertility.onnx` |
| M2 Soil moisture | `soil_moisture.onnx` |
| M3 Millet recommendation | MilletIQ rules (JavaScript port of `milletiq.py`) |
| M4 Fertilizer | `fertilizer.onnx` |
| M5 Bajra yield | `yield.onnx` (v2, the active model) |
| M6 Leaf disease | `disease.onnx` (v2) + out-of-domain gate + photo check, heatmap, advice |

- **Android:** a signed APK, `dist/VRPS-Field-1.2.0.apk` (Android 8.0 and newer). It installs over 1.1.0 and 1.0.0 (same signing key).
- **iPhone:** the same app as an installable web app (PWA). Open it in Safari, then choose Share → Add to Home Screen. After the first visit it works offline.

## Install on Android

1. Copy `VRPS-Field-1.2.0.apk` to the phone (USB, Drive or WhatsApp "document").
2. Open it. Allow "Install unknown apps" for the app you opened it from.
3. Optional: check the file against `VRPS-Field-1.2.0.apk.sha256` before installing.

Signing certificate SHA-256: `8c:69:1e:38:92:58:00:7d:54:c0:41:b0:2d:55:82:66:c4:b3:79:a6:3d:12:64:a5:6e:95:47:0b:2c:64:3b:90`.
Updates must be signed with the same key, or Android will refuse to install them over this version.

## Security

- **No API keys or passwords in the app.** The only network calls go to Open-Meteo forecast and place search, which are public and keyless. Every other request is blocked by the Content-Security-Policy.
- **Data stays on the phone.** Photos, soil values and results are never uploaded. History is stored locally and can be cleared.
- **Location** is optional, rounded to about 1 km (2 decimals), and sent only to Open-Meteo when the user asks for weather. Android asks for approximate location only.
- **Model integrity.** Every model and data file is checked against a SHA-256 fingerprint (`www/integrity.json`) before it is used. Settings → App check re-verifies them.
- **No HTML injection.** All text is inserted with `textContent`, never `innerHTML`.
- **Android hardening:**
  - HTTPS only, system certificates only (`network_security_config.xml`).
  - Cloud backup and device transfer are switched off (`allowBackup=false`, `data_extraction_rules.xml`).
  - The release build is not debuggable, and WebView debugging is off.
  - Code is minified.
  - The only exported component is the launcher activity.
- **Signing key** lives outside the project in `~/.vrps-keys/` (mode 600). It is never committed. Back it up somewhere safe: without it, the app cannot be updated.

## Build

Requirements: Node 20+, Python 3 with the pilot's dependencies, JDK 21, Android SDK (platform 37, build-tools 37).

```bash
npm install
python3 scripts/build_assets.py          # copies active models, writes config and integrity.json
npx cap sync android
cd android && ./gradlew assembleRelease  # signs with ~/.vrps-keys/keystore.properties if present
```

The APK is written to `android/app/build/outputs/apk/release/app-release.apk`.

For the iPhone web app, serve the `www/` folder over HTTPS (for example GitHub Pages). `dist/VRPS-Field-web-1.2.0.zip` contains the same files.

## Tests

| Test | Checks | Result |
|---|---|---|
| `node tests/ort_tabular_check.mjs` | M1, M2, M4, M5 against Python | match (worst difference 3.6e-7) |
| `node tests/disease_check.mjs` | M6 against Python, 256 images | 256/256 |
| `node tests/milletiq_check.mjs` | M3 against Python, 400 cases | 400/400 |
| `node tests/quality_cam_check.mjs` | Photo check, heatmap and weather risk against Python, 422 comparisons | 422/422 |
| `node tests/e2e.mjs` | Full app in Safari engine (iPhone 15) and Chrome (Pixel 7): language picker, Hindi switch, all six tools against Python, blurred-photo refusal, heatmap, advice sources, weather risk, buy links, offline mode, CSP, network hosts | 66/66 (1.2.0) |

Reference files for the parity tests are regenerated with `python3 scripts/make_disease_ref.py` and `python3 scripts/make_quality_cam_ref.py` (run these after any change to the disease model or the photo check).

Run `e2e.mjs` without a screenshot folder for the CSP check: Playwright's screenshot helper injects a style that WebKit reports as a CSP violation.

Version 1.2.0 was run on an Android 15 emulator: the app opened in Hindi, a downy mildew photo was labelled "मृदुरोमिल आसिता (डाउनी मिल्ड्यू)" at 96%, the heatmap was drawn over it, the Hindi advice and its sources appeared with the KVK line, the risk button with no saved location gave the right message, and after saving a Jaipur location it reported low risk for all three diseases (0 of 7 favourable days) with each weather window shown.

Version 1.1.0 was run on an Android 15 emulator: Hindi rendering, the number keypad, a fertilizer prediction and a buy link (opened in Chrome, outside the app). Version 1.0.0 was also run on an Android 15 emulator. The app check verified all 11 files, a yield prediction ran, and the disease model correctly refused a maize photo.

Research pilot: results are indicative and not a substitute for expert advice.
