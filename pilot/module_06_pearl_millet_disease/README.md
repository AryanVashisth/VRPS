# Pilot Module 6: Pearl millet leaf disease (colour features, partial classes)

> **Update 18 Dec 2026: crop health intelligence (dashboard disease page).** The model is unchanged (v2.1.0). New: `src/severity.py` (visible-symptom area, 3x3 region scan with the same model), `src/crop_health.py` (growth stage from the sowing date, disease-vs-deficiency check, indicative spread forecast, "what if I do nothing", treatment plan, spraying advisor, yield impact, health score/trend), `src/projection.py` (draws the two futures from the farmer's own photo - every frame stamped "ILLUSTRATION - not a photo"), `artifacts/crop_health_kb.json` (every agronomic line with its source: ICRISAT IB89 read in full, TNAU cumbu disease, pest and nutrient pages, Wilson/Hanna/Gascho 1996 for rust, Mallik et al. 2021 citing Chandra et al. 2017 for blast). Dashboard side: `dashboard/crop_health_api.py`, `health_store.py` (SQLite `data/crop_health.db`, photos in `data/disease_scans/`, both git-ignored), `nlu.py` + `assistant.py` (the offline brain: Hindi/Hinglish/English normalisation, concept matching, 23 live-data topics, BM25 retrieval over every sourced sentence of the knowledge base, follow-ups that keep the subject), `llm.py` (free-form conversation when a model is available: Claude with `ANTHROPIC_API_KEY`, or any local model served by Ollama with no key at all; it falls back to `assistant.py` and the page says which answered), `static/health.js`; tests `dashboard/tests/test_crop_health.py` (36).
>
> * **Sourced vs project settings.** Doses, weather windows, the 7-day downy mildew cycle, the ICRISAT 1-5 downy mildew scale and the 20-40% / 5-20% loss figures are quoted. Stage day ranges, severity bands (5/15/30% of leaf area), spray thresholds (wind 10/15 km/h, rain chance 40/70%, 32/35 C), differential weights, the 3-report cluster rule and the 5-point trend band, and scaling a published maximum loss by the measured symptom share are this project's settings; each is labelled in the output (`basis: "project"`).
> * **Not invented:** no prices (the farmer types them), no pre-harvest interval (not in the sources: "read the label"), no yield-loss number without a measurable symptom area (downy mildew prefers the farmer's 1-5 plant counts); the cost calculator is switched off at the user's request, no bacterial/viral diagnosis (no model or verified symptom guide). Missing sensor/weather data is shown as missing.
> * **Optional integrations** (off by default): `VRPS_COMMUNITY_URL` = another dashboard acting as community hub (reports leave as an ~11 km grid cell, queued while offline); `VRPS_EXPERT_WEBHOOK` = URL that receives expert requests as JSON; `VRPS_EXPERT_EMAIL` / `VRPS_EXPERT_PHONE` = contact links. `VRPS_HEALTH_DB` moves the database.
> * **Corrected 18 Dec 2026, from field use.** (a) The health score was `100 x (1 - symptom area)`, so a blast leaf with 3% of its area in lesions scored 97/100 and read as healthy. It now starts at 100 and deducts 40 for a named disease, 5-45 for the severity band and 10 more for downy mildew (systemic), and returns the deductions so the page can show them; a blast trace leaf now scores 55. The deductions are project settings, labelled as such. (b) The model named a class whenever its probability passed 0.5, so a 0.52/0.44 split between downy mildew and rust was shown as a confident diagnosis - which is how rust came back as downy mildew. `infer.py` now also requires a 0.20 margin over the runner-up (`MIN_MARGIN`, a project setting); below it the answer is both names with their percentages and a prompt to tick the symptoms. A confident answer also shows the runner-up when it is above 10%.
>
> * **Not-millet gate loosened 18 Dec 2026, measured.** Real leaves photographed on other phones were refused. `min_similarity` was 0.3066 - the lowest per-source 1st percentile of validation millet similarity, measured on the three collections the model trained on - so a photo from any other camera sat below it. `src/calibrate_gate.py` scores millet photos, camera-shifted copies and three negative sets and writes the chosen thresholds plus the manifest hash. Genuine web photos of millet scored 0.09-0.69. At `min_similarity` 0.10 (p_not_millet unchanged at 0.5), web millet wrongly rejected fell 8/14 -> 4/14 with no measured cost: Imagenette 100%, CIFAR-10 100%, PlantVillage other crops 97.5% still rejected. The protection is carried by P(Not millet), not by the similarity check. The rejection text is now about the frame ("No single millet leaf in this photo"), because a whole plant, an earhead or a field of real pearl millet lands here too.
>
> * **Cross-camera accuracy, measured 18 Dec 2026 (120 held-out photos per class).** Stored test photos vs the same photos through a cheap-phone pipeline (0.35-0.6x downscale, JPEG 35-70, colour and brightness jitter, slight blur): Blast 99.2% -> 58.3%, Downy mildew 99.2% -> 94.2%, Healthy 95.0% -> 90.0%, Rust 97.5% -> 66.7%, Not millet rejected 100% -> 100%. Most of the loss is the quality check firing, not a wrong disease name. **Every millet photo the model has been trained or tested on comes from the same three collections**; the split is held out by photo, not by source, so the 99% figures do not describe photos from the open web. Only 7 genuine millet leaf close-ups could be collected from openly licensed sources (1 rust, 1 blast, 5 downy mildew) - most millet photos on the web are whole plants, earheads or fields, which this model cannot read. No held-out source exists for Healthy, so no claim is made there. `src/train_cnn.py --robust` adds a camera-shift augmentation recipe for this; the run was stopped after 2 of 8 epochs (val macro-F1 0.950 vs 0.998 in use) and the shipped artifacts were left unchanged.
>
> * **Limits:** severity, region scan and health score are colour/model measurements not validated against field-scored severity; regions are squares of the photo, not detected leaves; Exserohilum leaf spot is still read as Blast; without a model the voice assistant understands 23 topics and retrieves sourced sentences, but it does not reason: it answers what it recognises and asks back when it does not and browser speech recognition in Chrome sends audio to Google; the two-futures images are drawn illustrations of the forecast, not photographs or a simulation of the pathogen.
>
> **Update 16 Dec 2026: v2.2.0 adds four things around the model.** The model weights are unchanged (v2.1.0); what is new is a photo check before it, an explanation after it, treatment advice from published sources, and a weather warning that needs no photo. New code: `src/quality.py`, `src/heatmap.py`, `src/risk.py`, `src/calibrate_quality.py`, `src/heatmap_study.py`. New data: `artifacts/quality.json`, `artifacts/disease_advice.json`, `artifacts/disease_risk.json`. Tests: `tests/test_quality_heatmap_risk.py` (33 pass).
>
> 1. **Photo quality check.** Four measurements on the same 224x224 the model sees: sharpness (variance of the 4-neighbour Laplacian), brightness (mean grey), clipping (share of pixels >= 250, for glare) and leaf share (share of leaf-coloured pixels, for "too far away"). A photo that fails gets a specific instruction instead of a disease name ("Hold the phone still and tap the leaf to focus", "Take the photo in daylight", ...). Limits are the 1st/99th percentile of the 11,532 millet training photos taken **per source**, keeping the most permissive value (the same rule as the not-millet gate), because pooled percentiles threw out 46% of the PESGL field photos - the ones that look most like a farmer's. The calibrated limits reject 209/11,532 training photos (1.8%), PESGL 6/177. Rebuild with `python -m src.calibrate_quality`; `--check` reports only, `--verify` runs the study below. Full numbers: `results/quality.json`.
>
>    Test photos that fail the check were still classified correctly (22/22), so the dataset alone cannot justify the check. The evidence is a degradation study on 120 clean test photos:
>
>    | Degradation | Model correct | Check fires | Model says "no millet" |
>    | --- | --- | --- | --- |
>    | none | 120/120 | 0% | 0% |
>    | blur radius 4 px | 101/120 | 57% | 7% |
>    | blur radius 8 px | 66/120 | 99% | 43% |
>    | brightness x0.15 | 84/120 | 100% | 23% |
>    | brightness x0.1 | 49/120 | 100% | 40% |
>    | leaf shrunk to 0.5 | 4/120 | 100% | 97% |
>
>    A distant leaf is the dangerous case: accuracy collapses and the model calls it "no millet" 97% of the time, which a farmer would read as "my crop is fine". So when the check says "far", the app always asks for a closer photo. For the other problems a confident "not millet" (p >= 0.9) is allowed through, because 82% of non-millet objects that fail the check are confidently rejected while only 2.9% of blurred real leaves and 0% of dark ones are.
>
>    Two existing tests changed: 32x32 CIFAR thumbnails now return `bad_photo` rather than `no_millet`. Both answers are safe (neither invents a disease) and the tests now assert that contract; `test_full_size_leaf_photos_of_other_crops_rejected_as_not_millet` keeps the strict check at full resolution. A `leaf_share` cut-off that would tell "distant leaf" from "object with no leaf" was measured and does not exist (a church photo has a higher median leaf share, 0.147, than a distant leaf, 0.118).
>
> 2. **Grad-CAM heatmap.** The network global-average-pools before its head, so the gradient of a logit with respect to a feature map is the same at every spatial position and can be written in closed form: `d logit_c / d a_k = sum_j head.W[c,j] * hardswish'(z_j) * embed.W[j,k]`. `src/heatmap.py` uses `embed.0.weight/bias` and `head.weight` from the ONNX file, cached in `artifacts/cam_weights.npz` with the model's SHA-256 so only NumPy is needed to draw a heatmap (no PyTorch, no autograd, no `onnx` package). **After retraining, run `python -m src.heatmap --export`**: a stale cache is refused, and the diagnosis is then returned without a heatmap; a unit test checks the closed form against a numerical gradient. `artifacts/disease_v2.onnx` gained a third output, `features` (1,960,7,7), by renaming an existing tensor - logits and embedding are bit-identical afterwards (max difference 0.0 on random input and on a real photo).
>
>    Whether the model reads the leaf was then measured on 300 millet and 100 not-millet test photos (`python -m src.heatmap_study`, `results/heatmap_study.json`). The outer ring is 44% of the area, so attention spread evenly would put 0.44 of the heat there; millet photos average 0.309 (median 0.309). By class Blast is the most focused (top 10% of pixels hold 0.386 of the heat) and Healthy the most diffuse (0.178), which fits - Healthy has no lesion to look at. No source is an outlier. Not-millet photos have a similar border share (0.322) but a much flatter peak (0.209), i.e. nothing in particular to point at.
>
> 3. **Treatment advice.** `artifacts/disease_advice.json` (English and Hindi) gives what the disease is, what favours it and what to do, with every treatment line attributed to a named source: the TNAU Agritech cumbu disease pages, the TNAU forecast for December 2026, the TNAU north-east monsoon alert of 28 October 2026, and ICRISAT Information Bulletin 89 (Thakur, Sharma & Rao 2011). Nothing is written from memory; the app shows the source list under the advice and a line telling the farmer to confirm doses with the local KVK before spraying.
>
> 4. **Weather risk, no photo needed.** `src/risk.py` counts how many forecast hours fall inside the published weather window for each disease - downy mildew 85-90% RH with 20-30 C, blast above 90% RH with 25-30 C, rust nights below 20 C with dew (approximated by RH >= 90%, following Sentelhas et al. 2008, *Agric. For. Meteorol.* 148:392-400) - all quoted verbatim with their section references in `artifacts/disease_risk.json`. A day counts as favourable at 6 or more such hours; 3 or more such days in the forecast is "high", 1-2 "moderate", 0 "low". **Those two cut-offs are this project's reading, not the source's**, and that caveat travels in the JSON and is shown in the app. The result is always phrased as "the weather suits this disease", never "you have this disease".
>
> **Update 16 Dec 2026: v2.1.0 adds a second photo source.** 177 PESGL photos (Zenodo [10.5281/zenodo.17086194](https://zenodo.org/records/17086194), CC BY 4.0; fetch with `python3 src/get_pesgl.py`) are added to training: Healthy leaves, Blast (*Pyricularia* sp.) and Downy mildew (*Sclerospora graminicola* "green ear" photos of the infected ear, not leaves). Near-duplicate shots are grouped (perceptual hash) so one leaf or ear never sits in both training and test, and the sampler gives each source a square-root share inside its class. The "not millet" gate is now tuned per source (lowest per-source 1st percentile of validation similarity = 0.307). On the PESGL test photos v2.0 got 2 of 37 right; v2.1 gets 36 of 37 (Blast 20/20, Healthy 8/8, Downy mildew 8/9), and all 4 healthy/downy-mildew demo photos are now accepted and correctly labelled. Other sources are unchanged within 1 percentage point; 3,123 of 3,123 never-seen objects are rejected. Limits: the PESGL test is small (37 photos of 21 distinct leaves/ears: 14 Blast, 4 Healthy, 3 Downy mildew); Exserohilum leaf spot has no class (4 of 9 such photos are called Blast, 5 rejected). Results: `results/v2_1/metrics.json`. The v2.0.0 files are backed up in `pilot/backup/module_06_disease_v2.0.0_before_pesgl_2026-12-16/`.
>
> **Update 5 Dec 2026: v2 is now the active model.** An image CNN predicts **Healthy, Rust, Blast, Downy mildew** and answers **"No pearl millet leaf detected"** for any other object (car, tomato, ...). Test macro-F1 0.998; see `dashboard/CHANGES_EXPLAINED.md` section 12 for data, results and limitations. Train: `python3 src/train_cnn.py --mode final`. The v1 colour model described below is kept as `src/infer_v1.py` / `artifacts/disease_v1.onnx`.


Classifies a pearl millet leaf photo as **Exserohilum leaf spot / Healthy / Downy mildew** (*Sclerospora graminicola*) using 30 colour features and a Random Forest, exported to ONNX.

**Read this first**

- Only 3 of the 5 planned classes. Smut and Pyricularia (blast) are **not** covered.
- 80 images total (9 / 41 / 30). The test set is 16 images, 2 of them Exserohilum.
- Random image split, no plant or leaf IDs. Near-duplicate photos can sit on both sides, so scores are optimistic.
- This is a colour-summary model, **not** a CNN. It cannot see lesion shape or texture.
- The ONNX input is the 30 features, not an image.

## Quick start

```bash
cd pilot/module_06_pearl_millet_disease
python3 -m venv .venv && source .venv/bin/activate   # do not commit .venv
pip install -r requirements.txt
python -m src.infer                                   # runs on a demo image
python -m src.infer data/demo_images/healthy__PESGL_1.jpg
```

```python
from src.infer import predict_from_image, predict_from_features
predict_from_image("leaf.jpg")
predict_from_features([...30 floats in schema.json order...])  # or a dict by name
```

Output: `disease_id, disease, confidence, probabilities, model_version`.

## Rebuild

```bash
python -m src.train
```

Reads images from the development module (`DEV_IMAGES` env var overrides the path). If that folder is missing it uses `data/processed/pearl_millet_colour_features_v1.csv`.

## Results (v1.0.0, 20% stratified holdout, seed 42)

| Metric | Value |
| --- | --- |
| Holdout accuracy | 1.000 (16 images) |
| Holdout macro F1 | 1.000 |
| 5-fold CV macro F1 | 0.884 +/- 0.071 |
| ONNX vs sklearn agreement | 1.000 |

The holdout number is too small and too leaky to trust. The CV figure is a better guide, and it is also optimistic for the same reason.

Details: `results/`, `docs/MODULE_06_PILOT.md`.
