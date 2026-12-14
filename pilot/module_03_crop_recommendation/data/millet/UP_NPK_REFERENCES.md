# MILLETIQ: verified Uttar Pradesh NPK references

Configuration file: `up_npk_reference_v1.json` (milletiq-up-1.0.0). Checked on 5 Dec 2026 against the PDFs listed below; every value was read from the document itself.

**These are fertilizer application doses, not soil-test values.** "40:20:20" means *apply* 40 kg N, 20 kg P2O5 and 20 kg K2O per hectare. They do not say how much N, P or K the soil should already contain.

## Verified references (used for matching)

| Millet | Condition | N | P2O5 | K2O | Unit | Source (where) | Status |
|---|---|---|---|---|---|---|---|
| Pearl millet (Bajra) | rainfed | 40 | 20 | 20 | kg/ha | GAP Manual 2025, Table 9, Uttar Pradesh row (pdf p.31) | verified |
| Pearl millet (Bajra) | irrigated | 60 | 20 | 40 | kg/ha | GAP Manual 2025, Table 9, Uttar Pradesh row, value in brackets (pdf p.31) | verified |
| Proso millet | not specified | 40 | 20 | 0 | kg/ha | IIMR Package of Practices: Proso Millet, state table (p.1) | verified |
| Barnyard millet (Sanwa) | not specified | 40 | 20 | 0 | kg/ha | IIMR Package of Practices: Barnyard Millet, state table (p.1) | verified |
| Barnyard millet (Sanwa) | UP plains | 40 | 20 | 20 | kg/ha | IIMR 2024 *Latest Millet Production and Processing Technologies* (pdf p.76) | verified (conflicts, see below) |

The proso dose also appears in:
- AICRP Small Millets 2022, pdf p.104 (40:20:0)
- IIMR 2024, pdf p.68 (40:20:0)
- IIMR 2020, pdf p.54 (40:20:0)
- GAP 2025 Table 30 (UP 40-20 N-P2O5; K2O not stated)

The barnyard 40:20:0 dose also appears in:
- AICRP Small Millets 2022, pdf p.106
- IIMR 2020, pdf p.62
- GAP 2025, pdf p.118 (N 40 kg/ha for UP, with 20 kg/ha P2O5)

### Conflicts and corrections

- **Barnyard millet: two published values.**
  - The Package of Practices, AICRP 2022 and IIMR 2020 give UP **40:20:0**.
  - IIMR 2024 gives **"Uttar Pradesh (Plains) 40:20:20"** and **"Uttar Pradesh (Hills) 40:20:0"**.

  Both are kept as separate profiles, each with its source. The engine uses whichever matches the reading better and shows which one it was.
- **GAP Manual year.** The manual's citation page reads "Gangaiah, B. and C. Tara Satyavathi. 2025", ©2025, December 2025, ISBN 978-93-94673-53-3. Its web address contains "2026", which is why earlier project notes called it "GAP 2026". The correct year is **2025**.

## Not verified (not used for matching)

| Reference | Finding |
|---|---|
| "Other small millets, UP 40:20:0 (AICRP Small Millets 2022)" | **Not verified as a general value.** AICRP 2022 has Uttar Pradesh rows only for proso (pdf p.104) and barnyard (pdf p.106). Its finger, foxtail, little and kodo millet tables have no UP row. So 40:20:0 is not applied to the other small millets. |
| Finger millet (Ragi) | **UP-specific NPK reference not yet verified.** No UP row in GAP 2025, the IIMR finger millet PoP, AICRP 2022 or IIMR 2024; these list Uttarakhand, Himachal and others, not UP. |
| Foxtail millet (Kangni) | **UP-specific NPK reference not yet verified.** GAP 2025 Table 26, the IIMR foxtail PoP, AICRP 2022 and IIMR 2024 give a UP sowing time and UP varieties, but no UP dose. "Other regions 20:20:0" is not used. |
| Little millet (Kutki) | **UP-specific NPK reference not yet verified.** No UP row in GAP 2025 Table 28, the IIMR little millet PoP, AICRP 2022 or IIMR 2024. |
| Kodo millet | **UP-specific NPK reference not yet verified.** Only a general 40:20:20 and rows for MP, Chhattisgarh and Tamil Nadu. |
| Sorghum (Jowar) | **UP-specific NPK reference not yet verified.** GAP 2025 and IIMR 2024 give national values by rainfall and soil depth (60-30-20; 80-40-40), not by state. No UP Department of Agriculture or state university dose was found online. No millet dose was applied to sorghum. |

