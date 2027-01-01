"""ONNX-only crop recommendation inference (Android-ready shape)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Dict, List, Mapping, Sequence, Tuple, Union

import numpy as np
import onnxruntime as ort

_ROOT = Path(__file__).resolve().parents[1]
_ART = _ROOT / "artifacts"

# Hindi names for the model's labels (shown next to the English name).
CROP_NAMES_HI: Dict[str, str] = {
    "barnyard_millet": "सांवा",
    "finger_millet": "रागी (मडुआ)",
    "foxtail_millet": "कंगनी (काकुन)",
    "kodo_millet": "कोदो",
    "little_millet": "कुटकी",
    "pearl_millet": "बाजरा",
    "proso_millet": "चीना",
}


# Where the values come from. "guide": looked up (Google, a guide book), so they describe a crop, not a field.
VALUE_SOURCES = ("field", "guide")

INPUT_NAMES_HI = {"N": "N", "P": "P", "K": "K", "pH": "pH", "Temperature": "तापमान", "Humidity": "हवा में नमी", "Rainfall": "बारिश"}


def crop_name_hi(label: str) -> str:
    """Hindi name of a crop label; falls back to the label itself."""
    return CROP_NAMES_HI.get(label, label)


def _number(name: str, value: object) -> float:
    """The value as a number; None (not measured) becomes NaN."""
    if value is None:
        return math.nan
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        raise ValueError(f"{name} is not a number: {value!r}")
    return number


class CropRecommendationModel:
    """Pilot-ready crop recommender using artifacts/schema + ONNX."""

    def __init__(self, artifacts_dir: Path | None = None) -> None:
        art = Path(artifacts_dir) if artifacts_dir else _ART
        self.schema = json.loads((art / "schema.json").read_text(encoding="utf-8"))
        self.labels = {
            int(k): v for k, v in json.loads((art / "labels.json").read_text(encoding="utf-8")).items()
        }
        self.feature_order: List[str] = list(self.schema["feature_order"])
        model_name = self.schema.get("android", {}).get("model_file", "crop_recommendation_v1.onnx")
        self.session = ort.InferenceSession(
            str(art / model_name),
            providers=["CPUExecutionProvider"],
        )
        self._input = self.session.get_inputs()[0].name
        self.npk_units = self.schema["npk_units"]
        self.limits: Dict[str, List[float]] = self.schema["input_checks"]["limits"]
        self.seen: Dict[str, List[float]] = self.schema["input_checks"]["seen"]
        self.ranges: Dict[str, Dict[str, List[float]]] = self.schema["train"]["published_ranges"]

    def _vector(self, features: Mapping[str, float]) -> np.ndarray:
        """One row for the model. N, P, K count only as a fertilizer dose: soil readings are left empty."""
        missing = [f for f in self.feature_order if f not in features]
        if missing:
            raise KeyError(f"Missing features: {missing}")
        unit = features.get("npk_unit") or self.npk_units["model"]
        if unit not in self.npk_units["to_model"]:
            raise ValueError(f"Unknown npk_unit {unit!r}; use one of {list(self.npk_units['to_model'])}")
        soil = unit != self.npk_units["model"]
        value = {f: _number(f, features[f]) for f in self.feature_order}
        for f, (low, high) in self.limits.items():
            if value[f] < low or value[f] > high:
                raise ValueError(f"{f} = {value[f]:g} cannot be right: it must be between {low:g} and {high:g}")
        if all(math.isnan(value[f]) for f in self.limits):
            raise ValueError(f"Nothing to base a recommendation on: give at least one of {', '.join(self.limits)}")
        row = [np.nan if soil and f in self.npk_units["largest_dose"] else value[f] for f in self.feature_order]
        return np.asarray([row], dtype=np.float32)

    def _warnings(self, x: np.ndarray) -> Tuple[List[str], List[str]]:
        """Why to trust the answer less, in English and Hindi. Empty for an ordinary field."""
        english, hindi = [], []
        for f, value in zip(self.feature_order, x[0].tolist()):
            if f not in self.seen:
                continue
            (low, high), name = self.seen[f], INPUT_NAMES_HI[f]
            if math.isnan(value):
                english.append(f"No value for {f}: a typical value was used, so the answer is less certain.")
                hindi.append(f"{name} की वैल्यू नहीं दी: एक आम वैल्यू मानी गई है, इसलिए नतीजा कम पक्का है.")
            elif not low <= value <= high:
                english.append(f"{f} {value:g} is outside {low:g} to {high:g}, the range of nearly all places this model "
                               "knows. These millets may not suit this place.")
                hindi.append(f"{name} {value:g}, {low:g} से {high:g} के बाहर है. मॉडल ने ऐसी जगहें लगभग नहीं देखीं: "
                             "हो सकता है ये मिलेट यहाँ ठीक न हों.")
        return english, hindi

    def _outside(self, features: Mapping[str, float]) -> Dict[str, List[str]]:
        """Per millet, the given inputs that lie outside its published range. A soil reading of N, P, K is not judged."""
        soil = (features.get("npk_unit") or self.npk_units["model"]) != self.npk_units["model"]
        value = {f: _number(f, features[f]) for f in self.feature_order
                 if features[f] is not None and not (soil and f in self.npk_units["largest_dose"])}
        return {crop: [f for f, v in value.items() if not r[f][0] <= v <= r[f][1]] for crop, r in self.ranges.items()}

    def _no_fit_warning(self, features: Mapping[str, float], crop: str, outside: List[str]) -> Tuple[str, str]:
        """Looked-up values that fit no millet: name the nearest one and what does not fit it."""
        def gaps(names: Mapping[str, str], template: str) -> str:
            return ", ".join(template.format(names.get(f, f), float(features[f]), *self.ranges[crop][f]) for f in outside)
        return (f"No millet's published range fits all of these values, so this is the model's own answer. Nearest: "
                f"{crop.replace('_', ' ')}, except {gaps({}, '{} {:g} (range {:g} to {:g})')}.",
                f"ये सभी वैल्यू किसी भी मिलेट की प्रकाशित रेंज में नहीं आतीं, इसलिए यह मॉडल का अपना जवाब है. सबसे पास: "
                f"{crop_name_hi(crop)}, सिवाय {gaps(INPUT_NAMES_HI, '{} {:g} (रेंज {:g} से {:g})')}.")

    def _npk_used(self, x: np.ndarray) -> bool:
        """The model itself skips N, P, K unless all three can be a dose (0 to the largest recommended one)."""
        value = dict(zip(self.feature_order, x[0]))
        return all(0 <= value[f] <= largest for f, largest in self.npk_units["largest_dose"].items())

    def predict_one(
        self, features: Mapping[str, float]
    ) -> Dict[str, Union[int, str, float, Dict[str, float]]]:
        """`recommended` is the answer to show: the 2 likeliest millets. With value_source "guide" it is every
        millet whose published range fits all the values, likeliest first (if none fits: the 2 likeliest), and
        `near_range` adds the millets that miss by a single input: published guides differ by about that much."""
        source = features.get("value_source") or "field"
        if source not in VALUE_SOURCES:
            raise ValueError(f"Unknown value_source {source!r}; use one of {list(VALUE_SOURCES)}")
        x = self._vector(features)
        outs = self.session.run(None, {self._input: x})
        label_id = int(np.asarray(outs[0]).reshape(-1)[0])
        probs_raw = np.asarray(outs[1])
        probs = probs_raw[0] if probs_raw.ndim == 2 else probs_raw
        prob_map = {self.labels[i]: float(probs[i]) for i in range(len(self.labels))}
        ranked = sorted(prob_map.items(), key=lambda item: item[1], reverse=True)
        crop = self.labels[label_id]
        warnings, warnings_hi = self._warnings(x)
        shown = ranked[:2]
        fits: List[str] = []
        near: List[Dict] = []
        if source == "guide":
            outside = self._outside(features)
            fits = [name for name, _ in ranked if not outside[name]]
            if fits:
                shown = [(name, prob_map[name]) for name in fits]
                near = [{"crop": name, "crop_hi": crop_name_hi(name), "probability": prob, "input": f,
                         "value": float(features[f]), "low": self.ranges[name][f][0], "high": self.ranges[name][f][1]}
                        for name, prob in ranked if len(outside[name]) == 1 for f in outside[name]]
                crop = fits[0]
                label_id = next(i for i, name in self.labels.items() if name == crop)
            else:
                nearest = min(prob_map, key=lambda name: (len(outside[name]), -prob_map[name]))
                english, hindi = self._no_fit_warning(features, nearest, outside[nearest])
                warnings, warnings_hi = [english, *warnings], [hindi, *warnings_hi]
        return {
            "crop_id": label_id,
            "crop": crop,
            "crop_hi": crop_name_hi(crop),
            "confidence": float(prob_map[self.labels[label_id]]),
            "probabilities": dict(ranked),
            "recommended": [
                {"crop": name, "crop_hi": crop_name_hi(name), "probability": prob} for name, prob in shown
            ],
            "value_source": source,
            "fits_published_range": fits,
            "near_range": near,
            "top3": [
                {"crop": name, "crop_hi": crop_name_hi(name), "probability": prob}
                for name, prob in ranked[:3]
            ],
            "names_hi": {name: crop_name_hi(name) for name, _ in ranked},
            "npk_used": self._npk_used(x),
            "warnings": warnings,
            "warnings_hi": warnings_hi,
            "model_version": self.schema.get("version"),
        }

    def predict_many(self, rows: Sequence[Mapping[str, float]]) -> List[Dict]:
        return [self.predict_one(row) for row in rows]


def demo() -> None:
    model = CropRecommendationModel()
    sample = {
        "N": 90,
        "P": 42,
        "K": 43,
        "pH": 6.5,
        "Temperature": 20.9,
        "Humidity": 82.0,
        "Rainfall": 202.9,
    }
    print(json.dumps(model.predict_one(sample), indent=2, ensure_ascii=False))


def main() -> None:
    parser = argparse.ArgumentParser(description="Recommend a crop from soil/weather features.")
    parser.add_argument("--n", type=float)
    parser.add_argument("--p", type=float)
    parser.add_argument("--k", type=float)
    parser.add_argument("--ph", type=float)
    parser.add_argument("--temperature", type=float)
    parser.add_argument("--humidity", type=float)
    parser.add_argument("--rainfall", type=float)
    parser.add_argument("--source", choices=VALUE_SOURCES, default="field",
                        help="guide: the values were looked up (Google, a guide book), not measured at a field")
    parser.add_argument("--artifacts", type=Path, default=_ART)
    args = parser.parse_args()

    values = {
        "N": args.n,
        "P": args.p,
        "K": args.k,
        "pH": args.ph,
        "Temperature": args.temperature,
        "Humidity": args.humidity,
        "Rainfall": args.rainfall,
    }
    if hasattr(sys.stdout, "reconfigure"):  # Hindi names also when Windows saves the output to a file
        sys.stdout.reconfigure(encoding="utf-8")
    missing = [f"--{name.lower()}" for name, v in values.items() if v is None]
    if len(missing) == len(values):
        print("No values given: this is an example field, not yours.", file=sys.stderr)
        demo()
        return
    if missing:
        parser.error(f"missing values: {' '.join(missing)}")

    model = CropRecommendationModel(args.artifacts)
    try:
        print(json.dumps(model.predict_one({**values, "value_source": args.source}), indent=2, ensure_ascii=False))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
