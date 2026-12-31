import json
import threading
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from django.conf import settings

_model_lock = threading.Lock()
_cached_model = None

FEATURE_COLUMNS = ["Year", "District", "Crop", "Area"]

# Fallback metadata derived from the inspected crop_yield_model.pkl
# (used on pages before the 95 MB model is lazily loaded into memory).
DEFAULT_MODEL_INFO = {
    "algorithm": "RandomForestRegressor",
    "n_estimators": 100,
    "feature_columns": FEATURE_COLUMNS,
    "target_column": "Productivity",
    "year_range": "1952 – 2023",
    "district_range": "0 – 13 (14 codes)",
    "crop_range": "0 – 21 (22 codes)",
    "area_range": "1 – 211,339+",
    "feature_importances": [
        {"name": "Crop", "value": 45.9},
        {"name": "Year", "value": 34.2},
        {"name": "Area", "value": 15.1},
        {"name": "District", "value": 4.8},
    ],
}


def get_model():
    """Load and cache the trained RandomForestRegressor in memory (thread-safe)."""
    global _cached_model
    if _cached_model is not None:
        return _cached_model

    with _model_lock:
        if _cached_model is None:
            model_path = Path(settings.MODEL_PATH)
            if not model_path.exists():
                raise FileNotFoundError(
                    f"Trained model file not found at: {model_path}"
                )
            _cached_model = joblib.load(model_path)
    return _cached_model


def load_label_mappings():
    """Read editable District and Crop code-to-label mappings from JSON."""
    mappings_path = Path(settings.LABEL_MAPPINGS_PATH)
    if not mappings_path.exists():
        return (
            {str(i): f"District {i}" for i in range(14)},
            {str(i): f"Crop {i}" for i in range(22)},
        )

    with mappings_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    districts = data.get("districts", {})
    crops = data.get("crops", {})
    return districts, crops


def _sorted_choices(mapping: dict, prefix: str):
    items = sorted(mapping.items(), key=lambda kv: int(kv[0]))
    choices = []
    for code, label in items:
        if label.strip().lower() == f"{prefix.lower()} {code}":
            display = f"{label}"
        else:
            display = f"{label} (code {code})"
        choices.append((int(code), display))
    return choices


def get_district_choices():
    districts, _ = load_label_mappings()
    return _sorted_choices(districts, "District")


def get_crop_choices():
    _, crops = load_label_mappings()
    return _sorted_choices(crops, "Crop")


def get_district_label(code: int) -> str:
    districts, _ = load_label_mappings()
    return districts.get(str(code), f"District {code}")


def get_crop_label(code: int) -> str:
    _, crops = load_label_mappings()
    return crops.get(str(code), f"Crop {code}")


def get_model_info():
    """Return model metadata, using live cached attributes when already loaded."""
    if _cached_model is None:
        return DEFAULT_MODEL_INFO

    model = _cached_model
    names = list(getattr(model, "feature_names_in_", FEATURE_COLUMNS))
    importances = getattr(model, "feature_importances_", None)
    if importances is not None and len(importances) == len(names):
        ranked = sorted(
            [
                {"name": name, "value": round(float(val) * 100, 1)}
                for name, val in zip(names, importances)
            ],
            key=lambda item: item["value"],
            reverse=True,
        )
    else:
        ranked = DEFAULT_MODEL_INFO["feature_importances"]

    return {
        **DEFAULT_MODEL_INFO,
        "algorithm": type(model).__name__,
        "n_estimators": len(getattr(model, "estimators_", []))
        or DEFAULT_MODEL_INFO["n_estimators"],
        "feature_columns": names,
        "feature_importances": ranked,
    }


def predict_productivity(year: int, district: int, crop: int, area: float) -> dict:
    """Run prediction on the trained model and summarize per-tree outputs."""
    model = get_model()
    input_df = pd.DataFrame(
        [[int(year), int(district), int(crop), float(area)]],
        columns=FEATURE_COLUMNS,
    )

    prediction = float(model.predict(input_df)[0])

    # Collect individual tree predictions for ensemble spread summary
    if hasattr(model, "estimators_") and model.estimators_:
        raw_values = input_df.to_numpy(dtype=np.float64)
        tree_preds = np.array(
            [float(est.predict(raw_values)[0]) for est in model.estimators_],
            dtype=np.float64,
        )
        tree_min = float(np.min(tree_preds))
        tree_max = float(np.max(tree_preds))
        tree_median = float(np.median(tree_preds))
        tree_std = float(np.std(tree_preds))
    else:
        tree_min = prediction
        tree_max = prediction
        tree_median = prediction
        tree_std = 0.0

    return {
        "prediction": round(prediction, 2),
        "tree_min": round(tree_min, 2),
        "tree_max": round(tree_max, 2),
        "tree_median": round(tree_median, 2),
        "tree_std": round(tree_std, 2),
    }
