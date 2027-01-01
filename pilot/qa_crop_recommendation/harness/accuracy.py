"""Prediction accuracy. Nothing of the application is written: the cross-validation fits the project's recipe in memory
only, because the shipped model has seen all dataset rows and cannot be scored on them."""
from common import *
import numpy as np, pandas as pd
from sklearn.metrics import confusion_matrix, f1_score, recall_score
from sklearn.model_selection import StratifiedKFold
from module_03_crop_recommendation.src import train as T
from module_03_crop_recommendation.src.infer import CropRecommendationModel

s, m = Suite("accuracy"), CropRecommendationModel()
C = "Prediction accuracy"
hold = m.schema["metrics_holdout"]
data = pd.read_csv(M3 / "data/processed/crop_recommendation_v1.csv")
X, y = data[FEATURES], data.crop.to_numpy(dtype=object)

# ---------------------------------------------------------------- dataset rows, 5-fold (same folds as the claim)
P = np.zeros((len(y), 7))
for tr, te in StratifiedKFold(5, shuffle=True, random_state=42).split(X, y):
    f = T.make_pipeline().fit(X.iloc[tr], y[tr]); P[te] = f.predict_proba(X.iloc[te])
L = np.array(MILLETS, dtype=object); order = L[np.argsort(-P, axis=1)]
hit = {k: np.array([t in o[:k] for t, o in zip(y, order)]) for k in (1, 2, 3)}; acc = {k: float(v.mean()) for k, v in hit.items()}
rec = recall_score(y, order[:, 0], labels=MILLETS, average=None); cm = confusion_matrix(y, order[:, 0], labels=MILLETS)
prec = [float(cm[i, i] / max(1, cm[:, i].sum())) for i in range(7)]
conf = P.max(axis=1); edges = np.linspace(0, 1, 11); b = np.clip(np.digitize(conf, edges) - 1, 0, 9)
ece = float(sum(abs(hit[1][b == i].mean() - conf[b == i].mean()) * (b == i).mean() for i in range(10) if (b == i).any()))
s.metrics["dataset_cv"] = {"rows": len(y), "top1": acc[1], "top2": acc[2], "top3": acc[3], "top1_ci": wilson(int(hit[1].sum()), len(y)), "top2_ci": wilson(int(hit[2].sum()), len(y)), "macro_f1": float(f1_score(y, order[:, 0], average="macro")),
                           "recall": dict(zip(MILLETS, map(float, rec))), "precision": dict(zip(MILLETS, prec)), "confusion": cm.tolist(), "ece": ece, "mean_confidence": float(conf.mean())}
G5 = "2,100 dataset rows, 5-fold, every row scored by a model that did not see it"
for i, (k, key) in enumerate(((1, "realworld_top1_accuracy_mean"), (2, "realworld_top2_accuracy_mean"), (3, "realworld_top3_accuracy_mean")), 1):
    s.check(f"ACC-{i:02d}", C, f"Published top-{k} accuracy on dataset rows is reproducible", G5, f"{hold[key]:.1%} +/- 0.5 points", "documented claim", lambda k=k, key=key: (abs(acc[k] - hold[key]) <= .005, f"{acc[k]:.2%}"), severity="High")
s.check("ACC-04", C, "First answer reaches the owner's 98% target on dataset rows", G5, "at least 98%", "target stated by the project owner", lambda: (acc[1] >= .98, f"{acc[1]:.2%}", "The millets overlap in these 7 inputs; see the confusion matrix."), severity="High")
s.check("ACC-05", C, "Top 2 shown reach the owner's 98% target on dataset rows", G5, "at least 98%", "target stated by the project owner", lambda: (acc[2] >= .98, f"{acc[2]:.2%}, 95% interval {wilson(int(hit[2].sum()), len(y))}"), severity="High")
for i, c in enumerate(MILLETS):
    s.check(f"ACC-{6 + i:02d}", C, f"{nice(c)}: found among dataset rows", "300 rows, 5-fold", "recall at least 85%", "QA threshold", lambda i=i: (rec[i] >= .85, f"recall {rec[i]:.1%}, precision {prec[i]:.1%}; most often taken for {nice(MILLETS[int(np.argsort(-cm[i])[1])])} ({int(np.sort(cm[i])[-2])})"))
s.check("ACC-13", C, "The shown match equals the hit rate on dataset rows", G5, "average gap (ECE) at most 5 points", "QA threshold", lambda: (ece <= .05, f"gap {ece:.1%}; mean match {conf.mean():.1%}, right {acc[1]:.1%}", "The page says the match is not a chance of success, which softens this."), severity="Low")
def parity():
    f = T.make_pipeline().fit(X, y); mine = f.predict_proba(X); out = m.session.run(None, {m._input: X.to_numpy(np.float32)})[1]
    return float(np.abs(mine - out).max()) < .01 and (mine.argmax(1) == out.argmax(1)).mean() > .998, f"largest difference {np.abs(mine - out).max():.4f}, same first millet {(mine.argmax(1) == out.argmax(1)).mean():.2%}"
s.check("ACC-14", C, "Shipped ONNX equals the recipe in the repository", "recipe refitted in memory, 2,100 rows", "same answers", "QA", parity, severity="High")

