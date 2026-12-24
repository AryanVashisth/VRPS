# What changed: NPK Automation (simple explanation)

Date: 3 December 2026

## In one paragraph

The dashboard has a new page in the left menu called **NPK Automation**. You can give it NPK readings in two ways: upload a CSV file, or plug in the Arduino Uno. Either way, the readings go through **one shared pipeline**. That pipeline checks the data, adds pH (6.5) and weather, runs your **existing** Soil Fertility and Crop Recommendation models, saves every result to a history file, and lets you download results as CSV. Nothing else in the dashboard was removed or redesigned. The models were not retrained or changed.

```
CSV upload ──┐
             ├──> check data ──> add pH + weather ──> existing ML models ──> results on screen
Arduino USB ─┘                                                         └──> saved in history ──> CSV download
```

---

## How to start the dashboard

Easiest way (one line in the VS Code terminal; the browser opens by itself, Ctrl+C stops it):

```bash
bash ~/Downloads/VRPS-pilot/pilot/dashboard/start_dashboard.sh
```

Or step by step:

```bash
cd ~/Downloads/VRPS-pilot/pilot/dashboard
python3 -m pip install -r requirements.txt        # first time only
export VRPS_LAT=<your farm latitude>              # e.g. 26.91  (optional, see "Weather")
export VRPS_LON=<your farm longitude>             # e.g. 75.79
python3 -m uvicorn app:app --port 8765
```

Open **http://127.0.0.1:8765/#auto** (or open http://127.0.0.1:8765 and click **NPK Automation** in the left menu).

---

## Today: using a CSV file

1. Click **Upload NPK CSV** (this is the default mode).
2. Choose your file, for example `Sensor logs/NPK LOG.csv`.
3. The page shows:
   - which columns it found (e.g. `N ← Nitrogen`)
   - how many rows are valid or rejected, and why each rejected row was rejected
   - a preview of the first 10 valid rows
4. Click **Run predictions on all N valid rows**. That one click predicts every row.
5. Results, the processing summary and the history table update automatically.
6. Download the results with the buttons under **Prediction history & export**.

**Column names it understands** (capital letters, spaces and units in brackets are ignored):

| Needed | Accepted names |
|---|---|
| Nitrogen | N, Nitrogen, `Nitrogen (mg/kg)` |
| Phosphorus | P, Phosphorus, Phosphorous |
| Potassium | K, Potassium |
| *optional* pH | pH, Soil pH |
| *optional* Temperature | Temperature, Temp |
| *optional* Humidity | Humidity, Hum, RH |
| *optional* Rainfall | Rainfall, Rain, Precipitation |
| *optional* time / place / quality | Timestamp, Time, Date / Area, Site, Location / Quality Flag, Flag |

**If your CSV has pH, temperature, humidity or rainfall**, those values are used. They are never replaced by defaults.

