"""Copy the active pilot models and their data into the app (www/models, www/data) and write a
SHA-256 integrity manifest that the app checks before it loads any file.

Run from pilot/vrps_app:  python3 scripts/build_assets.py
Re-run after any model is retrained. Legacy audit-only models (22-crop v1, yield v1, disease v1)
are not shipped.
"""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np

APP = Path(__file__).resolve().parents[1]
PILOT = APP.parent
WWW = APP / "www"
MODELS, DATA = WWW / "models", WWW / "data"
M1, M2 = PILOT / "module_01_soil_fertility/artifacts", PILOT / "module_02_soil_moisture/artifacts"
M3 = PILOT / "module_03_crop_recommendation"
M4, M5 = PILOT / "module_04_fertilizer_recommendation/artifacts", PILOT / "module_05_crop_yield/artifacts"
M6 = PILOT / "module_06_pearl_millet_disease/artifacts"


def load(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def main() -> None:
    for d in (MODELS, DATA):
        if d.exists():
            shutil.rmtree(d)
        d.mkdir(parents=True)

    s1, s2, s4, s5 = (load(M1 / "schema.json"), load(M2 / "schema.json"), load(M4 / "schema.json"),
                      load(M5 / "schema_v2.json"))  # app stays on yield v2 until its screen is updated for v4
    copies = {
        "soil_fertility.onnx": M1 / s1["android"]["model_file"],
        "soil_moisture.onnx": M2 / s2["android"]["model_file"],
        "fertilizer.onnx": M4 / s4["android"]["model_file"],
        "yield.onnx": M5 / s5["android"]["model_file"],
        "disease.onnx": M6 / "disease_v2.onnx",
    }
    for name, src in copies.items():
        shutil.copyfile(src, MODELS / name)
    np.load(M6 / "disease_v2_centroids.npy").astype("<f4").tofile(MODELS / "disease_centroids.f32")

    # Grad-CAM needs embed.0.weight/bias and head.weight. They come from module 6's
    # cam_weights.npz, which heatmap.py refuses if it no longer matches disease_v2.onnx,
    # so the phone can never explain the model with another model's weights.
    spec = importlib.util.spec_from_file_location("vrps_heatmap", PILOT / "module_06_pearl_millet_disease/src/heatmap.py")
    hm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hm)
    cw = hm.CamWeights(M6 / "disease_v2.onnx")
    with open(MODELS / "cam_weights.f32", "wb") as f:
        for arr in (cw.embed_w, cw.embed_b, cw.head_w):
            f.write(np.ascontiguousarray(arr, dtype="<f4").tobytes())

    # MilletIQ: reference JSON + EcoCrop ranges (numbers parsed as in src/millet.py)
    with open(M3 / "data/millet/millet_consolidated_v1.csv", newline="", encoding="utf-8") as f:
        varieties = list(csv.DictReader(f))
    for v in varieties:
        for key in list(v):
            if key.split("_")[0] in ("temp", "rain", "ph") and key.split("_")[-1] in ("min", "max"):
                v[key] = float(v[key])
    milletiq = {"reference": load(M3 / "data/millet/up_npk_reference_v1.json"), "varieties": varieties}

    # soil limits for the moisture advice come from the dashboard's manual log (single source)
    spec = importlib.util.spec_from_file_location("vrps_manual_log", PILOT / "module_02_soil_moisture/src/manual_log.py")
    ml = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ml)

    config = {
        "built_from": "pilot/ module artifacts (see scripts/build_assets.py)",
        "soil_fertility": {"version": s1["version"], "feature_order": s1["feature_order"],
                           "labels": [l["name"] for l in s1["labels"]], "metrics": s1["metrics_holdout"]},
        "soil_moisture": {"version": s2["version"], "feature_order": s2["feature_order"],
                          "policy": s2["recommended_policy"], "beats_persistence": s2["ship_model_beats_persistence"],
                          "metrics": s2["metrics_holdout"]},
        "fertilizer": {"version": s4["version"], "inputs": s4["inputs"],
                       "labels": [l["name"] for l in s4["labels"]], "metrics": s4["metrics"]},
        "yield": {"version": s5["version"], "crop": s5["crop"], "known_districts": s5["known_districts"],
                  "last_observed": s5["last_observed"], "policy_note": s5["policy_note"], "honesty": s5["honesty"],
                  "metrics": s5["metrics_holdout"]},
        "disease": load(M6 / "disease_v2.json"),
        # photo-quality limits and the advice/risk text: same files the Python module uses
        "disease_quality": load(M6 / "artifacts/quality.json") if (M6 / "artifacts/quality.json").exists()
            else load(M6 / "quality.json"),
        "disease_advice": load(M6 / "disease_advice.json"),
        "disease_risk": load(M6 / "disease_risk.json"),
        # Amazon India / Flipkart SEARCH links per fertilizer (no prices: none can be verified)
        "buy_links": load(PILOT / "module_04_fertilizer_recommendation/data/buy_links.json"),
        # Soil moisture: persistence error at 4 h on real readings, FAO-56 soil limits (dashboard manual_log)
        "moisture_backtest_4h": load(PILOT / "module_02_soil_moisture/results/manual_backtest.json")
            ["results"]["port1_water_content/regular_4h"]["4h"]["test"]["persistence"],
        "moisture_soils": {
            "presets": {k: {"fc": v["fc"], "wp": v["wp"]} for k, v in ml.SOIL_PRESETS.items()},
            "source": ml.SOIL_SOURCE, "p_millet": ml.P_DEPLETION["millet"], "p_source": ml.P_SOURCE, "layer_m": 0.3,
        },
    }
    (DATA / "config.json").write_text(json.dumps(config, separators=(",", ":")))
    (DATA / "milletiq.json").write_text(json.dumps(milletiq, separators=(",", ":"), ensure_ascii=False))

    # ONNX Runtime Web (CPU/WASM build only), copied from node_modules and fingerprinted like the models
    vendor = WWW / "vendor/ort"
    if vendor.exists():
        shutil.rmtree(vendor)
    vendor.mkdir(parents=True)
    dist = APP / "node_modules/onnxruntime-web/dist"
    for name in ("ort.wasm.min.mjs", "ort-wasm-simd-threaded.mjs", "ort-wasm-simd-threaded.wasm"):
        shutil.copyfile(dist / name, vendor / name)

    manifest = {}
    for p in sorted(list(MODELS.iterdir()) + list(DATA.iterdir()) + list(vendor.iterdir())):
        manifest[str(p.relative_to(WWW))] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                                                  "bytes": p.stat().st_size}
    (WWW / "integrity.json").write_text(json.dumps(manifest, indent=1))
    total = sum(v["bytes"] for v in manifest.values())
    print(f"{len(manifest)} files, {total / 1e6:.1f} MB")
    for k, v in manifest.items():
        print(f"  {k:32s} {v['bytes'] / 1e6:7.2f} MB  {v['sha256'][:12]}")


if __name__ == "__main__":
    main()
