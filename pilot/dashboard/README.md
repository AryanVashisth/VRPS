# VRPS Pilot Console

> **New (24 Dec 2026): Mandi & Market Rates, schemes banner, simpler disease page.** Live mandi prices (Agmarknet via data.gov.in; set `DATA_GOV_IN_API_KEY` for full results, otherwise the public sample key returns up to 300 rows), MSP, fertilizer MRP and seed sources: `/#market`. Government schemes banner on the home page (official links; list in `reference/schemes.json`, re-check each season or set `VRPS_SCHEMES_URL`). The disease page now shows one farmer card: disease, health score, curable or not, prevention, treatment and what to spray with buy links (`reference/disease_care.json`). The crop calendar, timeline and voice assistant panel were removed from the page (old file kept in `pilot/backup/dashboard_before_simplify_2026-12-24/`).

> **New (3 Dec 2026): NPK Automation page** (CSV upload or Arduino USB → fertility + crop predictions → history & CSV export). Open `/#auto`. Plain-language guide: [CHANGES_EXPLAINED.md](CHANGES_EXPLAINED.md).

> **Phone:** `bash start_dashboard.sh --phone`, then open the printed link (e.g. http://192.168.0.196:8765/#auto) on a phone on the same Wi-Fi. See section 11 of CHANGES_EXPLAINED.md.

> **New (5 Dec 2026): MILLETIQ.** The Crop Recommendation module now recommends **millets only**, ranked mainly by N, P and K against verified **Uttar Pradesh** fertilizer references (±10 mg/kg tolerance; N/P/K 30 % each, environment 10 %). See section 7 of [CHANGES_EXPLAINED.md](CHANGES_EXPLAINED.md).

> **Earlier (5 Dec 2026): millet recommendation.** Ranks 8 millet varieties with a suitability score, top 3, soil and NPK analysis, and an explanation. It is shown on NPK Automation, in history and CSV exports, on the Crop Recommendation page and in the Live feed. All module pages now use NPK Automation's readings. See the section "Changes from 4–5 December 2026" in [CHANGES_EXPLAINED.md](CHANGES_EXPLAINED.md).

Local dashboard that loads every pilot ONNX module and runs the same `infer.py` contracts the Android path will use. It also has a **Live feed** view that takes serial monitor output and runs the models on it automatically.

## Run

```bash
cd pilot/dashboard
python3 -m venv ../.venv && ../.venv/bin/pip install -r requirements.txt   # first time only
../.venv/bin/python -m uvicorn app:app --port 8765
```

Open http://127.0.0.1:8765 and choose **Live feed** in the left rail (direct link: `/#live`).

## Live feed: serial monitor to predictions

```
sensor board --USB--> serial_bridge.py --HTTP--> app.py + live.py --> Live feed page
                      (reads lines)              parse > gate > stabilise > predict
```

**With the Arduino on USB you do not need the bridge.** The dashboard opens the port itself (NPK Automation), and every line it reads is also fed to the Live feed. So NPK Automation, the Live feed and the Soil fertility / Crop recommendation / Fertilizer pages all use the same readings. On those three module pages, "Use live Arduino readings" (on by default) fills N, P, K, pH, temperature, humidity and rainfall, and reruns the prediction whenever they change. Untick it to type your own values. Use `serial_bridge.py` only when the dashboard is not the program reading the board.

The bridge only forwards text. All decisions (is this reading believable, is it settled, which model can run) are made in `live.py`, so a bridge restart or a dashboard restart never corrupts state.

### Connect a board

```bash
../.venv/bin/python serial_bridge.py --list                      # find the port
../.venv/bin/python serial_bridge.py --port /dev/cu.usbmodem1101 --baud 9600
../.venv/bin/python serial_bridge.py --port COM5 --baud 115200   # Windows
../.venv/bin/python serial_bridge.py --port auto                 # first real port
```

Close the Arduino Serial Monitor first: a port can have one owner. The bridge prints every line it reads, so it replaces the monitor. Run one bridge per board and give each a `--source` name (`--source npk`, `--source dht`).

No hardware at hand? Use any of these:

```bash
../.venv/bin/python serial_bridge.py --replay "../../Sensor logs/NPK LOG.csv" --speed 10 --source npk
../.venv/bin/python serial_bridge.py --file "path/to/saved_monitor_output.txt" --source npk
```

### Line formats understood

| Format | Example |
|---|---|
| CSV with a header row | `Area,Timestamp,Nitrogen,Phosphorous,Potassium,Quality Flag` then `Herbal garden,14:09:38,19,27,55,1` |
| Key and value | `N: 19 P: 27 K: 55` or `Temp=24.7,Hum=57.1` |
| CSV without a header | start the bridge with `--columns Nitrogen,Phosphorous,Potassium` |

Recognised names: N/P/K (also Nitrogen, Phosphorous), Temperature (T, Temp), Humidity (H, Hum, RH), Moisture, pH, EC, Quality Flag, Area. Anything else on a line is ignored. Unreadable lines are counted and shown, never fatal.

### What the gate rejects (all visible on the page)

| Reason | Rule |
|---|---|
| device flag 0 | the firmware marked the reading bad |
| settling zeros | N, P and K all 0 at once (probe not settled) |
| out of range | outside physical limits (for example humidity above 100) |
| jump too large | temperature moves more than 0.5 per sample or humidity more than 2 |
| holdoff after jump | the next 8 samples after a jump are also dropped |

A value reaches a model only after the last 5 accepted samples agree (spread within 2 units or 10 percent for NPK, 0.5 for temperature, 2 for humidity). A new `Area` label clears the NPK window, because the probe has moved.

### What gets fed where

| Model | From the live feed | Still typed on the page |
|---|---|---|
| Soil fertility | N, P, K, pH (EC if sent) | the other nutrients are left to the imputer |
| Crop recommendation | N, P, K, pH, temperature, humidity, rainfall | nothing |
| Fertilizer | N, P, K, temperature, humidity | moisture, soil type, crop type |

**NPK Automation is the single source.** While it reads the Arduino, every shared input (N, P, K, pH, temperature, humidity, rainfall) in the Live feed and on the module pages is the value from NPK Automation's latest prediction, shown as "NPK Automation". So every module with the same inputs gets identical values. Until NPK Automation's first prediction the modules wait, and if the sensor goes quiet (no reading for 30 s) they stop rather than reuse old values. Without NPK Automation (CSV mode or the serial bridge) the same fallbacks are used: the sensor values, pH 6.5 default and the weather API.

A prediction appears only when every live input is settled. While a window is moving again the card says what it is waiting for instead of showing a stale answer. Each card lists where every input came from (live, manual, imputed).

### Reliability behaviour

- Bridge: reconnects to the port after unplug or reset, buffers up to 500 lines if the dashboard is down, resends the CSV header after an outage, heartbeats every 2 s.
- Dashboard: shows `waiting`, `connected`, `reconnecting` or `bridge offline`; values older than 30 s are marked stale and stop feeding models.
- Every session writes `live_logs/lines_*.csv` (each line, accepted or rejected, with reason) and `live_logs/predictions_*.csv`. Share these when something looks wrong. The folder is git-ignored.

### Honest limits

NPK units from the probe are not confirmed against the training tables, so live predictions are a software test, not agronomic advice. Low confidence (below 0.5) is flagged on the card.

## API

`POST /api/live/ingest` (`{line, source}` or `{heartbeat}`), `GET /api/live/state`, `POST /api/live/manual`, `POST /api/live/reset`, plus the earlier `/api/modules` and `/api/infer/{module_id}`.
