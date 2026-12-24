# VRPS Pilot Intern Manual

How to open the code, run a model, and avoid overclaiming results.

Last updated: 27 November 2026

---

## 1. What this project is

VRPS is building toward a **mobile advisory app** for farmers (India, millet-aware).  
Right now you are looking at **pilot modules**: small, offline-ready models that prove the phone path.

| You have | You do not have yet |
| --- | --- |
| Six ONNX model folders | A finished Android app |
| A laptop Pilot Console | Field-proven accuracy |
| Schemas for inputs/outputs | Sensor drivers on device |

If a mentor asks “does this advise farmers today?”, the correct answer is:  
**No. It proves offline inference and data pipelines. Field validation comes next.**

---

## 2. Folder map (start here)

```
pilot/
  README.md                 # module table
  VALIDATION_AUDIT.md       # honesty / India-fit audit
  INTERN_USER_MANUAL.md     # this file
  dashboard/                # local web console to test all modules
  module_01_soil_fertility/
  module_02_soil_moisture/
  module_03_crop_recommendation/
  module_04_fertilizer_recommendation/
  module_05_crop_yield/
  module_06_pearl_millet_disease/
```

GitHub (branch `pilot`): https://github.com/AryanVashisth/VRPS/tree/pilot/pilot

### Original module numbers vs pilot folders

The research plan numbered Disease as #3 and Crop as #6.  
Pilot shipping order put Crop earlier as `module_03`. Map:

| Pilot folder | Original plan |
| --- | --- |
| module_01_soil_fertility | #1 Soil |
| module_02_soil_moisture | #2 Moisture |
| module_03_crop_recommendation | #6 Crop |
| module_04_fertilizer_recommendation | #4 Fertilizer |
| module_05_crop_yield | #5 Yield |
| module_06_pearl_millet_disease | #3 Disease |

---

## 3. Anatomy of one module

Every module follows the same shape:

```
module_XX_.../
  artifacts/
    *.onnx          # model the phone will load
    schema.json     # feature names, version, Android notes
    labels.json     # id → class name (classification only)
  src/
    train.py        # rebuild model (heavier)
    infer.py        # run prediction (what the app mirrors)
  data/             # raw / processed tables (or demo images)
  results/          # metrics.json and plots
  docs/             # short pilot notes
  README.md
  requirements.txt
```

**Golden rule:** Android and Python must use the same `feature_order` (or `inputs`) from `schema.json`. Never invent column names.

---

## 4. One-time setup

```bash
cd "pilot"
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r module_01_soil_fertility/requirements.txt
pip install -r dashboard/requirements.txt
```

Use the shared `pilot/.venv` for demos. Do not create a `.venv` inside each module folder.

---

## 5. Run a single prediction (CLI)

Example — soil fertility:

```bash
cd module_01_soil_fertility
../.venv/bin/python -m src.infer
```

Example — disease from an image:

```bash
cd module_06_pearl_millet_disease
../.venv/bin/python -m src.infer
# or pass a path:
../.venv/bin/python -m src.infer data/demo_images/healthy__PESGL_1.jpg
```

Each `infer.py` prints JSON: label (or number), confidence when available, `model_version`.

---

## 6. Run the Pilot Console (all modules)

```bash
cd dashboard
../.venv/bin/uvicorn app:app --port 8765
```

Open http://127.0.0.1:8765

1. Start on **Stack overview** (six modules, ready/pending)  
2. Open one module  
3. **Load sample** → **Run inference**  
4. For disease, upload a leaf image from `module_06_.../data/demo_images/`

Predictions stay on your laptop (ONNX Runtime). No cloud call.

### 6b. Feed serial monitor output automatically (Live feed)

1. Start the console as above, open **Live feed**.
2. In a second terminal: `../.venv/bin/python serial_bridge.py --list`, then `--port <your port> --baud <your baud>`. Close Arduino Serial Monitor first.
3. Watch the link dot turn green, readings appear under *Sensor values*, and *Predictions* fill in once N, P, K, temperature and humidity are settled.
4. Rejected lines are shown with a reason. If the pass rate is low, read the reasons before touching the code.

Full detail, formats and rules: `dashboard/README.md`. Share the CSVs in `dashboard/live_logs/` when reporting a problem.

---

## 7. What each module does (intern-level)

### Module 1 — Soil fertility
- **In:** N, P, K, ph, ec, oc, S, zn, fe, cu, Mn, B  
- **Out:** Less Fertile / Fertile / Highly Fertile  
- **Metric to quote:** macro F1 (not only accuracy)  
- **Careful:** training mixes India SHC rows with other tables; units are not identical across sources. Ask before treating phone inputs as kg/ha.

