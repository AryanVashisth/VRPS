"""Write the app's self-test data: test inputs plus the answers Python ONNX Runtime gives.

Run from the pilot folder, then rebuild the app:
    python mobile_app/tools/make_self_test.py

Reuses the case builders in mobile_test_android/tools/make_test_cases.py.
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

PILOT = Path(__file__).resolve().parents[2]
OUT = PILOT / "mobile_app/app/src/main/assets/selftest"

spec = importlib.util.spec_from_file_location("make_test_cases", PILOT / "mobile_test_android/tools/make_test_cases.py")
mt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mt)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    mt.ASSETS = OUT  # module_6 copies its demo photos to ASSETS/images
    cases = {"m1": mt.module_1(), "m2": mt.module_2(), "m3": mt.module_3(),
             "m4": mt.module_4(), "m5": mt.module_5(), "m6": mt.module_6()}
    (OUT / "test_cases.json").write_text(json.dumps(cases, indent=1), encoding="utf-8")
    print("self-test cases:", {k: len(v["cases"]) for k, v in cases.items()}, "->", OUT)


if __name__ == "__main__":
    main()
