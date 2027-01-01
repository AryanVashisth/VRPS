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

- **Crop need.** Typical rainfed doses from ICAR-IIMR / AICRP. With a soil test (`soil_levels`, as the model returns them) each nutrient is raised by 25% when Low and lowered by 25% when High. Pearl, foxtail, little, proso and barnyard millet get potash only when the soil is Low in it.
- **Quantity.** Urea is dosed to meet the crop's N need. Every other product is dosed to meet the crop's P2O5 need. Formula: kg/ha = need / (nutrient % / 100), then kg/acre = kg/ha × 0.4047. Field size can be in acres or bigha (1 bigha = 0.625 acre, pucca bigha).
- **Top-ups.** If the product gives less than 90% of the N or K2O need, `top_ups` says how much Urea or MOP to add, when, and the cost. `p_gap` is true if Urea alone leaves P2O5 uncovered.
- **Timing.** Urea goes half at sowing and half 25-30 days after sowing (kodo millet: 35-40 days, and only with irrigation or good rain). Every other product goes in fully at sowing.
- **Cost.** kg / bag size × a fixed reference price per bag, with a note that the dealer's price may differ. Only Urea and DAP have official prices; `price_source` says where the others come from.

```python
from src.dose import calculate_dose
calculate_dose("DAP", "Pearl Millet", 2, "acre", {"N": "Low", "P": "Medium", "K": "High"})
# DAP: total_kg 53, all at sowing, cost_inr 1430; top_ups: Urea 111 kg (45 at sowing, 66 after 25-30 days), cost_inr 660; total_cost_inr 2090
```

The dashboard calls it through `POST /api/fertilizer/dose`. The Android app reads the same `dose_table.json` (`DoseCalculator.kt`). To change a price or a crop's need, edit the JSON only. Tests: `tests/test_dose.py`.

## Ship to Android

Copy `artifacts/model.onnx`, `schema.json`, `labels.json`, `dose_table.json`. Inputs are eight tensors named in `schema.json` (`onnx_input`): six `float32[1,1]` and two `string[1,1]` (Soil_Type, Crop_Type). Outputs: label id and `float32[1,7]` probabilities.

## Rebuild

```bash
python -m src.train
```

## Results (v3.1.0)

Each label in the dataset is the product whose grade is closest in proportion to the need. v3.1 compares the need with the grade of every product and learns from those distances (`GradeMatch`, then logistic regression). v3.0 used an SVC on the amounts, which was less sure near ties.

| Recipe | 5-fold CV, 3,583 different N-P-K values | Public table, 99 rows, never trained on | Every need a soil test can give (216) | 20,000 random needs |
| --- | --- | --- | --- | --- |
| **GradeMatch + logistic regression (shipped)** | **100%** | **97** | **216** | **99.7%** |
| SVC C=10, gamma 0.2 (v3.0) | 100% | 97 | 216 | 96.8% |

- The last two columns compare with the closest-proportion rule, worked out without the model.
- The 2 misses in the public table are labels that break the rule.
- 100% means the model has learned that rule. It is not a field result: no field trial has tested these products.
- Of the 14,000 rows only 3,583 have different N-P-K values. v2.0's 99.99% had the same values on both sides of the split.

Full numbers: `results/metrics.json`. Tests: `tests/test_module4_real_inputs.py`, `tests/test_dose.py`.
