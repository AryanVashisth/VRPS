"""Clean india_crop_recommendation_npk.csv for module 03.

Steps
1. Drop missing values, exact duplicates, and agronomically impossible values.
2. Per crop, drop outliers outside 1.5 * IQR on any feature.
3. Drop "overlap" samples: rows whose conditions fit another millet as well as
   (or better than) their own label. Found with out-of-fold Random Forest
   probabilities plus k-nearest-neighbour agreement, so no row judges itself.
4. Balance classes by downsampling to the smallest class.

Writes data/processed/crop_recommendation_v2_clean.csv and prints:
- CV accuracy on the cleaned data, and
- an honest check: model trained on cleaned rows, tested on raw rows it never saw.

Run:  python scripts/clean_dataset.py
"""
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, top_k_accuracy_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, cross_val_score, train_test_split
from sklearn.neighbors import KNeighborsClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "india_crop_recommendation_npk.csv"
OUT = ROOT / "data" / "processed" / "crop_recommendation_v2_clean.csv"
FEATURES = ["N", "P", "K", "pH", "Temperature", "Humidity", "Rainfall"]
SEED = 42
MIN_TRUE_PROB = 0.70  # keep a row only if out-of-fold models are this sure of its label

# Physically valid ranges (mg/kg for NPK, degC, %, mm)
VALID = {"N": (0, 300), "P": (0, 200), "K": (0, 300), "pH": (3.5, 9.5),
         "Temperature": (5, 48), "Humidity": (10, 100), "Rainfall": (100, 3500)}


def basic_clean(df):
    df = df.dropna().drop_duplicates()
    df["label"] = df["label"].str.strip().str.lower()
    for c, (lo, hi) in VALID.items():
        df = df[df[c].between(lo, hi)]
    return df


def drop_iqr_outliers(df):
    keep = pd.Series(True, index=df.index)
    for _, g in df.groupby("label"):
        q1, q3 = g[FEATURES].quantile(0.25), g[FEATURES].quantile(0.75)
        iqr = q3 - q1
        ok = ((g[FEATURES] >= q1 - 1.5 * iqr) & (g[FEATURES] <= q3 + 1.5 * iqr)).all(axis=1)
        keep[g.index] = ok
    return df[keep]


def drop_overlap(df):
    X, y = df[FEATURES].to_numpy(), df["label"].to_numpy(dtype=object)
    probs = np.zeros(len(df))
    knn_ok = np.ones(len(df), dtype=bool)
    for rep in range(3):  # repeat with different folds for stability
        cv = StratifiedKFold(5, shuffle=True, random_state=SEED + rep)
        rf = RandomForestClassifier(400, random_state=SEED + rep, n_jobs=-1)
        p = cross_val_predict(rf, X, y, cv=cv, method="predict_proba")
        classes = np.sort(np.unique(y))
        probs += p[np.arange(len(y)), np.searchsorted(classes, y)] / 3
        knn = make_pipeline(StandardScaler(), KNeighborsClassifier(7))
        knn_ok &= cross_val_predict(knn, X, y, cv=cv) == y
    return df[(probs >= MIN_TRUE_PROB) & knn_ok]


def balance(df):
    n = df["label"].value_counts().min()
    return df.groupby("label", group_keys=False).sample(n=n, random_state=SEED)


def clean(df):
    df = basic_clean(df.copy())
    df = drop_iqr_outliers(df)
    df = drop_overlap(df)
    return balance(df)


def main():
    raw = pd.read_csv(RAW)
    print(f"Raw rows: {len(raw)}")

    # Honest check first: hold out 20% of RAW rows, clean only the rest.
    tr, te = train_test_split(raw, test_size=0.2, stratify=raw["label"], random_state=SEED)
    tr_clean = clean(tr)
    rf = RandomForestClassifier(500, random_state=SEED, n_jobs=-1).fit(tr_clean[FEATURES], tr_clean["label"])
    pred = rf.predict(te[FEATURES])
    print(f"\n[Honest] trained on cleaned, tested on unseen RAW rows: {accuracy_score(te['label'], pred):.4f}")
    print(f"[Honest] top-3 accuracy on unseen RAW rows:            "
          f"{top_k_accuracy_score(te['label'], rf.predict_proba(te[FEATURES]), k=3, labels=rf.classes_):.4f}")

    # Full cleaned dataset
    out = clean(raw)
    out = out.sort_values("label").reset_index(drop=True)
    out.insert(len(out.columns), "sample_id", [f"CR2_{i:05d}" for i in range(len(out))])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT, index=False)
    print(f"\nCleaned rows: {len(out)}  ({len(out)//out['label'].nunique()} per crop) -> {OUT}")

    cv = StratifiedKFold(5, shuffle=True, random_state=SEED)
    acc = cross_val_score(RandomForestClassifier(500, random_state=SEED, n_jobs=-1),
                          out[FEATURES], out["label"], cv=cv)
    print(f"5-fold CV accuracy on cleaned data: {acc.mean():.4f} (+/- {acc.std():.4f})")


if __name__ == "__main__":
    main()
