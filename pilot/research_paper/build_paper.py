"""Write the paper as a Word file and a PDF.   python research_paper/build_paper.py

Result numbers are read from experiments/results/*.json and from the modules' own files, not typed in.
Needs python-docx; the PDF step needs Microsoft Word on Windows.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import docx_kit as K
from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

HERE = Path(__file__).resolve().parent
PILOT = HERE.parent
load = lambda n: json.loads((HERE / "experiments" / "results" / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
base, comb, abl, rep, tp, fert, cost, e2e = (load(n) for n in ("baselines", "combined", "ablation", "repeats", "testplaces", "fertilizer", "cost", "endtoend"))
dose = json.loads((PILOT / "module_04_fertilizer_recommendation/artifacts/dose_table.json").read_text(encoding="utf-8"))
B, C, F = base["models"], comb["models"], fert["models"]
prop, look, pearl = C["Proposed"], C["Map lookup"], C["Always pearl millet"]
pc = lambda v, d=1: f"{100 * v:.{d}f}"  # noqa: E731
pv = lambda p: "p < 0.001" if p < .001 else f"p = {p:.3f}" if p < .1 else f"p = {p:.2f}"  # noqa: E731
nice = lambda c: c.replace("_millet", "").capitalize()  # noqa: E731
span = lambda vs, d=1: f"{100 * min(vs):.{d}f}–{100 * max(vs):.{d}f}%"  # noqa: E731
T = comb["tests"]
ds, un = [m["dataset"]["accuracy"] for m in B.values()], [m["districts"]["accuracy"] for m in B.values()]
latur, lab = fert["reading_error"]["india_shc_ahmedpur_latur_mh"], fert["reading_error"]["public_soil_fertility_labeled"]
P, Q, S = prop["places"], B["QDA"]["places"], e2e["speed"]
N = lambda v: f"{v:,}"  # noqa: E731

TITLE = "A soil- and climate-aware framework for millet crop and fertilizer recommendation, validated on unseen districts of India"
refs = json.loads((HERE / "references.json").read_text(encoding="utf-8"))
refs |= {
    "gap": "B. Gangaiah, C. Tara Satyavathi, Good Agricultural Practices (GAP) Manual for Sustainable Millets Production in India, ICAR-Indian Institute of Millets Research, Hyderabad, 2025, https://millets.res.in/pub/2026/GAP-English.pdf.",
    "rajendiran": "S. Rajendiran, M.L. Dotaniya, M.V. Coumar, Paradigm shift in soil fertility ratings for sustainable crop production and environmental quality, Indian Farming 70 (3) (2020) 18–21, https://epubs.icar.org.in/index.php/IndFarm/article/view/105423.",
    "des": "Directorate of Economics and Statistics, Ministry of Agriculture and Farmers Welfare, Government of India, District-wise, season-wise crop production statistics, 1997–2015, https://www.data.gov.in/catalog/district-wise-season-wise-crop-production-statistics-0.",
    "gbif": "GBIF: The Global Biodiversity Information Facility, Occurrence records of seven millet species in India, https://www.gbif.org.",
    "power": "NASA Langley Research Center, Prediction Of Worldwide Energy Resources (POWER) Project, climatology 2001–2025, https://power.larc.nasa.gov.",
    "sklearn": "F. Pedregosa, G. Varoquaux, A. Gramfort, V. Michel, B. Thirion, O. Grisel, et al., Scikit-learn: Machine learning in Python, Journal of Machine Learning Research 12 (2011) 2825–2830.",
    "onnx": "ONNX Runtime developers, ONNX Runtime, https://onnxruntime.ai.",
}

d = K.Paper(figures=["places", "flow", "transfer", "weather", "confusion", "reading"],
            tables=["crops", "fert", "data", "counts", "settings", "doses", "main", "ablation", "fmodels", "latur"], references=refs, title=TITLE)
FIG = HERE / "figures"

# ================================================================ title block
d.doc.add_paragraph(TITLE, style="Title").alignment = AL.LEFT
d.para("Anant Tayal", "Normal", AL.LEFT, size=11.5).paragraph_format.space_after = Pt(8)

ab = d.doc.add_table(rows=2, cols=3)
for j, t in ((0, "A R T I C L E   I N F O"), (2, "A B S T R A C T")):
    q = ab.rows[0].cells[j].paragraphs[0]
    q.paragraph_format.space_before = q.paragraph_format.space_after = Pt(5)
    d.text(q, t, size=8)
    d._rule(ab.rows[0].cells[j], bottom=4)
for j in range(3):
    d._rule(ab.rows[0].cells[j], top=6)
    d._rule(ab.rows[1].cells[j], bottom=6)
left, right = ab.rows[1].cells[0], ab.rows[1].cells[2]
q = left.paragraphs[0]
q.paragraph_format.space_before = Pt(4)
d.text(q, "Keywords:", italic=True, size=7.5)
for k in ("Crop recommendation", "Fertilizer recommendation", "Millets", "Soil health card", "Spatial validation", "Machine learning", "Precision agriculture"):
    d.text(left.add_paragraph(), k, size=7.5)
q = right.paragraphs[0]
q.alignment, q.paragraph_format.space_before, q.paragraph_format.space_after = AL.JUSTIFY, Pt(4), Pt(7)
d.text(q, "Millets suit the dry and uncertain conditions in which many Indian farmers work, but a farmer still has to choose the right millet for the place and the right fertilizer "
       "for the soil. Machine learning tools for these choices usually report their accuracy on held-out rows of the table they were trained on. This paper presents a two-stage framework for seven millets "
       f"and tests it at places outside that table. The crop stage learns from a public data set of 2,100 rows and from 1,278 real locations, built from official crop statistics and GBIF records and "
       "joined to NASA POWER season weather and SoilGrids pH. The fertilizer stage turns a soil test into the need of the chosen crop, matches that need to one of seven products, and returns a dose with "
       f"timing and cost. Eight standard classifiers trained on the public data set alone reached {span(ds)} accuracy in cross-validation, yet named the main millet group correctly in only {span(un)} of "
       f"{base['gov_districts']} districts, about the same as always answering pearl millet ({pc(pearl['districts']['accuracy'])}%). The proposed model reached {pc(prop['dataset']['accuracy'])}% on the data set, "
       f"{pc(rep['Proposed']['mean'])}% in unseen districts and {pc(prop['states']['accuracy'])}% in unseen states. The fertilizer model was trained on synthetic data labelled by a fixed rule, and agreed with that rule for "
       f"{pc(F['GradeMatch (proposed)']['random_needs'])}% of 20,000 random needs. When {N(latur['samples'])} real soil tests were read directly as the crop's need, the recommended product changed in {pc(latur['changed'], 0)}% of cases, averaged over eight crops. "
       "Both models run offline and answer in well under a millisecond on a laptop processor. The framework has not yet been tested in field trials.", size=8)
d._grid(ab, [50, 7, K.WIDE - 57])

# ================================================================ body
d.columns(2)
d.heading("1. Introduction").paragraph_format.space_before = Pt(4)
d.para("Millets are hardy cereals of dry and semi-arid regions. Replacing part of India's monsoon rice with coarse cereals such as millets and sorghum could raise the supply of iron and protein, "
       "cut greenhouse gas emissions and lower the demand for irrigation water, with calorie production unchanged [@davis]. A meta-analysis put the mean glycaemic index of millets about 36% below that of "
       "milled rice and refined wheat [@anitha]. Pearl millet alone is an important source of food and nutrition in the arid and semi-arid tropics [@jukanti].")
d.para("A farmer who wants to grow a millet faces two questions: which millet suits this place, and how much of which fertilizer does it need on this soil? The answers vary widely. In the national manual "
       "the recommended N–P~2~O~5~–K~2~O dose runs from 20-10-0 kg/ha for little millet in Bihar and Odisha to 120-60-40 kg/ha for irrigated pearl millet in Haryana [@gap]. India's Soil Health Cards give "
       "farmers measured values of soil N, P and K, but in a national survey only 66% of farmers understood the recommendations on the card and only 48% followed the recommended rate [@reddy].")
d.para("Machine learning is widely used for questions of this kind [@liakos,klompenburg]. Several crop recommendation models report accuracy or precision of 97% or more on their own data "
       "[@kulkarni,dey,musanase,senapaty]. Such a score shows how well a model reproduces its table. It does not show whether the answer holds for a field in a district the table never covered. "
       "In ecology, random cross-validation has hidden an almost complete loss of predictive power when the data have spatial structure [@ploton,roberts], and leakage between training and test data has been "
       "found in 17 scientific fields [@kapoor].")
d.para("A second problem is the meaning of the letters N, P and K. They can stand for what the soil holds, what the crop needs, or what a fertilizer contains. The public crop table used in this work does not say "
       "which is meant. A model trained on crop needs will still return a confident answer when it is given a soil test, although a high soil value means a low need.")
d.para("This paper presents a framework that covers both questions for seven millets: barnyard, finger, foxtail, kodo, little, pearl and proso millet. Its main contributions are:")
d.bullets([
    "A crop recommender trained jointly on a public data set and on 1,278 real locations in India, each with season weather and soil pH.",
    "An evaluation at three distances from the training data (held-out rows, unseen districts, unseen states) and at 100 held-out places, against two baselines that use no soil or weather data at all.",
    "A fertilizer stage that first turns a soil test into the crop's need, then matches the need to a product through the proportion of its nutrients, and returns a dose, its timing and its cost.",
    "A measurement, on real Soil Health Card samples, of how often the recommended product changes when a soil test is mistaken for a crop need.",
    f"An offline implementation of both models, with files of {S['crop']['size_kb'] * 1.024 / 1000:.1f} MB and {S['fertilizer']['size_kb']:.0f} kB."])

d.heading("2. Related works")
d.heading("2.1. Crop recommendation and crop suitability", 2)
d.para("Many studies treat crop choice as a classification problem on soil and weather values. Pudumalar et al. [@pudumalar] and Kulkarni et al. [@kulkarni] combined several base learners by majority voting. "
       "Suruliandi et al. [@suruliandi] compared feature selection methods, and Thilakarathne et al. [@thilakarathne] compared five classifiers for a cloud platform. Dey et al. [@dey] trained five models on "
       "a Kaggle data set with N, P, K, pH and three climate variables, the same kind of input as in this work. Shams et al. [@shams] added explanations to the recommendation. Others connect the model to "
       "soil sensors [@senapaty,islam]. The work of Musanase et al. [@musanase] is closest to ours in scope: it joins a neural network for crop choice with rule-based fertilizer tables, for crops in Rwanda. {t:crops} summarizes these studies.")
d.para("A separate line of work maps where a crop can grow. MaxEnt models have been fitted to records of finger millet in Nepal [@luitel] and of foxtail millet worldwide [@yang]. These studies use real locations, as we do, "
       "but each covers one species and does not rank crops for a farmer. For millets, smart farming research has so far looked at disease detection as well: Kundu et al. [@kundu] and Mishra et al. [@mishra] combined sensors "
       "with deep learning to detect rust and blast in pearl millet.")
d.table("crops", "Related works on crop recommendation. Results are those reported by the authors on their own data.", ["Authors", "Objective", "Methodology", "Reported result"], [
    ["Pudumalar et al. [@pudumalar]", "Crop choice from soil properties of a site", "Majority vote of random tree, CHAID, k-NN and naive Bayes", "High accuracy reported for the ensemble"],
    ["Kulkarni et al. [@kulkarni]", "Crop type (kharif or rabi) from soil, rainfall and temperature", "Majority vote of random forest, naive Bayes and linear SVM", "Average accuracy 99.91%"],
    ["Suruliandi et al. [@suruliandi]", "Crop prediction from soil and environment", "Wrapper feature selection with several classifiers", "Recursive feature elimination with adaptive bagging was best"],
    ["Thilakarathne et al. [@thilakarathne]", "Cloud platform for crop recommendation", "k-NN, decision tree, random forest, XGBoost and SVM compared", "Best model built into a free, open platform"],
    ["Dey et al. [@dey]", "Agricultural and horticultural crops in India from N, P, K, pH and climate", "Five models on a Kaggle data set", "XGBoost best: precision 99.09% (agricultural) and 99.3% (horticultural)"],
    ["Shams et al. [@shams]", "Crop recommendation with explanations", "XAI-CROP compared with five models", "R^2^ = 0.94, mean squared error 0.94"],
    ["Musanase et al. [@musanase]", "Crop and fertilizer recommendation for Rwanda", "Neural network for the crop, rule-based tables for the fertilizer", "Accuracy 97% (crop)"],
    ["Senapaty et al. [@senapaty]", "Soil nutrient sensing and crop recommendation", "Multi-class SVM with fruit fly optimization, IoT device", "Accuracy 97.3%"],
    ["Islam et al. [@islam]", "Nutrient monitoring, crop list and fertilizer amounts", "Soil, humidity and NPK sensors with machine learning", "Compared with traditional methods in field experiments"],
], [30, 46, 54, 49], where="top")

d.heading("2.2. Fertilizer recommendation", 2)
d.para("Agronomy has its own methods for this question. Soil test crop response studies fit equations that give the dose for a target yield, for example for pearl millet in Rajasthan [@gulati] and finger millet in northern India "
       "[@ayushi]. Nutrient management of finger millet has been reviewed by Maitra [@maitra]. Site-specific nutrient management, first developed for rice in Asia [@dobermann], raised yield by 12% and profit by 15% with 10% "
       "less fertilizer nitrogen than farmers' practice in a meta-analysis of 61 papers on maize, rice and wheat [@chivenge21]. Machine learning has been added to such work for maize, wheat and other cereals "
       "[@qin,timsina,liben]. {t:fert} lists the studies.")
d.heading("2.3. Validation and research gap", 2)
d.para("Ploton et al. [@ploton] showed what is at stake in validation. On forest biomass, random cross-validation suggested that their model explained more than half of the variation, while spatial validation revealed almost no "
       "predictive power. Roberts et al. [@roberts] and Meyer et al. [@meyer] therefore recommend leaving out whole blocks or locations. Three points remain open for millets. First, the scores in {t:crops} describe each "
       "study's own data, and we are not aware of a recommender for the seven millets that has been scored in districts left out of training. Second, such a model should be compared with simple answers, such as the most "
       "common millet or the millet of the nearest districts. Third, crop models and fertilizer models are often described apart, although the need for nutrients depends on the crop that was chosen.")

d.table("fert", "Related works on fertilizer recommendation.", ["Authors", "Crop and region", "Approach"], [
    ["Dobermann et al. [@dobermann]", "Rice, Asia", "Site-specific nutrient management"],
    ["Gulati et al. [@gulati]", "Pearl millet, Rajasthan", "Targeted yield equations from soil tests, with farmyard manure"],
    ["Ayushi et al. [@ayushi]", "Finger millet, northern India", "Soil test-based integrated nutrient supply for a target yield"],
    ["Qin et al. [@qin]", "Maize, US Corn Belt", "Four learning models for the economic N rate; whole locations left out in testing"],
    ["Ahmed et al. [@ahmed]", "Several crops", "Improved genetic algorithm on sensor time series"],
    ["Timsina et al. [@timsina]", "Cereals", "Nutrient Expert with machine learning"],
    ["Liben et al. [@liben]", "Wheat", "Site-specific doses from machine learning"],
    ["Chivenge et al. [@chivenge21,chivenge22]", "Maize, rice, wheat", "Meta-analysis and review of site-specific management"],
], [28, 25, 38])

d.heading("3. Materials and methods")
d.heading("3.1. Data used in the study", 2)
d.para("{t:data} lists the data. The public crop data set has 2,400 rows for eight crops. We dropped the 300 rows of sorghum and kept 2,100 rows with seven inputs: N, P, K, soil pH, temperature, humidity and rainfall. "
       "Every crop has exactly 300 rows, and we could not trace the original source. We therefore treat this data set as a benchmark, not as a set of field records. Its N, P and K values lie in the range of "
       "recommended fertilizer doses (11–76, 8–48 and 5–42 kg/ha), not of soil contents.")
d.table("data", "Data used in the study.", ["Data", "Source", "Records", "Content", "Used for"], [
    ["Public crop data set", "Public table, origin not recorded", "2,100 rows, 300 per millet", "N, P, K, pH, temperature, humidity, rainfall, crop", "Training, cross-validation"],
    ["District crop statistics, 1997–2015", "Government of India [@des]", f"345 rows, {base['gov_districts']} districts, {base['states']} states", "Millets with at least 10% of the district's millet area", "Training; unseen district and state tests"],
    ["Occurrence records", "GBIF [@gbif]", "933 records", "One record per millet and 0.1° square", "Training"],
    ["Held-out places", "GBIF [@gbif]", "100 places, 14 or 15 per millet", "Recorded millet, and millets grown in the district", "Test only"],
    ["Season weather and soil pH", "NASA POWER [@power], SoilGrids 2.0 [@poggio]", "All places above", "June–September temperature, humidity and rainfall; pH at 0–5 cm", "Inputs of the crop stage"],
    ["Fertilizer data set", "Synthetic, generated by our script", f"{N(fert['rows'])} rows, {N(fert['points'])} different N-P-K values", "Need of eight crops, one of seven products", "Training, cross-validation"],
    ["Public fertilizer table", "Public table", f"{fert['public_rows']} rows", "Same inputs, other crops", "Test only"],
    ["Soil Health Card samples", "Ahmedpur block, Latur district, Maharashtra", f"{N(e2e['samples'])} different samples", "Soil N, P, K (kg/ha) and pH", "Test only"],
], [32, 39, 36, 48, 30], where="top")
d.para("The real locations come from two sources. In the official crop statistics [@des], a district enters if it grows at least 500 ha of millets a year, and a millet enters if it covers at least 10% of the district's millet area. "
       "Where the statistics only say “small millets”, we infer the species from the list of small millets that the national manual gives for the state [@gap] and from the nearest GBIF records. The second source is GBIF [@gbif], thinned to one "
       "record per millet and 0.1° square. Each location received the June–September climatology of NASA POWER for 2001–2025 [@power] and the topsoil pH of SoilGrids 2.0 [@poggio]. "
       "June to September is the kharif season, in which most of these millets are sown.")
d.para("A further 100 GBIF places were set aside for testing. All training rows in a district or weather cell that contains one of these places were removed. {f:places} shows the locations and {t:counts} the number of rows per millet. "
       "Pearl millet dominates the real records, while proso and barnyard millet have only 7 and 23.")
d.figure("places", str(FIG / "fig1_places.png"), "Training locations and held-out test places. Boundaries are not drawn.")
W = base["weather"]
rows = [[nice(k), str(W[k]["n_dataset"]), str(W[k]["n_government"]), str(W[k]["n_gbif"]), str(prop["top3_by_crop"][k][1])] for k in comb["labels"]]
rows.append(["Total", N(sum(int(r[1]) for r in rows)), *(N(sum(int(r[j]) for r in rows)) for j in (2, 3, 4))])
d.table("counts", "Rows per millet and source.", ["Millet", "Public data set", "District statistics", "GBIF records", "Test places"], rows, [22, 18, 20, 16, 15], center=(1, 2, 3, 4), rules=(7,))
d.para(f"The fertilizer data set is synthetic. We generated its {N(fert['rows'])} rows with a script, 2,000 for each of seven products: urea, DAP, 10-26-26, 14-35-14, 17-17-17, 20-20 and 28-28. They cover eight crops, the seven millets and sorghum. For each row the script "
       "varied a recommended dose, halved in scale, by up to 25%, raised N for very dry or wet soil, and subtracted a random soil supply that depends on the soil type. The label is the product whose grade is closest in proportion to this need, and the total of N and P "
       "separates 28-28 from 20-20. Rows close to a boundary between products were discarded. The labels therefore come from a rule and not from the field. "
       f"There are only {N(fert['points'])} different N-P-K values, and in a random 80:20 split of all rows {pc(fert['test_rows_with_a_point_seen_in_training'])}% of the test rows repeat a value from the training part. We therefore keep one row per value.")

d.heading("3.2. Proposed framework", 2)
d.para("{f:flow} shows the two stages. The crop stage ranks the seven millets for a place. The farmer chooses one of the first three, and this choice sets the recommended dose from which the fertilizer stage starts. The two stages "
       "use N, P and K differently, so each interface asks what the numbers mean: a dose, a Soil Health Card value in kg/ha, or a sensor value in mg/kg.")
d.heading("3.2.1. Crop stage", 3)
d.para("Let *z* be the pH, temperature, humidity and rainfall of a place and *d* the fertilizer dose (N, P, K), if one is given. The place model learns from the three training sources together. Row *i* of source *s* with millet *c* gets the weight")
d.equation(K.sub(K.mr("w"), K.mr("i")) + K.mr("=") + K.sub(K.mr("α"), K.mr("s")) + K.frac(K.sub(K.mr("b"), K.mr("i")) + K.subsup(K.mr("n"), K.mr("s,c(i)"), K.mr("−") + K.sub(K.mr("β"), K.mr("s"))),
           K.total(K.mr("j∈s"), K.sub(K.mr("b"), K.mr("j")) + K.subsup(K.mr("n"), K.mr("s,c(j)"), K.mr("−") + K.sub(K.mr("β"), K.mr("s"))))))
d.para("where *b* is the millet's share of the district's millet area (1 for the other sources), *n* is the number of rows of that millet in the source, *α* is the share of the source in the total weight and *β* sets how far the "
       "millets are evened out. An extremely randomized trees model [@geurts] and a logistic regression on squares and products of the inputs are trained with these weights and blended:")
d.equation(K.sub(K.mr("P"), K.mt("place")) + K.paren(K.mr("c|z")) + K.mr("=0.7 ") + K.sub(K.mr("P"), K.mt("ET")) + K.paren(K.mr("c|z")) + K.mr("+0.3 ") + K.sub(K.mr("P"), K.mt("LR")) + K.paren(K.mr("c|z")))
d.figure("flow", str(FIG / "fig2_workflow.png"), "Proposed framework. The crop stage (blue) ranks the millets for a place; the fertilizer stage (orange) turns a soil test into a product and a dose for the chosen millet.", where="top")
d.para("The trees follow sharp changes, and the regression keeps the answer from jumping between neighbouring places. Three agronomic rules then adjust the result:")
d.equation(K.mr("P") + K.paren(K.mr("c|z,d")) + K.mr("∝") + K.sub(K.mr("P"), K.mt("place")) + K.paren(K.mr("c|z")) + K.mr("⋅") + K.root(K.sub(K.mr("v"), K.mr("c"))) + K.mr("⋅") + K.sub(K.mr("r"), K.mr("c")) + K.mr("⋅") + K.sub(K.mr("h"), K.mr("c")))
d.para("The vote *v~c~* compares the dose with the doses of each millet in the data set, by one Gaussian per millet, and is kept between 0.02 and 1. It is at least 0.5 when N and P match a dose that the national manual gives for that millet [@gap]. "
       "The vote is skipped when no dose is given or when a value exceeds 120-80-50 kg/ha, the largest N, P~2~O~5~ and K~2~O values in the manual, because such numbers are soil readings. The factor *r~c~* is 0.3 for a millet whose published range the inputs do not fit, "
       "provided they fit the range of some other millet, and 1 otherwise. The factor *h~c~* lowers pearl millet in very wet seasons:")
d.equation(K.sub(K.mr("h"), K.mt("pearl")) + K.mr("=") + K.mt("exp") + K.paren(K.mr("−") + K.mt("min") + K.paren(K.mr("3,") + K.mt("max") + K.paren(K.mr("0,") + K.frac(K.mr("R−800"), K.mr("500")))), "[", "]"))
d.para("where *R* is the June–September rainfall in mm; *h~c~* is 1 for the other millets. Impossible inputs are refused, and a value outside the range of 99% of the training rows gives a warning with the answer. {t:settings} lists the settings.")
d.table("settings", "Settings of the two models.", ["Setting", "Value"], [
    ["Source weights *α* (data set, statistics, GBIF)", "0.5, 0.4, 0.1"], ["Evening out *β* (same order)", "1, 0.5, 0.5"],
    ["Extra trees", "100 trees, at least 5 rows per leaf, 3 inputs per split"], ["Logistic regression", "Degree 2 terms, *C* = 1"], ["Dose vote", "Quadratic discriminant analysis, shrinkage 0.05"],
    ["GradeMatch width *ω*", "0.002"], ["GradeMatch classifier", "Logistic regression, *C* = 1000"], ["Random seed", "42"]], [44, 47])
d.para("The settings were chosen on training data, using three scores at once: unseen districts, held-out rows of the data set, and 34 cases taken from published guidance. The score for unseen districts is therefore slightly optimistic. "
       "The 100 test places were not used to choose settings, but an earlier version of the model had also been scored on them.")
d.heading("3.2.2. Fertilizer stage", 3)
d.para("The stage starts from the recommended dose of the chosen crop ({t:doses}). Soil N, P and K are rated low, medium or high with limits of 280 and 560 kg/ha for N, 10 and 25 kg/ha for P, and 140 and 336 kg/ha for K, "
       "as printed on Soil Health Cards in Maharashtra. Sensor values in mg/kg are first multiplied by 2.24. The need for nutrient *n* is")
d.equation(K.sub(K.mr("D"), K.mr("n")) + K.mr("=") + K.sub(K.mr("f"), K.mr("n")) + K.mr("⋅") + K.sub(K.mt("RDF"), K.mr("n")) + K.mr(",    ") + K.sub(K.mr("f"), K.mr("n")) + K.mr("=1.25, 1.00 ") + K.mt("or") + K.mr(" 0.75"))
d.para("for a low, medium or high soil value, following the adjustment of 25% described by Rajendiran et al. [@rajendiran]. Millets without potash in the usual dose receive a fixed amount only where the soil is low in K. Half of the nitrogen and all "
       "phosphorus and potash are needed at sowing.")
need, low = dose["crop_need_kg_per_ha"], dose["k2o_when_soil_is_low"]
d.table("doses", "Recommended rainfed dose used as the starting point (kg/ha).", ["Crop", "N", "P~2~O~5~", "K~2~O", "K~2~O if soil K is low"],
        [[k, str(v["N"]), str(v["P2O5"]), str(v["K2O"]), f"{v['K2O'] * 1.25:g}" if v["K2O"] else str(low[k])] for k, v in need.items()], [27, 12, 14, 14, 24], center=(1, 2, 3, 4),
        note="Typical values compiled from the national manual [@gap] and related guidance; state recommendations differ. Sorghum is included because it is in the fertilizer data set.")
d.para("The product is chosen by GradeMatch. Let *q* be the need at sowing and *g~j~* the N–P~2~O~5~–K~2~O grade of product *j*. The features are")
cosj = lambda j: K.mt("cos") + K.sub(K.mr("θ"), K.mr(j))  # noqa: E731
d.equation(K.sub(K.mr("m"), K.mr("j")) + K.mr("=") + K.mt("exp") + K.paren(K.frac(cosj("j") + K.mr("−") + K.lim("max", K.mr("k")) + K.mr(" ") + cosj("k"), K.mr("ω"))) + K.mr(",   ") + cosj("j") + K.mr("=")
           + K.frac(K.mr("q⋅") + K.sub(K.mr("g"), K.mr("j")), K.paren(K.mr("q"), "|", "|") + K.paren(K.sub(K.mr("g"), K.mr("j")), "|", "|")))
d.para("so the product whose nutrients are closest in proportion to the need gets 1 and the others fall towards 0. The grades 20-20 and 28-28 have the same proportion, and one more feature, the total amount, separates them. A logistic regression on these "
       "features gives the product. The product rate then follows from the nutrient *p* by which the product is dosed:")
d.equation(K.mr("Q=") + K.frac(K.sub(K.mr("D"), K.mr("p")), K.sub(K.mr("g"), K.mr("p")) + K.mr("/100")))
d.para("with *p* = N for urea and *p* = P~2~O~5~ for all other products. If the product covers less than 90% of the N or K~2~O need, urea or muriate of potash (MOP) is added. Urea is split between sowing and 25–30 days later (35–40 days for kodo millet). "
       "The output gives kilograms for the farmer's field, the dates and an approximate cost.")

d.heading("3.3. Evaluation", 2)
d.para("With *TP~c~*, *FP~c~* and *FN~c~* the true positives, false positives and false negatives of class *c*, *n* the number of rows and *K* the number of classes, we report accuracy and macro-averaged precision, recall and F1:")
tpc, fpc, fnc = (K.sub(K.mr(x), K.mr("c")) for x in ("TP", "FP", "FN"))
d.equation(K.mt("Accuracy") + K.mr("=") + K.frac(K.mr("1"), K.mr("n")) + K.total(K.mr("c"), tpc))
d.equation(K.mt("Precision") + K.mr("=") + K.frac(K.mr("1"), K.mr("K")) + K.total(K.mr("c"), K.frac(tpc, tpc + K.mr("+") + fpc)) + K.mr(",   ") + K.mt("Recall") + K.mr("=") + K.frac(K.mr("1"), K.mr("K")) + K.total(K.mr("c"), K.frac(tpc, tpc + K.mr("+") + fnc)))
d.equation(K.mt("F1") + K.mr("=") + K.frac(K.mr("1"), K.mr("K")) + K.total(K.mr("c"), K.frac(K.mr("2") + tpc, K.mr("2") + tpc + K.mr("+") + fpc + K.mr("+") + fnc)))
d.para("The crop models are tested in four ways. (i) Five-fold stratified cross-validation on the data set. (ii) Unseen districts: the districts are divided into five folds, and a model never sees the districts it is scored on. Because "
       "one division alone can move the score, we repeat this for ten divisions. (iii) Unseen states: all rows of one state are left out at a time. (iv) The 100 held-out places.")
d.para("In tests (ii) and (iii) the model has to name the main millet group of the district: pearl, finger or small millets. The statistics often do not separate the small millets further. No fertilizer dose is given in these two tests. "
       "Two baselines need no soil or weather data: always answering pearl millet, and a map lookup that returns the most common group among the five nearest training districts. Intervals are 95% Wilson intervals [@wilson], and paired results are compared with the exact McNemar test [@mcnemar].")
d.para("The fertilizer models are scored by five-fold cross-validation on the different N-P-K values, on the public table, on the 216 needs that a soil test can produce (eight crops with low, medium or high N, P and K), and on 20,000 random needs up to 150-100-100 kg/ha. "
       "The last two are compared with the closest-proportion rule, computed without a model. Experiments used scikit-learn [@sklearn] on a laptop with an Intel Core i5-12450H processor, and the final models run in ONNX Runtime [@onnx].")

# ================================================================ results
d.heading("4. Results and discussion")
d.heading("4.1. Scores on the data set do not carry over to real districts", 2)
d.para(f"{{t:main}} and {{f:transfer}} compare the models. The eight classifiers trained on the public data set alone look alike and look good: {span(ds)} accuracy in cross-validation. In the {base['gov_districts']} districts of the official statistics they "
       f"named the main millet group in only {span(un)} of cases. Always answering pearl millet gives {pc(pearl['districts']['accuracy'])}%. None of the eight named finger millet in any of the 48 districts where it is the main millet. "
       "The choice of classifier made almost no difference, which points to the data.")
d.figure("transfer", str(FIG / "fig4_transfer.png"), "Accuracy on the data set, in unseen districts and in unseen states. Models below the line were trained on the public data set only, so their district and state scores are the same. "
         "† Trained on the same data as the proposed model.")
p_ = lambda m, k: m["places"].get(k)  # noqa: E731
order = sorted(B, key=lambda n: -B[n]["dataset"]["accuracy"])
rows = [[n, *(pc(B[n]["dataset"][k]) for k in ("accuracy", "precision", "recall", "f1")), pc(B[n]["districts"]["accuracy"]), pc(B[n]["districts"]["accuracy"]), str(p_(B[n], "grown")), str(p_(B[n], "top3"))] for n in order]
for n, label in (("Logistic regression, same data", "Logistic regression†"), ("Random forest, same data", "Random forest†"), ("Proposed", "Proposed model")):
    rows.append([label, *(pc(C[n]["dataset"][k]) for k in ("accuracy", "precision", "recall", "f1")), f"{pc(rep[n]['mean'])} ± {pc(rep[n]['sd'])}", pc(C[n]["states"]["accuracy"]), str(p_(C[n], "grown")), str(p_(C[n], "top3"))])
rows.append(["Map lookup", "–", "–", "–", "–", f"{pc(rep['Map lookup']['mean'])} ± {pc(rep['Map lookup']['sd'])}", pc(look["states"]["accuracy"]), "–", "–"])
rows.append(["Always pearl millet", "–", "–", "–", "–", pc(pearl["districts"]["accuracy"]), pc(pearl["states"]["accuracy"]), str(pearl["places"]["grown"]), "–"])
d.table("main", "Results of the crop models. Accuracy, precision, recall and F1 are from five-fold cross-validation on the public data set (%).",
        ["Model", "Accuracy", "Precision", "Recall", "F1", "Unseen districts (%)", "Unseen states (%)", "First millet grown in the district (of 100 places)", "Recorded millet in the top 3 (of 100 places)"],
        rows, [37, 15, 15, 14, 13, 22, 18, 26, 24], where="top", center=tuple(range(1, 9)), rules=(8, 11), bold_rows=(10,),
        note="† Trained on the same data and weights as the proposed model, with pH and weather as inputs. Unseen districts: mean ± standard deviation over ten divisions into folds; models trained on the data set alone do not depend on the division. "
             f"The best fixed choice of three millets would contain the recorded millet at {comb['best_constant_top3'][1]} of the 100 places.")
w = lambda k, s, v, dd=0: f"{W[k][s][v]:.{dd}f}"  # noqa: E731
d.para(f"{{f:weather}} shows a likely reason. The mean humidity given for pearl millet is {w('pearl_millet', 'dataset', 'Humidity')}% in the data set but {w('pearl_millet', 'places', 'Humidity')}% at the real places where it is grown. For foxtail millet the seasonal "
       f"rainfall is {w('foxtail_millet', 'dataset', 'Rainfall')} mm against {w('foxtail_millet', 'places', 'Rainfall')} mm. A model that has learned the values of the data set places many real districts in the climate of another millet. "
       "This finding is in line with the results of spatial validation in ecology [@ploton,roberts].")
d.figure("weather", str(FIG / "fig3_weather.png"), "Mean June–September humidity and rainfall per millet in the public data set and at the real training places.")

d.heading("4.2. Performance of the proposed model", 2)
d.para(f"The proposed model reached {pc(prop['dataset']['accuracy'])} ± {pc(prop['dataset']['accuracy_sd'])}% on the data set, about three points below the best classifier trained on that data set alone. In return it named the main group in {pc(rep['Proposed']['mean'])} ± {pc(rep['Proposed']['sd'])}% of unseen districts, "
       f"against {pc(B['QDA']['districts']['accuracy'])}% for quadratic discriminant analysis (QDA), the best model on the data set ({pv(T['district_vs_qda']['p'])} on one division). In unseen states it reached {pc(prop['states']['accuracy'])}% "
       f"(95% interval {pc(prop['states']['ci95'][0])}–{pc(prop['states']['ci95'][1])}%).")
r = prop["states"]["recall"]
d.para(f"Two comparisons put these figures in perspective. First, the map lookup reached {pc(rep['Map lookup']['mean'])}% in unseen districts, the same as the model ({pv(T['district_vs_map']['p'])}). Neighbouring districts share climate and farming habits, so "
       f"knowing them is enough. The model has an advantage only where no neighbour is known: in unseen states the lookup fell to {pc(look['states']['accuracy'])}% ({pv(T['state_vs_map']['p'])}). Second, a random forest trained on the same data came close to the "
       f"proposed model in unseen districts ({pc(rep['Random forest, same data']['mean'])}%) and unseen states ({pc(C['Random forest, same data']['states']['accuracy'])}%), but reached only {pc(C['Random forest, same data']['dataset']['accuracy'])}% on the data set. "
       "Most of the gain at real places therefore comes from the real locations, and not from the architecture.")
d.para(f"The model is not equally good for all groups. In unseen states it found {pc(r['pearl'], 0)}% of the pearl millet districts and {pc(r['small'], 0)}% of the small millet districts, but only {pc(r['finger'], 0)}% of the finger millet districts.")
W100 = comb["wilson_places"]
d.para(f"At the 100 held-out places, the first millet is one that is grown in the district in {P['grown']} cases ({pc(W100['grown'][0], 0)}–{pc(W100['grown'][1], 0)}%), against {Q['grown']} for QDA ({pv(T['places_grown_vs_qda']['p'])}) and {pearl['places']['grown']} for always "
       f"pearl millet ({pv(T['places_grown_vs_pearl']['p'])}). “Grown” means that the statistics or GBIF name the millet for the district, or that the statistics record small millets there and the manual lists the millet for the state. If only records that name the species count, "
       f"the model gets {P['named']} and always pearl millet {pearl['places']['named']}. The millet recorded at the exact place is ranked first in {P['first']} cases and is among the first three in {P['top3']}. Several millets grow in most districts, so the framework shows three "
       "millets instead of one.")
d.figure("confusion", str(FIG / "fig5_confusion.png"), "Proposed crop model by millet: (a) confusion matrix for a 20% holdout of the public data set, accuracy "
         f"{pc(comb['holdout_accuracy'])}%; (b) share of held-out places at which the recorded millet is among the first three.", where="bottom")
t3 = prop["top3_by_crop"]
d.para(f"{{f:confusion}} shows the results per millet. On the data set, foxtail millet is the hardest class and is confused mostly with proso millet. At real places the order is different. Pearl, finger and kodo millet are found well, but barnyard millet is among the first three at only {t3['barnyard_millet'][0]} of "
       f"{t3['barnyard_millet'][1]} places and proso millet at {t3['proso_millet'][0]} of {t3['proso_millet'][1]}, below the chance level of 43%. These are the two millets with the fewest real training records ({{t:counts}}).")

d.heading("4.3. Contribution of each part", 2)
V = abl["variants"]
full = V["Full model"]
d.para(f"{{t:ablation}} removes one part at a time. The official statistics matter most in unseen districts: without them the score falls from {pc(full['districts']['accuracy'])}% to {pc(V['No official statistics']['districts']['accuracy'])}%. The dose vote matters for the data set "
       f"({pc(full['dataset']['accuracy'])}% against {pc(V['No N-P-K vote']['dataset']['accuracy'])}%) but not at real places. With no dose at all, the model names a millet grown in the district at {tp['without_dose']['grown']} of the 100 places and has the recorded millet in the top three at "
       f"{tp['without_dose']['top3']}. The published-range rule raises agreement with published guidance from {V['No published-range rule']['published']} to {full['published']} of {abl['published_cases']} cases. This is by design, since those cases are judged by the same ranges, and it does not improve the result at real places. "
       "The smooth model and the wet-season rule change the scores by less than two points.")
rows = [[n.replace("published-range", "range"), pc(v["dataset"]["accuracy"]), pc(v["districts"]["accuracy"]), pc(v["states"]["accuracy"]), str(v["places"]["grown"]), str(v["places"]["top3"]), str(v["published"])] for n, v in V.items()]
d.table("ablation", "Effect of removing one part of the crop model.", ["Variant", "Data set (%)", "Unseen districts (%)", "Unseen states (%)", "Grown (of 100)", "Top 3 (of 100)", f"Cases (of {abl['published_cases']})"], rows, [28, 10, 13, 13, 12, 10, 11],
        center=tuple(range(1, 7)), rules=(1,), note="One division into folds; the dose vote cannot act in the district and state tests, where no dose is given. “Cases” counts answers that fit the published range.")

d.heading("4.4. Fertilizer stage", 2)
G, RF = F["GradeMatch (proposed)"], F["Random forest"]
others = [m["random_needs"] for n, m in F.items() if n not in ("GradeMatch (proposed)", "SVM (RBF)")]
d.para(f"In cross-validation most fertilizer models look perfect ({{t:fmodels}}). The difference appears on needs that lie away from the points of the data set. A random forest scored {pc(RF['accuracy'])}% in cross-validation but agreed with the closest-proportion rule for only "
       f"{pc(RF['random_needs'])}% of the random needs. GradeMatch, which sees the proportions directly, agreed in {pc(G['random_needs'])}%, and in all {fert['soil_needs']} needs that a soil test can produce. On the public table it was right in {G['public']} of {fert['public_rows']} rows; the two misses are labels that do not follow the rule.")
d.para("These scores need a careful reading. The labels were made by a proportion rule, rows near a boundary were left out, and GradeMatch uses the same proportions, so a high score is expected by design. The synthetic data also share the columns and value range of the public table, "
       "so the two are not fully independent. The scores do not show that the rule gives the best yield, because no field trial stands behind the labels.")
rows = [[n, pc(m["accuracy"]), pc(m["f1"]), str(m["public"]), pc(m["soil_needs"]), pc(m["random_needs"])] for n, m in F.items()]
d.table("fmodels", "Results of the fertilizer models.", ["Model", "Accuracy (%)", "F1 (%)", f"Public table (of {fert['public_rows']})", "Soil-test needs (%)", "Random needs (%)"], rows, [29, 13, 10, 14, 13, 13], center=(1, 2, 3, 4, 5), bold_rows=(6,),
        note=f"Accuracy and F1: five-fold cross-validation on {N(fert['points'])} different N-P-K values. The last two columns give agreement with the closest-proportion rule.")
rw = latur["raw_products"]
cv = latur["converted_products"]["Pearl Millet"]
d.para(f"The input matters more than the classifier. We gave the model {N(latur['samples'])} different Soil Health Card samples twice: once with the soil values read directly as the need, and once after conversion. Averaged over the eight crops, the product differed in {pc(latur['changed'], 0)}% of cases, and in "
       f"{pc(lab['changed'], 0)}% for a second set of {lab['samples']} laboratory samples. {{f:reading}} shows the result for pearl millet. Read directly, the soil values lead to urea or 17-17-17 in {pc(rw['Urea'] + rw['17-17-17'], 0)}% of cases, because the soil values for N and K are much larger than those for P. "
       f"In fact {pc(latur['levels']['P']['Low'], 0)}% of these soils are low in phosphorus, and after conversion {pc(cv['28-28'] + cv['DAP'], 0)}% receive 28-28 or DAP. An interface that does not ask what N, P and K mean can turn the advice around without any visible error.")
d.figure("reading", str(FIG / "fig6_reading.png"), f"Product recommended for pearl millet on {N(latur['samples'])} Soil Health Card samples from Latur district, with the soil test read directly as the crop's need and after conversion.")

d.heading("4.5. The two stages together on real soils", 2)
L, need_, usual = e2e["levels"], e2e["need"], e2e["usual"]
d.para(f"To test the whole chain, we ran {N(e2e['samples'])} Soil Health Card samples from the Ahmedpur block of Latur district through both stages, each with its own pH and with the season weather of the district ({e2e['place']['Temperature']:.1f} °C, {e2e['place']['Humidity']:.0f}% humidity, {e2e['place']['Rainfall']:.0f} mm). "
       f"Latur was removed from the training data first. The model ranked pearl millet first for {pc(e2e['crop']['Pearl Millet'])}% of the samples. In the official statistics pearl millet covers {pc(e2e['recorded'][0][1], 0)}% of the district's millet area.")
d.para(f"The soil test changed the dose for {pc(1 - e2e['need_same_as_usual'], 0)}% of the samples compared with the standard dose. Phosphorus is low in {pc(L['P']['Low'], 0)}% of them, so the mean P~2~O~5~ need rose from {usual['P2O5']:.0f} to {need_['P2O5']:.1f} kg/ha, while the mean N need changed little ({usual['N']:.0f} to {need_['N']:.1f} kg/ha). "
       f"{{t:latur}} lists the most common cases. Every sample also needed a urea top-dressing, and the cost of the whole programme lies between ₹{N(int(e2e['cost_per_acre']['min']))} and ₹{N(int(e2e['cost_per_acre']['max']))} per acre at reference prices.")
short = {"Low": "L", "Medium": "M", "High": "H"}
rows = [[f"{short[x['level_N']]}-{short[x['level_P']]}-{short[x['level_K']]}", N(x["n"]), f"{x['need_N']:g}-{x['need_P']:g}-{x['need_K']:g}", x["product"], str(x["kg"]), N(x["cost"])] for x in e2e["by_level"][:8]]
d.table("latur", "Advice for pearl millet for the eight most common soil-test results in the Latur samples.", ["Soil N-P-K", "Samples", "Need N-P~2~O~5~-K~2~O (kg/ha)", "Product", "Product (kg/acre)", "Total cost (₹/acre)"], rows, [13, 14, 22, 15, 14, 15], center=(0, 1, 2, 3, 4, 5),
        note="L, M, H: low, medium, high. The need is for the whole season; the total cost includes urea and MOP top-ups at reference prices of 2026.")

d.heading("4.6. Speed and size", 2)
d.para(f"After export to ONNX, the crop model takes {S['crop']['size_kb'] * 1.024 / 1000:.1f} MB and the fertilizer model {S['fertilizer']['size_kb']:.0f} kB. The median time for one prediction on the laptop was {S['crop']['median_ms']:.2f} ms and {S['fertilizer']['median_ms']:.2f} ms. Training the crop model on all data took "
       f"{tp['fit_seconds']:.1f} s. Neither model needs a network connection for a prediction, which matters for use in villages with poor coverage.")

d.heading("4.7. Limitations", 2)
d.para("The results have clear limits. A district record shows that a millet is grown, not that it gives the best yield or income there, and no advice from this framework has been tested in a field trial. The real locations cover the kharif season only. For many districts the species of small millet was inferred and not recorded.")
d.para(f"The probabilities should not be read as the chance of a good harvest. At the 100 places the mean probability of the first millet was {pc(prop['mean_confidence_places'], 0)}%, while the recorded millet came first in {P['first']}%. Barnyard and proso millet, and finger millet in new states, need more records before the ranking can be relied on.")
d.para(f"On the fertilizer side, the training data are synthetic, so the scores describe a rule and not a result in the field. The 25% adjustment and the soil-test limits are general rules, and limits for potassium differ between sources because some state K and others K~2~O. One compound product is also not always the cheapest way to meet a need. Over the {cost['cases']} soil-test results, the advised programme cost a median of {pc(cost['median'], 0)}% more "
       "than DAP, urea and MOP bought for the same need. The straight fertilizers should therefore be shown as an alternative.")

d.heading("5. Conclusion")
d.para(f"This paper presented a two-stage framework that recommends a millet for a place and a fertilizer dose for that millet on a given soil. Its main lesson concerns validation. Eight standard classifiers with {span(ds, 0)} accuracy on a public data set did no better in real districts than always answering pearl millet. Training on official crop "
       f"statistics and occurrence records raised the score in unseen districts from about 50% to {pc(rep['Proposed']['mean'], 0)}%, and to {pc(prop['states']['accuracy'], 0)}% in unseen states. In unseen districts a lookup of the nearest districts does just as well, so the model is most useful where no nearby record exists.")
d.para(f"For fertilizer, matching the proportions of need and product reproduced the rule that generated the data almost completely, as expected. The larger effect came from the input: reading a soil test as a crop need changed the product in {pc(latur['changed'], 0)}% of cases on real soils. Crop and fertilizer recommenders should state what N, P and K mean and should be scored at places left out of training.")
d.para("Future work should collect field records for barnyard, proso and finger millet, extend the crop stage to the rabi and summer seasons, and compare the advice with farmers' practice and with state recommendations in field trials with agricultural extension centres.")

d.heading("Data availability")
d.para("Crop statistics, GBIF records, NASA POWER and SoilGrids data are open and available from the sources cited.")
d.heading("References")
d.reference_list()
d.running_heads("A. Tayal", "Manuscript draft")

unused = [k for k in refs if k not in d.cited]
assert not unused, f"references never cited: {unused}"

# ---------------------------------------------------------------- put table properties into the order Word's schema asks for
ORDER = {"tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook tblCaption".split(),
         "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark".split(), "tcBorders": "top left bottom right".split()}
for tag, names in ORDER.items():
    for e in d.doc.element.body.iter(qn("w:" + tag)):
        kids = sorted(e, key=lambda x: names.index(x.tag.split("}")[1]))
        for k in kids:
            e.remove(k)
        for k in kids:
            e.append(k)
st = d.doc.settings.element
hy = [x for x in st if x.tag in (qn("w:autoHyphenation"), qn("w:doNotHyphenateCaps"))]
for x in hy:
    st.remove(x)
after = [i for i, x in enumerate(st) if x.tag.split("}")[1] in ("writeProtection", "view", "zoom", "bordersDoNotSurroundHeader", "bordersDoNotSurroundFooter", "proofState", "stylePaneFormatFilter", "defaultTabStop", "hideSpellingErrors", "hideGrammaticalErrors")]
for k, x in enumerate(hy):
    st.insert((max(after) + 1 if after else 0) + k, x)

out = HERE / "Millet_Crop_Fertilizer_Recommendation_Paper.docx"
d.doc.save(out)
print("saved", out.name, "|", len(d.cited), "references")

if "--no-pdf" not in sys.argv:
    import win32com.client
    word = win32com.client.DispatchEx("Word.Application")  # an instance of our own: a Word window the user has open is not touched
    try:
        word.Visible, word.DisplayAlerts = False, 0
        doc = word.Documents.Open(str(out), ReadOnly=True)
        doc.ExportAsFixedFormat(str(out.with_suffix(".pdf")), 17, OptimizeFor=0, CreateBookmarks=1)
        print("pages", doc.ComputeStatistics(2), "words", doc.ComputeStatistics(0))
        doc.Close(False)
    finally:
        word.Quit()
