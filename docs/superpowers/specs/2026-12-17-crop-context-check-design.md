# Module 3: field context check (district, season, soil type) — design

Date: 2026-12-17. Status: draft for approval.

## Intent

The team wants better millet recommendations from Module 3 and asked for season and soil type as new inputs, with a target near 99% accuracy. The hard rule is **real data only: no invented or guessed values**.

Findings that shaped this design:

- The training data of the live model v2.1 (`module_03_crop_recommendation/data/processed/crop_recommendation_v2_clean.csv`, about 2,100 rows, 7 millets) has no location, season or soil column. Real season or soil values cannot be attached to those rows, and filling them from the crop label would leak the answer.
- No public per-field dataset has all 7 millets with NPK, soil type and season (searched Mendeley, Kaggle, AIKosh, data.gov.in, ICRISAT).
- Real, official data does exist at **district** level: the data.gov.in "district-wise, season-wise crop production" table (1997–2015, 246,091 rows), mirrored on Kaggle as `abhinand05/crop-production-in-india`. Millet rows: Bajra 5,427 (20 states), Ragi 4,145 (20), Korra/foxtail 126 (3), Samai/little 87 (3), Varagu/kodo 58 (3). Barnyard and proso millet are only in a lumped "Small millets" row.

The user chose approach A: keep the current model and add a second step that checks the model's answer against real district/season records and published soil guidance.

## Goals

1. On the dashboard's Module 3 page, let the user give field context: state, district, season, soil type. Soil type is chosen from a horizontal, swipeable row of cards (6 types, Hindi + English).
2. After a prediction, show for each of the model's top 3 millets:
   - whether it is recorded as grown in that district in that season (real government records, with the number of years recorded);
   - whether the chosen soil type is in the published suitable soils for that millet (with source).
3. Show a "considering your field" pick next to the model's own pick (rule below). Never hide the model's answer.
4. Pass the context and both checks to the existing Gemini second opinion.
5. Everything traceable: derived data built by a script from a named public source, the source written next to each value.

## Non-goals

- No retraining and no change to the ONNX model, `schema.json` features, or the Android app in this change.
- No new accuracy number. The 95.5% holdout stays the reported model accuracy. The context check is a rule on top, with no measured accuracy, and the UI must say so.
- Field data collection (`data/field_collection/`) stays as it is. Once real field rows exist, soil type and season can be tested as model inputs, in a separate piece of work.

## Anti-goals (failure even if it "works")

- Any soil type, season or district value that was not read from a source: no synthetic rows, no "bajra so sandy" filling.
- Claiming or displaying 99% (or any new accuracy) for the combined result.
- The context check silently replacing the model's answer.

## Approaches considered

- **A. Second-step check on top of the current model (chosen).** Keeps all 7 millets and the existing model. Uses the real district/season records and published soil guidance only as evidence shown to the user and as a transparent re-ranking. Cannot raise the measured accuracy, because there is no real labelled test set with context.
- **B. New model trained on district rows** (district × season × millet with district-average NPK and soil). Rejected: drops barnyard and proso, only 58–126 rows for three millets from 3 states, and the model would learn geography rather than soil and climate.
- **C. Wait for field data.** Most correct, but gives the team nothing now. It stays the long-term path, and A does not block it.

## Design

### Data (module_03_crop_recommendation)

- `scripts/build_context_data.py`: reads the raw APY CSV and writes `data/reference/millet_district_season.csv`. The raw CSV goes under `data/raw/apy_crop_production.csv` and is git-ignored, because it is 15 MB. The script docstring says how to download it (Kaggle `abhinand05/crop-production-in-india`, original: data.gov.in). The file has already been downloaded once with the user's Kaggle key (in the session scratchpad); the builder copies it into `data/raw/`. *(Builder's call:)* the derived `millet_district_season.csv`, `districts.json` and `millet_soils.json` are committed, so the dashboard and the tests work on a fresh checkout without the raw file.
  - Crop mapping: Bajra→pearl_millet, Ragi→finger_millet, Korra→foxtail_millet, Samai→little_millet, Varagu→kodo_millet. "Small millets" and "Other Cereals & Millets" are not mapped to any single millet.
  - Season mapping: Kharif→kharif, Rabi→rabi, Summer→zaid, Autumn→kharif, Winter→rabi, Whole Year→all. Autumn/Winter are the Odisha and West Bengal names for the kharif and rabi sowings.
  - Keep rows with Area > 0. Normalise state and district names (strip, title case).
  - Output columns: state, district, season, millet, years_recorded, first_year, last_year, mean_area_ha. One row per state + district + season + millet.
  - Also writes `data/reference/districts.json` (state → sorted districts) for the dropdowns.
