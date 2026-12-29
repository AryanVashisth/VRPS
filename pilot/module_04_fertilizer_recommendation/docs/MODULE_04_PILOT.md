# Module 4 pilot: fertilizer recommendation

Version 3.0.0 (29 December 2026). Path: `pilot/module_04_fertilizer_recommendation/`. Usage and results: see the module README.

## Data

- **Training:** `data/raw/millet_fertilizer_dataset_clean.csv`, 14,000 rows, 8 millet crops, 7 products. 3,583 different N-P-K values; one row per value is used. Its source is not recorded.
- **Outside check, never trained on:** `data/raw/fertilizer_prediction.csv`, a public table with 99 different rows. The label `10/26/2026` (a date read from the grade) is mapped back to `10-26-26`.

## Model

Median imputer, `ShrinkToRange` (scales N, P, K down together when one is above its training maximum), standard scaler, then an RBF support vector classifier (C=10, gamma=0.2) with calibrated probabilities. ONNX: 19 KB, same 8 inputs and 2 outputs as before. ONNX and Python give the same label on all 16,000 checked rows.

## Honest limits

- The labels follow one rule (closest N-P-K proportion), so the data is probably generated. The model repeats that rule; it adds no field experience.
- 20-20 and 28-28 have the same proportion. The dataset picks 28-28 for larger needs.
- The need from a soil test rests on typical rainfed doses (`dose_table.json`) and the +/-25% rule. State advice can differ.
- Two public tables were tried as extra tests and left out because their labels contradict themselves: the 13 extra rows of the larger Kaggle-style table, and the Western Maharashtra table (a model trained on it scores below guessing on new sites).
- Not validated by a KVK or in a field.
