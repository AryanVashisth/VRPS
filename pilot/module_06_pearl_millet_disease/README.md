# Pilot Module 6: Millet leaf disease (v5, ConvNeXt-V2)

Classifies a millet leaf photo into one of the disease classes found in the training dataset. The model is a **ConvNeXt-V2** (timm `convnextv2_nano.fcmae_ft_in22k_in1k`). Every layer is fine-tuned, and the model is exported as one ONNX file, `artifacts/disease_v5.onnx`, which **takes the image itself**.

Trained on the *Millet Disease Image Dataset v2* (7,484 finger millet and pearl millet images, the dataset's own leak-free train/val/test split, 8 classes). The best epoch by val macro F1 was **epoch 4**. Training stopped early at epoch 12.

## Results (v5.0.0, test split, 1,174 images, scored once with the ONNX file)

| Class | Test images | Recall | Precision |
| --- | --- | --- | --- |
| Blast | 420 | 91.0% | 0.979 |
| Downy mildew | 44 | 100% | 0.978 |
| Healthy | 207 | 100% | 1.000 |
| Mottle streak | 39 | 100% | 0.848 |
| Rust | 332 | 98.2% | 0.896 |
| Seedling blight | 40 | **60.0%** | 0.750 |
| Smut | 56 | 98.2% | 0.902 |
| Wilt | 36 | 75.0% | 0.931 |
| **All** | **1,174** | **94.0%**, macro F1 0.903 | |

Val: 96.1% accuracy, macro F1 0.878. ONNX and PyTorch agree on 100% of the checked photos, with a maximum probability difference of 2e-6.

Compared with v4 (EfficientNet-B0 frozen + logistic head), v5 is better on val (96.1% / 0.878 vs 92.8% / 0.816) and worse on test (94.0% / 0.903 vs 97.8% / 0.925). Pooled over val and test (2,339 images) the two are about equal: 95.0% vs 95.3%. The biggest test loss is **Blast**, where 38 of 420 photos are called Rust. **Seedling blight is still weak**: it is confused with Mottle streak, Smut and Wilt.

These are lab numbers. Test on real farm photos before showing results to farmers.

## Dataset layout

Point `M6_DATA` at the dataset folder. Two layouts work:

```
A) split already made (preferred)        B) one folder per class
   data/train/<Class>/*.jpg                  data/<Class>/*.jpg
   data/val/<Class>/*.jpg    (optional)
   data/test/<Class>/*.jpg   (optional)
```

- **A:** a missing `val` or `test` is carved from `train` (15% each, stratified). `valid` and `validation` also work as the val folder name.
- **B:** the data is split 70/15/15 at random. If the dataset has rotated or flipped copies of one leaf, those copies can land in different splits and the scores will look too good. Use layout A with a split grouped by leaf when you can.
- The classes are the folder names. Known names (Blast, Downy_Mildew, Healthy, Mottle_Streak, Rust, Seedling_Blight, Smut, Wilt, Ergot) get proper display names and causal agents. Any other folder is shown by its name.

## Train (GPU)

```powershell
cd pilot\module_06_pearl_millet_disease
.venv\Scripts\python -m pip install -r requirements.txt
$env:M6_DATA = "C:\path\to\dataset"
.venv\Scripts\python -m src.train
```

The first run downloads the pretrained weights from Hugging Face (about 60 MB).

| Env var | Default | Meaning |
| --- | --- | --- |
| `M6_DATA` | `~/Downloads/millet_disease_dataset` | dataset folder |
| `M6_BACKBONE` | `convnextv2_nano.fcmae_ft_in22k_in1k` | any timm ConvNeXt-V2 name |
| `M6_EPOCHS` | 30 | maximum epochs |
| `M6_BATCH` | 32 | lower it if the GPU runs out of memory |
| `M6_PATIENCE` | 8 | stop after this many epochs without a val gain |

**Why Nano:** its ONNX file is about 57 MB, so it fits on a phone and under GitHub's 100 MB file limit. Tiny (`convnextv2_tiny.fcmae_ft_in22k_in1k`) is about 110 MB, which GitHub will not accept. The script warns if the file is over 100 MB.

**Recipe:** AdamW with backbone lr 1e-4, head lr 1e-3 and weight decay 0.05. Two warm-up epochs, then a cosine schedule. Drop path 0.1, label smoothing 0.1, balanced class weights, grad clip 1.0 and mixed precision. Train augmentation is a random resized crop, flips, 90° rotations and colour jitter. The best epoch is picked by val macro F1. The test split is scored once, with the exported ONNX.

## Outputs

- `artifacts/`: `disease_v5.onnx`, `schema.json`, `labels.json` and `manifest.json` (SHA-256 hashes). Older `.onnx` files are deleted, because the Android app loads the first `.onnx` it finds.
- `results/`: `metrics.json` (with the per-epoch history), `classification_report.txt`, `confusion_matrix.png` and `test_predictions.csv`.
- `data/processed/millet_images_v5.csv`: the image index with split and label.
- `data/demo_images/`: 2 correctly predicted test photos per class.

## Inference

```bash
pip install numpy pillow onnxruntime
python -m src.infer                  # demo images
python -m src.infer path/to/leaf.jpg
```

```python
from src.infer import predict_from_image
predict_from_image("leaf.jpg")   # disease_id, disease, confidence, probabilities, model_version
```

The ONNX contract is the same as in v3/v4. Input `image` is float32[N,3,224,224], RGB in 0-1, resized to 224x224 with bilinear filtering and no crop. Output `probabilities` is float32[N,classes]. Normalisation and softmax are inside the graph, so the app needs no code change for the model itself. **If the new dataset has different classes, update the label and advice strings in the Android app** (`mobile_app/.../ml/Disease.kt` and the advice text).

History (v1–v4): `docs/MODULE_06_PILOT.md`.
