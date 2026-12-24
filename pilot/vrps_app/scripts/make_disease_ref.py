"""Rebuild tests/disease_ref.json + disease_pixels.bin from the CURRENT model.

    python3 scripts/make_disease_ref.py

disease_check.mjs compares the app's JS engine against these Python answers, so the
reference has to be regenerated whenever the model or the decision rule changes;
otherwise the test reports differences that are really just an old reference.
The .bin (hundreds of MB) is not committed.
"""
from __future__ import annotations

import csv
import json
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
M6 = ROOT.parents[0] / "module_06_pearl_millet_disease"
sys.path.insert(0, str(M6 / "src"))
from infer import PearlMilletDiseaseModel  # noqa: E402

N = 256


def main() -> None:
    model = PearlMilletDiseaseModel()
    rows = list(csv.DictReader(open(M6 / "results/v2_1/test_split.csv")))
    random.Random(0).shuffle(rows)
    picked = rows[: N - 6] + [{"path": str(p)} for p in sorted((M6 / "data/demo_images").glob("*.jpg"))]
    out, blob, offset = [], [], 0
    for r in picked[:N]:
        p = Path(r["path"])
        im = ImageOps.exif_transpose(Image.open(p)).convert("RGB")
        a = np.asarray(im, dtype=np.uint8)
        h, w = a.shape[:2]
        logits, emb = model.session.run(["logits", "embedding"], {"image": model._tensor(p)})
        res = model.predict_from_image(p, check_quality=False)   # the JS test calls decide() without quality
        out.append({"path": p.name, "h": h, "w": w, "offset": offset,
                    "disease": res["disease"], "status": res["status"],
                    "p_not": res["p_not_millet"], "sim": res["millet_similarity"],
                    "logits": [float(v) for v in logits[0]]})
        blob.append(a.tobytes())
        offset += h * w * 3
    (ROOT / "tests" / "disease_pixels.bin").write_bytes(b"".join(blob))
    (ROOT / "tests" / "disease_ref.json").write_text(json.dumps(out, indent=1))
    np.load(M6 / "artifacts/disease_v2_centroids.npy").astype("<f4").tofile(ROOT / "tests" / "centroids.f32")
    print(f"{len(out)} cases, pixels {offset / 1e6:.0f} MB, model {model.cfg['version']}")


if __name__ == "__main__":
    main()
