"""Re-run experiments E1, E3 and the PESGL part of E4 of the 14 Dec 2026 technical report.

Run from anywhere: python3 pilot/experiments/run_thesis_experiments.py
Writes results/experiments.json and figures. Changes no project files.
"""
import csv
import json
import statistics as st
import sys
from collections import Counter, defaultdict
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[2]
PILOT = ROOT / "pilot"
OUT = Path(__file__).resolve().parent / "results"
OUT.mkdir(exist_ok=True)
res = {}

# ---------------- E1: quality gate replay on the campus logs ---------------------------------
sys.path.insert(0, str(PILOT / "dashboard"))
from live import LiveState  # noqa: E402

def replay(path, source):
    s = LiveState(predict=None, log=False)
    reasons = Counter()
    accepted_rows = []
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    for line in lines:
        r = s.ingest(line, source=source)
        if r.get("status") == "header":
            continue
        if r.get("status") == "accepted":
            accepted_rows.append(line)
        else:
            reasons[r.get("reason")] += 1
    return {"lines": len(lines) - 1, "accepted": len(accepted_rows), "rejected": dict(reasons)}, accepted_rows

npk_path, dht_path = ROOT / "Sensor logs/NPK LOG.csv", ROOT / "Sensor logs/DHT22_readings.csv"
e1_npk, npk_ok = replay(npk_path, "npk")
e1_dht, _ = replay(dht_path, "dht")
# per-site medians of rows that passed the gate, and N:P:K ratios
site = defaultdict(list)
for line in npk_ok:
    a, _, n, p, k, _ = [x.strip() for x in line.split(",")]
    site[a].append((float(n), float(p), float(k)))
sites = {}
for a, rows in site.items():
    n, p, k = (st.median(x[i] for x in rows) for i in range(3))
    sites[a] = {"N": n, "P": p, "K": k, "n": len(rows)}
ratios = [(p / n, k / n) for rows in site.values() for (n, p, k) in rows if n > 0]
res["E1"] = {"npk": e1_npk, "dht": e1_dht,
             "total_lines": e1_npk["lines"] + e1_dht["lines"],
             "total_rejected": sum(e1_npk["rejected"].values()) + sum(e1_dht["rejected"].values()),
             "site_medians_after_gate": sites,
             "median_P_over_N": round(st.median(r[0] for r in ratios), 2),
             "median_K_over_N": round(st.median(r[1] for r in ratios), 2)}

# ---------------- E2: crop recommendation, old 22-crop RF vs MilletIQ ------------------------
sys.path.insert(0, str(PILOT / "module_03_crop_recommendation" / "src"))
from infer import CropRecommendationModel  # noqa: E402
crop = CropRecommendationModel()
scenarios = {"dry (Dec): 22 C, 60 % RH, 0.2 mm": (22.0, 60.0, 0.2),
             "monsoon: 30 C, 80 % RH, 100 mm": (30.0, 80.0, 100.0)}
cases = dict(sorted(sites.items()))
cases["Reference: pearl rainfed (18/4/7)"] = {"N": 17.86, "P": 3.90, "K": 7.41}
cases["Reference: pearl irrigated (27/4/15)"] = {"N": 26.79, "P": 3.90, "K": 14.82}
e2 = []
for name, v in cases.items():
    for sc, (t, h, rain) in scenarios.items():
        f = {"N": v["N"], "P": v["P"], "K": v["K"], "pH": 6.5, "Temperature": t, "Humidity": h, "Rainfall": rain}
        out = crop.predict_one(f)
        leg = out.get("legacy_general_model") or {}
        m = out.get("millet") or {}
        e2.append({"case": name, "scenario": sc, "N": v["N"], "P": v["P"], "K": v["K"],
                   "old_crop": leg.get("crop"), "old_conf": leg.get("confidence"),
                   "new_millet": m.get("recommended_name") or out.get("crop"),
                   "new_match": m.get("match_score"), "new_status": m.get("status")})
res["E2"] = e2

# ---------------- E3: disease v1 vs v2 on the 6 independent PESGL photos --------------------
sys.path.insert(0, str(PILOT / "module_06_pearl_millet_disease" / "src"))
import importlib
spec = importlib.util.spec_from_file_location("disease_v2", PILOT / "module_06_pearl_millet_disease/src/infer.py")
d2 = importlib.util.module_from_spec(spec); spec.loader.exec_module(d2)
spec = importlib.util.spec_from_file_location("disease_v1", PILOT / "module_06_pearl_millet_disease/src/infer_v1.py")
d1 = importlib.util.module_from_spec(spec); spec.loader.exec_module(d1)
M1 = getattr(d1, "PearlMilletDiseaseModel", None) or getattr(d1, "DiseaseModel")
M2 = getattr(d2, "PearlMilletDiseaseModel")
m1, m2 = M1(), M2()
e3 = []
for img in sorted((PILOT / "module_06_pearl_millet_disease/data/demo_images").glob("*.jpg")):
    truth = img.name.split("__")[0].replace("_", " ")
    o1 = m1.predict_from_image(str(img)) if hasattr(m1, "predict_from_image") else d1.predict_from_image(str(img))
    o2 = m2.predict_from_image(str(img))
    e3.append({"image": img.name, "truth": truth, "v1": o1.get("disease"), "v1_conf": o1.get("confidence"),
               "v2": o2.get("disease") or o2.get("message"), "v2_status": o2.get("status"),
               "v2_conf": o2.get("confidence")})
