# Module 6 pilot: millet leaf disease

Date: 13 December 2026
Version: 5.0.0 (v4.0.0 12 December 2026, v3.0.0 10 December 2026, v2.0.0 colour features, v1.0.0 27 November 2026)
Module id: `module_06_pearl_millet_disease`
Path: `pilot/module_06_pearl_millet_disease/`

## Version history

- **v5 (current):** ConvNeXt-V2 Nano (timm, FCMAE + ImageNet-22k weights), every layer fine-tuned, in `src/train.py`, on the same dataset and split as v4. Best epoch 4 by val macro F1. Test 94.0% / macro F1 0.903 (v4: 97.8% / 0.925), val 96.1% / 0.878 (v4: 92.8% / 0.816). Blast test recall fell to 91.0% (38 photos called Rust); Seedling blight 60.0%. A second run with EMA and layer-wise lr decay was stopped after 2 epochs and not used. The EfficientNet-B0 model (v4), `src/finetune.py`, the cached embeddings and the v4 results were removed. Classes come from the new dataset's folders. Recipe and dataset layout: `README.md`. **Everything below this list describes v4, kept as history.**
- **v1:** Exserohilum, Healthy, Downy mildew. 80 PESGL images, colour features + Random Forest.
- **v2:** Blast, Healthy and Rust from a new dataset, with Downy mildew from v1. Same colour features. Downy mildew and Healthy were hard to separate.
- **v3:** Same 4 classes. EfficientNet-B0 embeddings + logistic regression, exported as one ONNX file that takes the image.
- **v4:** 8 classes, trained on the Millet Disease Image Dataset v2 (finger millet + pearl millet, 7,484 images, leak-free split). Same model design as v3. Smut, Mottle streak, Seedling blight and Wilt are new. A full GPU fine-tune (`src/finetune.py`, v4.1) was tried and not shipped (see below).

## Limits

1. **Seedling blight is weak.** 57.5% on test and 21% on val. It is mostly predicted as Wilt or Mottle streak. Treat a "Seedling blight" or "Wilt" answer as a hint, not a diagnosis.
2. **Small ragi classes.** Mottle streak, Seedling blight and Wilt have about 45 distinct leaf photos each. The rest are brightness/flip copies, grouped into one split. Each split therefore holds about 10 distinct photos per class, and one photo wrong moves the score by several percent.
3. **Photo source per class.** The ragi classes are web-collected images (small, varied, some watermarks). Blast and Rust are mostly one camera set. Downy mildew, Smut and part of Blast and Healthy come from the PESGL pearl millet set (Zenodo). The model may partly learn the photo source, and field photos may differ.
4. **Not covered:** ergot, leaf spot. The model labels such a leaf as one of its eight classes.
5. **Demo images** are test-split photos the model gets right. They are a pipeline smoke test, not a validation.

## Data

Millet Disease Image Dataset v2. Sources: Kaggle *Finger Millet (Ragi) Dataset* (license unknown), Kaggle *Millet Crop Health* (license "other"), Zenodo 17086194 pearl millet leaves (CC BY 4.0). Check the licences before redistributing the images. Only the trained model and a few demo images are in this repo.

| id | Name | Folder | Train | Val | Test |
| --- | --- | --- | --- | --- | --- |
| 0 | Blast | `Blast` | 1,843 | 440 | 420 |
| 1 | Downy mildew | `Downy_Mildew` | 197 | 43 | 44 |
| 2 | Healthy | `Healthy` | 964 | 208 | 207 |
| 3 | Mottle streak | `Mottle_Streak` | 154 | 42 | 39 |
| 4 | Rust | `Rust` | 1,413 | 308 | 332 |
| 5 | Seedling blight | `Seedling_Blight` | 173 | 38 | 40 |
| 6 | Smut | `Smut` | 230 | 50 | 56 |
| 7 | Wilt | `Wilt` | 171 | 36 | 36 |

`data/processed/millet_images_v4.csv` lists every row (split, image, class, augmentation id).

## Preprocessing (app side), unchanged from v3 to v5

Open the photo as RGB, applying the EXIF rotation. Resize to 224x224 (bilinear, no crop), divide by 255, and convert HWC to CHW. Feed `float32[1,3,224,224]` as input `image`. Mean/std normalisation is inside the graph. Code: `src/features.py` (`image_array`).

## Model (v4, removed)

