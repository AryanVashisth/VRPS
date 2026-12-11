# Pilot Module 6: Pearl millet leaf disease (v3, CNN)

Classifies a pearl millet leaf photo as **Blast / Downy mildew / Healthy / Rust**. The model is a pretrained EfficientNet-B0 (ImageNet, frozen) plus a logistic-regression head. Both are exported as one ONNX file, `artifacts/disease_v3.onnx`, which **takes the image itself**.

**Read this first**

- v2 used colour histograms and mixed up Downy mildew and Healthy. v3 uses CNN embeddings, which see lesion pattern and texture.
- Blast, Healthy and Rust come from the new dataset (6,311 images). Downy mildew comes from 30 PESGL (Zenodo) images. 41 PESGL healthy leaves are also in training, so the model must separate the two classes within one photo source.
- Downy mildew is still only 30 photos. Its 30/30 score is promising, but the sample is small.
- The new images include augmented copies of each photo. The split is by photo group, and scores count original photos only.
- Exserohilum leaf spot was dropped (v1, 9 images). Smut and ergot are **not** covered.

## Quick start

```bash
cd pilot/module_06_pearl_millet_disease
python3 -m venv .venv && source .venv/bin/activate   # do not commit .venv
pip install numpy pillow onnxruntime                  # enough for inference
python -m src.infer                                   # all demo images
python -m src.infer path/to/leaf.jpg
```

```python
from src.infer import predict_from_image
predict_from_image("leaf.jpg")
```

Output: `disease_id, disease, confidence, probabilities, model_version`.

## Rebuild

```bash
pip install -r requirements.txt
python ../../module_03_pearl_millet_disease/download_data.py          # PESGL images (small)
MILLET_IMAGES="/path/to/dataset" python -m src.train                  # folder with blast/, Healthy/, rust/
```

Defaults: `MILLET_IMAGES=~/Downloads/archive (13)/dataset`, `PESGL_IMAGES=<repo>/module_03_pearl_millet_disease/data/images`. Embeddings are cached in `data/cache/` (gitignored). The first run takes about 3 minutes on CPU.

## Results (v3.0.0, StratifiedGroupKFold(5), seed 42)

| Metric | Value |
| --- | --- |
| Holdout accuracy (fold 0) | 0.998 (1,277 photos) |
| Holdout macro F1 | 0.999 |
| 5-fold group CV macro F1 | 0.998 +/- 0.001 |
| Downy mildew vs Healthy, PESGL, out-of-fold | 30/30 and 41/41 correct |
| ONNX vs sklearn agreement | 1.000 |

v2 scores for comparison: CV macro F1 0.977, and Downy mildew out-of-fold 27/30 with weak margins.

These are lab numbers. Each disease comes mainly from one photo source, so field accuracy is unknown. Test on real farm photos before showing results to farmers.

Details: `results/`, `docs/MODULE_06_PILOT.md`.
