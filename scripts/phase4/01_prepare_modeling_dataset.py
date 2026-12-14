#!/usr/bin/env python3
"""Phase 4 Task 2: prepare the single-event spatial benchmark dataset and splits.

Run from the repository root:
    python scripts/phase4/01_prepare_modeling_dataset.py

Primary spatial block width: 275 grid cells (27.5 km).
Sensitivity width: 206 grid cells (20.6 km), attempted separately and reported.

The script creates the required Task 2 Parquet dataset and split-assignment CSV.
It uses spatially disjoint block groups as the primary validation track. Event-
held-out assignments are created only when Task 1 explicitly certifies enough
independent eligible events; otherwise that column is left blank and the report
states why. Missing feature values are retained; no imputation is fitted here.

Scope: the current 2018 labels support a single-event retrospective spatial
benchmark only. The issue time is hypothetical/back-calculated. The outputs
must not be described as operational 72-hour forecast validation or unseen-
event generalisation.
"""
from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next((p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
             if all((p / marker).is_dir() for marker in ROOT_MARKERS)), None)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/ and scripts/).")

ML = ROOT / "data/processed/ml"
REPORTS = ROOT / "reports/phase4"
PATHS = {
    "features": ML / "forecast_feature_table.csv",
    "labels": ML / "sample_label_audit.csv",
    "readiness": ML / "model_readiness_audit.json",
    "eligibility": ML / "model_training_eligibility.csv",
    "quality": ML / "feature_quality_report.json",
    "dictionary": ML / "feature_dictionary.csv",
}
OUTPUT_PARQUET = ML / "modeling_dataset.parquet"
OUTPUT_SPLITS = ML / "split_assignments.csv"
OUTPUT_REPORT = REPORTS / "TASK2_SPATIAL_SPLIT_AUDIT.md"
PRIMARY_FEATURES = ["elevation_mean_m", "slope_mean_deg", "aspect_sin_mean", "aspect_cos_mean"]
CONFIRMED_POSITIVE = {"CONFIRMED_POSITIVE"}
CONFIRMED_NEGATIVE = {"CONFIRMED_NEGATIVE", "ASSESSED_NOT_FLOODED"}
PRIMARY_BLOCK_CELLS_DEFAULT = 275
SENSITIVITY_BLOCK_CELLS_DEFAULT = 206


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def parse_utc(series: pd.Series, field_name: str) -> pd.Series:
    parsed = pd.to_datetime(series, utc=True, errors="coerce")
    if parsed.isna().any():
        raise ValueError(f"{field_name} contains {int(parsed.isna().sum()):,} missing/unparseable timestamps.")
    return parsed


def make_group_split(y: pd.Series, groups: pd.Series, seed: int, name: str, attempts: int = 2000) -> pd.Series:
    """Deterministic 60/20/20 group-disjoint split with both classes per partition."""
    from sklearn.model_selection import GroupShuffleSplit

    y_array = y.astype(int).to_numpy()
    group_array = groups.astype(str).to_numpy()
    n_groups = len(set(group_array))
    if n_groups < 5:
        raise ValueError(f"{name}: only {n_groups} occupied blocks; at least 5 are needed for a practical 3-way group split.")
    indices = np.arange(len(y_array))

    for offset in range(attempts):
        random_seed = seed + offset
        outer = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=random_seed)
        dev_idx, test_idx = next(outer.split(indices, y_array, group_array))
        inner = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=random_seed + 10000)
        train_rel, val_rel = next(inner.split(dev_idx, y_array[dev_idx], group_array[dev_idx]))
        train_idx, val_idx = dev_idx[train_rel], dev_idx[val_rel]
        partitions = {"train": train_idx, "validation": val_idx, "test": test_idx}
        if any(len(ix) == 0 or set(np.unique(y_array[ix])) != {0, 1} for ix in partitions.values()):
            continue
        sets = {key: set(group_array[ix]) for key, ix in partitions.items()}
        if (sets["train"] & sets["validation"] or sets["train"] & sets["test"]
                or sets["validation"] & sets["test"]):
            continue
        result = pd.Series(index=np.arange(len(y_array)), dtype="string")
        for key, ix in partitions.items():
            result.iloc[ix] = key
        return result
    raise ValueError(
        f"{name}: no group-disjoint 60/20/20 allocation with both classes in each partition "
        f"was found after {attempts} deterministic attempts. The split is not weakened automatically."
    )


