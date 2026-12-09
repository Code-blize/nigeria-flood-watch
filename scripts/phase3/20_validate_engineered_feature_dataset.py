#!/usr/bin/env python3
"""Validate the engineered forecast-feature dataset and write Task 9 reports.

Run from the repository root:
    python scripts/phase3/20_validate_engineered_feature_dataset.py

The script is read-only with respect to source data. It writes quality outputs
under data/processed/ml and reports/phase3. It does not impute, relabel, fit a
model, or create data splits.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import geopandas as gpd
except ImportError as exc:  # pragma: no cover - environment-specific
    raise SystemExit("GeoPandas is required for spatial validation. Install the project environment dependencies.") from exc

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next((p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
             if all((p / marker).is_dir() for marker in ROOT_MARKERS)), None)
if ROOT is None:
    raise RuntimeError("Could not identify the repository root.")

ML = ROOT / "data/processed/ml"
REPORTS = ROOT / "reports/phase3"
FIGURES = REPORTS / "figures"

PATHS = {
    "feature_csv": ML / "forecast_feature_table.csv",
    "feature_gpkg": ML / "forecast_feature_table.gpkg",
    "lineage": ML / "feature_value_lineage.csv",
    "dictionary": ML / "feature_dictionary.csv",
    "availability": ML / "feature_availability_audit.csv",
    "task7_samples": ML / "training_samples.csv",
    "task7_labels": ML / "sample_label_audit.csv",
    "generation_report": ML / "forecast_feature_generation_report.json",
    "dynamic_availability": ML / "dynamic_feature_availability_2018.csv",
    "glofas_assessment": ML / "glofas_availability_assessment.csv",
}

STATIC_FEATURES = [
    "elevation_mean_m", "elevation_min_m", "slope_mean_deg",
    "aspect_sin_mean", "aspect_cos_mean", "aspect_circular_mean_deg",
    "aspect_resultant_length",
]
QA_COUNT_COLUMNS = ["elevation_sample_count", "slope_sample_count", "aspect_sample_count"]
RAINFALL_FEATURES = ["rain_1d_mm", "rain_3d_mm", "rain_7d_mm", "rain_14d_mm"]
GLOFAS_FEATURE = "glofas_discharge_forecast_t72h_ensemble_mean_m3s"
DYNAMIC_FEATURES = RAINFALL_FEATURES + [GLOFAS_FEATURE]
TIME_COLUMNS = ["prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc"]
CORE_COLUMNS = ["cell_id", "event_id", *TIME_COLUMNS]
UTC_NS_DTYPE = pd.DatetimeTZDtype(unit="ns", tz="UTC")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if pd.isna(value) if not isinstance(value, (list, tuple, dict)) else False:
        return None
    return value


def check_record(checks: list[dict], name: str, passed: bool, severity: str,
                 detail: str, observed: Any = None) -> None:
    checks.append({
        "check": name,
        "passed": bool(passed),
        "severity": severity,
        "detail": detail,
        "observed": json_safe(observed),
    })


def read_header(path: Path) -> list[str]:
    return pd.read_csv(path, nrows=0).columns.tolist()


def load_feature_snapshot(path: Path) -> tuple[pd.DataFrame, list[str]]:
    header = read_header(path)
    desired = set(CORE_COLUMNS + ["row", "col", "centroid_x_utm32n", "centroid_y_utm32n",
                                  "feature_snapshot_id", "static_feature_available_at_utc",
                                  "dynamic_features_included", "dynamic_features_status",
                                  "dynamic_feature_availability_rule"] + STATIC_FEATURES + QA_COUNT_COLUMNS + DYNAMIC_FEATURES)
    for feature in DYNAMIC_FEATURES:
        desired.update({f"{feature}__source_cell_id", f"{feature}__source_row", f"{feature}__source_col"})
    desired.update({f"{f}__source_cell_id" for f in DYNAMIC_FEATURES})
    usecols = [c for c in header if c in desired]
    df = pd.read_csv(path, usecols=usecols, low_memory=False,
                     dtype={"cell_id": "string"})
    return df, header


def parse_utc(series: pd.Series) -> tuple[pd.Series, dict]:
    raw = series.astype("string")
    # Normalize timezone and unit explicitly. Pandas 3 can infer seconds for
    # one column and nanoseconds for another, which can break comparisons.
    parsed = pd.Series(
        pd.to_datetime(raw, utc=True, errors="coerce"),
        index=series.index,
        name=series.name,
    ).astype(UTC_NS_DTYPE)
    explicit = raw.str.contains(r"(?:Z|[+-]\d{2}:?\d{2})$", case=False, regex=True, na=False)
    return parsed, {
        "parse_failures": int(parsed.isna().sum()),
        "explicit_timezone_rows": int(explicit.sum()),
        "rows": int(len(raw)),
        "distinct_utc_values": int(parsed.nunique(dropna=True)),
    }


def parse_utc_scalar(value: Any) -> pd.Timestamp:
    """Parse one timestamp as timezone-aware UTC at nanosecond resolution."""
    if value is None or pd.isna(value) or not str(value).strip():
        return pd.NaT
    stamp = pd.Timestamp(pd.to_datetime(value, utc=True, errors="coerce"))
    if pd.isna(stamp):
        return pd.NaT
    return stamp.as_unit("ns")


def feature_stats(df: pd.DataFrame, features: list[str]) -> list[dict]:
    rows = []
    n = len(df)
    for feature in features:
        if feature not in df.columns:
            rows.append({"feature_name": feature, "present_in_snapshot": False})
            continue
        x = pd.to_numeric(df[feature], errors="coerce")
        valid = x.dropna()
        rows.append({
            "feature_name": feature,
            "present_in_snapshot": True,
            "rows": n,
            "valid_values": int(x.notna().sum()),
            "missing_values": int(x.isna().sum()),
            "coverage_pct": float(x.notna().mean() * 100) if n else 0.0,
            "unique_valid_values": int(valid.nunique()),
            "constant_when_present": bool(valid.nunique() <= 1) if len(valid) else None,
            "minimum": float(valid.min()) if len(valid) else None,
            "q01": float(valid.quantile(0.01)) if len(valid) else None,
            "median": float(valid.median()) if len(valid) else None,
            "q99": float(valid.quantile(0.99)) if len(valid) else None,
            "maximum": float(valid.max()) if len(valid) else None,
            "mean": float(valid.mean()) if len(valid) else None,
            "std": float(valid.std()) if len(valid) > 1 else None,
        })
    return rows


def feature_decisions(feature_rows: list[dict], lineage: pd.DataFrame,
                      cutoff_text: str | None) -> list[dict]:
    stats_by_name = {r["feature_name"]: r for r in feature_rows}
    decisions = []
    static_reason = (
        "SRTM static terrain source is documented as publicly available before the "
        "hypothetical September 2018 issue time. Missing values are retained; this "
        "approval does not imply that every grid cell has a valid aspect value."
    )
    for feature in STATIC_FEATURES:
        row = stats_by_name.get(feature, {})
        decisions.append({
            "feature_name": feature,
            "classification": "APPROVED_FOR_OPERATIONAL_USE",
            "decision_reason": static_reason,
            "valid_values": row.get("valid_values"),
            "missing_values": row.get("missing_values"),
            "coverage_pct": row.get("coverage_pct"),
            "source_family": "SRTM static terrain",
        })

    decisions.append({
        "feature_name": "distance_to_hydrorivers_channel_m",
        "classification": "EXCLUDED",
        "decision_reason": (
            "HydroRIVERS v1.0 source documentation is dated October 2019; the "
            "repository does not establish availability by the hypothetical 2018 issue time. "
            "Keep as later-period/contextual information, not a strict 2018 predictor."
        ),
        "source_family": "HydroRIVERS hydrography",
    })

    for feature in RAINFALL_FEATURES:
        row = stats_by_name.get(feature, {})
        decisions.append({
            "feature_name": feature,
            "classification": "RETROSPECTIVE_ONLY",
            "decision_reason": (
                "The engineered September 2018 rainfall values originate from CHIRPS v3 DAILY_RNL, "
                "which was operational from 2025 and is retrospective for the 2018 issue-time snapshot. "
                "The current snapshot reports its values as unavailable/withheld; do not use these "
                "columns as as-issued 2018 predictors."
            ),
            "valid_values": row.get("valid_values"),
            "missing_values": row.get("missing_values"),
            "coverage_pct": row.get("coverage_pct"),
            "source_family": "CHIRPS v3 DAILY_RNL",
        })

    row = stats_by_name.get(GLOFAS_FEATURE, {})
    decisions.append({
        "feature_name": GLOFAS_FEATURE,
        "classification": "EXCLUDED",
        "decision_reason": (
            "No locally validated operational forecast run is demonstrated for the 2018 issue time; "
            "the retained operational forecast archive begins after the hypothetical issue date. "
            "Reforecast products generated later are retrospective and cannot be represented as "
            "available at the original issue time."
        ),
        "valid_values": row.get("valid_values"),
        "missing_values": row.get("missing_values"),
        "coverage_pct": row.get("coverage_pct"),
        "source_family": "GloFAS operational forecast",
    })

    for feature in QA_COUNT_COLUMNS:
        row = stats_by_name.get(feature, {})
        decisions.append({
            "feature_name": feature,
            "classification": "QA_ONLY_NOT_A_PREDICTOR",
            "decision_reason": "Per-cell source sample counts are quality diagnostics, not model predictors.",
            "valid_values": row.get("valid_values"),
            "missing_values": row.get("missing_values"),
            "coverage_pct": row.get("coverage_pct"),
            "source_family": "feature support metadata",
        })
    return decisions


def markdown_report(report: dict) -> str:
    lines = [
        "# Feature Engineering Quality Report",
        "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        f"**Overall status:** `{report['status']}`",
        "",
        "## Scope",
        "",
        "This report audits the Task 8 engineered feature snapshot for Task 9. It does not fit a model, create data splits, impute missing values or invent negative labels.",
        "",
        "## Dataset summary",
        "",
        f"- Feature-table rows: **{report['dataset']['row_count']:,}**",
        f"- Unique cell IDs: **{report['dataset']['unique_cell_ids']:,}**",
        f"- Unique cell/time combinations: **{report['dataset']['unique_cell_time_combinations']:,}**",
        f"- Forecast horizon: **{report['temporal']['forecast_horizon_hours_min']}–{report['temporal']['forecast_horizon_hours_max']} hours**",
        f"- Rows with exact 72-hour target validity: **{report['temporal']['rows_exactly_72_hours']:,}**",
        "",
        "## Structural, temporal and spatial checks",
        "",
        "| Check | Result | Severity | Detail |",
        "|---|---|---|---|",
    ]
    for c in report.get("checks", []):
        result = "PASS" if c["passed"] else "FAIL/WARN"
        detail = str(c.get("detail", "")).replace("|", "\\|")
        lines.append(f"| {c['check']} | {result} | {c['severity']} | {detail} |")
    lines += ["", "## Feature quality and availability decisions", "",
              "| Feature | Classification | Coverage | Decision reason |",
              "|---|---|---:|---|"]
    for d in report.get("feature_decisions", []):
        cov = d.get("coverage_pct")
        cov_text = f"{cov:.3f}%" if isinstance(cov, (int, float)) else "n/a"
        reason = str(d.get("decision_reason", "")).replace("|", "\\|")
        lines.append(f"| {d['feature_name']} | `{d['classification']}` | {cov_text} | {reason} |")
    lines += ["", "## Static EDA observations", ""]
    for item in report.get("static_eda_visual_observations", []):
        lines.append(f"- {item}")
    lines += ["", "The quantitative correlation matrices are recorded in the JSON report; inspect high-correlation pairs before model design.", ""]
    lines += ["", "## Dynamic temporal lineage summary", "",
              f"- Dynamic lineage records: **{report.get('dynamic_temporal_audit', {}).get('lineage_records', 0)}**",
              f"- Records available by cutoff: **{report.get('dynamic_temporal_audit', {}).get('available_by_cutoff_records', 0)}**",
              f"- Records available after cutoff: **{report.get('dynamic_temporal_audit', {}).get('available_after_cutoff_records', 0)}**",
              f"- Rainfall windows ending after cutoff: **{report.get('dynamic_temporal_audit', {}).get('window_end_after_cutoff_records', 0)}**",
              f"- Forecast references after cutoff: **{report.get('dynamic_temporal_audit', {}).get('forecast_reference_after_cutoff_records', 0)}**",
              "",
              "Native source spatial/temporal resolutions and CRS are retained in the temporal lineage audit and feature-dictionary metadata in the JSON report.",
              "", "## Known limitations", ""]
    for item in report.get("limitations", []):
        lines.append(f"- {item}")
    lines += ["", "## Reproducibility", "",
              "The script records input file paths, SHA-256 hashes, software versions, row counts and configuration assumptions in `data/processed/ml/feature_quality_report.json`.",
              "Run from the repository root with:",
              "```bash",
              "python scripts/phase3/20_validate_engineered_feature_dataset.py",
              "```",
              "", "## Modelling boundary", "",
              "Model fitting and train/validation/test splitting are explicitly deferred to the Model Development and Evaluation phase.", ""]
    return "\n".join(lines)


def main() -> int:
    ML.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    FIGURES.mkdir(parents=True, exist_ok=True)

    missing = [str(p.relative_to(ROOT)) for key, p in PATHS.items()
               if key in {"feature_csv", "feature_gpkg", "lineage", "dictionary"} and not p.is_file()]
    if missing:
        raise FileNotFoundError("Required Task 8 inputs are missing:\n- " + "\n- ".join(missing))

    checks: list[dict] = []
    limitations: list[str] = []
    print("Repository root:", ROOT)
    print("Loading engineered feature table (selected columns only)...")
    df, all_columns = load_feature_snapshot(PATHS["feature_csv"])
    n = len(df)

    missing_core = sorted(set(CORE_COLUMNS) - set(all_columns))
    check_record(checks, "required_core_columns", not missing_core, "CRITICAL",
                 "Required columns must exist in the engineered feature snapshot.", missing_core)
    if missing_core:
        raise ValueError(f"Required columns missing: {missing_core}")

    cell_ids = df["cell_id"].astype("string").str.strip()
    unique_cells = int(cell_ids.nunique(dropna=True))
    duplicate_cells = int(cell_ids.duplicated().sum())
    check_record(checks, "cell_id_unique", duplicate_cells == 0 and cell_ids.notna().all(), "CRITICAL",
                 "Cell IDs must be present and unique in this single-time feature snapshot.",
                 {"duplicates": duplicate_cells, "nulls": int(cell_ids.isna().sum())})

    parsed_times = {}
    timezone_audit = {}
    for col in TIME_COLUMNS:
        if col in df.columns:
            parsed_times[col], timezone_audit[col] = parse_utc(df[col])
        else:
            timezone_audit[col] = {"missing_column": True}
    time_parse_failures = sum(v.get("parse_failures", 0) for v in timezone_audit.values())
    explicit_zone_failures = sum(max(0, v.get("rows", 0) - v.get("explicit_timezone_rows", 0))
                                 for v in timezone_audit.values())
    check_record(checks, "timestamps_parse_and_include_timezone", time_parse_failures == 0 and explicit_zone_failures == 0,
                 "CRITICAL", "All required timestamps must parse and carry explicit timezone information.", timezone_audit)

    pred = parsed_times["prediction_time_utc"]
    cutoff = parsed_times["feature_cutoff_time_utc"]
    valid = parsed_times["target_valid_time_utc"]
    cutoff_violations = int((cutoff > pred).sum())
    check_record(checks, "feature_cutoff_not_after_prediction_time", cutoff_violations == 0, "CRITICAL",
                 "feature_cutoff_time_utc must be <= prediction_time_utc.", cutoff_violations)
    horizons = (valid - pred).dt.total_seconds() / 3600
    horizon_min = float(horizons.min()) if horizons.notna().any() else None
    horizon_max = float(horizons.max()) if horizons.notna().any() else None
    horizon_bad = int((~np.isclose(horizons, 72.0, equal_nan=False)).sum())
    check_record(checks, "target_valid_time_exactly_72h_after_prediction", horizon_bad == 0, "CRITICAL",
                 "target_valid_time_utc must equal prediction_time_utc + 72 hours for every row.",
                 {"non_72h_rows": horizon_bad, "min_hours": horizon_min, "max_hours": horizon_max})

    if {"cell_id", "prediction_time_utc"}.issubset(df.columns):
        pair_dups = int(df.assign(_pred=pred).duplicated(["cell_id", "_pred"]).sum())
    else:
        pair_dups = None
    check_record(checks, "cell_prediction_time_unique", pair_dups == 0, "CRITICAL",
                 "No duplicate cell_id × prediction_time_utc combinations are allowed.", pair_dups)

    sample_identity_audit = {"training_samples_present": PATHS["task7_samples"].is_file()}
    sample_identity_pass = True
    if PATHS["task7_samples"].is_file():
        sample_header = read_header(PATHS["task7_samples"])
        sample_usecols = [c for c in ["sample_id", "cell_id", "prediction_time", "prediction_time_utc"] if c in sample_header]
        sample_df = pd.read_csv(PATHS["task7_samples"], usecols=sample_usecols,
                                dtype={"sample_id": "string", "cell_id": "string"}, low_memory=False)
        sample_identity_audit["rows"] = int(len(sample_df))
        if "sample_id" in sample_df.columns:
            sample_identity_audit["duplicate_sample_ids"] = int(sample_df["sample_id"].duplicated().sum())
            sample_identity_audit["null_sample_ids"] = int(sample_df["sample_id"].isna().sum())
            sample_identity_pass &= sample_identity_audit["duplicate_sample_ids"] == 0 and sample_identity_audit["null_sample_ids"] == 0
        else:
            sample_identity_audit["sample_id_column_present"] = False
            sample_identity_pass = False
        time_col = "prediction_time_utc" if "prediction_time_utc" in sample_df.columns else "prediction_time" if "prediction_time" in sample_df.columns else None
        if time_col and "cell_id" in sample_df.columns:
            sample_times = pd.Series(
                pd.to_datetime(sample_df[time_col], utc=True, errors="coerce"),
                index=sample_df.index,
            ).astype(UTC_NS_DTYPE)
            sample_identity_audit["unparseable_sample_prediction_times"] = int(sample_times.isna().sum())
            sample_identity_audit["duplicate_sample_cell_time_pairs"] = int(sample_df.assign(_pred=sample_times).duplicated(["cell_id", "_pred"]).sum())
            sample_identity_pass &= sample_identity_audit["unparseable_sample_prediction_times"] == 0 and sample_identity_audit["duplicate_sample_cell_time_pairs"] == 0
        else:
            sample_identity_audit["cell_time_columns_present"] = False
            sample_identity_pass = False
    else:
        limitations.append("Task 7 training_samples.csv was absent; sample_id uniqueness was not checked.")
    check_record(checks, "task7_sample_id_and_cell_time_uniqueness", sample_identity_pass, "CRITICAL",
                 "The positive-candidate sample export must have unique non-null sample_id and unique cell/time pairs.", sample_identity_audit)

    features_present = [f for f in STATIC_FEATURES + DYNAMIC_FEATURES + QA_COUNT_COLUMNS if f in df.columns]
    all_stats = feature_stats(df, STATIC_FEATURES + DYNAMIC_FEATURES + QA_COUNT_COLUMNS)
    feature_stats_by_name = {r["feature_name"]: r for r in all_stats}
    correlation_features = [f for f in STATIC_FEATURES if f in df.columns]
    correlation_sample = df[correlation_features].apply(pd.to_numeric, errors="coerce")
    if len(correlation_sample) > 50000:
        correlation_sample = correlation_sample.sample(n=50000, random_state=42)
    pearson = correlation_sample.corr(method="pearson")
    spearman = correlation_sample.corr(method="spearman")
    high_corr_pairs = []
    for i, left in enumerate(correlation_features):
        for right in correlation_features[i + 1:]:
            value = pearson.loc[left, right]
            if pd.notna(value) and abs(float(value)) >= 0.95:
                high_corr_pairs.append({"feature_a": left, "feature_b": right, "pearson_r": float(value)})
    correlation_summary = {
        "method": "Pearson and Spearman on all rows or deterministic 50,000-row sample",
        "sample_rows": int(len(correlation_sample)),
        "random_seed": 42,
        "pearson": pearson.where(pd.notna(pearson), None).to_dict(),
        "spearman": spearman.where(pd.notna(spearman), None).to_dict(),
        "high_pearson_pairs_abs_ge_0_95": high_corr_pairs,
    }
    feature_table_missing = [f for f in STATIC_FEATURES + DYNAMIC_FEATURES if f not in df.columns]
    check_record(checks, "expected_predictor_columns_present", len(feature_table_missing) == 0, "CRITICAL",
                 "Expected engineered static and dynamic feature columns should exist, even when a dynamic column has no valid values.",
                 feature_table_missing)

    # Range checks use broad physical/domain constraints, not data-driven clipping.
    range_violations = {}
    for feature, lower, upper in [
        ("slope_mean_deg", 0.0, 90.0),
        ("aspect_sin_mean", -1.000001, 1.000001),
        ("aspect_cos_mean", -1.000001, 1.000001),
        ("aspect_resultant_length", 0.0, 1.000001),
        ("rain_1d_mm", 0.0, None), ("rain_3d_mm", 0.0, None),
        ("rain_7d_mm", 0.0, None), ("rain_14d_mm", 0.0, None),
        (GLOFAS_FEATURE, 0.0, None),
    ]:
        if feature not in df.columns:
            continue
        x = pd.to_numeric(df[feature], errors="coerce").dropna()
        bad = pd.Series(False, index=x.index)
        if lower is not None:
            bad |= x < lower
        if upper is not None:
            bad |= x > upper
        range_violations[feature] = int(bad.sum())
    check_record(checks, "physical_value_range_checks", all(v == 0 for v in range_violations.values()), "WARNING",
                 "Broad physical/domain bounds are checked; missing values are not treated as violations.", range_violations)

    lineage = pd.read_csv(PATHS["lineage"], low_memory=False)
    dictionary = pd.read_csv(PATHS["dictionary"], dtype=str, keep_default_na=False)
    dictionary_key = next((c for c in ["feature_name", "output_column", "name", "field_name"] if c in dictionary.columns), None)
    dictionary_metadata: dict[str, dict] = {}
    if dictionary_key:
        for _, drow in dictionary.iterrows():
            key = str(drow.get(dictionary_key, "")).strip()
            if key:
                dictionary_metadata[key] = {
                    str(k): (str(v) if pd.notna(v) else "")
                    for k, v in drow.to_dict().items()
                }
    predictor_names = STATIC_FEATURES + DYNAMIC_FEATURES
    missing_dictionary_features = [f for f in predictor_names if f not in dictionary_metadata]
    check_record(checks, "feature_dictionary_documents_predictors",
                 dictionary_key is not None and not missing_dictionary_features, "WARNING",
                 "The feature dictionary should document units, definitions and source metadata for the engineered predictors.",
                 {"key_column": dictionary_key, "missing_features": missing_dictionary_features,
                  "dictionary_columns": dictionary.columns.tolist()})
    lineage_required = ["output_column", "available_at_utc", "feature_cutoff_time_utc"]
    lineage_missing = [c for c in lineage_required if c not in lineage.columns]
    check_record(checks, "lineage_schema_supports_availability_audit", not lineage_missing, "WARNING",
                 "Lineage should expose output feature, available_at and cutoff evidence.", lineage_missing)

    lineage_time_cols = [
        "available_at_utc",
        "feature_cutoff_time_utc",
        "forecast_reference_time_utc",
        "valid_time_utc",
        "window_start",
        "window_end",
    ]
    temporal_lineage_rows = []
    for _, row in lineage.iterrows():
        record = {k: row.get(k) for k in ["record_type", "feature_name", "output_column", "source_product",
                    "source_version", "source_native_spatial_resolution", "source_native_temporal_resolution",
                    "source_crs", "band_date", "window_start", "window_end", "window_days",
                    "forecast_reference_time_utc", "valid_time_utc", "available_at_utc",
                    "feature_cutoff_time_utc", "availability_evidence", "value_status"]}
        for col in lineage_time_cols:
            value = row.get(col)
            record[col + "_parsed"] = parse_utc_scalar(value)
        av = record["available_at_utc_parsed"]
        co = record["feature_cutoff_time_utc_parsed"]
        record["available_by_cutoff"] = bool(av <= co) if pd.notna(av) and pd.notna(co) else None
        ref = record["forecast_reference_time_utc_parsed"]
        vt = record["valid_time_utc_parsed"]
        record["forecast_lead_hours"] = float((vt - ref).total_seconds() / 3600) if pd.notna(ref) and pd.notna(vt) else None
        temporal_lineage_rows.append(record)
    temporal_lineage = pd.DataFrame(temporal_lineage_rows)
    if not temporal_lineage.empty:
        # Ensure all parsed timestamp columns share datetime64[ns, UTC] even when all-NaT.
        for col in lineage_time_cols:
            parsed_col = f"{col}_parsed"
            if parsed_col in temporal_lineage.columns:
                temporal_lineage[parsed_col] = pd.to_datetime(
                    temporal_lineage[parsed_col], utc=True, errors="coerce"
                ).astype(UTC_NS_DTYPE)
    temporal_lineage.to_csv(REPORTS / "feature_temporal_lineage_audit.csv", index=False)

    dynamic_temporal_audit = {
        "lineage_records": 0,
        "available_at_missing_records": 0,
        "available_by_cutoff_records": 0,
        "available_after_cutoff_records": 0,
        "window_end_after_cutoff_records": 0,
        "forecast_reference_after_cutoff_records": 0,
        "forecast_lead_hours": [],
        "native_spatial_resolutions": {},
        "native_temporal_resolutions": {},
        "source_crs_values": [],
    }
    if not temporal_lineage.empty:
        dynamic_mask = temporal_lineage.get("output_column", pd.Series(index=temporal_lineage.index, dtype=str)).astype(str).isin(DYNAMIC_FEATURES)
        dynamic_lineage = temporal_lineage.loc[dynamic_mask].copy()
        dynamic_temporal_audit["lineage_records"] = int(len(dynamic_lineage))
        if "available_at_utc_parsed" in dynamic_lineage:
            av = dynamic_lineage["available_at_utc_parsed"]
            co = dynamic_lineage["feature_cutoff_time_utc_parsed"]
            dynamic_temporal_audit["available_at_missing_records"] = int(av.isna().sum())
            comparable = av.notna() & co.notna()
            dynamic_temporal_audit["available_by_cutoff_records"] = int((av[comparable] <= co[comparable]).sum())
            dynamic_temporal_audit["available_after_cutoff_records"] = int((av[comparable] > co[comparable]).sum())
        if {"window_end_parsed", "feature_cutoff_time_utc_parsed"}.issubset(dynamic_lineage.columns):
            wend = dynamic_lineage["window_end_parsed"]
            co = dynamic_lineage["feature_cutoff_time_utc_parsed"]
            comparable = wend.notna() & co.notna()
            dynamic_temporal_audit["window_end_after_cutoff_records"] = int((wend[comparable] > co[comparable]).sum())
        if {"forecast_reference_time_utc_parsed", "feature_cutoff_time_utc_parsed"}.issubset(dynamic_lineage.columns):
            ref = dynamic_lineage["forecast_reference_time_utc_parsed"]
            co = dynamic_lineage["feature_cutoff_time_utc_parsed"]
            comparable = ref.notna() & co.notna()
            dynamic_temporal_audit["forecast_reference_after_cutoff_records"] = int((ref[comparable] > co[comparable]).sum())
        if "forecast_lead_hours" in dynamic_lineage:
            dynamic_temporal_audit["forecast_lead_hours"] = sorted(
                float(v) for v in dynamic_lineage["forecast_lead_hours"].dropna().unique()
            )
        for col, outkey in [("source_native_spatial_resolution", "native_spatial_resolutions"),
                            ("source_native_temporal_resolution", "native_temporal_resolutions")]:
            if col in dynamic_lineage:
                dynamic_temporal_audit[outkey] = {
                    str(k): int(v) for k, v in dynamic_lineage[col].fillna("UNKNOWN").astype(str).value_counts().items()
                }
        if "source_crs" in dynamic_lineage:
            dynamic_temporal_audit["source_crs_values"] = sorted(
                dynamic_lineage["source_crs"].dropna().astype(str).unique().tolist()
            )
    check_record(checks, "dynamic_lineage_availability_and_windows_documented",
                 dynamic_temporal_audit["lineage_records"] > 0, "WARNING",
                 "Dynamic fields should have lineage records for available_at, observation windows or forecast reference/valid times.",
                 dynamic_temporal_audit)

    # Static-source availability timestamp should precede the prediction cutoff.
    static_availability_check = {"column_present": "static_feature_available_at_utc" in df.columns}
    if "static_feature_available_at_utc" in df.columns:
        static_avail = pd.Series(
            pd.to_datetime(df["static_feature_available_at_utc"], utc=True, errors="coerce"),
            index=df.index,
        ).astype(UTC_NS_DTYPE)
        static_availability_check.update({
            "parse_failures": int(static_avail.isna().sum()),
            "after_prediction_rows": int((static_avail > pred).sum()),
        })
        static_pass = static_avail.notna().all() and (static_avail <= pred).all()
    else:
        static_pass = False
    check_record(checks, "static_feature_available_by_prediction_time", static_pass, "CRITICAL",
                 "The documented static feature availability timestamp must parse and precede the prediction time.",
                 static_availability_check)

    # Geometry/GPKG validation. The full CSV and full GeoPackage cover the candidate grid;
    # Task 7's labelled LGA set can differ by boundary-intersection filtering.
    spatial_summary: dict[str, Any] = {"gpkg_present": PATHS["feature_gpkg"].is_file()}
    gpkg_pass = PATHS["feature_gpkg"].is_file()
    if gpkg_pass:
        layers = gpd.list_layers(PATHS["feature_gpkg"])
        layer_name = str(layers.iloc[0]["name"]) if len(layers) else None
        if layer_name is None:
            gpkg_pass = False
            spatial_summary["error"] = "No GeoPackage layer found."
        else:
            geo = gpd.read_file(PATHS["feature_gpkg"], layer=layer_name,
                                columns=[c for c in ["cell_id", "row", "col", "centroid_x_utm32n", "centroid_y_utm32n"]])
            geom = geo.geometry
            crs = geo.crs.to_string() if geo.crs is not None else None
            valid_geom = int(geom.is_valid.sum())
            empty_geom = int(geom.is_empty.sum() + geom.isna().sum())
            bounds = geom.bounds
            widths = bounds["maxx"] - bounds["minx"]
            heights = bounds["maxy"] - bounds["miny"]
            width_ok = np.isclose(widths.to_numpy(), 100.0, atol=1.0)
            height_ok = np.isclose(heights.to_numpy(), 100.0, atol=1.0)
            size_ok = bool(width_ok.all() and height_ok.all())
            spatial_summary.update({
                "layer": layer_name, "rows": int(len(geo)), "crs": crs,
                "valid_geometries": valid_geom, "invalid_geometries": int(len(geo) - valid_geom),
                "empty_geometries": empty_geom, "median_width_m": float(widths.median()),
                "median_height_m": float(heights.median()), "100m_cell_size_all_rows_pass": size_ok,
                "cell_width_out_of_tolerance_count": int((~width_ok).sum()),
                "cell_height_out_of_tolerance_count": int((~height_ok).sum()),
            })
            if {"centroid_x_utm32n", "centroid_y_utm32n"}.issubset(geo.columns):
                gx = geo.geometry.centroid.x.to_numpy()
                gy = geo.geometry.centroid.y.to_numpy()
                ax = pd.to_numeric(geo["centroid_x_utm32n"], errors="coerce").to_numpy()
                ay = pd.to_numeric(geo["centroid_y_utm32n"], errors="coerce").to_numpy()
                centroid_error = np.hypot(gx - ax, gy - ay)
                spatial_summary["centroid_attribute_max_abs_error_m"] = float(np.nanmax(centroid_error))
                spatial_summary["centroid_attributes_aligned"] = bool(np.nanmax(centroid_error) <= 0.05)
            if "cell_id" in geo.columns:
                gpkg_ids = set(geo["cell_id"].astype("string").str.strip().dropna())
                csv_ids = set(cell_ids.dropna())
                spatial_summary["gpkg_unique_cell_ids"] = len(gpkg_ids)
                spatial_summary["csv_unique_cell_ids"] = len(csv_ids)
                spatial_summary["gpkg_ids_not_in_csv"] = len(gpkg_ids - csv_ids)
                spatial_summary["csv_ids_not_in_gpkg"] = len(csv_ids - gpkg_ids)
            gpkg_pass = (crs is not None and crs.upper().replace(" ", "") in {"EPSG:32632", "32632"}
                         and valid_geom == len(geo) and empty_geom == 0 and size_ok
                         and len(geo) == len(df)
                         and spatial_summary.get("centroid_attributes_aligned", True))
    check_record(checks, "spatial_geopackage_crs_geometry_and_100m_cells", gpkg_pass, "CRITICAL",
                 "GeoPackage geometries should be valid, non-empty, EPSG:32632, 100 m cells and row-aligned to the CSV.", spatial_summary)

    # Reconcile the known Task 7 label set if present. One outside-LGA candidate-grid cell is acceptable only when documented.
    reconciliation = {"task7_files_present": False}
    if PATHS["task7_labels"].is_file():
        label_ids = pd.read_csv(PATHS["task7_labels"], usecols=["cell_id"], dtype={"cell_id": "string"})["cell_id"].str.strip()
        label_set = set(label_ids.dropna())
        csv_set = set(cell_ids.dropna())
        reconciliation = {
            "task7_files_present": True,
            "task7_label_rows": int(len(label_ids)),
            "task7_unique_cell_ids": len(label_set),
            "feature_snapshot_unique_cell_ids": len(csv_set),
            "feature_ids_not_in_task7_label_audit": len(csv_set - label_set),
            "task7_label_ids_not_in_feature_snapshot": len(label_set - csv_set),
            "unmatched_feature_cell_ids": sorted(csv_set - label_set)[:20],
        }
        mismatch = len(csv_set - label_set)
        allowed_one = (mismatch == 1 and set(csv_set - label_set) == {"g100_r00788_c00186"}
                       and len(label_set - csv_set) == 0)
        check_record(checks, "task7_label_grid_reconciliation", allowed_one or mismatch == 0, "WARNING",
                     "The known one-cell difference is documented when the full candidate grid is compared with Task 7's LGA-intersected grid.", reconciliation)
    else:
        limitations.append("Task 7 sample label audit was not present, so cross-artifact cell-ID reconciliation was not performed.")

    # Source decision classification. The earlier Task 5/Task 7 decisions are preserved here.
    decisions = feature_decisions(all_stats, lineage, None)
    for decision in decisions:
        decision["feature_dictionary_metadata"] = dictionary_metadata.get(decision["feature_name"], {})

    # Build a Task 9 availability audit. Preserve the current Task 7 file before
    # appending dynamic feature-column rows, so the prior audit is recoverable.
    availability_path = PATHS["availability"]
    if availability_path.exists():
        backup = ML / "feature_availability_audit_task7_backup.csv"
        if not backup.exists():
            shutil.copy2(availability_path, backup)
        availability_base = pd.read_csv(availability_path, low_memory=False)
    else:
        availability_base = pd.DataFrame()

    existing_names = set(availability_base.get("feature_name", pd.Series(dtype=str)).astype(str))
    cutoff_text = pred.iloc[0].isoformat() if pred.notna().any() else None
    lineage_for_feature = {}
    if "output_column" in lineage.columns:
        for feature in DYNAMIC_FEATURES:
            subset = lineage[lineage["output_column"].astype(str) == feature]
            lineage_for_feature[feature] = subset
    elif "feature_name" in lineage.columns:
        for feature in DYNAMIC_FEATURES:
            subset = lineage[lineage["feature_name"].astype(str) == feature]
            lineage_for_feature[feature] = subset

    append_rows = []
    for decision in decisions:
        feature = decision["feature_name"]
        if feature in existing_names:
            continue
        if feature not in DYNAMIC_FEATURES and feature not in {"distance_to_hydrorivers_channel_m"}:
            continue
        stat = feature_stats_by_name.get(feature, {})
        line = lineage_for_feature.get(feature, pd.DataFrame())
        first = line.iloc[0].to_dict() if len(line) else {}
        append_rows.append({
            "feature_name": feature,
            "feature_family": decision.get("source_family", ""),
            "source_dataset": first.get("source_product", decision.get("source_family", "")),
            "source_version": first.get("source_version", ""),
            "source_native_spatial_resolution": first.get("source_native_spatial_resolution", ""),
            "source_native_temporal_resolution": first.get("source_native_temporal_resolution", ""),
            "source_crs": first.get("source_crs", ""),
            "source_available_at_utc": first.get("available_at_utc", ""),
            "feature_cutoff_time_utc": first.get("feature_cutoff_time_utc", cutoff_text or ""),
            "eligible_for_2018_issue_time": decision["classification"] == "APPROVED_FOR_OPERATIONAL_USE",
            "decision": decision["classification"],
            "decision_reason": decision["decision_reason"],
            "feature_in_training_samples": False,
            "valid_value_count": stat.get("valid_values", 0),
            "missing_value_count": stat.get("missing_values", n),
            "coverage_pct": stat.get("coverage_pct", 0.0),
            "lineage_record_count": int(len(line)),
            "lineage_value_status": ";".join(sorted(set(line.get("value_status", pd.Series(dtype=str)).dropna().astype(str)))) if len(line) else "NO_MATCHING_LINEAGE_RECORD",
            "feature_dictionary_metadata_json": json.dumps(dictionary_metadata.get(feature, {}), ensure_ascii=False),
        })
    if append_rows:
        availability_out = pd.concat([availability_base, pd.DataFrame(append_rows)], ignore_index=True, sort=False)
    else:
        availability_out = availability_base.copy()
    # If the old Task 7 audit did not exist, create an audit with all decisions.
    if availability_out.empty:
        availability_out = pd.DataFrame(decisions)
    tmp_audit = availability_path.with_suffix(".csv.tmp")
    availability_out.to_csv(tmp_audit, index=False)
    tmp_audit.replace(availability_path)

    # Input hashes / config fingerprint.
    inputs = {}
    for key, path in PATHS.items():
        if path.is_file():
            inputs[key] = {"path": str(path.relative_to(ROOT)), "size_bytes": path.stat().st_size, "sha256": sha256(path)}

    # Decide status: critical invariant failures = FAIL; no such failures but known source/target limitations = PASS_WITH_LIMITATIONS.
    critical_failures = [c for c in checks if c["severity"] == "CRITICAL" and not c["passed"]]
    if critical_failures:
        status = "FAIL"
    else:
        status = "PASS_WITH_LIMITATIONS"

    limitations += [
        "The Task 8 feature snapshot covers 320,626 candidate-grid cells, while Task 7 intersects the grid with the validated LGA and retains 320,625 cells; the known unmatched ID is g100_r00788_c00186.",
        "The 2018 issue time is hypothetical and back-calculated from the observed COSMO-SkyMed acquisition time; it is not an observed operational forecast issuance.",
        "The 2018 target evidence supports 5,009 provisional positive candidates but no confirmed negatives; the sample set is not binary supervised-fit ready.",
        "No dynamic predictors are established as available by the hypothetical 2018 feature cutoff in the current Task 8 snapshot. CHIRPS v3 DAILY_RNL is retrospective for 2018; the retained GloFAS operational forecast evidence does not support a valid 2018 run.",
        "HydroRIVERS distance is excluded from the strict 2018 snapshot because the retained source-vintage evidence does not demonstrate availability by the hypothetical issue time.",
        "Aspect-derived features have missing values in some cells; missing values are retained and are not imputed.",
    ]

    temporal = {
        "timezone_audit": timezone_audit,
        "cutoff_after_prediction_rows": cutoff_violations,
        "forecast_horizon_hours_min": horizon_min,
        "forecast_horizon_hours_max": horizon_max,
        "rows_exactly_72_hours": int(np.isclose(horizons, 72.0, equal_nan=False).sum()),
        "rows_with_non_72h_or_unparsed_validity": horizon_bad,
    }
    dataset = {
        "row_count": n,
        "unique_cell_ids": unique_cells,
        "unique_cell_time_combinations": int(n - (pair_dups or 0)),
        "duplicate_cell_ids": duplicate_cells,
        "duplicate_cell_time_pairs": pair_dups,
        "columns_in_source": all_columns,
        "feature_columns_present": features_present,
        "missing_expected_feature_columns": feature_table_missing,
    }
    report = {
        "task": "Task 9 — validate and profile engineered features",
        "status": status,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT),
        "configuration": {
            "prediction_horizon_hours": 72,
            "expected_crs": "EPSG:32632",
            "expected_cell_size_m": 100,
            "static_predictors": STATIC_FEATURES,
            "dynamic_features": DYNAMIC_FEATURES,
            "qa_only_columns": QA_COUNT_COLUMNS,
            "imputation": False,
            "model_fitting": False,
            "data_splitting": False,
        },
        "dataset": dataset,
        "temporal": temporal,
        "spatial": spatial_summary,
        "task7_reconciliation": reconciliation,
        "task7_sample_identity_audit": sample_identity_audit,
        "feature_quality": all_stats,
        "correlation_summary": correlation_summary,
        "static_eda_visual_observations": [
            "Notebook 02 histogram output visually shows provisional positive candidates concentrated at lower elevation values than the full LGA candidate population, while the full population has a broader upper-elevation tail.",
            "Slope distributions are right-skewed and overlap substantially; most cells in both populations are at relatively low slope values, with a longer tail of steeper terrain in the full candidate population.",
            "Aspect sine and cosine and circular-mean aspect are circular representations; interpret them jointly/circularly rather than as ordinary linear variables.",
            "The aspect resultant-length distribution appears broader among provisional positives than in the full candidate population; review this alongside missingness and spatial coverage before assigning physical meaning.",
            "The contextual HydroRIVERS distance histogram appears more concentrated at shorter distances for provisional positives. HydroRIVERS remains excluded from the strict 2018 as-of predictor set because source availability by the issue time is not demonstrated.",
        ],
        "feature_decisions": decisions,
        "lineage_temporal_audit_rows": len(temporal_lineage),
        "dynamic_temporal_audit": dynamic_temporal_audit,
        "feature_dictionary_columns": dictionary.columns.tolist(),
        "feature_dictionary_metadata": dictionary_metadata,
        "physical_range_violations": range_violations,
        "checks": checks,
        "critical_failures": critical_failures,
        "limitations": list(dict.fromkeys(limitations)),
        "input_files": inputs,
        "outputs": {
            "availability_audit": str(availability_path.relative_to(ROOT)),
            "quality_report": str((ML / "feature_quality_report.json").relative_to(ROOT)),
            "markdown_report": str((REPORTS / "FEATURE_ENGINEERING_REPORT.md").relative_to(ROOT)),
            "feature_quality_summary": str((ML / "feature_quality_summary.csv").relative_to(ROOT)),
            "temporal_lineage_audit": str((REPORTS / "feature_temporal_lineage_audit.csv").relative_to(ROOT)),
        },
        "reproducibility": {
            "python_version": sys.version,
            "pandas_version": pd.__version__,
            "numpy_version": np.__version__,
            "geopandas_version": gpd.__version__,
            "script": "scripts/phase3/20_validate_engineered_feature_dataset.py",
            "run_command": "python scripts/phase3/20_validate_engineered_feature_dataset.py",
        },
    }

    feature_summary_path = ML / "feature_quality_summary.csv"
    pd.DataFrame(all_stats).to_csv(feature_summary_path, index=False)
    quality_path = ML / "feature_quality_report.json"
    quality_path.write_text(json.dumps(json_safe(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path = REPORTS / "FEATURE_ENGINEERING_REPORT.md"
    md_path.write_text(markdown_report(report), encoding="utf-8")

    print("\nTASK 9 FEATURE QUALITY AUDIT", flush=True)
    print("Status:", status)
    print("Feature-table rows:", f"{n:,}")
    print("Unique cell IDs:", f"{unique_cells:,}")
    print("Duplicate cell/time pairs:", pair_dups)
    print("Cutoff-after-prediction rows:", cutoff_violations)
    print("Rows exactly 72 hours:", report["temporal"]["rows_exactly_72_hours"])
    print("Critical failures:", len(critical_failures))
    print("\nOutputs:")
    print("-", availability_path.relative_to(ROOT))
    print("-", quality_path.relative_to(ROOT))
    print("-", md_path.relative_to(ROOT))
    print("-", feature_summary_path.relative_to(ROOT))
    print("-", (REPORTS / "feature_temporal_lineage_audit.csv").relative_to(ROOT))
    if critical_failures:
        print("\nCritical failures:")
        for failure in critical_failures:
            print("-", failure["check"], ":", failure["detail"])
        return 2
    print("\nNo critical structural/temporal/spatial failures detected.")
    print("Known limitations remain documented; no imputation/model fitting/splitting performed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")