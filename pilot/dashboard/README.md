# VRPS Pilot Console

Local dummy dashboard that loads every pilot ONNX module and runs the same `infer.py` contracts the Android path will use.

## Run

```bash
cd pilot/dashboard
# reuse the pilot venv if present
../.venv/bin/pip install -r requirements.txt
../.venv/bin/uvicorn app:app --port 8765
```

Open http://127.0.0.1:8765

## Live inputs

Every field can still be typed by hand. Four modules also get a **Live inputs** strip above the form:

| Live value | Source | Fills |
| --- | --- | --- |
| N, P, K | USB serial, Arduino port found automatically (Arduino / ESP32 printing the NPK sensor) | Module 1 `N P K`, Module 4 `Nitrogen Phosphorous Potassium` |
| Temperature, Humidity (now) | Open-Meteo `current=temperature_2m,relative_humidity_2m` | Module 4; shown on the Module 3 page |
| Temperature, Humidity, Rainfall (season) | NASA POWER climatology: June–September mean and total of the place | Module 3 |
| Soil moisture | Same USB serial line as NPK | Module 2, all 9 lag features (no NPK, no weather on this page) |

Click **Fill NPK** or **Fill weather**, or leave **Auto-fill live** ticked (on by default; NPK refreshes every 2 s, weather every minute). A live-filled field shows a green border and `· live` next to its label. If you type in that field, it goes back to being a manual value and auto-fill leaves it alone. Empty the field, or click a Fill button, to make it live again.

**Stable-input gate (auto-predict)**
- Auto-predict waits until the inputs stop moving. While they are moving it does not predict, and the last result is dimmed.
- NPK must give 3 readings in a row (about 6 s) where each of N, P, K stays within ±2 mg/kg or ±5% of its mean, whichever is bigger. Only then is the averaged NPK written into the form. The form is not rewritten for small sensor jitter after that.
- The sensor is waited for only while it is connected and sending. With no sensor (or a silent one), or if weather cannot be fetched, the typed values are used and auto-predict still runs. While the form holds the built-in sample, the badge says `Stable ✓ · sample values`.
- Crop yield auto-predicts from typed values, and the disease page as soon as a photo is chosen.
- Every field must be filled, and the whole form must stay unchanged for 3 s. That includes weather and any value you type by hand.
- Then it predicts once for that set of values. It predicts again only when a value really changes and settles again.
- The badge next to **Live inputs** shows the state: `Waiting for NPK sensor`, `Stabilizing NPK 2/3`, `Fill all fields`, `Choose a leaf image`, `Settling 2s`, `Stable ✓`.
- The **Predict** button still runs straight away. To tune the gate, change `STABLE_READS`, `NPK_TOL_ABS`, `NPK_TOL_REL` and `SETTLE_MS` at the top of the live section in `static/app.js`.

**Serial NPK**
- Close the Arduino IDE Serial Monitor first. Only one program can hold the COM port at a time.
- Plug in the Arduino. The console finds its port by itself at startup (Arduino, CH340, FTDI, CP210x, ESP32 USB ids; Bluetooth COM ports are skipped) and starts reading. If you unplug it, it keeps scanning every 2 s and reconnects, even if Windows gives it a new COM number.
- To force one port, pick it in the dropdown and click **Connect**. Pick **Auto-detect Arduino** to go back to automatic. Baud default is 9600.
- The parser accepts each of these line formats: `Nitrogen: 40 mg/kg`, `N: 40, P: 20, K: 30`, `N=40 P=20 K=30`, `40,20,30`, `{"N":40,"P":20,"K":30}`. The three values can arrive on separate lines.
- The raw last line is shown under the reading, so a format mismatch is easy to spot.
- The dot is amber when the reading is incomplete or older than 30 s. Auto-fill skips stale readings.

