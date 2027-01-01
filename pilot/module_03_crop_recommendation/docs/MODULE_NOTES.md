# Crop recommendation — design notes

Version: 3.1.0 (30 December 2026)  
Aligned with: [VRPS `module_01_soil_fertility`](https://github.com/AryanVashisth/VRPS/tree/pilot/pilot/module_01_soil_fertility)

## v3.1: fixes after the QA validation (30 December 2026)

The QA run (`qa_validation/`) found faults in v3.0. What changed:

| Finding | Change |
| --- | --- |
| Empty, impossible or infinite inputs got a normal answer | Limits per input in `schema.json` (`input_checks`); such values are refused |
| No sign that a place suits none of the 7 millets | `warnings` when a value lies outside the range that 99% of the training rows cover |
| Pearl millet became more likely as rain rose | Above 800 mm (June–September) pearl millet counts less: exp(-(rain-800)/500) |
| The weather model was jumpy near its limits | The extra trees (70%) are blended with a smooth logistic regression (30%) |
| 38 training rows shared a weather cell with a test place | Left out: 1,278 real places remain |

| Check | v3.0 | v3.1 |
| --- | --- | --- |
| 100 real places: the first millet is grown in that district | 90 | **91** |
| 100 real places: the recorded millet is in the top 3 / comes first | 60 / 28 | **61 / 27** |
| Unseen districts: main millet named | 79% of 309 | **82% of 283** |
| 34 published cases: fits the published range / same crop | 33 / 24 | **33 / 24** |
| Unseen dataset rows | 91.3% | **91.8%** |

- The unseen districts are a different set in each version, because rows were left out. On the same splits of the training data the change was 80.7% to 81.6%.
- The settings were chosen on training rows. The 100 test places were scored once, after the choice. A change of one place in 100 is not a real difference.
- **Not better everywhere:** of 32 districts that ICAR or the crop statistics name for a millet, v3.1 has that millet in the top 3 in 25; v3.0 had 28. The lost ones (Anantapur, Mahabubnagar, Samastipur) are borderline: with three random seeds v3.0 gives 26 to 28 and v3.1 gives 25 each time. The settings were not changed to win them back, because that would be tuning on the test.
- **Not solved:** barnyard and proso millet are still rarely found at places the model has not seen (9 and 6 GBIF training places). No setting changed that. It needs field records. Where only named records count, v3.1 is still not better than always answering pearl millet.

## v3.0: real places (29 December 2026)

A test on 100 real places showed that v2.2 failed outside its dataset. Causes and changes:

| Cause | Change |
| --- | --- |
| The dataset's weather per millet does not match real fields (pearl millet: humidity 33–59% in the dataset, about 71% in June–September at real places) | 1,316 real places join the training: official crop statistics by district and GBIF records, with NASA POWER season weather and SoilGrids pH |
| N, P, K are fertilizer doses in the dataset, but the dashboard sent soil readings. The model then answered pearl millet for 82–98% of places | N, P, K only vote, and only when they can be a dose (up to 120-80-50, the largest ICAR doses). A millet is not marked down for a dose that ICAR recommends for it |
| The dashboard sent the last 30 days' rain and the current temperature | It now sends the June–September normal of the place |
| Values looked up in published guidance often led to a millet they do not fit | If all inputs lie inside the published range of some millet, the others count less (x 0.3) |

| Check | v2.2 | v3.0 |
| --- | --- | --- |
| 100 real places: the first millet is grown in that district | 58 | **90** |
| 100 real places: the millet recorded at that place is in the top 3 | 48 | **60** |
| 100 real places: it comes first | 20 | **28** |
| 309 unseen districts: main millet named (pearl, finger or a small millet) | 45% | **79%** |
| 34 published cases: the answer fits the published range / is the same crop | 25 / 21 | **33 / 24** |
| Unseen dataset rows | 93.7% | 91.3% |

- **"Grown in that district"** means: named for that district in the official statistics 1997–2015, or recorded there by GBIF, or the statistics record "small millets" there and ICAR lists the millet for that state. With the first two only, v3.0 gets 79 (v2.2: 38). Always answering pearl millet gets 81 either way, so the stronger evidence is the 309 unseen districts, where that answer gets only 51%.
- **Kept out of training:** the 100 places, their districts and their weather cells. The settings were chosen on training rows and the published cases, not on these 100 places.
- **Published cases are not independent proof:** the model has the published ranges built in, and 14 of the 34 cases were used to set that rule.
- **Why not higher:** in 138 of 314 weather cells two or more millets are on record, so there is often no single right millet. Show the top 3.
- **Limits:** kharif season only. Barnyard and proso millet have few real places (23 and 7). Where the statistics only say "small millets", the millet is inferred from ICAR's state list and the nearest GBIF records.
- **Not used any more:** `crop_recommendation_v2_clean.csv` and `scripts/clean_dataset.py`. Training on all rows scores better on unseen dataset rows.

## v2.2: real dataset rows only (17 December 2026)

v2.1 added 100 generated rows per millet, drawn at random from published ranges. v2.2 removes them, because the project rule is that no generated data is used. Training now uses only the 1,421 millet rows of `data/processed/crop_recommendation_v2_clean.csv`. The published ranges are kept for checking answers only.

| Model | Real-world check | Published cases: same crop | Published cases: in a published range |
| --- | --- | --- | --- |
| **QDA reg 0.03 (shipped)** | **93.7% ± 0.1** | **13/20** | **16/20** |
| SVC RBF C=3, gamma=0.1 | 93.0% ± 0.6 | 14/20 | 18/20 |
| Random forest 300 | 90.3% | 13/20 | 16/20 |
| v2.1 SVC (with generated rows) | 90.5% | 17/20 | 20/20 |

- **Real-world check:** split the raw file, clean only the training part, train, then test on raw rows the model never saw. This is the number to quote.
- **Cleaned-file numbers:** CV and holdout on the cleaned file are 99.9–100% for every model, only because cleaning removed the overlapping rows. Do not quote them.
- **Why QDA:** it has the best real-world check. Generated rows were also tried (0, 10, 25 and 50 per millet, with QDA, SVC and logistic regression). Every amount lowered the real-world check (QDA 93.7% → 92.5% → 91.5% → 90.4%), while it raised agreement with the published cases (up to 17/20). The team chose accuracy, so v2.2 uses none.
- **QDA caveat:** probabilities are over-confident for inputs far from every crop's data (for example N=140). The dashboard range check flags these inputs.
- **Caveat:** the source of `data/raw/india_crop_recommendation_npk.csv` is not recorded (exactly 300 rows per crop). Until it is known, every accuracy here is "on this dataset", not "in the field".

## Goal

Recommend a crop from soil and weather features, with an **ONNX** artifact that can run offline (including Android via `onnxruntime-android`).

## Features (fixed order)

`N, P, K, pH, Temperature, Humidity, Rainfall`

Do not reorder. Python and Android must follow `artifacts/schema.json`.

## Pipeline (inside ONNX)

1. pH and season weather: median imputer, then extra trees (100 trees, 70%) blended with a quadratic logistic regression (30%), trained on the dataset (half of the weight), the official statistics (0.4) and GBIF places (0.1)  
2. N, P, K: one Gaussian per millet, as a vote; skipped when they cannot be a fertilizer dose  
3. Published ranges: if all inputs fit some millet, the others are multiplied by 0.3  
4. Rain: above 800 mm in the season, pearl millet counts less

ONNX file is about 5 MB. Same input and outputs as before: output 0 = label (int64), output 1 = probabilities.

## Scope (v1.3): millet-only

The model recommends one of 7 millets: barnyard, finger, foxtail, kodo, little, pearl and proso. `src/train.py` keeps only labels that end in `_millet`. The raw file also has 300 sorghum rows; they are dropped before training. The raw CSV itself is not changed.

## Model choice (v1.3)

Five ONNX-exportable model types were compared with 5x3 repeated stratified CV on the train split (80%). The 20% holdout was scored once, after the choice.

| Model | CV accuracy (train split) |
| --- | --- |
| **QDA, reg 0.03 (shipped)** | **94.9% +/- 1.4** |
| SVC RBF, C=3, gamma=0.1 | 94.7% |
| Logistic regression, C=1 | 94.6% |
| Extra trees, 500 | 94.4% |
| Random forest 300 (baseline) | 93.4% |

Holdout (420 rows): QDA **94.3%**, RF baseline 94.3% (a tie on this split; QDA leads by 1.4 points in CV). v1.2 scored 94.8% with sorghum included; sorghum was the easiest class (F1 0.99), so removing it lowers the average slightly. All models stop at about 95% because the millets overlap in these 7 features. More tuning will not fix that; more informative features (soil type, season, region) would.

Weakest crops: foxtail millet (F1 0.91) and little millet (0.91). Permutation importance: rainfall > temperature ≈ humidity > pH > N > P > K.

Caveat: QDA gives very confident probabilities for inputs far from any crop's data (e.g. N=140). Check that inputs are within the training ranges before trusting the confidence.

## Data

`data/raw/india_crop_recommendation_npk.csv` → cleaned `data/processed/crop_recommendation_v1.csv`  
(2,100 rows, 7 millet classes, 300 each, after the millet-only filter, bound filters and dedupe).

## Soil type and season (17 December 2026)

The team asked for soil type and season as inputs, aiming at about 99%. No real per-field dataset has all 7 millets with NPK, soil type and season, and the training rows have no location. Real values therefore cannot be attached, and guessing them from the crop label would leak the answer. They are **not** model inputs. Instead, the dashboard runs a field context check after the prediction, using real district-season records (data.gov.in, 1997–2015) and ICAR-IIMR soil guidance. See `data/reference/README.md` and the design in `docs/superpowers/specs/2026-12-17-crop-context-check-design.md` at the repo root. The model accuracy stays as reported. Adding soil and season to the model needs real field rows (`data/field_collection/`), compared with and without the new columns on the same split.

## Rebuild

```powershell
python -m src.train
python -m src.infer
```

## Ship to Android

Copy `artifacts/crop_recommendation_v1.onnx`, `schema.json`, `labels.json`.
