"""Figures of the paper, drawn at print size from experiments/results/*.json and the modules' own data files."""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

HERE = Path(__file__).resolve().parent
RES, FIG = HERE / "experiments" / "results", HERE / "figures"
M3 = HERE.parent / "module_03_crop_recommendation"
BLUE, ORANGE, AQUA, INK, SOFT, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e4e4e4"
ONE, TWO = 3.38, 7.0  # column and page width in inches
plt.rcParams.update({"font.family": "Arial", "font.size": 7.5, "axes.edgecolor": "#b5b5b5", "axes.linewidth": .6, "axes.labelcolor": SOFT, "text.color": INK,
                     "xtick.color": SOFT, "ytick.color": INK, "xtick.major.size": 0, "ytick.major.size": 0, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.titlesize": 8, "axes.titleweight": "bold", "axes.titlelocation": "left", "legend.frameon": False, "savefig.dpi": 330})
load = lambda n: json.loads((RES / f"{n}.json").read_text(encoding="utf-8"))  # noqa: E731
nice = lambda c: c.replace("_millet", "").capitalize()  # noqa: E731


def save(fig, name):
    FIG.mkdir(exist_ok=True)
    fig.savefig(FIG / f"{name}.png", facecolor="white")
    plt.close(fig)


def places_map():
    tr, te = pd.read_csv(M3 / "data/processed/real_places_v1.csv"), pd.read_csv(M3 / "data/reference/real_test_places.csv")
    fig, ax = plt.subplots(figsize=(ONE, 3.55))
    g, o = tr[tr.source == "gbif"], tr[tr.source == "government"].drop_duplicates("district_id")
    ax.scatter(g.longitude, g.latitude, s=5, color=BLUE, alpha=.55, lw=0)
    ax.scatter(o.longitude, o.latitude, s=15, color=AQUA, marker="s", edgecolor="white", lw=.4)
    ax.scatter(te.longitude, te.latitude, s=20, color=ORANGE, marker="^", edgecolor="white", lw=.5)
    ax.set(xlabel="Longitude (°E)", ylabel="Latitude (°N)", xlim=(67, 97.5), ylim=(7, 37))
    ax.set_aspect(1 / np.cos(np.radians(22)))
    ax.grid(color=GRID, lw=.5); ax.set_axisbelow(True)
    ax.legend(handles=[Line2D([], [], marker="s", ls="", color=AQUA, ms=4, label=f"District in the crop statistics ({len(o)})"),
                       Line2D([], [], marker="o", ls="", color=BLUE, ms=3, label=f"GBIF record ({len(g)})"),
                       Line2D([], [], marker="^", ls="", color=ORANGE, ms=4.5, label=f"Test place, never trained on ({len(te)})")],
              loc="upper center", bbox_to_anchor=(.47, -.13), ncol=1, fontsize=7, handletextpad=.3, labelspacing=.3)
    fig.subplots_adjust(left=.12, right=.985, top=.985, bottom=.235)
    save(fig, "fig1_places")


def workflow():
    fig, ax = plt.subplots(figsize=(TWO, 2.55))
    ax.set(xlim=(-.4, 100.4), ylim=(1.6, 38.4)); ax.axis("off")

    def box(x, y, w, h, title, body="", face="white", edge="#9a9a9a"):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=.9", fc=face, ec=edge, lw=.8))
        if body:
            ax.text(x + w / 2, y + h - 1.4, title, ha="center", va="top", fontsize=7.2, fontweight="bold")
            ax.text(x + w / 2, y + h - 4.6, body, ha="center", va="top", fontsize=6.5, color="#444444", linespacing=1.3)
        else:
            ax.text(x + w / 2, y + h / 2, title, ha="center", va="center", fontsize=7.2, fontweight="bold")

    def arrow(a, b, style="arc3,rad=0"):
        ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=7, lw=.9, color="#555555", connectionstyle=style, shrinkA=0, shrinkB=0))

    crop, fert = "#e9f2fc", "#fdeee6"
    ax.text(0, 37.2, "Crop stage", fontsize=7.5, fontweight="bold", color="#1b64be", va="center")
    ax.text(0, 17.6, "Fertilizer stage", fontsize=7.5, fontweight="bold", color="#b4470f", va="center")
    box(0, 22.6, 19, 12.4, "Place", "soil pH; June–September\ntemperature, humidity\nand rainfall")
    box(24, 22.6, 21, 12.4, "Place model", "extra trees (70%) and\nquadratic logistic\nregression (30%)", crop, BLUE)
    box(50, 22.6, 23, 12.4, "Agronomic rules", "N-P-K dose vote,\npublished ranges,\nwet-season limit", crop, BLUE)
    box(78, 22.6, 22, 12.4, "Ranked millets", "7 probabilities, top 3\nshown, warning outside\nthe training range", crop, BLUE)
    box(0, 2.5, 19, 12.4, "Soil test", "N, P, K from a Soil\nHealth Card (kg/ha) or a\nsensor (mg/kg × 2.24)")
    box(24, 2.5, 21, 12.4, "Need at sowing", "crop dose × 1.25, 1.00\nor 0.75 for low, medium\nor high soil; half of N", fert, ORANGE)
    box(50, 2.5, 23, 12.4, "GradeMatch", "closeness of the need to\nseven product grades,\nlogistic regression", fert, ORANGE)
    box(78, 2.5, 22, 12.4, "Dose plan", "kg per field, split and\ntiming, urea and MOP\ntop-ups, cost", fert, ORANGE)
    for y in (28.8, 8.7):
        for a, b in ((19, 24), (45, 50), (73, 78)):
            arrow((a + .4, y), (b - .3, y))
    # chosen millet goes to the fertilizer stage
    ax.plot([89, 89, 34.5], [22.4, 18.9, 18.9], color="#555555", lw=.9)
    arrow((34.5, 18.9), (34.5, 15.2))
    ax.text(61.5, 19.4, "millet chosen by the farmer sets the recommended dose", ha="center", va="bottom", fontsize=6.5, color="#444444")
    fig.subplots_adjust(left=.006, right=.994, top=.995, bottom=.0)
    save(fig, "fig2_workflow")


