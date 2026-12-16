# Pilot Module 4: Fertilizer recommendation

Predicts a fertilizer name (7 classes) from soil, crop and weather readings.

Inference uses **ONNX Runtime only** (on Android: `onnxruntime-android`). No network is needed. Median imputation and one-hot encoding are inside the ONNX graph.

## Quick start

```bash
cd pilot/module_04_fertilizer_recommendation
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m src.infer
```

```python
from src.infer import FertilizerModel
FertilizerModel().predict_one({
    "Temperature": 29, "Humidity": 52, "Moisture": 45, "Nitrogen": 12,
    "Potassium": 0, "Phosphorous": 36, "Soil Type": "Loamy", "Crop Type": "Sugarcane",
})
# {fertilizer_id, fertilizer, confidence, probabilities, model_version}
```

## Ship to Android

Copy `artifacts/model.onnx`, `schema.json`, `labels.json`. Inputs are eight tensors named in `schema.json` (`onnx_input`): six `float32[1,1]` and two `string[1,1]` (Soil_Type, Crop_Type). Outputs: label id and `float32[1,7]` probabilities.

## Rebuild

```bash
python -m src.train
```

## Results (v1.0.0, 99 rows after cleaning)

| Metric | Value |
| --- | --- |
| 5-fold stratified CV macro F1 | 0.954 +/- 0.064 |
| 5-fold out-of-fold accuracy | 0.980 |
| Holdout (20 rows) macro F1 | 1.000 (very noisy) |
| ONNX vs sklearn label agreement (all rows) | 1.000 |

Small sample: treat these numbers as a rough estimate. See `docs/MODULE_04_PILOT.md`.

## v2.0.0 (16 Dec 2026): soil-test-aware advisor is now the primary recommendation

**Audit of v1** (`python -m src.audit_v1` -> `results/audit_v2.json`): the 95%+ scores are genuine *for this dataset*, but the label is a 7-leaf rule on N, P, K alone. Repeated 5x10 CV: N/P/K only macro F1 1.000; temperature/humidity/moisture only 0.169 (chance). Across all 55 crop x soil combinations at fixed N/P/K the output barely changes. At the edges it is agronomically inverted (N-poor soil -> 10-26-26; P-rich soil -> 14-35-14), and its N/P/K scale (4-42) is not the sensor's mg/kg. v1 stays unchanged as a labelled **reference output only**.

**v2 advisor** (`src/advisor.py`, `data/advisor_reference_v2.json`):

1. Dose = verified Uttar Pradesh recommended dose from `module_03 .../up_npk_reference_v1.json` (pearl millet 40:20:20 rainfed / 60:20:40 irrigated; proso 40:20:0; barnyard 40:20:0 or 40:20:20 plains). Crops without a verified dose get **no quantity**.
2. Soil test (optional): mg/kg x 2.24 -> kg/ha -> Low/Medium/High (Soil Health Card limits). Each tested nutrient's dose is adjusted: Low +25%, Medium unchanged, High -25% (general soil-test rule, quoted from ICAR *Indian Farming* 3 June 2025 p.2 and the AgriMoon soil fertility course text pdf p.108; not a site-calibrated STCR equation). Untested nutrients keep the standard dose; a zero dose stays zero.
3. Products: exact arithmetic from statutory grades. Plan A DAP + MOP + Urea; Plan B SSP + MOP + Urea. Per hectare and for the farmer's area (ha or acre), with bag counts.
4. Timing and method: only from the cited manual pages (GAP 2025 pdf p.30 pearl millet, p.104 proso, p.118 barnyard), e.g. half N basal + half at 20-25 days, side dressing away from seed.
5. Precautions, including links to other modules: soil moisture status (Module 2) and pH.
6. **Buy online:** Amazon India and Flipkart **search links** only. No prices are shown: price data needs the platforms' affiliate APIs (approved accounts/keys), and scraping is against their terms.

Tests: `python -m pytest tests` (12).