**A row is rejected (not predicted) when:** N, P or K is missing or not a number, a value is outside 0–1999, all three are 0 (the probe hadn't settled yet), the Quality Flag is 0, or the row has the wrong number of fields. Empty files, files with no N/P/K columns, and broken files show a clear error message.

With your `NPK LOG.csv`: **212 rows → 155 processed, 57 rejected** (flag 0 or all zeros).

---

## Tomorrow: using the Arduino

1. Close the Arduino IDE **Serial Monitor**. Only one program can use the USB port at a time. Also don't run the old `serial_bridge.py` at the same time.
2. Plug the Arduino Uno into the Mac with the USB cable.
3. Start the dashboard (command above) and open **NPK Automation**.
4. Click **Connect Arduino Uno**.
5. Look at **B. Hardware status**:
   - **Connected** with a port like `/dev/cu.usbmodem…`: it works. Readings appear under *Last line*.
   - **searching**: no Arduino found. Check the cable. Some cheap cables only carry power, not data.
   - **reconnecting**: the port was found but couldn't be opened. Usually another program (the Serial Monitor) is using it.
6. Predictions start automatically once **5 readings in a row agree** (the probe has settled). A new prediction is saved only when the values change, so you don't get thousands of copies of the same reading.
7. If the cable is pulled out, the dashboard keeps trying to reconnect every 2 seconds on its own.

**Things you might need to set** (only if the defaults don't work):

| Problem | Fix (run before starting the dashboard) |
|---|---|
| Your sketch uses a different speed, e.g. `Serial.begin(115200)` | `export VRPS_SERIAL_BAUD=115200` (default is 9600) |
| The wrong port is picked or none is found | `python3 serial_bridge.py --list` to see the ports, then `export VRPS_SERIAL_PORT=/dev/cu.usbmodemXXXX` |

**Serial output formats it understands:**

```
Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag     <- same layout as NPK LOG.csv
Herbal garden,14:09:38.135,19,27,55,1
N: 19 P: 27 K: 55
19,27,55
Nitrogen: 19 mg/kg        <- one nutrient per line also works
Phosphorous: 27 mg/kg
Potassium: 55 mg/kg
```

Your Arduino sketch (`.ino` file) was **not in the project folder**, so I couldn't read it. These formats came from your `NPK LOG.csv`. If tomorrow's Serial Monitor shows a different format, send me a few lines and the parser can be adjusted.

---

## Weather

- Uses **Open-Meteo** (free, **no API key needed**, so there is no secret to protect).
- It gives **air** temperature and **air** relative humidity. These are not soil temperature or soil moisture.
- **Rainfall** = total rain over the **last 30 days** at your location (change with `export VRPS_RAINFALL_DAYS=…`).
- It refreshes every 15 minutes (change with `export VRPS_WEATHER_REFRESH_MIN=…`). The last good values are reused if the internet drops briefly, and the page shows the last update time.
- **Set your location** either with `VRPS_LAT` / `VRPS_LON` (above) or with the **Set farm location** form on the page (it's remembered).
- **If there is no weather** (no location set or no internet), temperature, humidity and rainfall are left **empty**. The soil fertility prediction still runs, but the crop prediction is **skipped** and the record is marked `partial: crop skipped`. No made-up numbers are used.

---

## Prediction history & CSV export

Every prediction (from CSV or Arduino) is saved in one file: `pilot/dashboard/data/prediction_history.db` (SQLite, built into Python). The project had no database before, so this is new. Uploading a new CSV **adds** records and never overwrites old ones.

Buttons:
- **Download latest prediction (CSV)**: the most recent single result
- **Download current CSV batch results (CSV)**: every result from the last CSV you processed
- **Download complete prediction history (CSV)**: everything, CSV and Arduino together
- **View prediction history**: table of the newest 200
- **Clear history**: deletes everything, only after you type `DELETE`

Each exported row = one processed reading + its predictions. Columns:

| Column | Meaning |
|---|---|
| prediction_id | unique ID |
| timestamp_utc | when the prediction was made |
| input_source | `CSV Upload` or `Arduino` |
| batch_id | which CSV upload it came from |
| area, sensor_timestamp | location label and time from the sensor/CSV (if present) |
| nitrogen, phosphorus, potassium | the readings |
| soil_ph, ph_source | pH used and where it came from (`default 6.5` or `reading`) |
| temperature_c, humidity_pct, weather_source | air weather used and where it came from |
| rainfall_mm, rainfall_source | rainfall used and where it came from |
| soil_fertility, fertility_confidence | Soil Fertility model result |
| recommended_crop, crop_confidence | Crop Recommendation model result |
| data_status | `ok`, or `partial: …` explaining what was missing |

---

## Files

**New files** (all in `pilot/dashboard/`):

| File | What it does |
|---|---|
| `pipeline.py` | The shared pipeline: checks one reading, adds pH/weather, runs both existing models, saves the result |
| `csv_input.py` | Reads an uploaded CSV, finds N/P/K columns, checks every row |
| `arduino.py` | Finds the Arduino's USB port, reads lines in the background, reconnects, sends readings to the pipeline |
| `weather.py` | Gets temperature, humidity and rainfall from Open-Meteo, with caching |
| `history.py` | Saves predictions to SQLite and turns them into CSV |
| `automation_api.py` | The web addresses (`/api/auto/...`) the page talks to |
| `static/automation.js` | The NPK Automation page's behaviour |
| `tests/test_automation.py` | 34 automatic tests |
| `CHANGES_EXPLAINED.md` | This file |
| `start_dashboard.sh` | One-line launcher: uses the right Python and opens the page in your browser |

**Changed files** (small additions only, nothing removed):

| File | Change |
|---|---|
| `app.py` | A few lines added to switch on the new page, reusing the same model loader as the Live feed |
| `static/index.html` | New NPK Automation section added; loads `automation.js` |
| `static/app.js`, `static/live.js` | Menu entry for the new page; the pages hide each other when switching |
| `static/styles.css` | 5 small style rules |
| `requirements.txt` | Added `certifi` (fixes HTTPS on Mac Python) and `httpx` (tests only). `pyserial` was already there |
| `.gitignore` | Ignores the `data/` folder (your history) |

---

## What was tested (actual results)

Run the tests yourself:
```bash
cd ~/Downloads/VRPS-pilot/pilot/dashboard
python3 -m unittest discover -s tests -v
```
Result on 3 Dec 2026: **34 tests, all passed.**

| Area | What was checked | Result |
|---|---|---|
| CSV | column name variations, real `NPK LOG.csv`, empty file, header only, missing columns, bad values, wrong field count, binary garbage, `;` separator | passed |
| Models | pipeline output equals calling the existing models directly; same input from CSV and Arduino gives the same prediction | passed |
| No fake data | CSV values never overwritten; no weather → crop skipped and fields left empty | passed |
| History & export | records saved, second upload keeps the old records, batch/latest/full exports have the correct rows and columns, clear needs `DELETE` | passed |
| Weather (mocked) | values, cache, API failure, missing location, incomplete rainfall | passed |
| Weather (real internet) | Open-Meteo returned real temperature, humidity and rainfall for a test location | worked |
| Full run on the real server | uploaded `NPK LOG.csv`: 212 rows → 155 predictions → downloaded CSV had 155 correct rows | worked |
| Arduino (**simulated only**) | port detection with fake port lists; all line formats; settling; duplicates; area change; mock unplug and reconnect; a *virtual* serial port through real pyserial (connect → predict → unplug detected → retrying) | passed |
| Arduino detection on this Mac | with no Arduino plugged in it correctly found nothing (ignored Bluetooth ports) | worked |

**The physical Arduino has NOT been tested.** All Arduino tests used simulated data. Tomorrow's real test is the first true check.

---

## Things to know (limitations)

1. **NPK units are not confirmed.** The probe's units haven't been checked against the units in the models' training data (this was already noted in `VALIDATION_AUDIT.md`). Treat results as a software test, not farming advice.
2. **The crop model sees unusual rainfall in the dry season.** At the test location in December, the last-30-days rainfall was **0 mm**, and the crop model recommended *muskmelon* for every row with low confidence (0.40–0.51). The crop model's training data has rainfall from about 20 to 299 mm, so dry-season values are outside what it learned. To use a different rainfall value, add a `Rainfall` column to your CSV.
3. **CSV rows get today's weather.** Your NPK log has only times of day (no dates), so historical weather can't be matched. Weather at processing time is used, and the `weather_source` column says so.
4. **pH is always 6.5** unless your CSV/sensor provides pH.
5. **The crop model has no millet / bajra class** (known from earlier audits).
6. The Arduino sketch wasn't available, so the serial format is based on the log file (see above).
7. The older **Live feed** page and `serial_bridge.py` still work as before and keep their own CSV logs in `live_logs/`. They are separate from this new history. Don't use both on the Arduino port at the same time.

---

## Later fixes (3 Dec 2026)

- **Uploading the same CSV twice now works.** Before, if you cleared the history and picked the same file again, the browser did nothing, because browsers ignore picking the same file twice. The file picker now resets every time you click it (`static/index.html`).
- **Added `start_dashboard.sh`** so the dashboard starts with the correct Python from any terminal.
- **Why every row says muskmelon:** in the crop model's training data, muskmelon is the only crop grown at very low rainfall (20–30 mm). The weather API currently gives almost no rain for the last 30 days (dry season), so the model picks muskmelon for nearly everything. Example with N 19, P 27, K 55: rainfall 0.2 mm → muskmelon; 50 mm → pomegranate; 100 mm → pomegranate. This comes from the existing model, not the new code. Adding a `Rainfall` column with a seasonal value to your CSV gives more meaningful results.

---

## Crop recommendation on its own, in the terminal (no dashboard)

New file: `pilot/module_03_crop_recommendation/arduino_live.py`. It does the same Arduino automation for the **crop model only** and prints results in the terminal. It needs only the crop module and pyserial.

```bash
cd ~/Downloads/VRPS-pilot/pilot/module_03_crop_recommendation
python3 arduino_live.py --list                         # see ports; shows what auto-detect picks
python3 arduino_live.py                                # plug in the Arduino; uses the location set on the dashboard
python3 arduino_live.py --lat 29.0 --lon 77.0          # or give the location yourself
python3 arduino_live.py --rainfall 100                 # use your own rainfall (mm) instead of the weather API
python3 arduino_live.py --baud 115200                  # if your sketch uses Serial.begin(115200)
python3 arduino_live.py --simulate "../../Sensor logs/NPK LOG.csv"   # test with no hardware
```

- It finds the Arduino by itself, shows every serial line, waits until 5 readings agree, then prints the recommended crop, the next best options and the inputs used.
- pH is 6.5 (change with `--ph`). Temperature, humidity and rainfall come from the weather API, or rainfall from `--rainfall`.
- No weather means no prediction (it says so; nothing is made up).
- Reconnects by itself if the cable is pulled. Press Ctrl+C to stop.
- Every prediction is added to `module_03_crop_recommendation/results/arduino_predictions.csv`.
- Tested with `--simulate` (your NPK log and the other line formats). **Not yet tested with the real Arduino.**

---

# Changes from 4–5 December 2026

Everything below was added after the sections above. Nothing was removed. All earlier features still work the same way.

## 1. The Arduino is detected and readings show up

**What was wrong:** the port was found, but no readings arrived. Only one program can read a serial port at a time, and two others were taking it:
- the **HeliosIQ** app (it opened every USB serial port on its own);
- the **Arduino IDE Serial Monitor**.

**Fixes:**

| File | Change |
|---|---|
| `arduino.py` | While the dashboard reads the port, it now locks it (`TIOCEXCL`), so other programs cannot take it. Every serial line is also passed to an optional `on_line` callback, which the Live feed uses. The old `handle_line` was split into `handle_line` + `_process_line`; behaviour is the same. |
| `automation_api.py` | `build_router(..., on_line=...)` passes that callback to the reader. |
| `app.py` | When the dashboard starts, it starts reading the Arduino straight away (Arduino mode is now the default). Set `VRPS_START_MODE=csv` to start in CSV mode instead. |
| `start_dashboard.sh` | Before starting, it stops any program holding a USB serial port (HeliosIQ, Serial Monitor, `serial_bridge.py`) and prints what it stopped. If port 8765 is already in use, it just opens the page. |

**Rule:** close the Arduino IDE Serial Monitor while the dashboard runs.

## 2. Live feed and module pages use the NPK Automation readings

Before, only NPK Automation used the Arduino. Now **NPK Automation is the single source**. While it reads the Arduino, every page that needs N, P, K, pH, temperature, humidity or rainfall gets **exactly the values of NPK Automation's latest prediction**, labelled "NPK Automation".

| File | Change |
|---|---|
| `pipeline.py` | Keeps the inputs of the latest Arduino prediction (`latest_arduino`). New `live_env()` hands them to the other pages. Without the Arduino (CSV mode), it gives the usual pH 6.5 default and weather-API values. |
| `live.py` | Uses those shared values (`env_fn`). Until NPK Automation's first prediction, the pages **wait** rather than use other values. If the sensor goes quiet, old values are marked **stale** and are not reused. Each module's inputs now include a `reading_seq` that goes up with every new accepted reading. The hand-entered defaults (`MANUAL_DEFAULTS`) now cover only the Fertilizer module's extra fields (Moisture, Soil Type, Crop Type). |
| `app.py` | Every serial line also goes to the Live feed. The Live feed shows the Arduino port and state (heartbeat). New address `GET /api/live/inputs/{module_id}` returns the live inputs for a module page. |

## 3. Soil Fertility and Crop Recommendation: live mode and manual mode

On these two module pages (`static/app.js`, `static/styles.css`):

- **Live mode ON:**
  - The fields fill in from the live reading and are read-only.
  - **There is no Run button.** The model runs by itself on every new valid reading (when `reading_seq` changes).
  - Duplicate runs are skipped. Only one run happens at a time, and one catch-up run is queued if needed.
  - Results that arrive late (from an older reading) are thrown away.
- **Live mode OFF:** the fields are editable, and the Run button runs the model on what you typed.
- **The Fertilizer module** also auto-fills from the live readings, but still has its Run button.
- A CSS fix makes hidden elements really hide.

Test: `tests/frontend_live_mode_check.js` (run from `pilot/dashboard` with `node tests/frontend_live_mode_check.js static/app.js`).

## 4. Folder tidy-up

- The unrelated Christmas web project was moved **out of** `VRPS-pilot` to `~/Downloads/Christmas`, unchanged.
- It kept reappearing because an old Vite dev server was still running and recreating the folder. That server was stopped.
- Everything else in `VRPS-pilot` stayed where it was.

## 5. Millet recommendation (new)

### Why

The crop model was trained on a 22-crop dataset with **no millet classes**. It can never recommend bajra or ragi, and in the dry season it answers "muskmelon". Retraining it cannot fix that, because there are no millet rows to learn from, and invented rows would be fake data. So a separate millet component was added. **The 22-crop model and its files are unchanged**, and its answer is still shown, labelled "General crop model (22 crops, no millet classes)".

### What it does

For every reading, it ranks 8 varieties: pearl millet (bajra), sorghum (jowar), finger millet (ragi), foxtail, little, kodo, barnyard and proso millet. It shows:

- **the recommended millet** and its **suitability score** (0–100 %)
- **the top 3**
- **soil analysis:** pH class, and soil type match if given
- **NPK analysis:** N, P and K rated low, medium or high, and the IIMR fertilizer dose adjusted for the soil test
- **an explanation:** which factor limits each variety
- **"No millet variety is suitable"** when nothing scores at least 20 %
- **"No millet recommendation"** for invalid readings: N, P and K all 0 (probe not in soil), pH outside 3–10, missing or negative values

### How it decides

- **Main engine:** a knowledge-based engine using the FAO EcoCrop method. For temperature, soil pH and seasonal rainfall, a value inside the variety's optimum range scores 100 %, a value beyond its absolute limits scores 0 %, and values in between are scaled. The overall score is the **worst** of these factors.
- **Where the ranges come from:**
  1. The two ICAR-IIMR documents you gave (IIMR 2024 Production Technologies and the Foxtail Package of Practices);
  2. then the IIMR GAP manual 2026 and IIMR 2020;
  3. then FAO ECOCROP.
- **N, P and K never block a variety**, because fertilizer can correct them. They change the fertilizer advice instead.
- **ML cross-check:** a Random Forest model, chosen after comparing Random Forest, Gradient Boosting, XGBoost and Logistic Regression. It is trained on **clearly labelled synthetic** samples drawn from the same ranges, because no real per-sample millet dataset exists. The page shows its answer as "agrees" or "differs". It is never the recommendation by itself.

### Inputs from the live Arduino

| Input | Where it comes from |
|---|---|
| N, P, K | the Arduino (NPK Automation's latest prediction) |
| pH | 6.5 default (or the reading, if the sensor sends pH) |
| Temperature (and humidity, shown only) | weather API |
| Seasonal rainfall | **only** from the site setting `module_03_crop_recommendation/data/millet/millet_config.json`, the `VRPS_SEASONAL_RAINFALL_MM` environment variable, a CSV column or the form field. The weather API's 30-day total (about 0.8 mm now) is **not** seasonal rainfall, so it is not used. Without a seasonal value, the result says **"rainfall not assessed"**. |

Optional site settings, in the same `millet_config.json` file or as environment variables:

| Setting | Environment variable | Used for |
|---|---|---|
| `soil_type` | `VRPS_SOIL_TYPE` | soil match |
| `state` | `VRPS_STATE` | state-wise IIMR fertilizer dose |
| `irrigated` | `VRPS_IRRIGATED` | treats a rainfall shortfall as met by irrigation |

### On the dashboard

- **NPK Automation:** the latest prediction shows Recommended millet, Millet suitability and Millet top 3. The crop line is renamed "Recommended crop (22-crop model)".
- **History table and CSV export:** 4 new columns, `recommended_millet`, `millet_suitability`, `millet_top3` and `millet_status`. Your existing history database is upgraded automatically by adding the columns: no rows are lost, and old rows have these columns empty.
- **CSV upload:** optional new columns are understood: `seasonal_rainfall` (also `season_rainfall`, `annual_rainfall`, `growing_season_rainfall`), `soil_type` (or `soil`) and `state`.
- **Crop Recommendation module page:** a millet panel above the general prediction, with new optional fields for Seasonal rainfall, Soil type, State and Irrigated.
- **Live feed:** the crop card adds "Millet: name (score %) · top 3".

### Files

**New, in `pilot/module_03_crop_recommendation/`:**

| File | What it is |
|---|---|
| `src/millet.py` | The millet engine |
| `src/millet_ml.py` | Loads and runs the ML cross-check model |
| `src/train_millet.py` | Makes the synthetic data, compares 4 models, exports ONNX, writes results |
| `artifacts/millet_ml_v1.onnx`, `artifacts/millet_ml_schema.json` | Trained cross-check model (5.2 MB) |
| `data/millet/millet_consolidated_v1.csv` | **Consolidated millet dataset:** requirement ranges, soils and fertilizer for the 8 varieties, each value with its source and page |
| `data/millet/millet_fertilizer_by_state_v1.csv` | IIMR state-wise fertilizer doses |
| `data/millet/sources/ecocrop_millets_extract.csv` | Unmodified FAO ECOCROP rows |
| `data/millet/synthetic/millet_synthetic_v1.csv` | 6,400 synthetic training rows, each marked `is_synthetic = 1` (kept separate) |
| `data/millet/millet_config.json` | Site settings (empty by default) |
| `data/millet/DATA_SOURCES.md` | All sources with links, rules for conflicting values, limitations |
| `results/millet/` | `EVALUATION_REPORT.md`, `dataset_audit.json`, `model_comparison.csv`, `classification_report.txt`, `confusion_matrix.png`, `metrics.json` |
| `tests/test_millet.py` | 12 tests |
| `backup/v1.1.0_before_millet_2026-12-05/` | Copy of the module (models, data, code) before this change |

**Changed:**

| File | Change |
|---|---|
| `module_03.../src/infer.py` | `predict_one()` returns all its old keys, plus a new `millet` section. Accepts the optional inputs `Seasonal_Rainfall`, `Soil_Type`, `State` and `Irrigated`. |
| `module_03.../predict.py` | Prints the millet result first. New options: `--seasonal-rainfall`, `--soil-type`, `--state`, `--irrigated`. |
| `module_03.../README.md`, `docs/MODULE_NOTES.md` | Millet section added |
| `dashboard/pipeline.py` | Passes seasonal rainfall, soil type and state to the crop module; saves the 4 millet fields |
| `dashboard/history.py` | 4 new columns, plus the automatic upgrade of existing databases |
| `dashboard/csv_input.py` | New optional column names |
| `dashboard/static/automation.js`, `app.js`, `live.js`, `styles.css` | Millet display, as described above |
| `dashboard/tests/test_automation.py` | 4 new millet tests |

**Not changed:** the original dataset, the 22-crop model (`crop_recommendation_v1.onnx`, `schema.json`, `labels.json`), the Soil Fertility model, the serial reading pipeline, NPK Automation's checks, and weather.

### Commands

```bash
cd ~/Downloads/VRPS-pilot/pilot/module_03_crop_recommendation
python3 predict.py --n 25 --p 12 --k 60 --ph 6.8 --temperature 29 --humidity 60 --rainfall 80 --seasonal-rainfall 450
python3 -m src.train_millet      # retrain the cross-check model (optional)
```

To score rainfall on the dashboard, set your season's rainfall before starting it, for example:

```bash
export VRPS_SEASONAL_RAINFALL_MM=450
```

You can instead put it in `millet_config.json`.

### Python packages installed

`skl2onnx`, `onnx`, `xgboost` and `onnxmltools` were installed into the Mac's Python 3.14, the one `start_dashboard.sh` uses. They are needed only to retrain the cross-check model; running it needs only `onnxruntime`. pip printed a warning that the installed `streamlit` wants a different `pillow` version. The dashboard does not use streamlit.

### Limitations

- **The ML cross-check learned from synthetic data.** Its scores (test top-3 accuracy 0.73) show consistency with the published ranges, not accuracy in real fields.
- **Pearl millet's pH range comes from non-Indian sources** (6.0–7.0), so alkaline bajra soils score lower than farmers' experience suggests.
- **The current air temperature stands in for the growing season.** A December reading does not describe kharif.
- **Rainfall is scored only when you give a seasonal figure.**
- **The sensor's NPK units are still unconfirmed** (mg/kg is assumed).

### Tests (5 Dec 2026)

| Suite | Result |
|---|---|
| Millet module tests | 12 passed |
| Dashboard tests | 48 passed |
| Frontend live-mode check | all passed |

Real runs of the whole app gave these results:
- A December Arduino-style reading: Foxtail millet 91 % (temperature and pH only; rainfall not assessed).
- A full manual input: Finger millet 100 %.
- The Soil Fertility results were unchanged.

## 6. Millet is now the main prediction, and weather also fills in manual mode (5 Dec 2026)

**Millet as the output.** Wherever the crop recommendation appears, the **millet recommendation is now the headline**. The general 22-crop answer (muskmelon, mungbean and so on) is shown only as a small "reference" line, because that model has no millet classes.

| Page | What you now see |
|---|---|
| NPK Automation, latest prediction | Recommended millet and suitability; the 22-crop answer is one small line below |
| History table | The millet columns come before the 22-crop columns (the database and CSV export are unchanged) |
| Crop Recommendation module page | The millet panel is the result; the 22-crop answer is one line underneath; the raw output is folded under "Raw output" |
| Live feed | The crop card's main label is the millet; the 22-crop answer is a small reference line |

**Weather in manual mode.** Before, unticking "Use live Arduino readings" left temperature, humidity and rainfall empty. Now they fill in from the farm location set on NPK Automation, along with the pH default (6.5). When NPK Automation has a reading, they use its values, so they are the same as everywhere else. They only fill **empty** fields, or fields still holding the last auto-filled value. Anything you type stays. N, P and K are never filled in manual mode.

What was checked: the server already sent the same weather to both modules in every state (no sensor, sensor connected and waiting, sensor reading). Only the page ignored it in manual mode.

Files: `static/app.js`, `static/automation.js`, `static/live.js`, `tests/frontend_live_mode_check.js` (2 new checks). The models, pipeline and server are unchanged.

---

## 7. MILLETIQ: millet recommendation from Uttar Pradesh NPK references (5 Dec 2026)

This **replaces** how the millet was chosen in sections 5 and 6. The pages, pipeline, CSV upload, export and logging stay where they were.

### What changed, in one paragraph

The recommendation is now made **mainly from N, P and K**. The sensor's readings (mg/kg) are compared with the **verified Uttar Pradesh fertilizer doses** for each millet, published by ICAR-IIMR and AICRP Small Millets. N, P and K count **30 % each**, and pH, temperature, humidity and rainfall together count **10 %**. Uttar Pradesh is the only reference: there is no state choice anywhere. The old 22-crop model (rice, mango, muskmelon and so on) no longer decides or shows anything. It is kept unchanged only for audit.

### Verified Uttar Pradesh references (fertilizer doses, N:P2O5:K2O kg/ha)

| Millet | Condition | Dose | Source |
|---|---|---|---|
| Pearl millet (Bajra) | rainfed | 40:20:20 | ICAR-IIMR GAP Manual 2025, Table 9 |
| Pearl millet (Bajra) | irrigated | 60:20:40 | ICAR-IIMR GAP Manual 2025, Table 9 |
| Proso millet | — | 40:20:0 | IIMR Package of Practices: Proso (also AICRP 2022, IIMR 2020/2024) |
| Barnyard millet | — | 40:20:0 | IIMR Package of Practices: Barnyard (also AICRP 2022, IIMR 2020) |
| Barnyard millet | UP plains | 40:20:20 | IIMR 2024 book (it differs from the others; both are kept) |

**Not verified, so never recommended:** finger, foxtail, little and kodo millet, and sorghum. None of the ICAR/IIMR/AICRP documents has an Uttar Pradesh row for them, and no UP-specific sorghum dose could be found. The dashboard lists them as "UP-specific NPK reference not yet verified".

The "other small millets UP 40:20:0 (AICRP 2022)" value could not be confirmed as a general value: that booklet has UP rows only for proso and barnyard. It is not used.

Details, pages and links: `module_03_crop_recommendation/data/millet/UP_NPK_REFERENCES.md`.

### Units (important)

**The sensor reports mg/kg** ("Nitrogen: 17 mg/kg" in the serial lines). **The references are kg/ha fertilizer doses**, a different kind of number: what to add, not what is already in the soil. As you asked, everything is shown in mg/kg. The doses are converted to a **mg/kg dose-equivalent**:
- N ÷ 2.24
- P2O5 × 0.4364 ÷ 2.24
- K2O × 0.8301 ÷ 2.24

For example, 40:20:20 kg/ha becomes 17.86 / 3.90 / 7.41 mg/kg.

Because a dose and a soil reading still mean different things, the engine is marked **provisional**. The page shows **NPK reference similarity** and **cultivation suitability** separately.

### How the match works

| Difference from the reference (mg/kg) | Label | Similarity |
|---|---|---|
| 0–3 | very close match | 100 → 85 % |
| 4–7 | good match | 85 → 65 % |
| 8–10 | within tolerance | 65 → 50 % |
| more than 10 | reduced similarity, still compared | below 50 %, falling smoothly |

- **Tolerance:** ±10 mg/kg. You can change it, the weights and the labels in `up_npk_reference_v1.json`.
- **A 0 kg/ha dose** (K2O in proso and barnyard) means "no extra potash". There is no ±10 range around it, a positive K reading is not penalised, and the page shows "no target".
- **Match score** = 90 % NPK similarity + 10 % environment, so rainfall or temperature can change it by at most 10 points.
- **Weak match:** a score below 50 means the reading is far from every verified reference; the nearest one is still named.
- **Proso and barnyard always tie on NPK,** because they have the same UP dose. The environment decides between them.

Full method: `module_03_crop_recommendation/docs/MILLETIQ_ALGORITHM.md`.

### On the dashboard

- **Crop Recommendation page:** a "MILLET RECOMMENDATION · Uttar Pradesh references" panel showing:
  - best millet and top 3;
  - match score, NPK similarity and cultivation suitability;
  - your N, P and K next to each reference (kg/ha and mg/kg), the ±10 range, the difference and the match label;
  - the environmental assessment (temperature, pH, rainfall, with humidity recorded);
  - an explanation;
  - the reference's source, page and link;
  - the varieties not ranked.

  The State field was removed. The Irrigated field now offers *not specified / rainfed / irrigated*, which chooses which pearl millet references compete. No conventional crop appears anywhere, including the raw output.
- **NPK Automation:**
  - The latest prediction shows the recommended millet, match score, NPK similarity, cultivation suitability and the reference.
  - The history table shows the new columns.
- **Live feed:** the crop card shows the millet with its match, NPK and cultivation scores.
- **History and CSV export:**
  - `recommended_crop` now holds the millet, and `crop_confidence` holds the match score ÷ 100.
  - 3 new columns: `millet_match_score`, `millet_npk_similarity` and `millet_reference`.
  - `millet_suitability` is the cultivation suitability.
  - Old rows keep their old values. The database is upgraded automatically, with no rows lost.
- **CSV upload:** a `state` column is no longer read.

### Unchanged

- Arduino reading, port lock and live/manual modes;
- the pH 6.5 default;
- the weather API (temperature, humidity, rainfall) and the farm location;
- CSV upload, export and prediction logging;
- the Soil Fertility module;
- the old 22-crop model file.

### Removed from the active system (kept in the archive)

The earlier ML cross-check that was trained on **synthetic** data, its accuracy report, and the multi-state fertilizer table were moved to `module_03_crop_recommendation/backup/retired_synthetic_ml_2026-12-05/`. Nothing loads them.

### Files

| File | Change |
|---|---|
| `module_03.../src/milletiq.py` | **New:** MILLETIQ engine |
| `module_03.../data/millet/up_npk_reference_v1.json` | **New:** UP references, tolerance, weights, unit conversion |
| `module_03.../data/millet/UP_NPK_REFERENCES.md` | **New:** verification documentation |
| `module_03.../docs/MILLETIQ_ALGORITHM.md` | **New:** algorithm explanation |
| `module_03.../results/millet/NPK_TEST_REPORT.md` | **New:** 17 NPK combinations tested |
| `module_03.../src/infer.py` | `predict_one()` returns the millet as `crop` (same keys); old model kept as `legacy_general_model` |
| `module_03.../src/millet.py` | Now the environmental helper; skips the archived multi-state table |
| `module_03.../predict.py` | MILLETIQ output; `--state` removed; `--irrigated` / `--rainfed` added |
| `module_03.../data/millet/millet_config.json` | `state` removed; `irrigated` defaults to not specified |
| `module_03.../tests/test_millet.py` | Rewritten: 15 tests |
| `module_03.../README.md`, `docs/MODULE_NOTES.md`, `data/millet/DATA_SOURCES.md` | Updated (GAP Manual year corrected to 2025) |
| `dashboard/pipeline.py`, `history.py`, `csv_input.py` | New millet fields and columns; no state input |
| `dashboard/static/app.js`, `automation.js`, `live.js`, `styles.css` | MILLETIQ display |
| `dashboard/tests/test_automation.py` | Updated, plus a "no conventional crop" test |

**Backup of everything before this change**, including your history database: `module_03_crop_recommendation/backup/v1.2.0_before_milletiq_up_2026-12-05/`.

### Tests (5 Dec 2026)

| Suite | Result |
|---|---|
| Module tests | 15 passed |
| Dashboard tests | 49 passed |
| Frontend live-mode check | all passed |

The whole app was also run in-process with a throwaway history database:

| Input | Result |
|---|---|
| Arduino reading 17/24/49 mg/kg | Proso millet (match 63.3) |
| Crop page in live mode | the same answer |
| Manual 27/4/15, irrigated | Pearl millet, irrigated reference (99.3) |
| CSV upload | millets on every row |
| CSV export | contains the new columns |
| Soil Fertility | unchanged |

## 8. NPK Automation page: millet only (5 Dec 2026)

- **Old history rows.** The 21 rows saved on 4 Dec, before MILLETIQ, had `recommended_crop = muskmelon` and empty millet columns. `backfill_milletiq.py` recomputed MILLETIQ for each row **from that row's own stored readings** (N, P, K, pH, temperature, humidity); nothing was invented.
  - Result: 19 rows Proso millet and 2 rows Pearl millet.
  - `recommended_crop`, `crop_confidence` and the millet columns now hold the millet, and `millet_status` notes "recomputed with MILLETIQ on 2026-12-05 from the stored inputs".
  - The page's history table and all three CSV downloads now contain millets only.
  - The original rows, with the muskmelon predictions, are saved in `module_03_crop_recommendation/backup/v1.2.0_before_milletiq_up_2026-12-05/dashboard/prediction_history_before_millet_backfill.db`.
- **Page text.** The subtitle now reads "soil fertility + MILLETIQ millet recommendation (Uttar Pradesh references)", and "Crop skipped (no weather)" is now "Millet skipped (no weather)".
- **New predictions** already store the millet in `recommended_crop` (section 7), so no conventional crop can appear on this page again.
- **Removed earlier:** one test row that I had added to the history during diagnosis (17/24/49 at 11:27 UTC).

Files: `backfill_milletiq.py` (new), `static/automation.js`.

## 9. Equal NPK matches are marked (5 Dec 2026)

You chose to keep the mg/kg conversion, let the environment decide ties, and leave 80:40:40 unmapped.

- **The verified UP doses overlap.** Proso and barnyard are both 40:20:0, and pearl rainfed and barnyard (UP plains) are both 40:20:20. NPK alone cannot separate them; the 10 % environment part orders them. For example, at 27 °C barnyard ranks first and at 22 °C proso does.
- **New:** the top 3 now marks each such millet as "equal NPK match to #1; environment decided the order". Files: `src/milletiq.py` (`equal_npk_to_best`) and `static/app.js`.
- **80:40:40 is not a barnyard dose** in any ICAR/IIMR/AICRP source checked; it is IIMR's national sorghum value. It stays unmapped, so 80/40/40 matches the nearest verified reference (pearl irrigated) as a weak match.
- **Sensor values (mg/kg) that sit on each verified dose:**

  | Dose (kg/ha) | N, P, K (mg/kg) | Millets |
  |---|---|---|
  | 40:20:0 | N ≈ 17.9, P ≈ 3.9, any K | proso / barnyard |
  | 40:20:20 | N ≈ 17.9, P ≈ 3.9, K ≈ 7.4 | pearl rainfed / barnyard (plains) |
  | 60:20:40 | N ≈ 26.8, P ≈ 3.9, K ≈ 14.8 | pearl irrigated |

  Typing the kg/ha dose numbers themselves (40/20/0) into the N, P and K fields is read as mg/kg and does not match.

## 10. Direct mg/kg comparison, no conversion (5 Dec 2026)

You asked for no unit conversion: the sensor gives mg/kg, and manual entries are mg/kg by default. **This replaces the mg/kg dose-equivalent in sections 7 and 9.** The input table in section 9 no longer applies.

- **How it works now.** The sensor's (or typed) N, P and K in mg/kg are compared with the published UP reference numbers **as written**, with ±10 mg/kg tolerance:

  | Reading (N, P, K mg/kg) | Result |
  |---|---|
  | 40 / 20 / any K | proso / barnyard (40:20:0) |
  | 40 / 20 / 20 | pearl rainfed (40:20:20) |
  | 60 / 20 / 40 | pearl irrigated (60:20:40) |
  | 42 / 22 / 25 or 35 / 18 / 15 (your brief's examples) | pearl rainfed |
- **It's a setting:** `"comparison_mode": "direct"` in `module_03_crop_recommendation/data/millet/up_npk_reference_v1.json`. Set it to `"converted"` to bring back the dose-equivalent conversion.
- **Evidence rule** (replaces the 2-point tie-break). If two references are equally close on the nutrients they share, and one also has a K target the reading meets within ±10, that one ranks first. So 42/22/25 gives pearl (K 25 is within ±10 of 20) rather than proso/barnyard (no K target). The K = 0 references are still never penalised. On a complete tie, an uncontested reference ranks above a contested one.
- **On the dashboard:**
  - N, P and K on the Crop Recommendation page are labelled "(mg/kg)".
  - The NPK table shows the reference "(compared as mg/kg)", and the top 3 explains when the evidence rule put #1 above a higher score.
  - The source section still says the numbers were published as kg/ha doses, and the engine stays labelled "provisional": a dose is not a soil-test value.
- **History.** The 21 recomputed rows were redone in direct mode with `backfill_milletiq.py --recompute --apply`: 16 Proso millet, 5 Pearl millet. `millet_reference` now reads e.g. "40:20:0 N:P2O5:K2O (published kg/ha, compared as mg/kg)".
- **Backup before this change** (code, config, tests, history database): `module_03_crop_recommendation/backup/v1.3.0_before_direct_mgkg_2026-12-05/`.
- **Files:**
  - `src/milletiq.py`, `data/millet/up_npk_reference_v1.json`
  - `static/app.js`, `pipeline.py`, `backfill_milletiq.py`
  - tests in both modules
  - `UP_NPK_REFERENCES.md`, `MILLETIQ_ALGORITHM.md`, `NPK_TEST_REPORT.md`
- **Tests:** 17 module tests passed, 49 dashboard tests passed, and the frontend check passed.

## 11. Open the dashboard on a phone (5 Dec 2026)

```bash
bash ~/Downloads/VRPS-pilot/pilot/dashboard/start_dashboard.sh --phone
```

- The script prints the phone link, e.g. **http://192.168.0.196:8765/#auto** (the Mac's Wi-Fi address on 5 Dec 2026; the printed link always shows the current one).
- The phone must be on the **same Wi-Fi** as the Mac. The Mac must stay on, running the dashboard with the Arduino plugged in, because the phone only views it.
- There's no password: anyone on that Wi-Fi can open it. Use `--phone` only on a trusted (home or lab) network. Without `--phone`, the dashboard is reachable from the Mac only, as before.
- Tested: the page and the API answered at the Wi-Fi address (on a spare port, in CSV mode). The layout already adapts to phone screens.

File: `start_dashboard.sh` (new `--phone` option).

**Update: phone link on the website.** The left sidebar now has a **"📱 Open on phone"** box.
- When started with `--phone`, the box shows the phone link (e.g. http://192.168.0.196:8765/#auto).
- Otherwise it says "Phone access: off" and shows the command to turn it on.

Files: `app.py` (new `GET /api/phone`), `static/index.html`, `static/app.js`, `static/styles.css`, `start_dashboard.sh` (passes the link to the app). The rest of the dashboard is unchanged.

## 12. Pearl millet disease page: Healthy, Rust, Blast, Downy mildew, and "no millet" for other objects (5 Dec 2026)

**Before:** a colour-summary model (30 colour numbers + Random Forest) trained on 80 images. It knew only Exserohilum leaf spot / Healthy / Downy mildew, could not see lesion shapes, and gave a disease for any picture, including a car.

**Now:** an image CNN (MobileNetV3-Large, ImageNet-pretrained, fine-tuned) with five outputs: **Healthy, Rust, Blast, Downy mildew, Not millet.**

| Upload | Page shows |
|---|---|
| Pearl millet leaf | The condition (e.g. "Rust"), its confidence, and the scores of the 4 conditions |
| Car, tomato, person, any other object, blank or noise image | **"No pearl millet leaf detected"**, no disease, no disease scores |
| Millet leaf the model cannot decide on | "Uncertain (retake photo)" |

**How a non-millet image is caught (two checks; either one rejects):**
1. The "Not millet" output wins, or its probability is ≥ 0.5. It was trained on about 16,000 non-millet pictures: everyday objects (Imagenette), cars/trucks/animals/planes/ships (CIFAR-10) and other crop leaves (PlantVillage: tomato, maize, potato, apple, soybean).
2. The image's features are far from every millet class (cosine similarity < 0.30 to the class centres). This catches things unlike anything seen in training.

**Data used** (read in place, nothing copied over or changed):
- **Roboflow "pearl millet v1"** (CC BY 4.0), already on this Mac in `VRPS 2/data/uploads`: Healthy, Rust, Downy mildew. This source has **no Blast**. Roboflow had split the labels into word columns ("Rust"+"disease", "Downy"+"mildew"+"disease"); they were mapped back. 30 rows labelled only "Valid" were skipped.
- **Your field dataset** `~/Documents/millet_disease_test/dataset`: Rust (2,059), **Blast (2,926)**, Healthy. Checked by file hash: none of its Rust or Blast images are from Roboflow; 442 of its Healthy images were exact Roboflow copies and were counted once.
- `~/Documents/MILLETIQ/data` was **not** used: its 184 images are synthetic placeholders (flat green squares with painted dots). The new model rejects all of them as "no millet".
- Downloaded negatives (579 MB) in `module_06_pearl_millet_disease/data/external/`.

**Split:** grouped 70 / 15 / 15. All augmented copies of one photo (Roboflow's `.rf.` copies, the field set's `normal0`–`normal3` copies) stay in the same split, so test images are never near-copies of training images.

**Test results** (test split: 1,702 millet images, 2,768 non-millet):

| Class | Precision | Recall | F1 | Test images |
|---|---|---|---|---|
| Healthy | 0.995 | 1.000 | 0.997 | 362 |
| Rust | 0.999 | 0.997 | 0.998 | 672 |
| Blast | 0.998 | 0.998 | 0.998 | 436 |
| Downy mildew | 0.996 | 1.000 | 0.998 | 232 |
| Not millet | 1.000 | 0.999 | 1.000 | 2,768 |

With both rejection checks, as the dashboard runs:
- millet images classified correctly: **1,699 / 1,702**; wrongly rejected as "no millet": **0**
- non-millet test images rejected: **2,766 / 2,768** (the 2 misses are maize leaves called Healthy)
- **objects never shown in training** (church, golf ball, grape leaves): **3,121 / 3,123** rejected (2 golf balls got through)

**Limitations (please read):**
- **Blast comes from one source only** (the field dataset: 256×256 photos of single leaves on blurred backgrounds). Healthy is mostly Roboflow close-ups. The model may partly use photo style, so the scores above are likely higher than on new phone photos. Testing on your own phone photos is the real check.
- Only 6 real millet photos from an independent source were available (the old PESGL demo images). Of the 2 healthy leaves, one is called Healthy and one is rejected as "no millet"; the downy-mildew "green ear" photos (not leaves) are rejected; the Exserohilum leaf-spot photos are not a class (one rejected, one called Rust).
- Diseases that are not classes (Exserohilum leaf spot, smut, ergot, bacterial streak) will be shown as the nearest class or rejected.
- Maize, sugarcane and other grass leaves look like millet and may occasionally be accepted.
- The similarity threshold was lowered from 0.449 (validation 1st percentile) to 0.30 because 0.449 rejected real millet photos; the comparison is in `results/v2/gate_threshold_study.json`.

**Files:**
- New: `src/train_cnn.py` (training), `artifacts/disease_v2.onnx` (16.8 MB), `artifacts/disease_v2.json` (classes, preprocessing, thresholds), `artifacts/disease_v2_centroids.npy`, `results/v2/` (metrics, report, test list, threshold study), `tests/test_disease_v2.py` (5 tests), `data/external/` (downloaded negatives).
- Replaced: `src/infer.py` (same `PearlMilletDiseaseModel.predict_from_image` call the dashboard uses; new keys `status`, `message`, `millet_detected`), `artifacts/schema.json`, `artifacts/manifest.json`, `results/metrics.json`.
- Kept as legacy: `src/infer_v1.py`, `artifacts/disease_v1.onnx`, `artifacts/schema_v1.json`, `labels.json`, `results/v1/`. `predict_from_features` still uses the v1 model.
- Dashboard: `static/app.js`, with a new disease result panel (condition, message, scores; nothing for "no millet") and updated page text. No other page changed.
- Backup before the change: `backup/v1.4.0_before_disease_v2_2026-12-05/` (whole module 6 and `app.js`).

**Retrain:** `python3 src/train_cnn.py --mode final` (about 25 min on this Mac). `--mode eval` holds out cars, trucks and tomato to test rejection of those exact objects (it does not export a model).

**Tests:** 5 disease tests, 49 dashboard tests and the frontend check passed. Checked through the running dashboard: Rust → Rust, Blast → Blast, car → no millet, tomato leaf → no millet.

## 13. Units: published kg/ha references are converted to mg/kg before comparing (6 Dec 2026)

**Why:** the sensor and manual entries are in **mg/kg**; the Uttar Pradesh references are published in **kg/ha**. Until now (direct mode, section 10) the numbers were compared as written, so "40 kg/ha" was treated as "40 mg/kg". That is why the dashboard said "published kg/ha, compared as mg/kg" and "provisional".

**Now (converted mode, the default):** readings and manual values stay in mg/kg. Each reference is converted to mg/kg first, then compared:

| Nutrient | Conversion |
|---|---|
| N | N (kg/ha) ÷ 2.24 |
| P | P2O5 (kg/ha) × 0.4364 ÷ 2.24 |
| K | K2O (kg/ha) × 0.8301 ÷ 2.24 |

2.24 kg/ha = 1 mg/kg (top 15 cm of soil, bulk density 1.5 g/cm³, the project's existing factor). 0.4364 and 0.8301 turn P2O5 and K2O into the elemental P and K the sensor reports.

| Reference | Compared as (mg/kg) |
|---|---|
| Pearl millet rainfed 40:20:20 | 17.86 / 3.90 / 7.41 |
| Pearl millet irrigated 60:20:40 | 26.79 / 3.90 / 14.82 |
| Proso / barnyard 40:20:0 | 17.86 / 3.90 / no K target |

**What changes for you:**
- Typing 40/20/20 no longer gives a perfect pearl match (40 mg/kg is not 40 kg/ha). The perfect pearl rainfed reading is now about 18 / 4 / 7 mg/kg.
- Readings with K well above 15 mg/kg (e.g. 18 / 4 / 40) match proso/barnyard (40:20:0, no K target).
- Your earlier sensor reading 17 / 24 / 49 still gives barnyard (match 64, was 56).
- The tolerance stays ±10 mg/kg. The converted targets are small (P 3.90, K 7.41), so ±10 is a wide window, especially for P. If you want it tighter, ±10 kg/ha would be ±4.46 mg/kg (`"tolerance"` in `up_npk_reference_v1.json`).
- The dashboard shows each reference as "20 kg/ha → 7.41" and the status "units converted (both mg/kg)". It still notes that a fertilizer dose is not a soil-test value; the units match now, the quantities are still different.
- All 21 history rows were recomputed in converted mode (now 18 proso, 3 pearl).

**Files:** `data/millet/up_npk_reference_v1.json` (`comparison_mode` "converted", unit status and notes), `src/milletiq.py` (docstring and conversion wording), `static/app.js` (one note line), `tests/test_millet.py` and `tests/test_automation.py` (converted expectations), `UP_NPK_REFERENCES.md`, `MILLETIQ_ALGORITHM.md`, `NPK_TEST_REPORT.md`, history DB. Back to direct mode: set `"comparison_mode": "direct"`.

**Backup:** `backup/v1.5.0_before_converted_mgkg_2026-12-06/` (the files above and `prediction_history.db`).

**Tests:** 17 module tests, 49 dashboard tests and the frontend check passed. Checked through the running dashboard: 18/4/7 mg/kg → Pearl millet rainfed, match 99.

## 14. Proso versus barnyard: no more alphabetical tie-break (6 Dec 2026)

**Problem:** proso and barnyard have the same Uttar Pradesh dose (40:20:0), so only the environment separates them. Between 27 and 30 °C (pH around 6.5) both are 100 % suitable, so the last tie-break was the name, and "Barnyard" always beat "Proso".

**Now:** on a full tie, the millet whose current temperature and pH (and seasonal rainfall, when given) sit **nearest the middle of its optimum range** ranks first. Optimum ranges (from `millet_consolidated_v1.csv`): proso 20–30 °C, barnyard 27–33 °C.

| Temperature (pH 6.5, high K) | Before | Now |
|---|---|---|
| up to 26 °C | Proso (barnyard less suitable) | Proso |
| 27–29 °C | Barnyard (alphabet) | **Proso** (nearer its optimum centre) |
| 30 °C and above | Barnyard | Barnyard |

The explanation on the dashboard says why, e.g. "Equally suitable as Barnyard millet; Proso millet ranks first because the current temperature and pH are nearer the middle of its optimum ranges (offset 0.8 vs 0.833)".

**Which millet you can get, in short:**
- Pearl millet: K up to about 17 mg/kg (rainfed target 7.41, irrigated 14.82).
- Proso or barnyard: higher K (their 40:20:0 dose has no K target); then the temperature decides, proso below about 30 °C and barnyard from 30 °C.
- Finger, foxtail, little, kodo millet and sorghum are never recommended: no verified Uttar Pradesh dose.

**Files:** `src/milletiq.py` (`optimum_offset`, ranking key, explanation line), `tests/test_millet.py` (new test). History recomputed (18 proso, 3 pearl). Backup: `backup/v1.5.0_before_converted_mgkg_2026-12-06/milletiq.py.before_centrality` and `prediction_history.before_centrality.db`.

**Tests:** 18 module tests, 49 dashboard tests and the frontend check passed.

## 15. Crop yield: Bajra district model replaces the all-crop model (14 Dec 2026)

**Before (v1):** one Random Forest for 55 crops at state level (year, area, rainfall, crop, season, state). Bajra MAE 0.67 t/ha on 85 test rows.

**Now (v2):** a Bajra (pearl millet) model at district level, from the RI-01 "Yield Prediction" project: district, year, area and **last year's yield**, trained on the ICRISAT district data (260 districts, 1967-2017).

| Test | v1 | v2 method | Last year's yield alone |
|---|---|---|---|
| v1's own table, 83 Bajra rows (t/ha) | 0.670 | 0.580 (Extra Trees), 0.664 (RF) | 0.335 |
| Same, without 3 rows of ~17 t/ha | 0.473 | 0.341 (RF) | 0.272 |
| District table, 2,001 rows 2007-2017 (kg/ha) | 503.7 (v1-style, no last-year input) | **311.2** (shipped) | 313.7 |

**What you see on the dashboard (Crop yield page):** fields District, Crop_Year, Area_ha, Previous_Yield_kg_ha (sample: Jaipur 2018). The answer is in kg/ha, with "last year ... kg/ha" underneath. A district that is not in the data still gets an estimate, marked "district not in training data".

**Honest note:** last year's yield does most of the work. The model is only slightly better than simply repeating last year on average, though it makes fewer large errors. That is why both are shown.

**Files:** new `src/train.py`, `src/infer.py` (same `CropYieldModel.predict_one` call), `src/compare_v1_v2.py`, `artifacts/yield_v2.onnx` (0.46 MB), `artifacts/schema.json`, `artifacts/manifest.json`, `results/metrics.json`, `results/model_comparison_v2.csv`, `results/v1_vs_v2_comparison.json`, `data/raw/bajra_district_icrisat.csv`, `tests/test_yield_v2.py` (7 tests). Legacy v1: `src/train_v1.py`, `src/infer_v1.py`, `artifacts/yield_v1.onnx`, `artifacts/schema_v1.json`, `results/v1/`. Dashboard: `app.py` (sample input), `static/app.js` (District is a text field, unit and last-year line, honesty note).

**Backup:** `backup/v1.6.0_before_yield_v2_2026-12-14/` (whole Module 5, `app.py`, `app.js`).

**Tests:** 7 yield tests, 49 dashboard tests and the frontend check passed; checked through the running dashboard (Jaipur 2018 -> 1,362 kg/ha, last year 1,454).

## 16. Disease page: photo check, heatmap, sourced advice and a weather warning (16 Dec 2026)

The disease model is unchanged (Module 6 v2.1.0). Four things were added around it, because the model's answer alone was not enough to act on.

**1. The photo is checked before the model runs.** Four measurements on the same 224x224 the model sees: sharpness (variance of the 4-neighbour Laplacian), brightness (mean grey), clipping (share of pixels >= 250, for glare) and leaf share (share of leaf-coloured pixels, for "too far away"). A photo that fails gets one instruction ("Hold the phone still and tap the leaf to focus") instead of a disease name. Limits are the 1st/99th percentile of the 11,532 millet training photos taken **per source**, keeping the most permissive value: pooled percentiles threw out 46% of the PESGL field photos, the ones that look most like a farmer's. The calibrated limits reject 209 of 11,532 training photos (1.8%), PESGL 6 of 177.

Test photos that fail the check were still classified correctly (22/22), so the dataset alone cannot justify the check. The evidence is a degradation study on 120 clean test photos:

| Degradation | Model correct | Check fires | Model says "no millet" |
|---|---|---|---|
| none | 120/120 | 0% | 0% |
| blur radius 4 px | 101/120 | 57% | 7% |
| blur radius 8 px | 66/120 | 99% | 43% |
| brightness x0.15 | 84/120 | 100% | 23% |
| brightness x0.1 | 49/120 | 100% | 40% |
| leaf shrunk to 0.5 | 4/120 | 100% | 97% |

A distant leaf is the dangerous case: accuracy collapses and the model calls it "no millet" 97% of the time, which a farmer would read as "my crop is fine". So a "far" photo is always sent back. For the other problems a confident "not millet" (p >= 0.9) is still allowed through, because 82% of non-millet objects that fail the check are confidently rejected, against 2.9% of blurred real leaves and 0% of dark ones.

**2. "Where the model looked".** A Grad-CAM heatmap is drawn over the photo. The network global-average-pools before its head, so the gradient of a logit with respect to a feature map is identical at every spatial position and can be written in closed form (`d logit_c / d a_k = sum_j head.W[c,j] * hardswish'(z_j) * embed.W[j,k]`); the weights come from the ONNX file via a small cache, `artifacts/cam_weights.npz`, so there is no PyTorch, no autograd and no `onnx` package. If the heatmap cannot be drawn, the diagnosis and advice are still returned. (Fixed 17 Dec 2026: the first version read the weights with the `onnx` package, which the dashboard's environment does not have, and every photo failed with "No module named onnx". `tests/test_disease_endpoint.py` now posts real photos.) The model file gained a third output, `features` (1,960,7,7), by renaming an existing tensor; logits and the embedding are bit-identical afterwards (max difference 0.0).

Whether the model reads the leaf was measured on 300 millet and 100 not-millet test photos. The outer ring is 44% of the area, so evenly spread attention would put 0.44 of the heat there; millet photos average 0.309. Blast is the most focused (top 10% of pixels hold 0.386 of the heat) and Healthy the most diffuse (0.178), which fits, since Healthy has no lesion to look at. Not-millet photos have a similar border share (0.322) but a much flatter peak (0.209).

**3. Advice after the answer.** What the disease is, what favours it and what to do, with every treatment line attributed: the TNAU Agritech cumbu disease pages, the TNAU forecast for December 2026, the TNAU north-east monsoon alert of 28 October 2026, and ICRISAT Information Bulletin 89 (Thakur, Sharma & Rao 2011). Nothing is written from memory. The page lists the sources and asks the farmer to confirm doses with the local KVK.

**4. Disease risk from the weather, no photo needed.** A new button counts the forecast hours that fall inside each disease's published weather window (downy mildew 85-90% RH with 20-30 C, blast above 90% RH with 25-30 C, rust nights below 20 C with dew, approximated by RH >= 90% following Sentelhas et al. 2008, *Agric. For. Meteorol.* 148:392-400), all quoted verbatim with their section references. A day counts as favourable at 6 or more such hours; 3 or more such days is "high", 1-2 "moderate", 0 "low". **Those two cut-offs are this project's reading, not the sources'**, and the page says so. The result always says the weather suits the disease, never that the disease is present.

**Files:** new `module_06_pearl_millet_disease/src/quality.py`, `src/heatmap.py`, `src/risk.py`, `src/calibrate_quality.py`, `src/heatmap_study.py`, `artifacts/quality.json`, `artifacts/disease_advice.json`, `artifacts/disease_risk.json`, `results/quality.json`, `results/heatmap_study.json`, `results/heatmap_examples.png`, `tests/test_quality_heatmap_risk.py`. Changed: `src/infer.py` (`check_quality`, `explain`, `advice()`, `save_heatmap()`), `artifacts/disease_v2.onnx` (third output), `tests/test_disease_v2.py`. Dashboard: `app.py` (heatmap files served from a random 32-hex name, only 40 kept; `GET /api/disease/risk`), `static/app.js`, `static/index.html`, `static/styles.css`.

**Tests:** 33 Module 6 tests (including the closed-form Grad-CAM against a numerical gradient) and 52 dashboard tests passed. Checked through the running dashboard: a photo returned a heatmap URL and advice with 4 sources, the heatmap was served as a PNG, a path-traversal request for `app.py` returned 404, and `/api/disease/risk` returned a 7-day table for the saved location.

## 17. Crop yield: millet-only district model (v4) replaces the Bajra model (18 Dec 2026)

**Before (v2):** Bajra only, ICRISAT district data to 2017. The user typed district, year, area and last year's yield. On its test it was barely better than simply repeating last year (MAE 311 vs 314 kg/ha).

**Now (v4):** one model for **Bajra, Jowar, Ragi and Small millets**, trained on the government's district crop statistics (DES portal, 1997-98 to 2022-23, downloaded by `src/fetch_des_millets.py`) with IMD 0.25 degree gridded rainfall. It predicts the change from the district's 5-year average. Chosen on 2016-2018 among 8 candidates (Ridge, Huber, HistGradientBoosting, Extra Trees; one model for all millets or one per crop), then scored once on 2019-2022:

| Test 2019-2022 (2,423 district-seasons) | MAE kg/ha |
| --- | --- |
| v4 HistGradientBoosting, one model for all millets | **250.6** |
| 5-year district average | 269.4 |
| Last year's yield | 284.7 |

Bootstrap over districts: v4 minus 5-year average -18.8 kg/ha (95% CI -23.5 to -14.1). By crop (v4 / 5-year average): Bajra 271 / 292, Jowar 295 / 323, Ragi 193 / 195, Small millets 160 / 169.

**What you see on the dashboard (Crop yield page):** fields Crop, Season, State, District (with suggestions from the model's records), Crop_Year, and optional Area_ha and Season_Rain_mm (sample: Bajra Kharif, Jaipur, 2023). Blank area = last recorded area; blank rain = normal rain (a forecast at sowing). The answer is in kg/ha with "5-yr average ... · last recorded ... (2022-23)" underneath; warnings (records end in 2022-23, small area, Ragi no better than the average) appear below it. Metrics row: MAE, 5-yr average MAE, Last-year MAE. A misspelt district gets "Did you mean ...".

**Honest note:** the gain over the 5-year average is real but modest (about 7%), and none for Ragi. Seasonal rain totals add almost nothing. District averages, not farms.

**Files:** module `src/train.py` (now v4), `src/infer.py` (now v4, same `CropYieldModel.predict_one` call), new `src/features_v4.py`, `src/fetch_des_millets.py`, `src/build_dataset_millets.py`, `artifacts/yield_v4.onnx`, `artifacts/history_v4.json`, `artifacts/schema.json`, `artifacts/manifest.json`, `results/metrics.json`, `results/v4/`, `data/raw/des_millets_district.csv`, `data/raw/des_district_coords*.csv`, `data/raw/imd_season_rain.csv`, `data/processed/millets_district_v4.csv`, `tests/test_yield_v4.py` (11 tests). Legacy v2: `src/train_v2.py`, `src/infer_v2.py`, `artifacts/schema_v2.json`, `artifacts/manifest_v2.json`, `results/v2/metrics.json`. Dashboard: `app.py` (v4 sample, `GET /api/yield/options`), `static/app.js` (suggestion lists, optional fields, result line, metrics labels, warnings). Android app: `vrps_app/scripts/build_assets.py` now reads `schema_v2.json`, so the app keeps yield v2 until its screen is changed.

**Backup:** `backup/before_yield_v4_2026-12-18/` (`app.py`, `app.js`, `index.html`, the v2 module files, `build_assets.py`).

**Tests:** 18 yield tests (11 v4, 7 legacy v2/v1), 52 dashboard tests and the frontend check passed. `tests/test_live_moisture.py` fails to import (`MOIST_ID` is no longer in `live.py` since its 17 Dec edit); unrelated to this change. Checked through the running dashboard: Jaipur Bajra Kharif 2023 -> 1,950 kg/ha (5-yr average 1,852, 2022-23 1,778); with 250 mm rain (46% of normal) -> 1,703 kg/ha; "Tumakuru" -> "Did you mean: Tumkur?".

**Follow-up fixes (18 Dec 2026, same day):**
- The "disease risk from the weather" box showed on every module page. Its CSS (`.risk-row { display: flex }`, from entry 16) overrode the `hidden` attribute; `styles.css` now has `.risk-row[hidden] { display: none; }`, so it appears only on the disease detection page.
- Crop and Season on the yield page are now dropdowns: "Bajra (pearl millet)", "Jowar (sorghum)", "Ragi (finger millet)", "Small millets (kodo, kutki, foxtail ...)", and the seasons recorded for the chosen millet. Before, Crop was a text box pre-filled with Bajra, so the page looked Bajra-only.
- The yield answer showed the crop name instead of the yield (the v4 result has a `crop` field, which the result view picked first); it now shows e.g. "756 kg/ha". Yield metrics read "250.6 kg/ha" instead of "250.6000".
- Checked on the running dashboard with a scripted page (jsdom): risk box hidden on Crop yield and Soil fertility, shown on disease detection; Jowar Rabi, Solapur 2023 -> 756 kg/ha (5-yr average 685, 2022-23 778).
- Browsers kept showing the old page after updates (no cache lifetime on `/`, `app.js`, `styles.css`, so they reused stale copies, and the risk box still appeared everywhere). `app.py` now sends `Cache-Control: no-cache` for the page and `/static/` files (the browser revalidates by ETag: a cheap 304 when unchanged), and `app.js` also hides the risk box with an inline style outside the disease page.
- `live.py` was restored to its committed version: an uncommitted 17 Dec edit had removed `MOIST_ID` and the live soil-moisture code that `app.py` still uses, so every `/api/live/inputs/...` call failed with an ImportError. The removed edit is kept in `backup/before_yield_v4_2026-12-18/dashboard/live_uncommitted_2026-12-17.py`. 55 dashboard tests pass (including `test_live_moisture.py`).
- Gappy yield records no longer end in an error. Where a millet is barely grown (e.g. Jowar Kharif in Ghaziabad: 1-40 ha, no records 2014-2016), the model's "3 of the previous 5 years" rule fails; `infer.py` now falls back to the average of the latest recorded years within 10 years (up to 5), marked `method: "recent-average fallback"` and shown as "recent average of N recorded years (model not used)". Fewer than 3 records in 10 years still gives an error, now with the latest recorded years and a hint. Ghaziabad Jowar Kharif 2018 -> 835 kg/ha (2010-2013, 2017). 21 yield tests pass.


## 18. Crop yield v5: any year, missing years kept as gaps, "insufficient data" instead of errors (18 Dec 2026)

**Why:** v4 needed 3 of the 5 years before the chosen year to be recorded, and for years after 2022-23 it reused the last records as if they were last year. Government records have gaps (e.g. Ghaziabad Jowar has no rows for 2014-2016 because DES does not publish them), so many districts gave an error, and future years such as 2028 or 2030 were not really forecast. Its fixed cut at 6,000 kg/ha also dropped genuine records (Guntur Rabi Jowar, 6-8 t/ha).

**Now (v5):**
- **Data checks** (`src/data_v5.py`): every DES row is kept and flagged: `ok`, `small_area` (<10 ha), `missing_production` (kept as missing, never 0) or `implausible` (23 rows: far above the district's own history with no same-year support from a neighbouring district, or above 12,000 kg/ha). 67 recorded zero yields stay zero. No duplicates; similar district names were checked and are different districts. Audit: `results/v5/data_audit.json`.
- **Model** (`src/train.py`, `src/features_v5.py`): one pooled multi-horizon model for all four millets. From the records up to an origin year it predicts 1-15 years ahead, using what is actually recorded (number of records, gap, recent level, trend, state context, area, rain as % of normal). Missing years are never filled. Chosen on validation (origin 2005, targets 2006-2011) among Extra Trees, Random Forest, XGBoost, HistGradientBoosting and Ridge, then tested on rolling origins 2007/2011/2014/2018 with targets 2012-2022:

| Test (36,160 predictions) | MAE kg/ha | R² | WAPE % |
| --- | --- | --- | --- |
| v5 Extra Trees | **357.0** | **0.556** | **27.9** |
| Recent mean (last 5 records) | 367.8 | 0.528 | 28.8 |
| Last usable record | 386.5 | 0.464 | 30.2 |
| Historical mean | 397.5 | 0.466 | 31.1 |
| Historical linear trend | 469.9 | 0.086 | 36.8 |

- **Cases:** A good district records, B incomplete, C 1-2 records, D no usable district record so the state series is used (labelled "state-level evidence"; production needs an area you enter), E nothing usable in the state either, so "Insufficient data" and no number.
- **Dashboard yield page** (same layout): the answer box, messages, a history chart (DES records as green points joined only between consecutive years, unused rows hollow red, "×" where production is not published, the estimate as an orange diamond with its 80% range in a shaded "beyond DES records" area), and a table: predicted yield, production (yield × area and where the area came from), crop and season, historical average, last record with year, difference, data available, forecast horizon, evidence case, rain, typical error for that case and horizon, and the DES record when the year is inside the records. Metrics row: MAE, Recent-mean MAE, Last-record MAE. The sample is now Jaipur Bajra Kharif 2028. `app.py` keeps one loaded yield model (the v5 ONNX is 42 MB) instead of loading it per request.

**Honest note:** the overall gain over the recent mean is small (about 3%). For Jowar, Ragi and series with only 1-2 records the recent mean, shown beside the estimate, did slightly better. Long-range values follow the 1997-2022 pattern of rising yields. Known rain barely helps (356.1 vs 357.0).

**Files:** module `src/data_v5.py`, `src/features_v5.py`, `src/train.py` (v5), `src/infer.py` (v5, same `CropYieldModel.predict_one`), `tests/test_yield_v5.py`, `artifacts/yield_v5.onnx`, `artifacts/history_v5.json`, `artifacts/schema.json`, `artifacts/manifest.json`, `results/metrics.json`, `results/v5/`, `data/processed/millets_district_v5.csv`. v4 moved to `src/train_v4.py`, `src/infer_v4.py`, `artifacts/schema_v4.json`, `artifacts/manifest_v4.json`, `results/v4/summary_metrics.json`. Dashboard: `app.py`, `static/app.js`, `static/styles.css`.

**Backup:** `backup/before_yield_v5_2026-12-18/`.

**Tests:** 63 yield tests (v5, v4, v2/v1), 55 dashboard tests and the frontend check pass. Checked on the running dashboard: Jaipur Bajra 2028 -> 2,063 kg/ha (case A), Ghaziabad Jowar Kharif 2018 -> 1,014 (case B, gaps listed), Krishna Bajra 2030 -> 2,255 (case D, state-level), Ghaziabad Ragi Rabi 2029 -> Insufficient data (case E), Solapur Jowar Rabi 2040 -> 1,214 (beyond the tested 15 years, warning, no error figure).
