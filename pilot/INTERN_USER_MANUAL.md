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

---

## 7. What each module does (intern-level)

### Module 1 — Soil fertility
- **In:** N, P, K (live from USB NPK sensor), ph (manual)  
- **Out:** Less Fertile / Fertile / Highly Fertile  
- **Metric to quote:** macro F1 (not only accuracy)  
- **Units:** the model works in kg/ha. Choose kg/ha for Soil Health Card values and mg/kg for sensor values; the module converts (x 2.24). Never convert by hand first.  
- **Careful:** "Highly Fertile" is weak (63 training-data rows). The 860 public lab rows do not state their unit; kg/ha is assumed from their range.

### Module 2 — Soil moisture (4 hours ahead)
- **In:** lag and rolling features from a moisture time series  
- **Out:** predicted water content; `recommended` follows persistence while that policy wins  
- **Careful:** dataset is not yet campus India. Quote the policy, not “our Indian field forecast”.

### Module 3 — Crop recommendation
- **In:** N, P, K, pH, Temperature, Humidity, Rainfall. N, P, K are the **recommended fertilizer dose** in kg/ha (for example 40-20-20), not the soil test. Temperature and humidity are June–September averages, rainfall is the June–September total. The dashboard fills this season weather by itself.  
- **Out:** one of 7 millets: barnyard, finger, foxtail, kodo, little, pearl, proso (v3.1, trained on the dataset and on 1,278 real places)  
- **Quote this:** at **91 of 100** real places kept out of training, the first millet is grown in that district. Always answering pearl millet would give 81, so quote this next to it: in 283 districts it had not seen, it names the main millet (pearl, finger or a small millet) in **82%**, against 50% for always pearl millet.  
- **Careful:** several millets suit the same place, so the exact millet collected at a place comes first in only 27 of 100 and is in the top 3 in 61. The dashboard shows the top 2 and, in small, the third. On dataset rows it scores 92% (v2.2: 94%), because the dataset and real places disagree. On 34 published cases the answer fits the published range in 33, but the model has learned those ranges, so that is not independent proof. It knows only the kharif season.
- **Values from Google or a guide book:** choose this under "Where are these values from?". The answer is then every millet whose published range fits the values, and any of them can be right. Never quote this as accuracy: it only compares with the stored ranges.  
- **Field context (dashboard, optional):** under the inputs, pick state, district, season (Kharif/Rabi/Zaid), and slide through the soil cards to pick a soil type. These are **not model inputs**. After a prediction, "Result check" shows for the millets on the page whether each one is recorded as grown in that district and season (government records 1997–2015) and whether the soil is named as suitable (ICAR-IIMR GAP manual). The "Considering your field" pick differs from the model only when another likely millet (10% or more) has a district record for that season and a soil that is not ruled out, and the model's pick does not have both. Bajra and ragi are recorded in about 20 states, and the minor millets in 3 or none, so the pick leans towards bajra and ragi. This check has no measured accuracy. Say "district records show…", never "the model is 99% sure". Barnyard and proso millet have no district records, and foxtail, little and kodo millet are recorded in only 3 states. Source files: `module_03_crop_recommendation/data/reference/`.

### Module 4 — Fertilizer name
- **In:** weather + moisture + N/P/K + soil type + crop type. Only N, P, K change the answer; for soil readings the crop type matters too.  
- **Unit of N, P, K:** choose what your numbers are: what the crop needs (kg/ha), a Soil Health Card reading (kg/ha), or the NPK sensor (mg/kg). Soil readings are turned into the crop's need first.  
- **Out:** the product whose N-P-K is closest in proportion to that need (Urea, DAP, grades, …)  
- **Quote this:** right for 97 of 99 rows of a public table it was never trained on.  
- **Dose:** the calculator adjusts the crop's dose to the soil test and adds Urea and MOP (potash) for what the product does not cover.  
- **Careful:** the dataset's labels follow one rule, so its 100% cross-validation is not a field result. Nobody has tested the advice in a field: ask a KVK before a farmer buys.

### Module 5 — Crop yield
- **In:** year, area, rainfall, crop, season, state  
- **Out:** yield number from the table’s units  
- **Careful:** coconut rows explode all-crop error. Prefer Bajra / non-coconut metrics. Rajasthan is missing from this file.

### Module 6 — Millet leaf disease (finger + pearl millet)
- **In:** leaf image → resized to 224x224 → ONNX (ConvNeXt-V2 Nano CNN inside, v5)  
- **Out:** Blast / Downy mildew / Healthy / Mottle streak / Rust / Seedling blight / Smut / Wilt  
- **Careful:** 94.0% on the test split. Blast is 91% (sometimes called Rust), Seedling blight only 60% and Wilt 75%. Ergot is not covered. Scores are lab numbers, so say “lab baseline” until it is tested on field photos.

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