res["E3"] = {"pesgl": e3,
             "v1_metrics": json.load(open(PILOT / "module_06_pearl_millet_disease/results/v1/metrics.json")),
             "v2_metrics": json.load(open(PILOT / "module_06_pearl_millet_disease/results/metrics.json")),
             "gate_study": json.load(open(PILOT / "module_06_pearl_millet_disease/results/v2/gate_threshold_study.json"))}

# ---------------- E4: yield (from the module's results files) --------------------------------
res["E4"] = {"v2": json.load(open(PILOT / "module_05_crop_yield/results/metrics.json")),
             "compare": json.load(open(PILOT / "module_05_crop_yield/results/v1_vs_v2_comparison.json"))}

json.dump(res, open(OUT / "experiments.json", "w"), indent=1, default=str)

# ---------------- Figures ---------------------------------------------------------------------
OLD, NEW, BASE, INK, MUTED = "#257de0", "#f47230", "#8a8a8a", "#1f1f1f", "#6b6b6b"
plt.rcParams.update({"font.family": "Times New Roman", "font.size": 10, "axes.edgecolor": "#bdbdbd",
                     "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                     "axes.spines.top": False, "axes.spines.right": False})


def hbar(ax, labels, values, colors, fmt, hatch=None):
    y = range(len(labels))
    bars = ax.barh(list(y), values, color=colors, height=0.6, edgecolor="white", linewidth=2)
    for b, c in zip(bars, colors):
        if c == BASE:
            b.set_hatch("///"); b.set_edgecolor("white")
    ax.set_yticks(list(y)); ax.set_yticklabels(labels); ax.invert_yaxis()
    for b, v in zip(bars, values):
        ax.text(b.get_width() + max(values) * 0.01, b.get_y() + b.get_height() / 2, fmt(v),
                va="center", color=INK, fontsize=9)
    ax.grid(axis="x", color="#ececec"); ax.set_axisbelow(True)
    ax.set_xlim(0, max(values) * 1.15)


# Fig 1: gate rejections
rej = Counter(e1_npk["rejected"]) + Counter(e1_dht["rejected"])
names = {"device_flag": "Device flag = 0", "settle_zero": "Settling zeros (N=P=K=0)", "range": "Out of range",
         "spike": "Jump too large", "holdoff": "Hold-off after jump", "parse": "Not a reading"}
items = sorted(rej.items(), key=lambda x: -x[1])
fig, ax = plt.subplots(figsize=(6.2, 2.6))
hbar(ax, [names.get(k, k) for k, _ in items], [v for _, v in items], [OLD] * len(items), lambda v: f"{v}")
ax.set_xlabel("Lines rejected")
fig.tight_layout(); fig.savefig(OUT / "fig1_gate.png", dpi=200); plt.close(fig)

# Fig 2: yield test A and test B
A = res["E4"]["compare"]["test_A_pilot_data"]
T = res["E4"]["v2"]["test"]
fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.9))
la = ["v1 all-crop RF", "v2 method, RF", "v2 method, ET", "Last year's yield"]
va = [A["v1_pilot_rf"]["mae"], A["candidate_Random Forest"]["mae"], A["candidate_Extra Trees"]["mae"],
      A["persistence_prev_year"]["mae"]]
hbar(ax[0], la, va, [OLD, NEW, NEW, BASE], lambda v: f"{v:.3f}")
ax[0].set_xlabel("MAE (t/ha), 83 Bajra rows"); ax[0].set_title("(a) v1's own table", fontsize=10, color=INK)
lb = ["v1-style RF", "v2 GB (shipped)", "Last year's yield", "District mean"]
vb = [T["v1-style RF (no previous year)"]["mae"], T["Gradient Boosting"]["mae"],
      T["Persistence (previous year)"]["mae"], T["District mean"]["mae"]]
hbar(ax[1], lb, vb, [OLD, NEW, BASE, BASE], lambda v: f"{v:.0f}")
ax[1].set_xlabel("MAE (kg/ha), 2,001 district rows"); ax[1].set_title("(b) district table", fontsize=10, color=INK)
fig.tight_layout(); fig.savefig(OUT / "fig2_yield.png", dpi=200); plt.close(fig)

# Fig 3 (per-class bar) dropped: a bar axis must start at 0; per-class F1 is given as a table.
# Fig 4: gate threshold study (small multiples, one measure each)
g = res["E3"]["gate_study"]
th = sorted(g.keys(), key=float, reverse=True)
wrong = [g[t]["millet_wrongly_rejected"] for t in th]
leak = [int(g[t]["unseen_rejected"].split("/")[1]) - int(g[t]["unseen_rejected"].split("/")[0]) for t in th]
fig, ax = plt.subplots(1, 2, figsize=(6.6, 2.5), sharex=True)
for a, vals, title in ((ax[0], wrong, "(a) real millet wrongly rejected"), (ax[1], leak, "(b) unseen objects let through")):
    a.plot([float(t) for t in th], vals, color=NEW, lw=2, marker="o", ms=6, markeredgecolor="white")
    for x, v in zip([float(t) for t in th], vals):
        a.annotate(str(v), (x, v), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=9, color=INK)
    a.axvline(0.30, color=MUTED, lw=1, ls="--")
    a.set_title(title, fontsize=10, color=INK); a.set_xlabel("Similarity threshold")
    a.grid(axis="y", color="#ececec"); a.set_ylim(0, max(vals) * 1.35 + 1)
ax[0].set_ylabel("Images")
fig.tight_layout(); fig.savefig(OUT / "fig4_gate_threshold.png", dpi=200); plt.close(fig)

print(json.dumps({"E1": res["E1"], "E2": e2, "E3": e3}, indent=1, default=str))
