# Reference data

## For the model (v3.0)

- **real_test_places.csv:** the 100 real places used to test the crop model. They, their districts and their weather cells are never trained on. `grown_here` lists the millets known to grow in that district; `named_records` only those named by the statistics or GBIF. `record` is the GBIF number (gbif.org/occurrence/<number>).
- **millet_recommended_dose.csv:** fertilizer doses per millet and state, copied from the ICAR-IIMR GAP manual (2025) with table and PDF page. The rainfed dose for pearl millet in Rajasthan is left out: it is misprinted there ("20-2-:20").
- **../processed/real_places_v1.csv:** the 1,316 training places, built by `scripts/build_real_places.py` from the statistics below, [GBIF](https://www.gbif.org) records, [NASA POWER](https://power.larc.nasa.gov) and [SoilGrids](https://soilgrids.org). 57 of 590 districts in the statistics were not found on the district map and are left out.

# Reference data for the field context check

The dashboard uses these files to check the model's millet against the user's district, season and soil type. They are **not** model inputs, and the model does not change.

## millet_district_season.csv, districts.json

- **Source:** "District-wise, season-wise crop production statistics", Directorate of Economics and Statistics (Ministry of Agriculture and Farmers Welfare), on [data.gov.in](https://www.data.gov.in/catalog/district-wise-season-wise-crop-production-statistics-0). Licence: Government Open Data License – India.
- **Copy used:** Kaggle [abhinand05/crop-production-in-india](https://www.kaggle.com/datasets/abhinand05/crop-production-in-india), `crop_production.csv`, 246,091 rows, crop years 1997–2015. Downloaded 2026-12-17.
- **Built by:** `scripts/build_context_data.py`. The raw file is saved as `data/raw/apy_crop_production.csv`, which is git-ignored.
- **Result:** 1,213 rows, one per state + district + season + millet, with the years recorded, the first and last year, and the mean area in hectares. Only rows with an area above 0 are used.

| Millet | Name in source | Rows | States | Districts |
| --- | --- | --- | --- | --- |
| pearl_millet | Bajra | 568 | 20 | 416 |
| finger_millet | Ragi | 532 | 20 | 315 |
| little_millet | Samai | 49 | 3 | 31 |
| foxtail_millet | Korra | 37 | 3 | 33 |
| kodo_millet | Varagu | 27 | 3 | 26 |
| barnyard_millet | none | 0 | | |
| proso_millet | none | 0 | | |

**Season mapping:** Kharif → kharif, Autumn → kharif, Rabi → rabi, Winter → rabi, Summer → zaid, Whole Year → all (it counts for every season). Autumn and Winter are the names Odisha and West Bengal use.

**Limits**
- The data ends in 2015, and district names and boundaries are from that time. Newer districts are missing.
- "Small millets" and "Other Cereals & Millets" lump several millets together, so they are not used. That is why barnyard and proso millet have no rows, and why foxtail, little and kodo millet are recorded in only 3 states. Where a millet has no records in a state, the check says "no data", not "not grown".
- A record means the millet was grown in that district and season in at least one year. It does not mean the soil or weather of every field there suits it.

## millet_soils.json

The suitable soil types for each millet, quoted from one source: Gangaiah, B. and C. Tara Satyavathi (2025), *Good Agricultural Practices (GAP) Manual for Sustainable Millets Production in India*, ICAR-Indian Institute of Millets Research ([PDF](https://millets.res.in/pub/2026/GAP-English.pdf)). Each millet has the quoted "Soil" paragraph and its PDF page number. "Sandy" usually comes from "sandy loam" in the text. For proso millet the same paragraph says "coarse sands are not suited", so read sandy as sandy loam, not pure sand. The labels are red, black, sandy, loamy, clayey and alluvial.

- A compound term counts for every label it names ("sandy loam" → sandy and loamy).
- Terms outside these labels (laterite, gravelly, light soils, and so on) are kept under `other_terms` and are not mapped.
- A soil a source does not name is "not mentioned", not "unsuitable".