def weather():
    w = load("baselines")["weather"]
    order = sorted(w, key=lambda c: w[c]["places"]["Humidity"] - w[c]["dataset"]["Humidity"])
    fig, axes = plt.subplots(1, 2, figsize=(ONE, 2.45), sharey=True)
    for ax, key, label, lim in zip(axes, ("Humidity", "Rainfall"), ("Humidity (%)", "Seasonal rainfall (mm)"), ((40, 85), (250, 1080))):
        for i, c in enumerate(order):
            a, b = w[c]["dataset"][key], w[c]["places"][key]
            ax.plot([a, b], [i, i], color="#c9c9c9", lw=1.6, zorder=1)
            ax.scatter(a, i, s=26, color=BLUE, zorder=2, edgecolor="white", lw=.6)
            ax.scatter(b, i, s=26, color=ORANGE, zorder=2, edgecolor="white", lw=.6, marker="D")
        ax.set(xlabel=label, xlim=lim, ylim=(-.6, 6.6))
        ax.grid(axis="x", color=GRID, lw=.5); ax.set_axisbelow(True)
        ax.spines["left"].set_visible(False)
    axes[0].set_yticks(range(7), [nice(c) for c in order])
    axes[1].set_xticks([400, 700, 1000])
    fig.legend(handles=[Line2D([], [], marker="o", ls="", color=BLUE, ms=5, label="Public data set"), Line2D([], [], marker="D", ls="", color=ORANGE, ms=4.5, label="Real places")],
               loc="upper center", ncol=2, fontsize=7.2, bbox_to_anchor=(.55, 1.01), handletextpad=.2)
    fig.subplots_adjust(left=.165, right=.985, top=.905, bottom=.155, wspace=.1)
    save(fig, "fig3_weather")


def transfer():
    base, comb, rep = load("baselines")["models"], load("combined")["models"], load("repeats")
    rows = [(n, 100 * m["dataset"]["accuracy"], 100 * m["districts"]["accuracy"], None) for n, m in base.items()]
    rows.sort(key=lambda r: r[1])
    rows += [(n.replace(", same data", "†"), 100 * comb[n]["dataset"]["accuracy"], 100 * rep[n]["mean"], 100 * comb[n]["states"]["accuracy"])
             for n in ("Logistic regression, same data", "Random forest, same data", "Proposed")]
    fig, ax = plt.subplots(figsize=(ONE, 3.55))
    y = np.array([*range(8), 9, 10, 11], float)
    pearl = 100 * comb["Always pearl millet"]["districts"]["accuracy"]
    ax.axvline(pearl, color="#8a8a8a", lw=.9, ls=(0, (3, 2)), zorder=0)
    ax.text(pearl + .8, 12.0, "always pearl millet", fontsize=6.6, color=SOFT, va="center")
    for yy, (n, d, u, s) in zip(y, rows):
        lo = min(v for v in (d, u, s) if v is not None)
        ax.plot([lo, max(d, u)], [yy, yy], color="#d4d4d4", lw=1.6, zorder=1)
        ax.scatter(d, yy, s=28, color=BLUE, zorder=3, edgecolor="white", lw=.6)
        ax.scatter(u, yy, s=28, color=ORANGE, zorder=3, edgecolor="white", lw=.6, marker="D")
        if s is not None:
            ax.scatter(s, yy, s=32, color=AQUA, zorder=2, edgecolor="white", lw=.6, marker="^")
    ax.axhline(8, color="#d9d9d9", lw=.6)
    ax.set_yticks(y, [r[0] for r in rows])
    ax.get_yticklabels()[-1].set_fontweight("bold")
    ax.set(xlim=(44, 100), ylim=(-.6, 12.5), xlabel="Accuracy (%)")
    ax.grid(axis="x", color=GRID, lw=.5); ax.set_axisbelow(True); ax.spines["left"].set_visible(False)
    fig.legend(handles=[Line2D([], [], marker="o", ls="", color=BLUE, ms=5, label="Data set, 5-fold CV"), Line2D([], [], marker="D", ls="", color=ORANGE, ms=4.5, label="Unseen districts"),
                        Line2D([], [], marker="^", ls="", color=AQUA, ms=5, label="Unseen states")], loc="upper center", ncol=3, fontsize=7, bbox_to_anchor=(.5, 1.005), handletextpad=.1, columnspacing=.9)
    fig.subplots_adjust(left=.345, right=.965, top=.93, bottom=.105)
    save(fig, "fig4_transfer")