**Live soil moisture (Module 2)**
- The Soil moisture page shows only the moisture sensor row. NPK and weather are not shown there.
- The **Live sensor: ON / OFF** button switches between sensor and manual entry. OFF: no sensor fill, the 9 fields become plain manual values (type them or click **Load sample**). ON: the sensor values are written into the form again. The browser remembers the choice.
- The Arduino prints moisture on the same serial port as NPK. Accepted lines: `Moisture: 22.5 %`, `Soil moisture = 0.225`, `SM: 22.5`, `VWC: 0.225`, `{"moisture": 22.5}`. A value of 1 or less is read as a fraction, 1 to 100 (or with `%`) as percent. Raw ADC counts above 100 are rejected: calibrate on the Arduino and print percent.
- Module 2 needs 24 h of 15-minute history, not one reading. The server keeps 15-minute buckets (mean of the readings in each) and logs readings, at most one a minute, to `data/moisture_log.csv`, so history survives a restart. It keeps logging while the button is OFF.
- Until 24 h of history exist, missing slots take the nearest newer value. The row lists the approximated features, and the badge shows `Approx · history 3.0 / 24 h`. Auto-predict still runs, but treat those results as approximate.
- Override the log path with `VRPS_MOIST_LOG`.

**Weather**
- Untick **Live weather** in the weather row to turn it off. The console then does not fetch from Open-Meteo or auto-fill Temperature, Humidity and Rainfall, and those fields become plain manual values. Tick it again to fetch fresh weather and fill the fields. The browser remembers your choice.
- The default location is the ABESIT campus (28.6303, 77.4385). You can edit lat/lon in the strip.
- The server caches each result for 5 minutes.
- This is air temperature and humidity at 2 m from a weather model grid, not an on-field sensor.
- The crop page shows the live temperature and humidity in its fields, but Module 3 gets the place's June–September average for them, because it learned whole-season values. The page says so above the form and under the answer. A value you type yourself goes to the model as typed. Rainfall is filled with the June–September total. If NASA POWER cannot be reached, its weather fields stay as typed, and the server asks again after 10 minutes.

**Optional env vars:** `VRPS_SERIAL_PORT=COM5` (fix one port instead of auto-detect), `VRPS_SERIAL_AUTO=0` (do not auto-connect at startup), `VRPS_SERIAL_BAUD`, `VRPS_LAT`, `VRPS_LON`.

**Units:** the NPK sensor is taken as mg/kg. Module 1 has a **Unit of N, P, K** field: live values set it to mg/kg and lock it, for Soil Health Card values pick kg/ha. The page never converts; `infer.py` converts to kg/ha. Module 4 has the same field with one more choice, what the crop needs; soil readings are turned into that need by `src/need.py`. In Module 3, N, P, K are the recommended fertilizer dose, so the sensor does not fill them, and values marked as a soil reading are not used. Do not quote live predictions as field accuracy.

**Crop page, where the values are from:** pick *Google or a guide book* for looked-up values. Live weather then stays out of the form, and the answer is every millet whose published range fits the values, plus those that miss by one input. With *My field* the page shows the top 2 millets and the third in small.

## AI second opinion (Gemini)

The crop and the fertilizer page have a button, **Ask Gemini (AI second opinion)**, under the result. Gemini says whether it agrees with the model, what it thinks is best and why, in the language of the page (Hindi or English).

- Both pages use the same key: `GEMINI_API_KEY` in `dashboard/.env` (`GEMINI_MODEL` is optional). Without a key the button is off.
- Nothing is sent until the button is pressed. Then the values on the page and the model's answer go to Google.
- It is an opinion, not ground truth: it can be wrong and can change from one time to the next.

## Farm report

**All predictions > Report** puts every module's latest result on one page (**Report language**: Hindi or English, separate from the console's language), with "What to do now" at the top. **Download PDF** saves it.

- Opening, **Update** and **Download PDF** all re-run the modules first. Fields that a sensor or weather had filled take the newest reading; typed values stay. A module that fails shows "Not checked", never an old result.
- Results from the built-in sample values are marked SAMPLE and give no advice.
- Fertilizer advice is held back when the soil is already High in that nutrient.
- The PDF is printed by the local Chrome or Edge (`report.py`; `VRPS_BROWSER` sets another). Without one, the print dialog opens: choose "Save as PDF".

## What it is for

- Smoke-test Modules 1–6 from one screen
- Confirm schema field names before sensor mapping
- Demo the stack in meetings without claiming field accuracy

Predictions stay on-device style: local ONNX Runtime only.