These five varieties still appear on the dashboard, with their environmental suitability. They are marked "UP-specific NPK reference not yet verified" and are never recommended.

**To add one later:** put a profile into `up_npk_reference_v1.json` with `"verification": "verified"` and its source and page. Nothing else needs to change.

## Units: sensor versus reference

| | Sensor (Arduino Uno + NPK probe) | Published reference |
|---|---|---|
| What it is | Nutrient **in the soil** (probe estimate) | Fertilizer **to apply** |
| Unit | mg/kg | kg/ha |
| Evidence | Serial lines `Nitrogen: 17 mg/kg`, `Phosphorous: 24 mg/kg`, `Potassium: 49 mg/kg` (dashboard `live_logs`). The raw Modbus frame `1 3 2 0 11 …` carries the register value 0x0011 = 17. | Table headings "N-P2O5-K2O kg/ha" |
| P and K form | Elemental P and K **assumed**. The sketch is not in the project, so it could not be checked; RS485 NPK probes usually report elemental values. | P2O5 and K2O (oxides) |

**Comparison mode: converted (default since 6 Dec 2026, your choice).** The sensor and manual values stay in mg/kg. The published kg/ha doses are converted to mg/kg before comparing, so both sides are in the same unit:
- N (mg/kg) = N (kg/ha) ÷ 2.24
- P (mg/kg) = P2O5 (kg/ha) × 0.4364 ÷ 2.24
- K (mg/kg) = K2O (kg/ha) × 0.8301 ÷ 2.24

(2.24 = kg/ha per mg/kg for the top 15 cm of soil at bulk density 1.5 g/cm³; 0.4364 and 0.8301 turn the oxide forms into elemental P and K.)

| Reference (kg/ha) | Compared as (mg/kg) |
|---|---|
| Pearl rainfed 40:20:20 | 17.86 / 3.90 / 7.41 |
| Pearl irrigated 60:20:40 | 26.79 / 3.90 / 14.82 |
| Proso / barnyard 40:20:0 | 17.86 / 3.90 / no K target |
| Barnyard UP plains 40:20:20 | 17.86 / 3.90 / 7.41 |

The ±10 tolerance is in mg/kg. The units now match; the remaining difference is the quantity: the reference is a fertilizer dose (what to add), the sensor measures what is already in the soil. So a match means "the reading is close to the converted reference", not proof that the soil suits the crop.

**Direct mode** (`"comparison_mode": "direct"`, used on 5 Dec 2026) compares the published numbers as written, without conversion (40:20:20 → 40 / 20 / 20).

## Sources

- **GAP2025:** Gangaiah, B. and C. Tara Satyavathi (2025). *Good Agricultural Practices (GAP) Manual for Sustainable Millets Production in India.* ICAR-IIMR. ISBN 978-93-94673-53-3. https://www.millets.res.in/pub/2026/GAP-English.pdf
- **POP_PROSO:** ICAR-IIMR. *Recommended Package of Practices: Proso Millet.* https://www.millets.res.in/technologies/6-Recommended_Package_of_Practices-Proso_Millet.pdf
- **POP_BARNYARD:** ICAR-IIMR. *Recommended Package of Practices: Barnyard Millet.* https://www.millets.res.in/technologies/5-Recommended_Package_of_Practices-Barnyard_Millet.pdf
- **AICRP2022:** Sukanya, T.S. et al. (2022). *Good Agronomic Practices for Higher Yield in Small Millets.* ICAR-AICRP on Small Millets / ICAR-IIMR. ISBN 978-93-94673-11-3. https://www.millets.res.in/pub/2022/Good_Agronomic_Practices_2022.pdf
- **IIMR2024:** ICAR-IIMR (2024). *Latest Millet Production and Processing Technologies.* https://www.millets.res.in/farmer/2024/1Latest-Millet-Production-and-Process-Tech.pdf
- **IIMR2020:** ICAR-IIMR (2020). *Latest Millets Production and Processing Technologies.* https://www.millets.res.in/farmer/Latest_Millet_English_Full_Book_2020.pdf
- Also checked, with no UP dose found: the IIMR Package of Practices for finger millet, kodo millet and little millet (https://www.millets.res.in/technologies.php).
