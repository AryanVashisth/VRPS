# QA validation of crop and fertilizer recommendation

Independent test of Modules 3 and 4 and of the dashboard around them. It only reads the application: checksums before and after each run prove that nothing changed.

| What | Where |
|---|---|
| Report | [report/VRPS_Crop_Fertilizer_QA_Report.pdf](report/VRPS_Crop_Fertilizer_QA_Report.pdf) |
| All cases, expected and actual | [results/test_results.csv](results/test_results.csv), [results/test_results.json](results/test_results.json) |
| Totals and metrics | [results/summary.json](results/summary.json) |
| Logs | [logs/execution.log](logs/execution.log) and one log per suite |
| Page screenshots | [results/screenshots/](results/screenshots/) |
| Sources and frozen test places | [evidence/](evidence/) |

## Run it

From the `pilot` folder, in the project's Python environment. The extra packages can stay outside the project:

```
python -m pip install --target C:\qa_extras -r qa_independent\requirements-qa.txt
set PYTHONPATH=C:\qa_extras
python qa_independent\run_all.py
python qa_independent\report\build_report.py
```

The run takes about three minutes. The live server tests and the PDF need Chrome or Edge. One test asks NASA POWER for the weather of Jodhpur, and the test server fetches live weather for the same place.

## Suites

| Suite | What it checks |
|---|---|
| m3_functional, m4_functional | Documented behaviour, bad input, robustness, files |
| m3_accuracy, m4_accuracy | Published accuracy, baselines, leakage, dataset quality |
| m3_generalization | States never seen, map lookup, built-in answers |
| m3_external, m4_external | ICAR, government records and other authorities |
| m3_independent, m4_independent | Sources the project did not use, second calculation of the whole fertilizer advice |
| api_integration | API, and Module 3 to Module 4 |
| performance, live_server | Speed, load, memory, security, and the page in a real browser |
| mutation | Plants 13 faults in a temporary copy to test the harness itself |

To test another copy of the application, set `QA_APP_ROOT` to its folder and `QA_OUT` to a folder for the results, then run a suite file directly.

A case is **unverified** when it ran but the authorities disagree or no checkable source exists.
