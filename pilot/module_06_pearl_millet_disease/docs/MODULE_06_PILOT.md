# Module 6 pilot: pearl millet leaf disease

Date: 10 December 2026
Version: 3.0.0 (v2.0.0 colour features, v1.0.0 27 November 2026)
Module id: `module_06_pearl_millet_disease`
Path: `pilot/module_06_pearl_millet_disease/`

## Version history

- **v1:** Exserohilum, Healthy, Downy mildew. 80 PESGL images, colour features + Random Forest.
- **v2:** Blast, Healthy and Rust from a new dataset, with Downy mildew from v1. Same colour features. Downy mildew and Healthy were hard to separate (out-of-fold 27/30, weak margins).
- **v3:** Same 4 classes. EfficientNet-B0 embeddings + logistic regression, exported as one ONNX file that takes the image. 41 PESGL healthy leaves were added. Downy mildew and Healthy are now separated within one source.

## Limits

1. **Classes not covered.** Smut and ergot. The model will label such a leaf as one of its four classes.
2. **Downy mildew is small.** 30 photos (plus 8 fixed augmentations each, for training only). All come from PESGL.
3. **Photo source per class.** Blast and Rust come from one camera set (256x256 `DSC_xxxx`). Healthy comes from Roboflow (640x640) and PESGL. Downy mildew comes from PESGL only. Within PESGL the model separates Downy mildew from Healthy perfectly out-of-fold, so it is not just detecting the source. Field photos may still differ.
4. **Demo images come from the training set.** They are a smoke test of the pipeline, not a validation.

## Data

| id | Name | class_dir | Source | Photos | Photo groups |
| --- | --- | --- | --- | --- | --- |
| 0 | Blast | `blast` | new dataset `blast/` | 2,926 | 999 |
| 1 | Downy mildew | `sclerospora_graminicola` | PESGL Zenodo 17086194 | 30 | 30 |
| 2 | Healthy | `healthy` | new dataset `Healthy/` + PESGL | 1,326 + 41 | 502 + 41 |
| 3 | Rust | `rust` | new dataset `rust/` | 2,059 | 1,003 |

Photo group: `Blastnormal<k>DSC_0002` → `DSC_0002`. `<name>_jpg.rf.<hash>` → `<name>`. Each PESGL image is its own group. `data/processed/pearl_millet_images_v3.csv` lists every row with its group and source.

## Preprocessing (app side)

Open the photo as RGB, applying the EXIF rotation. Resize to 224x224 (bilinear, no crop), divide by 255, and convert HWC to CHW. Feed `float32[1,3,224,224]` as input `image`. ImageNet mean/std normalisation is inside the graph. Code: `src/features.py` (`image_array`).

## Model

- Backbone: EfficientNet-B0 trunk + global average pool from torchvision (ImageNet weights, frozen), giving a 1280-d embedding.
- Head: StandardScaler + LogisticRegression (class_weight=balanced, C chosen by group CV from 0.05 to 1.0). The scaler is folded into the linear layer.
- Export: one ONNX file (opset 17). Output `probabilities`, `float32[1,4]`, in label-id order.
- Metrics: StratifiedGroupKFold(5) on original photos. Fold 0 is the holdout. Augmented copies follow their photo. The exported head is refit on all rows.

## Results

| Metric | Value |
| --- | --- |
| Holdout accuracy | 0.998 (1,277 photos) |
| Holdout macro F1 | 0.999 |
| 5-fold group CV macro F1 | 0.998 +/- 0.001 |
| PESGL Downy mildew / Healthy, out-of-fold | 30/30, 41/41 |
| ONNX vs sklearn agreement (200 photos) | 1.000 |

## Artifacts

`artifacts/`: `disease_v3.onnx` (16 MB), `schema.json`, `labels.json`, `manifest.json` (SHA-256 hashes).
`results/`: `metrics.json`, `confusion_matrix.png` (holdout + out-of-fold), `classification_report.txt`.
`data/demo_images/`: 2 photos per class and source.

## Android

Load `disease_v3.onnx` with `onnxruntime-android`. Apply the preprocessing above and read the 4 probabilities. Feature code is not needed any more. Check parity on the demo images: the app should give the same label and confidence within about 0.01.

## Next steps

- Collect field photos of Downy mildew and healthy leaves, from the same phone and farm, and test on them.
- Add smut and ergot.
- If field accuracy drops, fine-tune the backbone (it is frozen now).
