# Synthetic millet NPK dataset (millet-npk-synthetic-v1, 16 Dec 2026)

**This dataset is synthetic.** It is generated from published reference values, not from field observations. A model trained on it learns those references. Its test accuracy therefore means **agreement with the ICAR / Uttar Pradesh references**, not accuracy on farms. No model has been trained on it yet.

Rebuild with `python3 src/build_millet_npk_dataset.py` (seed 42; the same seed gives the same file).

## Files

| File | Content |
|---|---|
| `millet_npk_synthetic_v1.csv` | 3,000 rows: 1,000 per crop, 800 train / 200 test each |
| `millet_npk_synthetic_v1.meta.json` | Seed, settings, the reference values used, per-crop ranges, input file hashes, and the MILLETIQ agreement check |

## Columns

| Column | Unit | Meaning |
|---|---|---|
| N, P, K | mg/kg, whole numbers | Soil reading as the Arduino probe reports it |
| pH | pH | Soil pH |
| Temperature | °C | Growing-season air temperature |
| Humidity | % RH | Same range for every crop (see below) |
| Rainfall | mm per growing season | Seasonal rainfall |
| crop | | **Label**: `pearl_millet`, `proso_millet` or `barnyard_millet` |
| profile_id | | The verified Uttar Pradesh dose the row was generated from |
| n/p/k_target_mg_kg | mg/kg | That dose converted to mg/kg; empty = 0 kg/ha dose (no target) |
| split | | `train` or `test`: a fixed 80/20 split, stratified by profile |
| sample_id | | `MNS_00000` … |

## How rows are generated

| Profile | UP dose N:P2O5:K2O (kg/ha) | Target N / P / K (mg/kg) | Rows | Source |
|---|---|---|---|---|
| pearl_millet_rainfed | 40:20:20 | 17.86 / 3.90 / 7.41 | 500 | GAP 2025, Table 9, pdf p.31 |
| pearl_millet_irrigated | 60:20:40 | 26.79 / 3.90 / 14.82 | 500 | GAP 2025, Table 9, pdf p.31 |
| proso_millet_up | 40:20:0 | 17.86 / 3.90 / no target | 1,000 | IIMR Proso Package of Practices, p.1 |
| barnyard_millet_up | 40:20:0 | 17.86 / 3.90 / no target | 500 | IIMR Barnyard Package of Practices, p.1 |
| barnyard_millet_up_plains | 40:20:20 | 17.86 / 3.90 / 7.41 | 500 | IIMR 2024, pdf p.76 |

- **N, P, K:** the target plus Gaussian sensor noise (standard deviation 3 mg/kg), rounded and clipped at 0. The conversion is the one MILLETIQ uses: N = kg/ha ÷ 2.24, P = P2O5 × 0.4364 ÷ 2.24, K = K2O × 0.8301 ÷ 2.24. A 0 kg/ha dose is "no target", so that K is drawn uniformly from 0 to 24.82 mg/kg (the largest K target plus the 10 mg/kg tolerance).
- **pH, temperature, rainfall:** each crop's ranges from `millet_consolidated_v1.csv` (ICAR-IIMR and FAO ECOCROP, page-referenced). Values are flat across the optimum and fall linearly to zero at the absolute limits.
- **Humidity:** no source gives per-crop humidity, so every crop uses 30–90 % RH. It carries no information about the label.

Choices that are not from any source and can be changed in the script: noise 3 mg/kg (MILLETIQ's "very close match" band), humidity 30–90 %, 1,000 rows per crop, 20 % test, seed 42.

## What to expect from a model

The published doses overlap, so even a perfect model cannot reach 100 %:

- Proso millet and barnyard millet have the same UP dose (40:20:0). Only temperature, pH and rainfall can tell them apart, and their ranges overlap.
- Barnyard millet's plains dose (40:20:20) is identical to pearl millet rainfed.

As a reference, the MILLETIQ rule engine names the correct crop on **291 of the 600 test rows (48.5 %)**. It mostly answers pearl millet whenever the reading fits 40:20:20. A trained model should be compared with this figure and reported as agreement with the references, on synthetic data.
