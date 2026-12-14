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

Writes `artifacts/crop_recommendation_v1.onnx`, `results/metrics.json`, confusion matrix, and feature importance. Also refreshes `models/crop_rf.onnx` for compatibility.

## Live from Arduino (terminal)

```bash
python3 arduino_live.py            # auto-detects the Arduino Uno; --help for options
python3 arduino_live.py --simulate "../../Sensor logs/NPK LOG.csv"   # no hardware
```

See `../dashboard/CHANGES_EXPLAINED.md` (last section) for details.

## Predict

```powershell
python predict.py --n 90 --p 42 --k 43 --ph 6.5 --temperature 20.9 --humidity 82 --rainfall 203
```

Or the JSON API demo:

```powershell
python -m src.infer
```

## Android / on-device

Copy from `artifacts/`:

- `crop_recommendation_v1.onnx`
- `schema.json`
- `labels.json`

Input: `float32[1,7]` in `schema.json` feature order. Output: class id + probability vector.

## MILLETIQ millet recommendation (Uttar Pradesh references, milletiq-up-1.0.0)

The final recommendation is a **millet**, chosen by how close the sensor's N, P and K (mg/kg) are to **verified Uttar Pradesh fertilizer references**. The NPK part counts 90 % (N, P and K 30 % each) and the environment 10 %. Uttar Pradesh is the only reference context. The old 22-crop classifier is kept unchanged for audit only (`legacy_general_model`); it does not decide or display the recommendation.

- **Engine:** `src/milletiq.py`. Reference matching with no ML and no synthetic data. The environmental ranges come from `src/millet.py`.
- **UP references and settings** (comparison_mode "direct": sensor mg/kg compared with the reference numbers as written; tolerance ±10 mg/kg; weights): `data/millet/up_npk_reference_v1.json`
- **Verification documentation:** `data/millet/UP_NPK_REFERENCES.md`
- **Algorithm:** `docs/MILLETIQ_ALGORITHM.md`
- **Test report:** `results/millet/NPK_TEST_REPORT.md`

**Verified UP references:**

| Millet | Condition | N:P2O5:K2O (kg/ha) |
|---|---|---|
| Pearl millet | rainfed | 40:20:20 |
| Pearl millet | irrigated | 60:20:40 |
| Proso millet | — | 40:20:0 |
| Barnyard millet | — | 40:20:0 |
| Barnyard millet | UP plains | 40:20:20 |

Finger, foxtail, little and kodo millet, and sorghum, are "UP-specific NPK reference not yet verified": they are shown, but never recommended.

```bash
python3 predict.py --n 17 --p 24 --k 49 --ph 6.5 --temperature 27 --humidity 65 --rainfall 0.5
python3 predict.py --n 27 --p 4 --k 15 --ph 6.5 --temperature 29 --humidity 60 --rainfall 80 --seasonal-rainfall 450 --irrigated
python3 -m pytest -q tests
```

Backups: `backup/v1.2.0_before_milletiq_up_2026-12-05/` (state before this change) and `backup/v1.1.0_before_millet_2026-12-05/`. Retired synthetic-data ML files: `backup/retired_synthetic_ml_2026-12-05/`.
