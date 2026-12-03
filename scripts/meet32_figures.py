"""Figures for Meet 32 (live serial feed). Every plot is computed from the intern logs
by running the real gate in pilot/dashboard/live.py. Run from anywhere:

    pilot/.venv/bin/python scripts/meet32_figures.py <output_dir>
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pilot" / "dashboard"))
import live  # noqa: E402

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "figures_tmp"
OUT.mkdir(parents=True, exist_ok=True)
LOGS = ROOT / "Sensor logs"

INK, PAPER, ACC, MUTED, OK, BAD, LINE = "#14201a", "#eef1eb", "#b86a2a", "#5c6b61", "#2f6b45", "#8f3b2c", "#c5cec3"
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 13, "axes.edgecolor": LINE, "axes.labelcolor": INK,
    "xtick.color": MUTED, "ytick.color": MUTED, "axes.facecolor": "white", "figure.facecolor": "white",
    "axes.spines.top": False, "axes.spines.right": False, "axes.titleweight": "bold", "axes.titlesize": 14,
})
NPK_DT = 3.15


def run_npk():
    """Replay the NPK log; return per-row records with gate verdict and stable value."""
    s = live.LiveState(log=False)
    rows = []
    lines = (LOGS / "NPK LOG.csv").read_text(encoding="utf-8-sig").splitlines()
    area_idx: dict[str, int] = {}
    for line in lines[1:]:
        parts = line.split(",")
        area = parts[0]
        r = s.ingest(line, "npk", columns=["Area", "Timestamp", "Nitrogen", "Phosphorous", "Potassium", "Quality Flag"])
        i = area_idx.get(area, 0)
        area_idx[area] = i + 1
        st = s.stable.get("Nitrogen", {})
        rows.append({
            "area": area, "i": i, "N": float(parts[2]), "P": float(parts[3]), "K": float(parts[4]),
            "flag": int(parts[5]), "status": r["status"], "reason": r["reason"],
            "stable": st.get("value") if st.get("settled") else None,
        })
    return pd.DataFrame(rows)


def run_dht():
    s = live.LiveState(log=False)
    rows = []
    for i, line in enumerate((LOGS / "DHT22_readings.csv").read_text(encoding="utf-8-sig").splitlines()[1:]):
        t, h, _ = line.split(",")
        r = s.ingest(line, "dht", columns=["Temperature", "Humidity", "quality_flag"])
        st = s.stable.get("Humidity", {})
        rows.append({"i": i, "T": float(t), "H": float(h), "status": r["status"], "reason": r["reason"],
                     "stable": st.get("value") if st.get("settled") else None})
    return pd.DataFrame(rows)


npk, dht = run_npk(), run_dht()
npk.to_csv(OUT / "npk_gate_replay.csv", index=False)
dht.to_csv(OUT / "dht_gate_replay.csv", index=False)

# ---- F1: the settle ramp, raw vs what the console accepts -------------------------
fig, axes = plt.subplots(1, 3, figsize=(15, 4.6), sharey=False)
for ax, area in zip(axes, ["C block", "Temple inside", "Temple opp side"]):
    g = npk[npk.area == area]
    x = g.i * NPK_DT
    ax.plot(x, g.N, color=MUTED, lw=1.4, zorder=1)
    ok = g[g.status == "accepted"]
    bad = g[g.status == "rejected"]
    ax.scatter(ok.i * NPK_DT, ok.N, s=26, color=OK, zorder=3, label="accepted")
    ax.scatter(bad.i * NPK_DT, bad.N, s=40, color=BAD, marker="x", zorder=3, label="rejected (flag 0)")
    st = g[g.stable.notna()]
    if len(st):
        first = st.iloc[0]
        ax.axvline(first.i * NPK_DT, color=ACC, ls="--", lw=1.6)
        ax.annotate(f"settled at {first.i * NPK_DT:.0f} s\nvalue {first.stable:g}", (first.i * NPK_DT, g.N.max() * 0.45),
                    xytext=(8, 0), textcoords="offset points", color=ACC, fontsize=11, va="center")
    ax.set_title(area)
    ax.set_xlabel("seconds since probe placed")
    ax.set_ylim(-g.N.max() * 0.06, g.N.max() * 1.18)
axes[0].set_ylabel("Nitrogen reading")
axes[0].legend(frameon=False, loc="lower right", fontsize=10)
fig.tight_layout()
fig.savefig(OUT / "f1_settle_ramp.png", dpi=170)
plt.close(fig)

settle_rows = []
for area, g in npk.groupby("area", sort=False):
    st = g[g.stable.notna()]
    settle_rows.append({"area": area, "rows": len(g), "settle_s": (st.iloc[0].i * NPK_DT) if len(st) else None,
                        "plateau_N": st.stable.iloc[-1] if len(st) else None})
pd.DataFrame(settle_rows).to_csv(OUT / "settle_summary.csv", index=False)

# ---- F2: DHT22 humidity spike ----------------------------------------------------
fig, ax = plt.subplots(figsize=(12.5, 4.4))
ax.plot(dht.i, dht.H, color=MUTED, lw=1.2, zorder=1)
ok = dht[dht.status == "accepted"]
bad = dht[dht.status == "rejected"]
ax.scatter(ok.i, ok.H, s=8, color=OK, zorder=2, label="accepted")
ax.scatter(bad.i, bad.H, s=26, color=BAD, zorder=3, label="rejected (jump or holdoff)")
ax.set_xlabel("sample number")
ax.set_ylabel("Humidity (%)")
ax.legend(frameon=False, loc="upper right")
spike = dht.loc[dht.H.idxmax()]
ax.annotate(f"peak {spike.H:g} %, firmware flag stayed 1", (spike.i, spike.H), xytext=(14, -4), textcoords="offset points", color=BAD)
fig.tight_layout()
fig.savefig(OUT / "f2_dht_spike.png", dpi=170)
plt.close(fig)

# ---- F3: N, P, K are one signal -----------------------------------------------------
plateau = npk[npk.stable.notna()].groupby("area", sort=False).last()
site = {a: g[(g.flag == 1) & (g.N > 0)].tail(8)[["N", "P", "K"]].median() for a, g in npk.groupby("area", sort=False)}
site = pd.DataFrame(site).T
site = site[site.N > 0]
site.to_csv(OUT / "npk_site_plateaus.csv")
fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.6))
for ax, col, color in zip(axes, ["P", "K"], [ACC, OK]):
    ax.scatter(site.N, site[col], s=110, color=color, zorder=3)
    lo, hi = site.N.idxmin(), site.N.idxmax()
    ax.annotate(lo, (site.N[lo], site[col][lo]), xytext=(10, -16), textcoords="offset points", fontsize=10, color=MUTED)
    ax.annotate(hi, (site.N[hi], site[col][hi]), xytext=(-8, -20), textcoords="offset points", fontsize=10, color=MUTED, ha="right")
    coef = np.polyfit(site.N, site[col], 1)
    xs = np.linspace(0, site.N.max() * 1.1, 10)
    ax.plot(xs, np.polyval(coef, xs), color=LINE, lw=2, zorder=1)
    r = np.corrcoef(site.N, site[col])[0, 1]
    ax.set_title(f"{col} against N across six sites, r = {r:.3f}")
    ax.set_xlabel("Nitrogen reading")
    ax.set_ylabel(f"{'Phosphorous' if col == 'P' else 'Potassium'} reading")
fig.tight_layout()
fig.savefig(OUT / "f3_single_signal.png", dpi=170)
plt.close(fig)

# ---- F4: probe values against the training ranges --------------------------------------
root = ROOT / "pilot"
sets = {
    "Module 1 (Soil Health Card)": pd.read_csv(root / "module_01_soil_fertility/data/processed/soil_fertility_india_v1.csv"),
    "Module 3 (crop table)": pd.read_csv(root / "module_03_crop_recommendation/data/processed/crop_recommendation_v1.csv"),
    "Module 4 (fertilizer table)": pd.read_csv(root / "module_04_fertilizer_recommendation/data/raw/fertilizer_prediction.csv").rename(
        columns={"Nitrogen": "N", "Phosphorous": "P", "Potassium": "K"}),
}
fig, axes = plt.subplots(1, 3, figsize=(15, 4.2))
for ax, var in zip(axes, ["N", "P", "K"]):
    labels = list(sets)
    for y, name in enumerate(labels):
        d = sets[name][var]
        lo, hi = d.quantile(0.05), d.quantile(0.95)
        ax.plot([lo, hi], [y, y], color=MUTED, lw=9, solid_capstyle="butt", alpha=0.55)
        ax.plot([d.median()], [y], marker="|", color=INK, ms=22, mew=2.5)
    vals = site[var]
    ax.scatter(vals, [-0.9] * len(vals), color=ACC, s=60, zorder=4)
    ax.set_yticks(list(range(len(labels))) + [-0.9])
    ax.set_yticklabels(labels + ["Campus probe"] if var == "N" else [""] * (len(labels) + 1), fontsize=11)
    ax.set_xlim(-5, max(sets["Module 1 (Soil Health Card)"][var].quantile(0.95) * 1.05, vals.max() * 1.2))
    ax.set_title(f"{var}")
    ax.set_xlabel("5th to 95th percentile of training data, bar; median, tick")
    ax.xaxis.label.set_size(9.5)
fig.tight_layout()
fig.savefig(OUT / "f4_scale_mismatch.png", dpi=170)
plt.close(fig)

# ---- F5: what the gate removed ------------------------------------------------------------------
fig, ax = plt.subplots(figsize=(9, 3.6))
cats = [("accepted", OK), ("device_flag", BAD), ("spike", ACC), ("holdoff", "#d9a56e")]
logs = {"NPK log (212 lines)": npk, "DHT22 log (481 lines)": dht}
for y, (name, df) in enumerate(logs.items()):
    left = 0
    n = len(df)
    for key, color in cats:
        cnt = int((df.status == "accepted").sum()) if key == "accepted" else int((df.reason == key).sum())
        if cnt:
            ax.barh(y, cnt / n * 100, left=left, color=color, height=0.55)
            if cnt / n > 0.05:
                ax.text(left + cnt / n * 50, y, f"{cnt}", ha="center", va="center", color="white", fontsize=12, fontweight="bold")
            left += cnt / n * 100
ax.set_yticks(range(len(logs)))
ax.set_yticklabels(list(logs))
ax.set_xlim(0, 100)
ax.set_xlabel("share of lines (%)")
ax.invert_yaxis()
handles = [plt.Rectangle((0, 0), 1, 1, color=c) for _, c in cats]
ax.legend(handles, ["accepted", "device flag 0", "jump too large", "holdoff after jump"], frameon=False, ncol=4,
          loc="upper center", bbox_to_anchor=(0.5, -0.32), fontsize=10)
fig.tight_layout()
fig.savefig(OUT / "f5_gate_result.png", dpi=170)
plt.close(fig)

# ---- what the models say at each site plateau ------------------------------------------------------
import importlib.util  # noqa: E402


def load(mid, cls):
    spec = importlib.util.spec_from_file_location(mid, root / mid / "src/infer.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, cls)()


m1 = load("module_01_soil_fertility", "SoilFertilityModel")
m3 = load("module_03_crop_recommendation", "CropRecommendationModel")
m4 = load("module_04_fertilizer_recommendation", "FertilizerModel")
res = []
for a, r in site.iterrows():
    p1 = m1.predict_one({"N": r.N, "P": r.P, "K": r.K, **{k: None for k in ["ph", "ec", "oc", "S", "zn", "fe", "cu", "Mn", "B"]}})
    p3 = m3.predict_one({"N": r.N, "P": r.P, "K": r.K, "pH": 6.8, "Temperature": 25.0, "Humidity": 58.0, "Rainfall": 100.0})
    p4 = m4.predict_one({"Temperature": 25, "Humidity": 58, "Moisture": 40, "Nitrogen": r.N, "Phosphorous": r.P,
                         "Potassium": r.K, "Soil Type": "Loamy", "Crop Type": "Maize"})
    res.append({"site": a, "N": r.N, "P": r.P, "K": r.K,
                "m1": p1["fertility"], "m1_conf": round(p1["confidence"], 2),
                "m3": p3["crop"], "m3_conf": round(p3["confidence"], 2),
                "m4": p4["fertilizer"], "m4_conf": round(p4["confidence"], 2)})
pd.DataFrame(res).to_csv(OUT / "site_predictions.csv", index=False)
print(pd.DataFrame(res).to_string())
print(pd.DataFrame(settle_rows).to_string())
print(site)
