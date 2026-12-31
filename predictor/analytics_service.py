import json
import math
import threading
from pathlib import Path

import numpy as np
import pandas as pd
from django.conf import settings
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

from .ml_service import FEATURE_COLUMNS, get_model, get_model_info

_cache_lock = threading.Lock()
_dataset_cache = {
    "path": None,
    "mtime": None,
    "df": None,
    "district_map": {},
    "crop_map": {},
    "has_production": False,
    "meta": {},
}
_metrics_cache = {
    "path": None,
    "mtime": None,
    "result": None,
}

# Flexible aliases to recognize common Kerala Crop Statistics CSV headers
COLUMN_ALIASES = {
    "Year": ["year", "crop_year", "crop year", "yr"],
    "District": ["district", "district_name", "district name", "dist"],
    "Crop": ["crop", "crop_name", "crop name", "commodity"],
    "Area": ["area", "area_ha", "area (ha)", "area_hectares", "cultivated area"],
    "Productivity": [
        "productivity",
        "yield",
        "crop_productivity",
        "yield_kg_ha",
        "yield (kg/ha)",
        "productivity (kg/ha)",
    ],
    "Production": [
        "production",
        "prod",
        "total_production",
        "production_tonnes",
        "production (tonnes)",
    ],
}


def find_dataset_path() -> Path | None:
    """Locate an existing Kerala Crop Statistics CSV in the project."""
    configured = Path(settings.DATASET_PATH)
    if configured.is_file():
        return configured

    candidates = []
    data_dir = Path(settings.DATA_DIR)
    if data_dir.is_dir():
        candidates.extend(sorted(data_dir.glob("*.csv")))
    candidates.extend(sorted(Path(settings.BASE_DIR).glob("*.csv")))

    if not candidates:
        return None
    # Prefer files mentioning kerala/crop if multiple exist
    for p in candidates:
        lower = p.name.lower()
        if "kerala" in lower or "crop" in lower or "yield" in lower:
            return p
    return candidates[0]


def _resolve_columns(raw_columns):
    norm = {str(c).strip().lower(): c for c in raw_columns}
    resolved = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in norm:
                resolved[canonical] = norm[alias]
                break
    return resolved


def _clear_caches():
    with _cache_lock:
        _dataset_cache.update(
            {
                "path": None,
                "mtime": None,
                "df": None,
                "district_map": {},
                "crop_map": {},
                "has_production": False,
                "meta": {},
            }
        )
        _metrics_cache.update({"path": None, "mtime": None, "result": None})


