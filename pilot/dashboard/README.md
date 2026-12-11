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
| N, P, K | USB serial, Arduino port found automatically (Arduino / ESP32 printing the NPK sensor) | Module 1 `N P K`, Module 3 `N P K`, Module 4 `Nitrogen Phosphorous Potassium` |
| Temperature, Humidity | Open-Meteo `current=temperature_2m,relative_humidity_2m` | Module 3, Module 4 |
| Rainfall | Open-Meteo `daily=precipitation_sum`, total of the last 30 days (mm) | Module 3 |
| Soil moisture | Same USB serial line as NPK | Module 2, all 9 lag features (no NPK, no weather on this page) |

Click **Fill NPK** or **Fill weather**, or leave **Auto-fill live** ticked (on by default; NPK refreshes every 2 s, weather every minute). A live-filled field shows a green border and `· live` next to its label. If you type in that field, it goes back to being a manual value.

**Stable-input gate (auto-predict)**
- Auto-predict waits until the inputs stop moving. While they are moving it does not predict, and the last result is dimmed.
- NPK must give 3 readings in a row (about 6 s) where each of N, P, K stays within ±2 mg/kg or ±5% of its mean, whichever is bigger. Only then is the averaged NPK written into the form. The form is not rewritten for small sensor jitter after that.
- Every field must be filled, and the whole form must stay unchanged for 3 s. That includes weather and any value you type by hand.
- Then it predicts once for that set of values. It predicts again only when a value really changes and settles again.
- The badge next to **Live inputs** shows the state: `Waiting for NPK sensor`, `Stabilizing NPK 2/3`, `Waiting for weather`, `Fill all fields`, `Settling 2s`, `Stable ✓`.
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
- Rainfall is the past 30 days' total. Module 3 was trained on a seasonal rainfall figure, so treat a dry-month 0 mm with care.

**Optional env vars:** `VRPS_SERIAL_PORT=COM5` (fix one port instead of auto-detect), `VRPS_SERIAL_AUTO=0` (do not auto-connect at startup), `VRPS_SERIAL_BAUD`, `VRPS_LAT`, `VRPS_LON`.

**Units:** the NPK sensor usually reports mg/kg. Module 3 and Module 4 were trained on different scales. Record the mismatch in the Sensor Schema Map, and do not quote live predictions as field accuracy.

## What it is for

- Smoke-test Modules 1–6 from one screen
- Confirm schema field names before sensor mapping
- Demo the stack in meetings without claiming field accuracy

Predictions stay on-device style: local ONNX Runtime only.