def block_ids(rows: pd.Series, cols: pd.Series, width: int) -> pd.Series:
    r = pd.to_numeric(rows, errors="raise").astype("int64") // width
    c = pd.to_numeric(cols, errors="raise").astype("int64") // width
    return "r" + r.astype(str) + "_c" + c.astype(str)


def overlap_count(frame: pd.DataFrame, group_col: str, split_col: str) -> int:
    counts = frame.groupby(group_col, dropna=False)[split_col].nunique(dropna=True)
    return int((counts > 1).sum())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--block-cells", type=int, default=PRIMARY_BLOCK_CELLS_DEFAULT,
                        help="Primary block width in 100 m grid cells (default 275).")
    parser.add_argument("--sensitivity-block-cells", type=int, default=SENSITIVITY_BLOCK_CELLS_DEFAULT,
                        help="Secondary sensitivity width in 100 m grid cells (default 206).")
    args = parser.parse_args()

    if args.block_cells < 1 or args.sensitivity_block_cells < 1:
        raise ValueError("Block widths must be positive integers.")
    missing = [str(p.relative_to(ROOT)) for p in PATHS.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required Task 1 / Phase 3 input(s) missing:\n- " + "\n- ".join(missing))

    readiness = read_json(PATHS["readiness"])
    if readiness.get("overall_status") != "READY_FOR_SINGLE_EVENT_SPATIAL_BASELINE_ONLY" or not readiness.get("spatial_baseline_ready", False):
        raise ValueError(
            "Task 1 has not certified the single-event spatial benchmark as ready. "
            f"Current status: {readiness.get('overall_status')!r}. Run the revised Task 1 audit first."
        )
    if readiness.get("operational_72h_forecast_ready") is not False:
        raise ValueError("Expected explicit operational forecast readiness=False for the current 2018 snapshot.")

    eligibility = pd.read_csv(PATHS["eligibility"], dtype=str, keep_default_na=False)
    required_eligibility = eligibility.loc[eligibility["modelling_objective"].eq("single_event_retrospective_spatial_baseline")]
    if required_eligibility.empty or required_eligibility.iloc[0]["eligibility"] != "READY_FOR_SPATIAL_BASELINE":
        raise ValueError("Eligibility register does not permit the single-event spatial baseline.")

    quality = read_json(PATHS["quality"])
    decisions = {str(x.get("feature_name")): str(x.get("classification", "")) for x in quality.get("feature_decisions", [])}
    not_approved = [x for x in PRIMARY_FEATURES if decisions.get(x) != "APPROVED_FOR_OPERATIONAL_USE"]
    if not_approved:
        raise ValueError("Primary predictor approval check failed: " + ", ".join(not_approved))
    dictionary = pd.read_csv(PATHS["dictionary"], dtype=str, keep_default_na=False)
    if "feature_name" not in dictionary.columns or not set(PRIMARY_FEATURES).issubset(set(dictionary["feature_name"])):
        raise ValueError("Feature dictionary does not contain every primary predictor.")

    feature_header = pd.read_csv(PATHS["features"], nrows=0).columns.tolist()
    required_feature_cols = {
        "cell_id", "event_id", "row", "col", "prediction_time_utc",
        "feature_cutoff_time_utc", "target_valid_time_utc", *PRIMARY_FEATURES,
    }
    if not required_feature_cols.issubset(feature_header):
        raise ValueError("Feature table missing: " + ", ".join(sorted(required_feature_cols - set(feature_header))))
    features = pd.read_csv(
        PATHS["features"], usecols=sorted(required_feature_cols), low_memory=False,
        dtype={"cell_id": "string", "event_id": "string"},
    )
    labels = pd.read_csv(PATHS["labels"], low_memory=False,
                         dtype={"cell_id": "string", "event_id": "string", "sample_id": "string"})
    if "prediction_time" not in labels.columns and "prediction_time_utc" not in labels.columns:
        raise ValueError("Label audit lacks prediction_time/prediction_time_utc.")
    if "prediction_time_utc" not in labels.columns:
        labels = labels.rename(columns={"prediction_time": "prediction_time_utc"})
    required_label_cols = {"cell_id", "event_id", "prediction_time_utc", "target_label_status", "target_flood_72h"}
    if not required_label_cols.issubset(labels.columns):
        raise ValueError("Label audit missing: " + ", ".join(sorted(required_label_cols - set(labels.columns))))
    for frame, name in ((features, "feature table"), (labels, "label audit")):
        frame["cell_id"] = frame["cell_id"].astype("string").str.strip()
        frame["event_id"] = frame["event_id"].astype("string").str.strip()
        if frame[["cell_id", "event_id"]].isna().any().any() or (frame[["cell_id", "event_id"]] == "").any().any():
            raise ValueError(f"{name} contains blank cell_id/event_id values.")
        frame["prediction_time_utc"] = parse_utc(frame["prediction_time_utc"], f"{name}.prediction_time_utc")
    key_cols = ["cell_id", "event_id", "prediction_time_utc"]
    if features.duplicated(key_cols).any() or labels.duplicated(key_cols).any():
        raise ValueError("Duplicate cell/event/prediction-time keys found.")

    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    selected_labels = labels.loc[statuses.isin(CONFIRMED_POSITIVE | CONFIRMED_NEGATIVE)].copy()
    if selected_labels.empty:
        raise ValueError("No confirmed binary labels are present.")
    status_selected = selected_labels["target_label_status"].astype(str).str.upper().str.strip()
    derived_target = np.where(status_selected.isin(CONFIRMED_POSITIVE), 1, 0).astype("int8")
    supplied = pd.to_numeric(selected_labels["target_flood_72h"], errors="coerce")
    mismatch = supplied.notna() & supplied.ne(derived_target)
    if mismatch.any():
        raise ValueError("Provided target values contradict confirmed label statuses.")
    selected_labels["target_flood_72h"] = derived_target

    joined = features.merge(
        selected_labels[[*key_cols, "target_label_status", "target_flood_72h"] + (["prediction_time_status"] if "prediction_time_status" in selected_labels.columns else [])],
        on=key_cols, how="inner", validate="one_to_one",
    )
    if joined.empty:
        raise ValueError("No feature rows matched confirmed labels on cell/event/issue time.")
    unmatched_labels = selected_labels.merge(features[key_cols], on=key_cols, how="left", indicator=True).query("_merge == 'left_only'")
    if len(unmatched_labels):
        raise ValueError(f"{len(unmatched_labels):,} confirmed label rows have no matching feature row.")
    if joined["target_flood_72h"].nunique() != 2:
        raise ValueError("The joined modelling population does not contain both classes.")

    joined["feature_cutoff_time_utc"] = parse_utc(joined["feature_cutoff_time_utc"], "feature_cutoff_time_utc")
    joined["target_valid_time_utc"] = parse_utc(joined["target_valid_time_utc"], "target_valid_time_utc")
    if (joined["feature_cutoff_time_utc"] > joined["prediction_time_utc"]).any():
        raise ValueError("Feature cutoff after prediction time detected.")
    if not joined["target_valid_time_utc"].eq(joined["prediction_time_utc"] + pd.Timedelta(hours=72)).all():
        raise ValueError("At least one target valid time is not exactly 72 hours after prediction time.")
    for name in PRIMARY_FEATURES:
        joined[name] = pd.to_numeric(joined[name], errors="coerce")
        if joined[name].notna().sum() == 0:
            raise ValueError(f"Primary feature {name} is entirely missing in the labelled population.")

    joined["row"] = pd.to_numeric(joined["row"], errors="raise").astype("int64")
    joined["col"] = pd.to_numeric(joined["col"], errors="raise").astype("int64")
    joined["spatial_block_id"] = block_ids(joined["row"], joined["col"], args.block_cells)
    joined["spatial_block_split"] = make_group_split(
        joined["target_flood_72h"], joined["spatial_block_id"], args.seed, "Primary spatial split"
    ).to_numpy()

    # 206-cell block sensitivity split: report if feasible, but it is not the
    # primary assignment and must not replace the predeclared 275-cell split.
    joined["spatial_block_id_206_sensitivity"] = block_ids(joined["row"], joined["col"], args.sensitivity_block_cells)
    try:
        joined["spatial_block_split_206_sensitivity"] = make_group_split(
            joined["target_flood_72h"], joined["spatial_block_id_206_sensitivity"], args.seed + 50000,
            "206-cell sensitivity spatial split",
        ).to_numpy()
        sensitivity_status = "CREATED"
    except ValueError as exc:
        joined["spatial_block_split_206_sensitivity"] = "NOT_AVAILABLE"
        sensitivity_status = f"NOT_AVAILABLE: {exc}"

    event_validation_ready = bool(readiness.get("event_validation_ready", False))
    if event_validation_ready and joined["event_id"].nunique() >= 3:
        joined["event_holdout_split"] = make_group_split(
            joined["target_flood_72h"], joined["event_id"], args.seed, "Event-held-out split"
        ).to_numpy()
        event_holdout_status = "CREATED"
    else:
        joined["event_holdout_split"] = ""
        event_holdout_status = "NOT_AVAILABLE_SINGLE_EVENT_OR_INSUFFICIENT_INDEPENDENT_EVENTS"

    if overlap_count(joined, "spatial_block_id", "spatial_block_split") != 0:
        raise AssertionError("Primary spatial-block leakage detected.")
    if sensitivity_status == "CREATED" and overlap_count(joined, "spatial_block_id_206_sensitivity", "spatial_block_split_206_sensitivity") != 0:
        raise AssertionError("206-cell sensitivity spatial-block leakage detected.")
    if event_holdout_status == "CREATED" and overlap_count(joined, "event_id", "event_holdout_split") != 0:
        raise AssertionError("Event-held-out leakage detected.")
    if joined["cell_id"].duplicated().any():
        raise AssertionError("A cell appears more than once in this single-snapshot modelling dataset.")

    joined["benchmark_scope"] = "SINGLE_EVENT_RETROSPECTIVE_SPATIAL_BENCHMARK_ONLY"
    joined["operational_72h_forecast_eligible"] = False
    model_cols = [
        "cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc",
        "row", "col", "spatial_block_id", "spatial_block_split", "spatial_block_id_206_sensitivity",
        "spatial_block_split_206_sensitivity", "event_holdout_split", "target_label_status",
        "target_flood_72h", *PRIMARY_FEATURES, "benchmark_scope", "operational_72h_forecast_eligible",
    ]
    if "prediction_time_status" in joined.columns:
        model_cols.insert(3, "prediction_time_status")
    modelling = joined[model_cols].copy()
    assignments = joined[[
        "cell_id", "event_id", "prediction_time_utc", "target_flood_72h", "spatial_block_id",
        "spatial_block_split", "spatial_block_id_206_sensitivity", "spatial_block_split_206_sensitivity",
        "event_holdout_split",
    ]].copy()
    assignments.insert(0, "sample_id", (
        joined["event_id"].astype(str) + "|" + joined["cell_id"].astype(str) + "|" + joined["prediction_time_utc"].astype(str)
    ))
    assignments["split_seed"] = args.seed
    assignments["spatial_block_cells_primary"] = args.block_cells
    assignments["spatial_block_width_m_primary"] = args.block_cells * 100
    assignments["spatial_block_cells_sensitivity"] = args.sensitivity_block_cells
    assignments["spatial_block_width_m_sensitivity"] = args.sensitivity_block_cells * 100
    assignments["event_holdout_status"] = event_holdout_status
    assignments["benchmark_scope"] = "SINGLE_EVENT_RETROSPECTIVE_SPATIAL_BENCHMARK_ONLY"

    # Verify both classes are present in every primary split.
    class_counts = joined.groupby("spatial_block_split")["target_flood_72h"].agg(["count", "sum", "nunique"])
    if set(class_counts.index) != {"train", "validation", "test"} or not class_counts["nunique"].eq(2).all():
        raise ValueError("Primary split does not contain both classes in train/validation/test.")

    ML.mkdir(parents=True, exist_ok=True)
    REPORTS.mkdir(parents=True, exist_ok=True)
    temp_paths: list[Path] = []
    try:
        with tempfile.NamedTemporaryFile(dir=ML, suffix=".parquet.tmp", delete=False) as tmp:
            parquet_tmp = Path(tmp.name)
        temp_paths.append(parquet_tmp)
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="", dir=ML, suffix=".csv.tmp", delete=False) as tmp:
            csv_tmp = Path(tmp.name)
        temp_paths.append(csv_tmp)
        modelling.to_parquet(parquet_tmp, index=False)
        assignments.to_csv(csv_tmp, index=False)
        os.replace(parquet_tmp, OUTPUT_PARQUET)
        os.replace(csv_tmp, OUTPUT_SPLITS)
    except ImportError as exc:
        raise SystemExit("A Parquet engine is required. Install pyarrow and rerun.") from exc
    finally:
        for path in temp_paths:
            if path.exists():
                path.unlink()

    report_lines = [
        "# Phase 4 Task 2 — Spatial Split Audit", "",
        f"**Generated (UTC):** {pd.Timestamp.now(tz='UTC').isoformat()}",
        "**Status:** `PREPARED_SINGLE_EVENT_SPATIAL_BENCHMARK_ONLY`", "",
        "## Labelled population", "",
        f"- Samples: **{len(modelling):,}**",
        f"- Positive: **{int(joined['target_flood_72h'].eq(1).sum()):,}**",
        f"- Assessed-not-flooded: **{int(joined['target_flood_72h'].eq(0).sum()):,}**",
        f"- Events: **{joined['event_id'].nunique():,}**",
        f"- Primary features: **{', '.join(PRIMARY_FEATURES)}**",
        "- Missing feature values imputed: **0**", "",
        "## Primary spatial validation", "",
        f"- Block width: **{args.block_cells * 100:,} m ({args.block_cells} grid cells)**",
        f"- Occupied primary blocks: **{joined['spatial_block_id'].nunique():,}**",
        f"- Block overlap across train/validation/test: **{overlap_count(joined, 'spatial_block_id', 'spatial_block_split')}**",
        "- Both classes in each partition: **yes**", "",
        "| Partition | Samples | Positives | Negatives |", "|---|---:|---:|---:|",
    ]
    for split_name in ("train", "validation", "test"):
        subset = joined.loc[joined["spatial_block_split"].eq(split_name)]
        report_lines.append(f"| {split_name} | {len(subset):,} | {int(subset['target_flood_72h'].eq(1).sum()):,} | {int(subset['target_flood_72h'].eq(0).sum()):,} |")
    report_lines += [
        "", "## Sensitivity and event validation", "",
        f"- 206-cell (20.6 km) sensitivity split: **{sensitivity_status}**",
        f"- Event-held-out split: **{event_holdout_status}**", "",
        "## Interpretation limits", "",
        "- The primary split keeps every 27.5 km grid block wholly within one partition.",
        "- No additional spatial buffer is applied between blocks assigned to different partitions; adjacent blocks may border one another.",
        "- Only one event has suitable time-specific labels, so this does not test unseen-event generalisation.",
        "- The 2018 issue time is hypothetical/back-calculated. Do not report these results as operational 72-hour forecast skill.",
        "- This dataset supports a single-event retrospective spatial benchmark only.", "",
        "## Outputs", "",
        f"- `{OUTPUT_PARQUET.relative_to(ROOT)}`",
        f"- `{OUTPUT_SPLITS.relative_to(ROOT)}`", "",
    ]
    OUTPUT_REPORT.write_text("\n".join(report_lines), encoding="utf-8")

    print("PHASE 4 TASK 2 — MODELLING DATASET AND SPATIAL SPLITS")
    print("Status: PREPARED_SINGLE_EVENT_SPATIAL_BENCHMARK_ONLY")
    print(f"Samples: {len(modelling):,} | positives: {int(joined['target_flood_72h'].eq(1).sum()):,} | negatives: {int(joined['target_flood_72h'].eq(0).sum()):,}")
    print(f"Primary block: {args.block_cells * 100:,} m ({args.block_cells} cells); occupied blocks: {joined['spatial_block_id'].nunique():,}")
    print("Primary block leakage:", overlap_count(joined, "spatial_block_id", "spatial_block_split"))
    print("206-cell sensitivity:", sensitivity_status)
    print("Event-held-out validation:", event_holdout_status)
    print("Imputation performed: no")
    print("Operational 72-hour forecast claim supported: no")
    print("Outputs:")
    print("-", OUTPUT_PARQUET.relative_to(ROOT))
    print("-", OUTPUT_SPLITS.relative_to(ROOT))
    print("-", OUTPUT_REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
