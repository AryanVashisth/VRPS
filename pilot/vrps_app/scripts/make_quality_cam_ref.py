"""Reference data for tests/quality_cam_check.mjs: the Python answers for real photos.

Writes tests/quality_cam_ref.json and tests/quality_cam_pixels.bin (not committed).
The .bin holds the 224x224 RGB bytes the Python model saw, so the JS test measures
exactly the same pixels and any difference is the maths, not the image decoder.
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[1]
M6 = ROOT.parents[0] / "module_06_pearl_millet_disease"
sys.path.insert(0, str(M6 / "src"))
import heatmap as hm  # noqa: E402
import quality  # noqa: E402
import risk  # noqa: E402
from infer import PearlMilletDiseaseModel  # noqa: E402

N_GOOD = 40


def degraded(src: Path, out_dir: Path) -> list[Path]:
    """Photos that must FAIL the check, one per fault, so the JS sees those paths too."""
    im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
    w, h = im.size
    small = Image.new("RGB", (w, h), (130, 128, 125))
    sw, sh = max(1, w // 5), max(1, h // 5)
    small.paste(im.resize((sw, sh), Image.LANCZOS), ((w - sw) // 2, (h - sh) // 2))
    cases = {"blur": im.filter(ImageFilter.GaussianBlur(8)),
             "dark": ImageEnhance.Brightness(im).enhance(0.12),
             "bright": ImageEnhance.Brightness(im).enhance(3.2),
             "far": small}
    paths = []
    for name, img in cases.items():
        p = out_dir / f"degraded_{name}.jpg"
        img.save(p, quality=92)
        paths.append(p)
    return paths


def main() -> None:
    model = PearlMilletDiseaseModel()
    cam_w = hm.CamWeights(M6 / "artifacts" / "disease_v2.onnx")
    rows = [r for r in csv.DictReader(open(M6 / "results/v2_1/test_split.csv"))]
    random.Random(7).shuffle(rows)
    good = [Path(r["path"]) for r in rows[:N_GOOD]]
    tmp = ROOT / "tests" / "_degraded"
    tmp.mkdir(parents=True, exist_ok=True)
    paths = good + degraded(good[0], tmp) + sorted((M6 / "data/demo_images").glob("*.jpg"))

    pixels, cases = [], []
    for p in paths:
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB").resize((224, 224), Image.BILINEAR)
        a = np.asarray(im, dtype=np.uint8)
        pixels.append(a.tobytes())
        q = quality.check(p)
        r = model.predict_from_image(p)
        case = {"name": p.name, "quality": q, "status": r["status"], "disease": r["disease"],
                "p_not_millet": r.get("p_not_millet"), "confidence": r.get("confidence"),
                "probabilities": r.get("probabilities", {}),
                "advice": (r.get("advice") or {}).get("name_en")}
        if r["status"] == "ok":
            _, _, feats = model.session.run(["logits", "embedding", "features"], {"image": model._tensor(p)})
            m = hm.cam(feats[0], r["disease_id"], cam_w)
            case["cam7x7"] = [round(float(v), 6) for v in m.ravel()]
            case["border_share"] = round(float(hm.attention_stats(hm.upsample(m, (224, 224)))["border_share"]), 4)
        cases.append(case)

    (ROOT / "tests" / "quality_cam_pixels.bin").write_bytes(b"".join(pixels))
    # the same weather cases the Python tests use, so both engines are scored identically
    def hours(t, h, days=4):
        times, tt, hh = [], [], []
        for d in range(days):
            for k in range(24):
                times.append(f"2026-07-{d + 1:02d}T{k:02d}:00")
                tt.append(t); hh.append(h)
        return {"time": times, "temperature_2m": tt, "relative_humidity_2m": hh,
                "precipitation": [0.0] * len(times)}
    weather = []
    for label, (t, h) in {"downy_mildew_window": (25, 88), "blast_window": (27, 93),
                          "rust_night": (15, 95), "dry": (35, 30)}.items():
        hr = hours(t, h)
        out = risk.assess(hr)
        weather.append({"label": label, "hourly": hr,
                        "levels": {k: v["level"] for k, v in out["diseases"].items()},
                        "days": {k: v["favourable_day_count"] for k, v in out["diseases"].items()}})

    (ROOT / "tests" / "quality_cam_ref.json").write_text(json.dumps(
        {"size": 224, "cases": cases, "weather": weather}, indent=1))
    print(f"{len(cases)} photo cases, {len(weather)} weather cases")
    print("pixels:", (ROOT / 'tests' / 'quality_cam_pixels.bin').stat().st_size / 1e6, "MB")


if __name__ == "__main__":
    main()