- Backbone: EfficientNet-B0 trunk + global average pool from torchvision (ImageNet weights, frozen), giving a 1280-d embedding.
- Training rows: each train image plus 3 fixed variants (mirror, rotate 90, centre crop). Val and test use originals only.
- Head: StandardScaler + LogisticRegression (class_weight=balanced). C was chosen on val macro F1 from 0.01 to 1.0 (picked 0.3). The final head is refit on train+val, and the scaler is folded into the linear layer.
- Export: one ONNX file (opset 17). Output `probabilities`, `float32[1,8]`, in label-id order.

## v4 results (test split, 1,174 images, scored once)

| Metric | Value |
| --- | --- |
| Accuracy | 0.978 |
| Macro F1 | 0.925 |
| Val accuracy / macro F1 (head trained on train only) | 0.928 / 0.816 |
| ONNX vs sklearn agreement (200 photos) | 1.000 |

Per-class test recall: Blast 1.000, Downy mildew 1.000, Healthy 1.000, Mottle streak 0.897, Rust 0.991, Seedling blight 0.575, Smut 0.964, Wilt 1.000 (precision 0.766, because Seedling blight images fall into it).

## Fine-tune experiment (v4.1, not shipped)

`src/finetune.py` trains all of EfficientNet-B0 on the GPU: 25 epochs, AdamW, cosine LR, class-weighted label-smoothed loss, random-crop/flip/rotate/colour augmentation, mixed precision. Best epoch by val macro F1 was 21. The result was val 0.955 / 0.841 and test 0.967 / 0.878 (accuracy / macro F1). Pooled over val + test it ties with the frozen model (accuracy 0.961 vs 0.953, macro F1 0.86 vs 0.87). It did not fix Seedling blight (test recall 0.33), and it dropped 3 Downy mildew images to Smut. The frozen model was kept. (Its metrics file was removed with v4.)

## Tuning experiments (12 December 2026): no reliable gain, v4.0 kept

Frozen ImageNet backbones, each with the same logistic head (train + 3 flip/rotate/crop variants), C chosen on val. Flip TTA was tried as well.

| Backbone | Params | Val macro F1 | Val acc | Val Seedling blight recall |
| --- | --- | --- | --- | --- |
| swin_t | 27.5M | 0.877 | 95.5% | 0.42 |
| efficientnet_b2 | 7.7M | 0.865 | 95.3% | 0.42 |
| **efficientnet_b0 (shipped)** | 4.0M | 0.829 | 93.3% | 0.21 |
| mobilenet_v3_large | 3.0M | 0.818 | 93.7% | 0.29 |
| efficientnet_v2_s | 20.2M | 0.814 | 92.5% | 0.24 |
| regnet_y_3_2gf | 17.9M | 0.813 | 93.4% | 0.26 |
| efficientnet_b3 | 10.7M | 0.800 | 92.7% | 0.13 |
| convnext_tiny | 27.8M | 0.799 | 93.9% | 0.18 |
| b2 + swin_t embeddings concatenated | 35M | 0.896 | 96.3% | — |

B2 was the best val result at a mobile-friendly size, so it was picked on val and then scored on test: accuracy 96.5%, macro F1 0.898. That is *lower* than B0 on test (97.8%, 0.925). Val and test disagree in the same way as for the GPU fine-tune. Pooled over val + test (2,339 images), B0, B2 and the fine-tune are all at 95.6–96.1% accuracy.

Why: Seedling blight, Wilt and Mottle streak have only ~8–10 distinct photos per split, and the copies of each photo succeed or fail together. These splits cannot measure differences of a few F1 points. More distinct photos of those classes would help more than a different model.

## Artifacts

`artifacts/` (written by `python -m src.train`): `disease_v5.onnx` (about 57 MB), `schema.json`, `labels.json`, `manifest.json` (SHA-256 hashes).
`results/`: `metrics.json`, `confusion_matrix.png` (test), `classification_report.txt` (test + val), `test_predictions.csv`.
`data/demo_images/`: 2 test photos per class.

## Android

Load `disease_v5.onnx` with `onnxruntime-android`. Apply the preprocessing above and read the probabilities. The app's label and advice strings cover the 8 v4 classes; v5 uses the same 8 classes, so no app change is needed. Check parity on the demo images: the app should give the same label, with confidence within about 0.01.

## Next steps

- More distinct photos of Seedling blight, Wilt and Mottle streak. Field photos, not more copies of the same leaf.
- Test on farm photos of both crops, taken with the target phone.
- Consider showing a "not sure" answer when confidence is below about 0.6.