# ---------------------------------------------------------------- 100 held-out real places
t = pd.read_csv(M3 / "data/reference/real_test_places.csv")
ans = [m.predict_one(v) for v in t[FEATURES].to_dict("records")]
grown = [set(str(g).split(";")) for g in t.grown_here]
k1, k2, k3 = (sum(c in list(a["probabilities"])[:k] for a, c in zip(ans, t.recorded_crop)) for k in (1, 2, 3))
gr = sum(a["crop"] in g for a, g in zip(ans, grown)); pearl = sum("pearl_millet" in g for g in grown)
s.metrics["real_places"] = {"n": 100, "first_grown": gr, "always_pearl_grown": pearl, "recorded_top1": k1, "recorded_top2": k2, "recorded_top3": k3, "ci_top1": wilson(k1, 100), "ci_top2": wilson(k2, 100), "ci_top3": wilson(k3, 100), "ci_grown": wilson(gr, 100)}
RP = "100 real places kept out of training"
s.check("ACC-15", C, "Claim: the first millet is grown in that district", RP, f"{hold['test_places_grown_in_district']} of 100", "documented claim", lambda: (gr == hold["test_places_grown_in_district"], f"{gr} of 100"), severity="High")
s.check("ACC-16", C, "Claim: the recorded millet comes first / is in the top 3", RP, f"{hold['test_places_recorded_millet_first']} / {hold['test_places_recorded_millet_top3']}", "documented claim", lambda: ((k1, k3) == (hold["test_places_recorded_millet_first"], hold["test_places_recorded_millet_top3"]), f"{k1} / {k3}"), severity="High")
s.check("ACC-17", C, "The 2 millets on the cards contain the recorded millet at real places", RP, "at least 98% (owner's target)", "target stated by the project owner", lambda: (k2 >= 98, f"{k2} of 100, 95% interval {wilson(k2, 100)}", "Several millets suit one place, so this cannot be near 100 with a list of 2. The page quotes the 98% for dataset rows only."), severity="High")
s.check("ACC-18", C, "The top 2 do better than 2 millets picked at random", RP, "better than 2 of 7 (28.6%), p < 0.05", "QA", lambda: (binom_tail(k2, 100, 2 / 7) < .05, f"{k2}% against 28.6%, p = {binom_tail(k2, 100, 2 / 7):.1g}"))
s.check("ACC-19", C, "The first millet does better than always answering pearl millet", RP, f"more than {pearl}", "QA", lambda: (gr > pearl, f"{gr} against {pearl}"))
named = [set(str(g).split(";")) for g in t.named_records]; g2, p2 = sum(a["crop"] in g for a, g in zip(ans, named)), sum("pearl_millet" in g for g in named)
s.check("ACC-20", C, "The same, counting only millets that are on record by name", RP, f"more than {p2}", "QA", lambda: (g2 > p2, f"{g2} against {p2}", "Without the evidence inferred from ICAR state lists, a constant answer is at least as good."), severity="High")
by = pd.DataFrame({"c": t.recorded_crop, "h2": [c in names(a) for a, c in zip(ans, t.recorded_crop)]}).groupby("c").h2.agg(["sum", "size"]); s.metrics["real_places"]["top2_by_crop"] = {c: [int(by.loc[c, "sum"]), int(by.loc[c, "size"])] for c in by.index}
for i, c in enumerate(MILLETS, 21):
    def one(c=c):
        if c not in by.index: return UNVERIFIED, "no test place"
        a, n = int(by.loc[c, "sum"]), int(by.loc[c, "size"])
        return (UNVERIFIED if n < 5 else a / n > 2 / 7), f"{a} of {n}", "fewer than 5 places: too few to judge" if n < 5 else ""
    s.check(f"ACC-{i:02d}", C, f"Real places where {nice(c)} is recorded: it is one of the 2 shown", RP, "more often than chance (2 of 7)", "QA", one)

# ---------------------------------------------------------------- values looked up on Google (34 published cases)
g = pd.read_csv(M3 / "data/google_test_cases.csv"); rows = g[FEATURES].to_dict("records")
fo, go = [m.predict_one(v) for v in rows], [m.predict_one({**v, "value_source": "guide"}) for v in rows]
first = [sum(a["crop"] == c for a, c in zip(o, g.google_crop)) for o in (fo, go)]
card = [sum(c in names(a) for a, c in zip(o, g.google_crop)) for o in (fo, go)]; page = sum(c in on_page(a) for a, c in zip(go, g.google_crop))
s.metrics["google_cases"] = {"n": 34, "first_field": first[0], "first_guide": first[1], "cards_field": card[0], "cards_guide": card[1], "on_page_guide": page, "cards_shown_guide": float(np.mean([len(names(a)) for a in go])), "on_page_count": float(np.mean([len(on_page(a)) for a in go]))}
s.check("ACC-28", C, "Looked-up values: documented result (29 on the cards, 4 named as close, 1 missing)", "34 published cases", "29 / 33", "documented claim", lambda: ((card[1], page) == (29, 33), f"{card[1]} / {page}"), severity="High")
s.check("ACC-29", C, "Looked-up values: the looked-up millet comes first", "34 published cases", "at least 98% (owner's target)", "target stated by the project owner", lambda: (first[1] / 34 >= .98, f"{first[1]} of 34 ({first[1] / 34:.0%}); without the new mode {first[0]}"), severity="High")
s.check("ACC-30", C, "Looked-up values: the guide mode lists the looked-up millet at least as often as the field mode", "34 published cases", f"at least {card[0]}", "QA", lambda: (card[1] >= card[0], f"{card[1]} against {card[0]}"))
s.save()
