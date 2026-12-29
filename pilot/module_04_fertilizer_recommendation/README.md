# Pilot Module 4: Fertilizer recommendation

Predicts a fertilizer name (7 classes) for millet crops. Trained on `data/raw/millet_fertilizer_dataset_clean.csv` (14,000 rows, 8 millet crops, 2,000 rows per fertilizer).

Inference uses **ONNX Runtime only** (on Android: `onnxruntime-android`). No network is needed. All preprocessing is inside the ONNX graph. The model uses only Nitrogen, Potassium and Phosphorous; the other five inputs do not change the label in the data. The ONNX graph still takes all eight inputs, so callers do not change.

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
    "Potassium": 0, "Phosphorous": 12, "Soil Type": "Loamy", "Crop Type": "Pearl Millet",
})
# {fertilizer_id, fertilizer, confidence, probabilities, npk_unit, need_kg_per_ha, soil_levels, model_version}
```

## What N, P, K mean

The model takes what the **crop needs** (N-P2O5-K2O in kg/ha). A soil test says what the **soil holds**, which is the opposite. Say which one you send with `npk_unit`:

| `npk_unit` | Your numbers are | What happens |
| --- | --- | --- |
| `need` (default) | the crop's need, kg/ha | go to the model as they are; above 150-100-100 they are refused as a likely soil test |
| `kg/ha` | a Soil Health Card reading | turned into a need first |
| `mg/kg` | an NPK sensor reading | x 2.24, then as above |

From soil to need (`src/need.py`, numbers in `artifacts/dose_table.json` -> `soil_test`): rate each nutrient Low, Medium or High (limits of Module 1), raise the crop's dose by 25% for Low and lower it by 25% for High ([ICAR, Indian Farming, March 2020](https://epubs.icar.org.in/index.php/IndFarm/article/download/105423/41277/273019)), and take half of the N at sowing.

## Dose calculator

The model only names the product. `src/dose.py` turns it into a dose for the farmer's field, using the rules in `artifacts/dose_table.json`:

- **Quantity.** Urea is dosed to meet the crop's N need. Every other product is dosed to meet the crop's P2O5 need. Formula: kg/ha = need / (nutrient % / 100), then kg/acre = kg/ha × 0.4047. Crop needs are typical rainfed values from ICAR-IIMR / AICRP. Field size can be in acres or bigha (1 bigha = 0.625 acre, pucca bigha).
- **Timing.** Urea goes half at sowing and half 25-30 days after sowing. Every other product goes in fully at sowing.
- **Cost.** kg / bag size × a fixed reference price per bag, with a note that the dealer's price may differ.
- **N gap.** If the product gives less than 90 % of the crop's N need, the calculator says so and suggests asking the KVK about Urea.

```python
from src.dose import calculate_dose
calculate_dose("DAP", "Pearl Millet", 2, "acre")
# kg_per_acre 26, total_kg 53, splits [{At sowing: 53 kg}], cost_inr 1430, n_gap True
```

The dashboard calls it through `POST /api/fertilizer/dose`. The Android app reads the same `dose_table.json` (`DoseCalculator.kt`). To change a price or a crop's need, edit the JSON only. Tests: `tests/test_dose.py`.

## Ship to Android

Copy `artifacts/model.onnx`, `schema.json`, `labels.json`, `dose_table.json`. Inputs are eight tensors named in `schema.json` (`onnx_input`): six `float32[1,1]` and two `string[1,1]` (Soil_Type, Crop_Type). Outputs: label id and `float32[1,7]` probabilities.

## Rebuild

```bash
python -m src.train
```

## Results (v3.0.0)

Each label in the dataset is the product whose grade is closest in proportion to the need. v2.0 learned amounts, so it could fail on needs larger than the training data, and soil readings went in as if they were needs: on real Soil Health Cards it answered Urea where the soil had the most nitrogen. v3.0 scales N, P, K down together into the training range and turns soil readings into a need.

| Recipe | 5-fold CV, 3,583 different N-P-K values | Public table, 99 rows, never trained on | Every need a soil test can give (216) |
| --- | --- | --- | --- |
| **SVC C=10, gamma 0.2 (shipped)** | **100%** | **97** | **216** |
| Random forest | 99.6% | 96 | 208 |
| Logistic regression C=10 | 99.97% | 95 | 198 |
| Logistic regression C=10, no scaling (v2.0 recipe) | 99.97% | 93 | 194 |

- The last column compares with the closest-proportion rule, worked out without the model.
- 100% means the model has learned that rule. It is not a field result: no field trial has tested these products.
- Of the 14,000 rows only 3,583 have different N-P-K values. v2.0's 99.99% had the same values on both sides of the split.

Full numbers: `results/metrics.json`. Tests: `tests/test_module4_real_inputs.py`.
