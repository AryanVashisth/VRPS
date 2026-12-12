# Crop recommendation — design notes

Version: 1.2.0 (12 December 2026)  
Aligned with: [VRPS `module_01_soil_fertility`](https://github.com/AryanVashisth/VRPS/tree/pilot/pilot/module_01_soil_fertility)

## Goal

Recommend a crop from soil and weather features, with an **ONNX** artifact that can run offline (including Android via `onnxruntime-android`).

## Features (fixed order)

`N, P, K, pH, Temperature, Humidity, Rainfall`

Do not reorder. Python and Android must follow `artifacts/schema.json`.

## Pipeline (inside ONNX)

1. Median imputer  
2. QuadraticDiscriminantAnalysis (`reg_param=0.03`): one Gaussian per crop.

ONNX file is about 7 KB (the v1.1 random forest was about 15 MB). Output 0 = label (int64), output 1 = probabilities.

## Model choice (v1.2)

Five ONNX-exportable model types were compared with 5x3 repeated stratified CV on the train split (80%). The 20% holdout was scored once, after the choice. v1.1 picked its variant by holdout score, so its holdout number was slightly optimistic.

| Model | CV accuracy (train split) |
| --- | --- |
| **QDA, reg 0.03 (shipped)** | **94.9% +/- 1.1** |
| SVC RBF, C=3, gamma=0.1 | 94.7% |
| Logistic regression, C=1 | 94.4% |
| Extra trees, 500 | 94.4% |
| Random forest 300 (v1.1 baseline) | 93.5% |

Holdout (480 rows): QDA **94.8%**, RF baseline 93.1%. Soft-voting ensembles (QDA+SVC, +ET) reached 94.9–95.0% in CV, which is within noise, and skl2onnx cannot export them. All models stop at about 95% because the crops overlap in these 7 features. More tuning will not fix that; more informative features (soil type, season, region) would.

Weakest crops: foxtail millet (F1 0.91) and little millet (0.91). Permutation importance: rainfall > humidity > temperature > pH ≈ N > P > K.

Caveat: QDA gives very confident probabilities for inputs far from any crop's data (e.g. N=140). Check that inputs are within the training ranges before trusting the confidence.

## Data

`data/raw/india_crop_recommendation_npk.csv` → cleaned `data/processed/crop_recommendation_v1.csv`  
(2,400 rows, 8 millet/sorghum classes, 300 each, after bound filters / dedupe).

## Rebuild

```powershell
python -m src.train
python -m src.infer
```

## Ship to Android

Copy `artifacts/crop_recommendation_v1.onnx`, `schema.json`, `labels.json`.