### Module 2 — Soil moisture (4 hours ahead)
- **In:** lag and rolling features from a moisture time series  
- **Out:** predicted water content; `recommended` follows persistence while that policy wins  
- **Careful:** dataset is not yet campus India. Quote the policy, not “our Indian field forecast”.

### Module 3 — Crop recommendation
- **In:** N, P, K, pH, Temperature, Humidity, Rainfall  
- **Out:** one of 22 crop names  
- **Careful:** **no pearl millet / bajra class**. Never demo this as millet advice.

### Module 4 — Fertilizer name
- **In:** weather + moisture + N/P/K + soil type + crop type  
- **Out:** fertilizer product name (Urea, DAP, grades, …)  
- **Careful:** only 99 clean rows. This is not a Soil Health Card dose (kg/ha) engine.

### Module 5 — Millet district yield (v5, 18 Dec 2026)
- **In:** crop (Bajra, Jowar, Ragi, Small millets), season, state, district, **any year** (e.g. 2028, 2030, 2035); optional area (ha) and season rain (mm)  
- **Out:** district yield in kg/ha with production, the historical average and last record from the DES data, how many years are recorded or missing, how far ahead the forecast is, the typical error for that case, messages, and a chart (record gaps stay gaps; the forecast is an orange diamond in a shaded "beyond DES records" area). When there is no usable record for the crop and season in the district or the state, it answers "Insufficient data" instead of a number.  
- **Careful:** test (2012-2022, 1-15 years ahead) MAE 357 kg/ha vs 368 for the recent 5-record mean and 387 for the last record. For Jowar, Ragi and districts with only 1-2 records the recent mean did slightly better. "Case D" answers use state-level evidence, not the district. Long-range values follow the 1997-2022 rising trend. District averages, not farms. Old models kept: v4 `src/infer_v4.py`, v2 Bajra `src/infer_v2.py` (still used by the Android app), v1 `src/infer_v1.py`.

### Module 6 — Pearl millet leaf disease (v2.2.0)
- **In:** leaf photo → 224×224 → MobileNetV3 CNN (ONNX)  
- **Out:** Healthy / Rust / Blast / Downy mildew, or “no pearl millet leaf detected”, or “photo not clear enough” with the reason  
- **Also:** a Grad-CAM heatmap (`python -m src.infer --heatmap --explain`, written to `results/heatmaps/`), treatment advice from TNAU and ICRISAT with every line sourced (`artifacts/disease_advice.json`), and a weather-only risk check (`src/risk.py`)  
- **Careful:** the photo check comes first — a leaf that fills too little of the frame is always sent back, because the model then says “no millet” 97% of the time instead of being wrong out loud. The weather risk says the weather suits the disease, never that the disease is present, and its 6-hour / 3-day cut-offs are ours, not the sources’. Exserohilum leaf spot has no class. The old colour model is `src/infer_v1.py`.

---

## 8. How to read `metrics.json` without fooling yourself

1. Prefer **macro F1** for classification (every class counts).  
2. Prefer **MAE** for regression; also check a crop slice (e.g. Bajra).  
3. If train and test can share the same leaf or the same duplicated row, scores look too good.  
4. `onnx_sklearn_agreement` only proves conversion, not field truth.  
5. If confidence is ~0.4 to 0.5, say “uncertain” in any demo.

---

## 9. Meeting arc (so you know why folders exist)

| Meets | Theme |
| --- | --- |
| 30 to 33 | Sensors → schema → campus Dataset v0.1 → live Module 1 trial |
| 34 to 37 | Remaining pilots + console → close stack → Month 6 integration writing |

Do not redo sensor workshops when the topic is fertilizer/yield/disease.

---

## 10. Coding habits for this repo

1. Change features? Update `schema.json`, retrain, re-export ONNX, re-check `infer.py`.  
2. Never commit `.venv`, `__pycache__`, or huge raw image archives.  
3. Do not add “Co-authored-by” or tool names on slides or commits.  
4. Keep README honesty lines when you touch a module.  
5. For Android later: one screen → one schema → one ONNX file → one result string.

---

## 11. Mini checklist before you demo

- [ ] Console shows the module as **ready**  
- [ ] You can explain inputs in one sentence  
- [ ] You can name the metric you trust  
- [ ] You say one honesty line (millet gap / small n / persistence / lab images)  
- [ ] You do not promise farmer accuracy

---

## 12. Who to ask

If schema fields and campus sensors disagree, stop and write the mismatch in the Sensor Schema Map (Meet 31 deliverable). Do not “fix” the model to match a wrong unit.