- `data/reference/millet_soils.json`: for each of the 7 millets, its suitable soil types from published agronomy sources (IIMR, TNAU Agritech, ICAR, Vikaspedia), using the labels red, black, sandy, loamy, clayey, alluvial, with the source URL and a short quote per millet. Filled by hand from the sources. Any millet/soil the sources do not mention is "not mentioned", not "unsuitable". *(Builder's call)* Mapping rule: a compound term counts for every label it names ("sandy loam" → sandy and loamy, "red loamy" → red and loamy). A term outside the 6 labels (laterite, gravelly, "light soils", "well-drained") is kept in the quote and a `other_terms` list but is not mapped to any label. No extra soil cards are added. A label is set only when a source names it.
- `data/reference/README.md`: sources, licence (data.gov.in GODL), date downloaded, the mappings above, and the known limits: data ends in 2015, district boundaries are from that era, and barnyard/proso have no district rows.

### Check logic (dashboard/verify.py)

- `context_check(context, probabilities)`: context = {state, district, season, soil_type}, every field optional. For each millet returns:
  - `region`: `grown_here_this_season` (with years_recorded) / `grown_here_other_season` / `not_recorded_here` / `no_data_in_state` / `no_district_data`.
    - `no_district_data`: barnyard and proso (they have no separate government rows), or no district given.
    - `no_data_in_state`: the millet has no records anywhere in the chosen state. Foxtail, little and kodo are recorded in only 3 states, so missing records elsewhere say nothing. This is neutral, not negative.
    - `not_recorded_here`: the state has records for this millet, but this district has none.
    - When no season is given, any season counts and the label reads "grown in this district" (`grown_here_any_season`).
    - A "Whole Year" record counts for kharif, rabi and zaid.
  - `soil`: `suitable` / `not_mentioned` / `not_given`.
- **Context pick rule (only positive evidence moves the pick):** a millet has *support* when its region is `grown_here_this_season` / `grown_here_any_season` and its soil is not `not_mentioned`, or, when only a soil type is given, when its soil is `suitable`. The model's pick stays unless it has no support **and** another millet with probability ≥ 10% has support. In that case, the most probable supported millet becomes the context pick. A millet with no data is never picked over the model because of missing data. When context is empty, there is no context pick. If the pick does not move, the line reads "Model's pick fits your field records" or "No record supports a different millet".
- `/api/verify/module_03_crop_recommendation` gains an optional `context` field and returns `context_check` alongside `range_check`. The Gemini prompt adds the context and the check.
- New `GET /api/crop/context-options`: states, districts per state, seasons, soil types (with Hindi names), for the form.

### Dashboard UI (Module 3 only)

```
[ N ][ P ][ K ][ pH ][ Temp ][ Humidity ][ Rainfall ]      ← model inputs (unchanged)

Field context (optional, not used by the model itself)
State [Rajasthan ▾]  District [Jodhpur ▾]  Season (Kharif)(Rabi)(Zaid)
Soil type  ◀ [■ लाल Red] [■ काली Black] [■ रेतीली Sandy] [■ दोमट Loamy] … ▶
```

- The soil cards sit in a horizontal row that scrolls with a swipe or the arrow buttons (CSS scroll-snap), and the selected card is highlighted. Each card has a colour swatch, the Hindi name and the English name. Keyboard and screen-reader friendly (radio group).
- The result area adds a table for the top 3 millets with region and soil marks, plus a line: "Considering your field: Finger millet (model's own pick: Pearl millet)". Under it: "Based on government district records 1997–2015 and published soil guidance; this check has no measured accuracy."
- All new strings go in `static/i18n.js` (hi + en). Context values are kept per module like the other inputs.

### Tests

- `tests/`: unit tests for the season/crop mappings, for `context_check` (each region/soil state), for the pick rule (including no context and no qualifying millet), and for the API returning `context_check`.
- `build_context_data.py` checks itself: it fails if the output has fewer than 5 millets or any unmapped season.

## Decided by the user

- Approach A, real data only, soil type chosen by sliding cards on the dashboard, millet-specific.

## Left to the builder

- Exact card colours and layout, as long as it matches the existing styles.
- The district dropdown behaviour when the state has no records (show "no records" and disable it).
- Updating `module_03_crop_recommendation/README.md`, `docs/MODULE_NOTES.md` and `INTERN_USER_MANUAL.md` with a short section on the context check.
