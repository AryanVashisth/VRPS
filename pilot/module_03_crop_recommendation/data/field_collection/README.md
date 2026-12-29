# Millet field data collection (soil type + season)

The current crop model uses 7 numbers: N, P, K, pH, temperature, humidity and rainfall. With these alone it stops at about 94–95% accuracy, because several millets grow in the same weather. Soil type and season can help separate them. The current dataset has neither, so they have to come from real fields.

Fill `millet_field_data_template.csv`, one row per field (plot) where a millet is actually grown. Delete the example row first.

**Do not** fill soil type or season from a guess about the crop (for example "bajra, so sandy"). The model would learn the guess, and its accuracy would look high without being real.

## Columns

| Column | Required | What to write |
| --- | --- | --- |
| `sample_id` | yes | `FD_00001`, `FD_00002`, … unique per row |
| `collected_on` | yes | Date as `YYYY-MM-DD` |
| `collector` | yes | Who recorded the row |
| `state`, `district` | yes | Full names, for example `Rajasthan`, `Jodhpur` |
| `village` | no | Village or farm name |
| `latitude`, `longitude` | no | Decimal degrees, from a phone GPS |
| `altitude_m` | no | Metres above sea level |
| `crop` | yes | One of the 7 labels below |
| `season` | yes | `kharif`, `rabi` or `zaid` |
| `sowing_month` | no | 1–12 |
| `soil_type` | yes | One of the soil labels below |
| `N`, `P`, `K` | yes | From the soil test of that field |
| `npk_unit` | yes | `kg/ha` or `mg/kg`, as printed on the report. Do not convert |
| `pH` | yes | From the soil test |
| `Temperature` | yes | Mean °C over the growing season |
| `Humidity` | yes | Mean relative humidity %, growing season |
| `Rainfall` | yes | Total mm over the growing season |
| `weather_source` | yes | For example `IMD district normal`, `station`, `NASA POWER` |
| `soil_test_source` | yes | For example `Soil Health Card`, `KVK lab`, `NPK sensor` |
| `notes` | no | Anything unusual (irrigated, intercropped, failed crop) |

## Allowed values

**crop**

| Label | Hindi |
| --- | --- |
| `barnyard_millet` | सांवा |
| `finger_millet` | रागी (मडुआ) |
| `foxtail_millet` | कंगनी (काकुन) |
| `kodo_millet` | कोदो |
| `little_millet` | कुटकी |
| `pearl_millet` | बाजरा |
| `proso_millet` | चीना |

**soil_type**: the same names as Module 4, plus alluvial.

| Label | Hindi |
| --- | --- |
| `red` | लाल मिट्टी |
| `black` | काली मिट्टी |
| `sandy` | रेतीली मिट्टी |
| `loamy` | दोमट मिट्टी |
| `clayey` | चिकनी मिट्टी |
| `alluvial` | जलोढ़ मिट्टी |

Take the soil type from the Soil Health Card or the KVK report where it is printed. If it is not printed, write what the farmer or the extension worker calls it, and say so in `notes`.

**season**: `kharif` (June–October), `rabi` (October–March), `zaid` (March–June).

## How much data is enough

- At least 100 rows per millet, 700 in total, before retraining.
- Spread each millet over several districts. 100 rows from one village teach the model that village, not the crop.
- Record every millet field you visit, even the common ones (bajra, ragi). A model trained on rare crops only will guess them too often.

## When the data is ready

Put the filled file in this folder and ask for a retrain. The plan is to train the model with and without the new columns on the same split, and keep soil type and season only if they really raise accuracy on held-out fields.
