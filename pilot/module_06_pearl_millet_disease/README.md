# Pilot Module 6: Millet leaf disease (v4, CNN, 8 classes)

Classifies a millet leaf photo as **Blast / Downy mildew / Healthy / Mottle streak / Rust / Seedling blight / Smut / Wilt**. The model is a pretrained EfficientNet-B0 (ImageNet, frozen) plus a logistic-regression head. Both are exported as one ONNX file, `artifacts/disease_v4.onnx`, which **takes the image itself**.

**Read this first**

- v4 is trained on the *Millet Disease Image Dataset v2*: 7,484 images of **finger millet (ragi) and pearl millet**, with its own leak-free train/val/test split. Copies of one leaf stay in one split.
- Test accuracy is 97.8% (1,174 images, never used for training or tuning), with macro F1 0.925.
- **Seedling blight is weak.** It catches 23 of 40 test images (57.5%) and only 21% on val. It is mostly mixed up with Wilt and Mottle streak.
- Mottle streak, Seedling blight and Wilt are ragi web images. Each class has about 45 distinct photos plus brightness/flip copies, so their scores rest on about 10 photos per split and swing a lot between val and test.
- The module id still says "pearl_millet" for compatibility, but the model now covers both crops. Ergot is still not covered.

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
MILLET_V2="/path/to/millet_disease_dataset_v2" python -m src.train   # folder holding train/ val/ test/
```

The default `MILLET_V2` is `~/Downloads/millet_disease_dataset_v2/millet_disease_dataset_v2`. Embeddings are cached in `data/cache/` (gitignored). The embedding step uses an NVIDIA GPU if PyTorch has CUDA; on CPU (8 threads) it takes about 10 minutes.

GPU on Windows: the regular `pip install torch` gives a CPU-only build. Use a venv with the CUDA wheel:

```powershell
python -m venv --system-site-packages .venv
.venv\Scripts\python -m pip install --force-reinstall --no-deps "torch==2.14.1+cu130" "torchvision==0.29.1+cu130" --index-url https://download.pytorch.org/whl/cu130
.venv\Scripts\python -m src.train
```

### Fine-tuning option (`src/finetune.py`, GPU)

`src/finetune.py` trains every layer of EfficientNet-B0. It uses augmentation, class-weighted loss and mixed precision, and runs 25 epochs at about 40 s each on an RTX 2050. It writes the same artifacts as `train.py`, as version 4.1.0. It was tried and **not shipped**:

| | Frozen + logistic head (shipped, v4.0) | Fine-tuned (v4.1) |
| --- | --- | --- |
| Val accuracy / macro F1 | 92.8% / 0.816 | 95.5% / 0.841 |
| Test accuracy / macro F1 | 97.8% / 0.925 | 96.7% / 0.878 |
| Val + test pooled (2,339 images) | 95.3% / 0.87 | 96.1% / 0.86 |
| Downy mildew on test | 44/44 | 41/44 |

The pooled scores are a tie. The frozen model was kept because it is simpler, gives the same result on every CPU rebuild, and gets Downy mildew perfect. Downy mildew is the main pearl millet disease. Full fine-tune metrics: `results/finetune_v4.1_metrics.json`.

A comparison of 8 frozen backbones (B2, B3, Swin-T, ConvNeXt and others) also found no reliable gain over B0. See `docs/MODULE_06_PILOT.md`.

## Results (v4.0.0, test split)

| Class | Test images | Correct |
| --- | --- | --- |
| Blast | 420 | 100% |
| Downy mildew | 44 | 100% |
| Healthy | 207 | 100% |
| Mottle streak | 39 | 89.7% |
| Rust | 332 | 99.1% |
| Seedling blight | 40 | **57.5%** |
| Smut | 56 | 96.4% |
| Wilt | 36 | 100% (precision 0.77) |
| **All** | **1,174** | **97.8%**, macro F1 0.925 |

C (logistic regression) was chosen on val (0.3). The exported head is trained on train+val, and the ONNX output matches sklearn exactly (1.000 agreement).

These are lab numbers. The ragi classes are web photos, so field accuracy is unknown. Test on real farm photos before showing results to farmers.

Details: `results/`, `docs/MODULE_06_PILOT.md`.