def _sync_label_mappings(district_map: dict, crop_map: dict):
    """Update predictor/label_mappings.json with real CSV names when available."""
    if not district_map and not crop_map:
        return
    mappings_path = Path(settings.LABEL_MAPPINGS_PATH)
    payload = {
        "_note": "Auto-populated from the uploaded/detected Kerala Crop Statistics CSV.",
        "districts": {str(k): str(v) for k, v in sorted(district_map.items())},
        "crops": {str(k): str(v) for k, v in sorted(crop_map.items())},
    }
    mappings_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def save_uploaded_dataset(uploaded_file) -> dict:
    """Validate and save an uploaded CSV dataset into settings.DATA_DIR."""
    name = (uploaded_file.name or "").lower()
    if not name.endswith(".csv"):
        raise ValueError("Please upload a valid .csv file.")

    # Quick parse test before persisting
    preview_bytes = uploaded_file.read()
    if not preview_bytes:
        raise ValueError("The uploaded CSV file is empty.")

    from io import BytesIO

    try:
        test_df = pd.read_csv(BytesIO(preview_bytes))
    except Exception as exc:
        raise ValueError(f"Could not read CSV file: {exc}") from exc

    resolved = _resolve_columns(test_df.columns)
    required = ["Year", "District", "Crop", "Area", "Productivity"]
    missing = [col for col in required if col not in resolved]
    if missing:
        found = ", ".join(str(c) for c in test_df.columns)
        raise ValueError(
            f"CSV is missing required column(s): {', '.join(missing)}. "
            f"Found columns: {found}"
        )

    data_dir = Path(settings.DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    target = Path(settings.DATASET_PATH)
    target.write_bytes(preview_bytes)

    _clear_caches()
    loaded = load_dataset(sync_labels=True)
    if loaded is None or loaded["df"].empty:
        raise ValueError("CSV loaded, but contained no valid rows after cleaning.")

    return {
        "filename": target.name,
        "rows": int(len(loaded["df"])),
        "dropped_rows": int(loaded["meta"].get("dropped_rows", 0)),
        "districts": len(loaded["district_map"]),
        "crops": len(loaded["crop_map"]),
    }


def _encode_category(series: pd.Series, prefix: str):
    cleaned = series.astype(str).str.strip()
    numeric = pd.to_numeric(cleaned, errors="coerce")
    # If all non-null values are already integer codes, preserve them
    if numeric.notna().all() and ((numeric % 1) == 0).all():
        codes = numeric.astype(int)
        # Load any existing human-friendly labels if present
        mappings_path = Path(settings.LABEL_MAPPINGS_PATH)
        existing = {}
        if mappings_path.is_file():
            try:
                raw_json = json.loads(mappings_path.read_text(encoding="utf-8"))
                key = "districts" if prefix == "District" else "crops"
                existing = {int(k): str(v) for k, v in raw_json.get(key, {}).items()}
            except Exception:
                existing = {}
        label_map = {
            int(c): existing.get(int(c), f"{prefix} {int(c)}")
            for c in sorted(codes.unique())
        }
        labels = codes.map(label_map)
        return codes, labels, label_map, False

    # Otherwise encode alphabetically (matching sklearn LabelEncoder behavior)
    unique_labels = sorted(cleaned.unique())
    label_to_code = {lbl: idx for idx, lbl in enumerate(unique_labels)}
    code_to_label = {idx: lbl for lbl, idx in label_to_code.items()}
    codes = cleaned.map(label_to_code).astype(int)
    return codes, cleaned, code_to_label, True


def load_dataset(sync_labels: bool = False):
    """Load, clean, normalize, and cache the Kerala Crop Statistics CSV."""
    path = find_dataset_path()
    if path is None:
        return None

    mtime = path.stat().st_mtime
    with _cache_lock:
        if (
            _dataset_cache["path"] == str(path)
            and _dataset_cache["mtime"] == mtime
            and _dataset_cache["df"] is not None
        ):
            return _dataset_cache

    raw = pd.read_csv(path)
    total_raw_rows = len(raw)
    resolved = _resolve_columns(raw.columns)
    required = ["Year", "District", "Crop", "Area", "Productivity"]
    missing = [col for col in required if col not in resolved]
    if missing:
        return {
            "df": pd.DataFrame(),
            "district_map": {},
            "crop_map": {},
            "has_production": False,
            "meta": {
                "filename": path.name,
                "path": str(path),
                "error": f"Missing required columns: {', '.join(missing)}. "
                f"Found: {', '.join(str(c) for c in raw.columns)}",
            },
        }

    df = pd.DataFrame()
    df["Year"] = pd.to_numeric(raw[resolved["Year"]], errors="coerce")
    df["District_Raw"] = raw[resolved["District"]]
    df["Crop_Raw"] = raw[resolved["Crop"]]
    df["Area"] = pd.to_numeric(raw[resolved["Area"]], errors="coerce")
    df["Productivity"] = pd.to_numeric(raw[resolved["Productivity"]], errors="coerce")

    has_production = "Production" in resolved
    if has_production:
        df["Production"] = pd.to_numeric(raw[resolved["Production"]], errors="coerce")
    else:
        df["Production"] = np.nan

    # Drop invalid/missing core values
    df = df.dropna(subset=["Year", "District_Raw", "Crop_Raw", "Area", "Productivity"])
    df = df[(df["Area"] >= 0) & (df["Productivity"] >= 0)].copy()
    df["Year"] = df["Year"].astype(int)
    df["District_Raw"] = df["District_Raw"].astype(str).str.strip()
    df["Crop_Raw"] = df["Crop_Raw"].astype(str).str.strip()
    df = df[(df["District_Raw"] != "") & (df["Crop_Raw"] != "")].copy()

    # Fill missing Production safely from Area * Productivity only if column missing or NaN
    if not has_production:
        df["Production"] = df["Area"] * df["Productivity"]
    else:
        df["Production"] = df["Production"].fillna(0.0)

    d_codes, d_labels, d_map, d_is_text = _encode_category(
        df["District_Raw"], "District"
    )
    c_codes, c_labels, c_map, c_is_text = _encode_category(df["Crop_Raw"], "Crop")
    df["District_Code"] = d_codes.values
    df["District"] = d_labels.values
    df["Crop_Code"] = c_codes.values
    df["Crop"] = c_labels.values

    if sync_labels and (d_is_text or c_is_text):
        _sync_label_mappings(d_map, c_map)

    dropped_rows = max(0, total_raw_rows - len(df))
    meta = {
        "filename": path.name,
        "path": str(path),
        "raw_rows": int(total_raw_rows),
        "clean_rows": int(len(df)),
        "dropped_rows": int(dropped_rows),
        "production_source": "CSV Production column"
        if has_production
        else "Derived (Area × Productivity)",
        "year_min": int(df["Year"].min()) if not df.empty else None,
        "year_max": int(df["Year"].max()) if not df.empty else None,
        "labels_are_text": bool(d_is_text or c_is_text),
    }

    payload = {
        "path": str(path),
        "mtime": mtime,
        "df": df,
        "district_map": d_map,
        "crop_map": c_map,
        "has_production": has_production,
        "meta": meta,
    }
    with _cache_lock:
        _dataset_cache.update(payload)
    return payload


def _safe_float(val, digits=2):
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return 0.0
        return round(f, digits)
    except Exception:
        return 0.0


def build_dashboard_payload(
    year_filter: str = "",
    district_filter: str = "",
    crop_filter: str = "",
    search_query: str = "",
) -> dict:
    """Compute filtered KPIs, chart datasets, and top/lowest rankings."""
    loaded = load_dataset()
    if loaded is None:
        return {
            "dataset_available": False,
            "dataset_error": "",
            "dataset_meta": {
                "expected_path": str(settings.DATASET_PATH),
                "path": "",
                "production_source": "",
            },
            "filters": {
                "years": [],
                "districts": [],
                "crops": [],
                "selected": {
                    "year": year_filter,
                    "district": district_filter,
                    "crop": crop_filter,
                    "q": search_query,
                },
            },
            "kpis": {
                "total_records": 0,
                "total_districts": 0,
                "total_crops": 0,
                "avg_productivity": 0.0,
            },
            "charts": {
                "yearly": {"labels": [], "values": []},
                "crop_comparison": {"labels": [], "values": []},
                "district_production": {"labels": [], "values": []},
                "crop_distribution": {"labels": [], "values": []},
            },
            "analysis": {
                "top_crops": [],
                "lowest_crops": [],
                "highest_district": None,
                "district_crop_performance": [],
            },
        }

    if loaded["meta"].get("error"):
        return {
            "dataset_available": False,
            "dataset_error": loaded["meta"]["error"],
            "dataset_meta": loaded["meta"],
            "filters": {
                "years": [],
                "districts": [],
                "crops": [],
                "selected": {
                    "year": year_filter,
                    "district": district_filter,
                    "crop": crop_filter,
                    "q": search_query,
                },
            },
            "kpis": {
                "total_records": 0,
                "total_districts": 0,
                "total_crops": 0,
                "avg_productivity": 0.0,
            },
            "charts": {
                "yearly": {"labels": [], "values": []},
                "crop_comparison": {"labels": [], "values": []},
                "district_production": {"labels": [], "values": []},
                "crop_distribution": {"labels": [], "values": []},
            },
            "analysis": {
                "top_crops": [],
                "lowest_crops": [],
                "highest_district": None,
                "district_crop_performance": [],
            },
        }

    base_df = loaded["df"]
    all_years = sorted(int(y) for y in base_df["Year"].unique())
    all_districts = sorted(str(d) for d in base_df["District"].unique())
    all_crops = sorted(str(c) for c in base_df["Crop"].unique())

    df = base_df
    if year_filter and str(year_filter).strip().isdigit():
        df = df[df["Year"] == int(year_filter)]
    if district_filter and district_filter.strip():
        df = df[df["District"] == district_filter.strip()]
    if crop_filter and crop_filter.strip():
        df = df[df["Crop"] == crop_filter.strip()]
    if search_query and search_query.strip():
        q = search_query.strip().lower()
        df = df[
            df["Crop"].str.lower().str.contains(q, regex=False)
            | df["District"].str.lower().str.contains(q, regex=False)
        ]

    if df.empty:
        return {
            "dataset_available": True,
            "dataset_error": "",
            "dataset_meta": loaded["meta"],
            "no_matches": True,
            "filters": {
                "years": all_years,
                "districts": all_districts,
                "crops": all_crops,
                "selected": {
                    "year": year_filter,
                    "district": district_filter,
                    "crop": crop_filter,
                    "q": search_query,
                },
            },
            "kpis": {
                "total_records": 0,
                "total_districts": 0,
                "total_crops": 0,
                "avg_productivity": 0.0,
            },
            "charts": {
                "yearly": {"labels": [], "values": []},
                "crop_comparison": {"labels": [], "values": []},
                "district_production": {"labels": [], "values": []},
                "crop_distribution": {"labels": [], "values": []},
            },
            "analysis": {
                "top_crops": [],
                "lowest_crops": [],
                "highest_district": None,
                "district_crop_performance": [],
            },
        }

    # 1. KPIs
    kpis = {
        "total_records": int(len(df)),
        "total_districts": int(df["District"].nunique()),
        "total_crops": int(df["Crop"].nunique()),
        "avg_productivity": _safe_float(df["Productivity"].mean(), 2),
    }

    # 2. Year-wise Productivity Trend (Line Chart)
    yearly_series = df.groupby("Year")["Productivity"].mean().sort_index()
    yearly_chart = {
        "labels": [int(y) for y in yearly_series.index],
        "values": [_safe_float(v, 2) for v in yearly_series.values],
    }

    # 3. Crop-wise Productivity Comparison (Bar Chart)
    crop_prod_series = (
        df.groupby("Crop")["Productivity"].mean().sort_values(ascending=False)
    )
    crop_chart = {
        "labels": [str(c) for c in crop_prod_series.index],
        "values": [_safe_float(v, 2) for v in crop_prod_series.values],
    }

    # 4. District-wise Production Analysis
    dist_production_series = (
        df.groupby("District")["Production"].sum().sort_values(ascending=False)
    )
    district_chart = {
        "labels": [str(d) for d in dist_production_series.index],
        "values": [_safe_float(v, 2) for v in dist_production_series.values],
    }

    # 5. Crop Distribution (Pie Chart — top 10 crops + "Others" for readability)
    crop_counts = df["Crop"].value_counts()
    if len(crop_counts) > 10:
        top_counts = crop_counts.iloc[:10]
        others_val = int(crop_counts.iloc[10:].sum())
        dist_labels = [str(c) for c in top_counts.index] + ["Others"]
        dist_values = [int(v) for v in top_counts.values] + [others_val]
    else:
        dist_labels = [str(c) for c in crop_counts.index]
        dist_values = [int(v) for v in crop_counts.values]
    pie_chart = {"labels": dist_labels, "values": dist_values}

    # 6. Top 10 and Lowest 10 Productive Crops
    crop_stats = (
        df.groupby("Crop")
        .agg(
            avg_productivity=("Productivity", "mean"),
            total_area=("Area", "sum"),
            records=("Productivity", "count"),
        )
        .reset_index()
        .sort_values("avg_productivity", ascending=False)
    )
    top_crops = [
        {
            "crop": row["Crop"],
            "avg_productivity": _safe_float(row["avg_productivity"], 2),
            "total_area": _safe_float(row["total_area"], 2),
            "records": int(row["records"]),
        }
        for _, row in crop_stats.head(10).iterrows()
    ]
    lowest_crops = [
        {
            "crop": row["Crop"],
            "avg_productivity": _safe_float(row["avg_productivity"], 2),
            "total_area": _safe_float(row["total_area"], 2),
            "records": int(row["records"]),
        }
        for _, row in crop_stats.tail(10).sort_values("avg_productivity", ascending=True).iterrows()
    ]

    # 7. Highest Productivity District
    dist_avg = (
        df.groupby("District")
        .agg(
            avg_productivity=("Productivity", "mean"),
            total_production=("Production", "sum"),
            total_area=("Area", "sum"),
            crop_count=("Crop", "nunique"),
        )
        .reset_index()
        .sort_values("avg_productivity", ascending=False)
    )
    highest_row = dist_avg.iloc[0]
    highest_district = {
        "district": str(highest_row["District"]),
        "avg_productivity": _safe_float(highest_row["avg_productivity"], 2),
        "total_production": _safe_float(highest_row["total_production"], 2),
        "total_area": _safe_float(highest_row["total_area"], 2),
        "crop_count": int(highest_row["crop_count"]),
    }

    # 8. District-wise Top Crop Performance
    dc = (
        df.groupby(["District", "Crop"])
        .agg(
            avg_productivity=("Productivity", "mean"),
            total_area=("Area", "sum"),
            records=("Productivity", "count"),
        )
        .reset_index()
        .sort_values(["District", "avg_productivity"], ascending=[True, False])
    )
    best_per_dist = dc.groupby("District").head(1)
    district_crop_performance = []
    for _, row in best_per_dist.iterrows():
        d_info = dist_avg[dist_avg["District"] == row["District"]].iloc[0]
        district_crop_performance.append(
            {
                "district": str(row["District"]),
                "top_crop": str(row["Crop"]),
                "top_crop_productivity": _safe_float(row["avg_productivity"], 2),
                "district_avg_productivity": _safe_float(
                    d_info["avg_productivity"], 2
                ),
                "total_area": _safe_float(d_info["total_area"], 2),
                "crop_count": int(d_info["crop_count"]),
            }
        )
    district_crop_performance.sort(
        key=lambda item: item["district_avg_productivity"], reverse=True
    )

    return {
        "dataset_available": True,
        "dataset_error": "",
        "dataset_meta": loaded["meta"],
        "no_matches": False,
        "filters": {
            "years": all_years,
            "districts": all_districts,
            "crops": all_crops,
            "selected": {
                "year": year_filter,
                "district": district_filter,
                "crop": crop_filter,
                "q": search_query,
            },
        },
        "kpis": kpis,
        "charts": {
            "yearly": yearly_chart,
            "crop_comparison": crop_chart,
            "district_production": district_chart,
            "crop_distribution": pie_chart,
        },
        "analysis": {
            "top_crops": top_crops,
            "lowest_crops": lowest_crops,
            "highest_district": highest_district,
            "district_crop_performance": district_crop_performance,
        },
    }


def evaluate_model_performance() -> dict:
    """Evaluate the REAL trained crop_yield_model.pkl on the loaded CSV dataset."""
    model_info = get_model_info()
    loaded = load_dataset()
    if loaded is None or loaded["meta"].get("error") or loaded["df"].empty:
        return {
            "available": False,
            "reason": loaded["meta"].get("error", "")
            if loaded and loaded["meta"].get("error")
            else "Upload or place your Kerala Crop Statistics CSV to compute real R², MAE, MSE, and RMSE metrics on crop_yield_model.pkl.",
            "model_info": model_info,
            "metrics": None,
            "scatter_points": [],
        }

    path = loaded["path"]
    mtime = loaded["mtime"]
    with _cache_lock:
        if (
            _metrics_cache["path"] == path
            and _metrics_cache["mtime"] == mtime
            and _metrics_cache["result"] is not None
        ):
            return _metrics_cache["result"]

    df = loaded["df"]
    X = pd.DataFrame(
        {
            "Year": df["Year"].astype(int),
            "District": df["District_Code"].astype(int),
            "Crop": df["Crop_Code"].astype(int),
            "Area": df["Area"].astype(float),
        },
        columns=FEATURE_COLUMNS,
    )
    y = df["Productivity"].astype(float)

    model = get_model()

    # Standard 80/20 evaluation split (when enough rows exist)
    if len(df) >= 20:
        _, X_eval, _, y_eval = train_test_split(
            X, y, test_size=0.2, random_state=42
        )
        eval_scope = f"20% test split ({len(X_eval):,} of {len(df):,} rows, random_state=42)"
    else:
        X_eval, y_eval = X, y
        eval_scope = f"Full dataset ({len(df):,} rows)"

    # Cap prediction batch cleanly if CSV is huge to keep page snappy
    if len(X_eval) > 25000:
        sample_idx = np.random.RandomState(42).choice(
            len(X_eval), size=25000, replace=False
        )
        X_eval = X_eval.iloc[sample_idx]
        y_eval = y_eval.iloc[sample_idx]
        eval_scope += " · sampled 25,000 rows"

    y_pred = model.predict(X_eval)

    r2 = float(r2_score(y_eval, y_pred))
    mae = float(mean_absolute_error(y_eval, y_pred))
    mse = float(mean_squared_error(y_eval, y_pred))
    rmse = float(math.sqrt(mse))

    # Build up to 250 scatter points for Actual vs Predicted chart
    n_pts = min(250, len(y_eval))
    rng = np.random.RandomState(42)
    idx = rng.choice(len(y_eval), size=n_pts, replace=False) if len(y_eval) > n_pts else np.arange(len(y_eval))
    y_actual_arr = y_eval.to_numpy()
    scatter_points = [
        {"x": _safe_float(y_actual_arr[i], 2), "y": _safe_float(y_pred[i], 2)}
        for i in idx
    ]

    result = {
        "available": True,
        "reason": "",
        "eval_scope": eval_scope,
        "model_info": get_model_info(),
        "metrics": {
            "r2": round(r2, 4),
            "r2_percent": round(r2 * 100, 2),
            "mae": round(mae, 2),
            "mse": round(mse, 2),
            "rmse": round(rmse, 2),
        },
        "scatter_points": scatter_points,
    }
    with _cache_lock:
        _metrics_cache.update({"path": path, "mtime": mtime, "result": result})
    return result
