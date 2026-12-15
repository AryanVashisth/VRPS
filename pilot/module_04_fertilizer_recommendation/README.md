# Pilot Module 4: Fertilizer recommendation

Predicts a fertilizer name (7 classes) for millet crops. Trained on `data/raw/millet_fertilizer_dataset_clean.csv` (14,000 rows, 8 millet crops, 2,000 rows per fertilizer).

Inference uses **ONNX Runtime only** (on Android: `onnxruntime-android`). No network is needed. Median imputation and scaling are inside the ONNX graph. The model uses only Nitrogen, Potassium and Phosphorous: tuning showed the other five inputs did not help (see Results). The ONNX graph still takes all eight inputs, so callers do not change.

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
# {fertilizer_id, fertilizer, confidence, probabilities, model_version}
```

## Ship to Android

Copy `artifacts/model.onnx`, `schema.json`, `labels.json`. Inputs are eight tensors named in `schema.json` (`onnx_input`): six `float32[1,1]` and two `string[1,1]` (Soil_Type, Crop_Type). Outputs: label id and `float32[1,7]` probabilities.

## Rebuild

```bash
python -m src.train
```

## Results (v2.0.0, millet dataset, 14,000 rows)

Tuning: 5-fold CV on the 80 % train split over feature set (N-P-K only vs all 8 inputs), model (logistic regression with C in 1-1000, random forest, gradient boosting). Winner: logistic regression, C=10, N-P-K only.

| Setup | CV macro F1 (train split) |
| --- | --- |
| **LogReg C=10, N-P-K only (shipped)** | **0.9999** |
| LogReg C=10, all 8 inputs | 0.9997 |
| Random forest, N-P-K only | 0.9997 |
| Gradient boosting, all 8 inputs | 0.9989 |
| Random forest, all 8 inputs | 0.9890 |

| Metric | Value |
| --- | --- |
| 5-fold CV accuracy, all rows | 0.9999 (1 wrong out of 14,000) |
| Holdout (2,800 rows, unseen in tuning) accuracy | 1.000 |
| ONNX vs sklearn label agreement (all rows) | 1.000 |

The near-perfect score means the labels in this dataset follow a fixed N-P-K rule. Accuracy on real farm readings will likely be lower. Full grid: `results/metrics.json` -> `tuning`.
