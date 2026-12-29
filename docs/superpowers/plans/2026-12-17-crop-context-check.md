# Module 3 field context check: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add district / season / soil type context to the Module 3 dashboard page and check the model's top millets against real government district-season records and published soil guidance, without changing the model.

**Architecture:** An offline script turns the data.gov.in APY crop production CSV into a small committed reference table. A hand-filled, cited `millet_soils.json` holds the published soil guidance. A new module `dashboard/context.py` loads both files and computes `context_check`. The verify endpoint returns it and passes it to Gemini. `app.js` renders the context inputs (soil cards in a scroll-snap row) and the result table.

**Tech Stack:** Python 3.11 (pilot/.venv), pandas, FastAPI, vanilla JS/CSS, pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-crop-context-check-design.md`

## Global Constraints

- Real data only: every district/season row comes from the APY file, and every soil label from a quoted source. No synthetic or inferred values.
- No change to the ONNX model, `artifacts/schema.json`, training code or the Android app.
- No new accuracy number anywhere. The UI states: "Based on government district records 1997–2015 and published soil guidance; this check has no measured accuracy."
- Millet labels: barnyard_millet, finger_millet, foxtail_millet, kodo_millet, little_millet, pearl_millet, proso_millet.
- Soil labels: red, black, sandy, loamy, clayey, alluvial. Seasons: kharif, rabi, zaid.
- Every new UI string goes in `dashboard/static/i18n.js` (hi + en).
- Commits carry no Claude attribution (user preference).

## Review Focus

- District names typed or stored with different case/spacing ("JODHPUR " vs "Jodhpur") must still match. Test: `test_lookup_is_case_and_space_insensitive`.
- An unknown state, district, season or soil value from the client must not crash the endpoint; it is treated as not given. Test: `test_unknown_values_are_ignored`.
- Probabilities missing a millet, or an empty dict: the check still returns all 7 millets and no pick. Test: `test_empty_probabilities`.
- A context change after a prediction must re-run the check (stale result). Covered in app.js by including the context in `verifyState.key`.
- Raw APY file missing: the dashboard still works from the committed reference files. Only the build script needs the raw file.

---

### Task 1: District–season reference data

**Files:**
- Create: `pilot/module_03_crop_recommendation/scripts/build_context_data.py`
- Create (generated, committed): `pilot/module_03_crop_recommendation/data/reference/millet_district_season.csv`, `districts.json`
- Create: `pilot/module_03_crop_recommendation/data/reference/README.md`
- Modify: `.gitignore` (add `pilot/module_03_crop_recommendation/data/raw/apy_crop_production.csv`)
- Test: `pilot/tests/test_context.py`

**Interfaces:**
- Produces: `CROP_MAP: dict[str, str]` and `SEASON_MAP: dict[str, str]` (value `"all"` for Whole Year), `build(raw: pd.DataFrame) -> pd.DataFrame` with columns state, district, season, millet, years_recorded, first_year, last_year, mean_area_ha.

- [ ] Test: `test_build_maps_crops_and_seasons`: a tiny frame with Bajra/Kharif, Ragi/Summer, Ragi/Winter, Korra/Whole Year, Small millets/Kharif, and a Bajra row with Area 0 → output millets {pearl_millet, finger_millet, foxtail_millet}, seasons {kharif, zaid, rabi, all}, no Small millets row, Area-0 row dropped, two Bajra years → years_recorded 2.
- [ ] Implement. Strip whitespace, title-case the state and district. Raise `ValueError` on an unmapped season.
- [ ] Copy the raw file into `data/raw/apy_crop_production.csv` and run the script. Expected: 5 millets, prints row counts per millet.
- [ ] Write the README (source, GODL licence, download date 2026-12-17, mappings, limits) and commit.

### Task 2: Published soil guidance

**Files:**
- Create: `pilot/module_03_crop_recommendation/data/reference/millet_soils.json`

Format: `{ "<millet>": { "soils": [labels], "other_terms": [str], "sources": [{"url": str, "quote": str}] } }`, plus top-level `"labels"` with `{label: {"en":..., "hi":...}}`.

- [ ] Look up each millet in IIMR / TNAU Agritech / ICAR / Vikaspedia pages and copy the soil sentence verbatim as the quote. Map it with the spec rule: compound terms count for each label they name, other terms go in other_terms.
- [ ] Test: `test_soils_file_valid`: 7 millets, every soil in the 6 labels, every millet has ≥1 source with a non-empty url and quote.
- [ ] Commit.

### Task 3: Context check logic and API

**Files:**
- Create: `pilot/dashboard/context.py`
- Modify: `pilot/dashboard/app.py` (`VerifyBody.context: dict | None`, verify route, `GET /api/crop/context-options`)
- Modify: `pilot/dashboard/verify.py` (`ask_gemini(..., context_check=None)` adds context to the prompt)
- Test: `pilot/tests/test_context.py`

**Interfaces:**
- Produces: `context_check(context: dict | None, probabilities: dict[str, float]) -> dict` returning `{"given": {state, district, season, soil_type}, "millets": {millet: {"region": str, "years_recorded": int|None, "seasons_here": [str], "soil": str}}, "pick": {"crop": str, "moved": bool, "reason": "moved"|"fits"|"no_better"} | None, "source": str}`. `context_options() -> dict` with `states: {state: [districts]}`, `seasons`, `soils: {label: {en, hi}}`.
- Region values: grown_here_this_season, grown_here_any_season, grown_here_other_season, not_recorded_here, no_data_in_state, no_district_data. Soil values: suitable, not_mentioned, not_given.

- [ ] Tests (each with a small in-memory table injected via `context.load(table, soils)`):
  - `test_region_states`: one case for each region value.
  - `test_whole_year_counts_for_every_season`.
  - `test_pick_moves_only_on_positive_evidence`: model foxtail 0.5 (no_data_in_state), barnyard 0.3, pearl 0.2 (grown_here_this_season) → pick pearl, moved. Same without the pearl record → pick foxtail, reason no_better.
  - `test_pick_ignores_low_probability` (supported millet at 0.05 → no move).
  - `test_soil_only_context`.
  - `test_no_context_no_pick`, plus the Review Focus tests.
  - `test_verify_endpoint_returns_context_check` (FastAPI TestClient, `ai=false`).
- [ ] Implement, then run `python -m pytest tests/test_context.py -v`. Expected: all pass.
- [ ] Commit.

### Task 4: Dashboard UI

**Files:**
- Modify: `pilot/dashboard/static/app.js`, `static/i18n.js`, `static/styles.css`

- [ ] On the Module 3 page, under the model inputs, add a "Field context (optional, not used by the model itself)" block. It holds the State and District selects (from `/api/crop/context-options`, district disabled until a state is chosen), Season as three toggle buttons, and Soil type as a radio group of cards in a horizontal scroll-snap row with ◀ ▶ buttons. Each card shows a colour swatch, the Hindi name and the English name.
- [ ] Keep the context in `state.inputs[CROP_MODULE].__context`. Send it in the verify request, and include it in `verifyState.key`. Changing the context re-runs the check.
- [ ] In the verify box, add a table for the top 3 millets with region and soil marks, the pick line, and the disclaimer line.
- [ ] Run the dashboard, make a prediction with Jodhpur/kharif/sandy, and check the table and the pick. Check in both Hindi and English.
- [ ] Commit.

### Task 5: Docs

- [ ] Add a short "Field context check" section to `module_03_crop_recommendation/README.md`, `docs/MODULE_NOTES.md` and `INTERN_USER_MANUAL.md`. Run the full `pytest tests/test_context.py` and commit.
