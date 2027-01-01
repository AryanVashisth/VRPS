# QA harness: crop recommendation (Module 3)

Tests the module and its dashboard page without changing them. Report: `report/VRPS_Crop_Recommendation_QA_Report.pdf`.

## Run

From the `pilot` folder, with the project's own packages and `requirements-qa.txt` installed:

```
python qa_crop_recommendation/run_all.py                  # about 2 minutes; writes results/ and logs/
python qa_crop_recommendation/experiments/compare_models.py   # model comparison, needed by the report
python qa_crop_recommendation/report/build_report.py      # PDF from results/ (needs Edge or Chrome)
python qa_crop_recommendation/harness/external.py         # one suite alone
```

`run_all.py` returns 0 when every suite ran and no application file changed. Failed cases do not change the exit code: they are results.
The findings text in `build_report.py` is written by hand. If the set of failed cases changes, the script stops and says which ones differ.

## Contents

| Path | What it is |
| --- | --- |
| `harness/functional.py` | files, functions, command line, edge cases, robustness |
| `harness/accuracy.py` | 5-fold accuracy, 100 real places, 34 looked-up cases |
| `harness/external.py` | ICAR, FAO, government and research sources |
| `harness/api.py`, `ui.py` | web addresses; the real page in a headless browser |
| `harness/performance.py` | speed, load, memory (runs alone) |
| `harness/mutation.py` | plants 10 faults in a temporary copy and checks that they are noticed |
| `experiments/` | `compare_models.py` compares the shipped model with two 4-model averages (in memory, about 20 seconds); `candidate_train.py` is the candidate, **not** installed |
| `evidence/` | outside evidence and `sources.json` with links and how each was read |
| `results/` | `test_results.csv`, `test_results.json`, `summary.json`, `model_comparison.json`, screenshots, one raw file per suite |
| `logs/` | `execution.log`, one log per suite, output of the project's own tests |

## Status words

- **PASS / FAIL:** the actual result meets / does not meet the expectation that was written before the run.
- **UNVERIFIED:** it ran, but the sources disagree or none settles it.
- **NOT EXECUTED:** designed, but blocked (Gemini with a real key, Android app).
- **ERROR:** the case itself crashed (none in the delivered run).

No Gemini call is made and the serial port stays off. The server under test may fetch live weather for Jodhpur district, as it does in normal use.