def confusion():
    c = load("combined")
    m, names, top = np.array(c["confusion"]), [nice(n) for n in c["labels"]], c["models"]["Proposed"]["top3_by_crop"]
    fig, (ax, bx) = plt.subplots(1, 2, figsize=(TWO, 2.75), gridspec_kw={"width_ratios": [1.15, 1]})
    ramp = matplotlib.colors.LinearSegmentedColormap.from_list("b", ["#ffffff", "#cce3fd", "#6aabf1", "#1757ac"])
    ax.imshow(m, cmap=ramp, vmin=0, vmax=60, aspect="auto")
    for i in range(7):
        for j in range(7):
            if m[i, j]:
                ax.text(j, i, m[i, j], ha="center", va="center", color="white" if m[i, j] > 30 else INK, fontsize=7.5)
    ax.set_xticks(range(7), names, rotation=28, ha="right", rotation_mode="anchor"); ax.set_yticks(range(7), names)
    ax.set_xticks(np.arange(-.5, 7), minor=True); ax.set_yticks(np.arange(-.5, 7), minor=True)
    ax.grid(which="minor", color="#ececec", lw=.6); ax.tick_params(which="minor", length=0); ax.tick_params(axis="x", colors=INK)
    ax.set(xlabel="Predicted", ylabel="Actual"); ax.set_title("(a) 420 held-out rows of the data set")
    rows = sorted(top, key=lambda k: top[k][0] / top[k][1])
    share = [100 * top[k][0] / top[k][1] for k in rows]
    bx.barh(range(7), share, height=.56, color=BLUE)
    for i, k in enumerate(rows):
        bx.text(share[i] - 1.5, i, f"{top[k][0]} of {top[k][1]}", va="center", ha="right", fontsize=7, color="white")
    bx.axvline(300 / 7, color="#8a8a8a", lw=.9, ls=(0, (3, 2)), zorder=0)
    bx.text(300 / 7 + 1, 6.62, "chance (3 of 7)", fontsize=6.6, color=SOFT, va="center")
    bx.set_yticks(range(7), [nice(k) for k in rows]); bx.set(xlim=(0, 102), ylim=(-.5, 6.9), xlabel="Recorded millet among the top 3 (%)"); bx.set_xticks([0, 25, 50, 75, 100])
    bx.grid(axis="x", color=GRID, lw=.5); bx.set_axisbelow(True); bx.set_title("(b) 100 real places never trained on")
    fig.subplots_adjust(left=.105, right=.985, top=.92, bottom=.205, wspace=.24)
    save(fig, "fig5_confusion")


def reading():
    r = load("fertilizer")["reading_error"]["india_shc_ahmedpur_latur_mh"]
    raw, good = r["raw_products"], r["converted_products"]["Pearl Millet"]
    names = ["Urea", "10-26-26", "17-17-17", "14-35-14", "DAP", "28-28"]
    fig, ax = plt.subplots(figsize=(ONE, 2.5))
    y = np.arange(len(names))[::-1]
    a, b = [100 * raw.get(n, 0) for n in names], [100 * good.get(n, 0) for n in names]
    ax.barh(y + .2, a, height=.34, color=ORANGE); ax.barh(y - .2, b, height=.34, color=BLUE)
    for yy, u, v in zip(y, a, b):
        ax.text(u + 1.2, yy + .2, f"{u:.0f}" if u >= 1 or u == 0 else f"{u:.1f}", va="center", fontsize=6.8)
        ax.text(v + 1.2, yy - .2, f"{v:.0f}" if v >= 1 or v == 0 else f"{v:.1f}", va="center", fontsize=6.8)
    ax.set_yticks(y, names); ax.set(xlim=(0, 92), ylim=(-.6, 5.6), xlabel="Share of soil samples (%)")
    ax.grid(axis="x", color=GRID, lw=.5); ax.set_axisbelow(True)
    fig.legend(handles=[Line2D([], [], marker="s", ls="", color=ORANGE, ms=5.5, label="Soil test read as the need"), Line2D([], [], marker="s", ls="", color=BLUE, ms=5.5, label="Soil test turned into a need")],
               loc="upper center", ncol=2, fontsize=7, bbox_to_anchor=(.52, 1.01), handletextpad=.1, columnspacing=1)
    fig.subplots_adjust(left=.16, right=.985, top=.9, bottom=.15)
    save(fig, "fig6_reading")


if __name__ == "__main__":
    for f in (places_map, workflow, weather, transfer, confusion, reading):
        f()
    print(sorted(p.name for p in FIG.glob("*.png")))
