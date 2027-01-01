# Pilot Module 3: Crop recommendation (ONNX, VRPS-aligned)


Recommends a crop from soil and weather features. Training stays in scikit-learn; the shipped artifact is **ONNX** (same pattern as VRPS `module_01_soil_fertility`).

## Layout

```
data/raw/          # source CSV
data/processed/    # cleaned training table
src/train.py       # rebuild model + metrics
src/infer.py       # ONNX inference API
artifacts/         # ONNX + schema + labels + manifest
results/           # metrics, plots, report
docs/              # design notes
```

## Install

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

## Train

```powershell
python -m src.train
```

Trains on the 2,100 millet rows of the dataset and on 1,278 real places, compares with the v2 recipe, and writes `artifacts/crop_recommendation_v1.onnx` (about 5 MB), `results/metrics.json`, the confusion matrix and permutation importance. Also refreshes `models/crop_rf.onnx` (same file, old name). To rebuild the real places first: `python scripts/build_real_places.py`. See `docs/MODULE_NOTES.md`.

## Predict

```powershell
python predict.py --n 40 --p 20 --k 20 --ph 7.5 --temperature 31 --humidity 50 --rainfall 400
```

What the inputs mean:

- **N, P, K:** the recommended fertilizer dose in kg/ha, for example 40-20-20. Not the soil test. With `npk_unit` set to `kg/ha` (Soil Health Card) or `mg/kg` (sensor), or with values too large for a dose, they are not used and the answer rests on pH and weather (`npk_used` says so).
- **Temperature, Humidity:** June–September average. **Rainfall:** June–September total in mm.

Or the JSON API demo:

```powershell
python -m src.infer
```

**Which millets to show:** `recommended`.

- **Values from a field (default):** the 2 likeliest millets. On dataset rows kept out of training the right millet is one of the first 2 in 98% (first: 92%). At 100 real places the first 3 hold the recorded millet in 61, so the dashboard also shows the third, in small.
- **Values looked up on Google or in a guide book** (`value_source` = `"guide"`, or `--source guide`): every millet whose published range (in `schema.json`) fits all the values, likeliest first. Millets that miss by one input are in `near_range` with that input, because published guides differ. If no range fits, the answer is the model's 2 likeliest, with a warning. In the 34 published cases the looked-up millet is listed in 29, is named as close in 4, and is missing in 1. This is a check against stored ranges, not an accuracy for fields.

What comes back besides the millets:

- **An error** when a value cannot be true (for example humidity 150 or pH 0), when only some values are given on the command line, or when there is nothing to base an answer on.
- **`warnings`** (and `warnings_hi`) when a value lies outside what 99% of the training rows cover. The answer is then a guess, and may be that no millet suits the place.
- **`probabilities`** compare the 7 millets with each other. They are not the chance of a good harvest.

## Field context check (dashboard)

The dashboard can check the model's millets against the user's district, season and soil type. These are not model inputs, and the model does not change. The reference data is in `data/reference/` (see its README for sources and limits):

- `millet_district_season.csv`: built from the data.gov.in district-wise, season-wise crop production statistics (1997–2015) by `scripts/build_context_data.py`.
- `millet_soils.json`: suitable soils per millet, quoted from the ICAR-IIMR GAP manual (2025), with page numbers.

The logic is in `dashboard/context.py`, and the tests in `tests/test_context.py`.

## Android / on-device

Copy from `artifacts/`:

- `crop_recommendation_v1.onnx`
- `schema.json`
- `labels.json`

Input: `float32[1,7]` in `schema.json` feature order. Output: class id + probability vector.