#!/usr/bin/env python3
"""Phase 4 Task 2: prepare a modelling table and leakage-aware split assignments.

Run from the repository root:
    python scripts/phase4/01_prepare_modeling_dataset.py --block-cells 10

IMPORTANT
---------
The script is deliberately gated by the Phase 4 Task 1 readiness audit. It will
not create or overwrite modelling_dataset.parquet or split_assignments.csv while
Task 1 reports that supervised 72-hour modelling is not ready.

When readiness passes, it:
  * selects only explicitly approved, predeclared SRTM baseline predictors;
  * joins confirmed labels to features by cell, event and prediction time;
  * checks the frozen 72-hour target and feature-cutoff timestamps;
  * retains missing feature values without imputing them;
  * creates separate spatial-blocked and event-held-out split tracks; and
  * writes outputs transactionally after all validation checks pass.

It does not fit a model or calculate performance metrics.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import tempfile
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next(
    (p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
     if all((p / marker).is_dir() for marker in ROOT_MARKERS)),
    None,
)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/, scripts/).")

ML = ROOT / "data/processed/ml"
DOCS = ROOT / "docs"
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

# Predeclared baseline feature set. Do not expand it by selecting every numeric
# column in the feature table. Alternative approved terrain descriptors are
# reserved for later sensitivity/ablation analysis.
PRIMARY_FEATURES = [
    "elevation_mean_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
]
CONFIRMED_POSITIVE = {"CONFIRMED_POSITIVE"}
CONFIRMED_NEGATIVE = {"CONFIRMED_NEGATIVE", "ASSESSED_NOT_FLOODED"}


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object in {path}")
    return value


def first_existing_column(df: pd.DataFrame, options: list[str], purpose: str) -> str:
    for column in options:
        if column in df.columns:
            return column
    raise ValueError(f"Could not find {purpose}; expected one of: {options}")


def parse_utc(series: pd.Series, field_name: str) -> pd.Series:
    parsed = pd.to_datetime(series, utc=True, errors="coerce")
    if parsed.isna().any():
        count = int(parsed.isna().sum())
        raise ValueError(f"{field_name} contains {count:,} missing or unparseable timestamps.")
    return parsed


def readiness_blockers(readiness: dict[str, Any], eligibility: pd.DataFrame) -> list[str]:
    blockers: list[str] = []
    status = str(readiness.get("overall_status", "UNKNOWN"))
    if status != "READY_FOR_SUPERVISED_MODELING":
        blockers.append(f"Task 1 overall_status is {status!r}, not READY_FOR_SUPERVISED_MODELING.")

    labels = readiness.get("labels", {})
    if not bool(labels.get("binary_supervised_fit_ready", False)):
        blockers.append("Task 1 does not certify binary supervised labels as fit-ready.")
    if int(labels.get("confirmed_positives", 0) or 0) <= 0:
        blockers.append("There are no confirmed-positive labels; provisional candidates do not satisfy this requirement.")
    if int(labels.get("confirmed_negatives", 0) or 0) <= 0:
        blockers.append("There are no confirmed assessed-not-flooded labels.")
    if not bool(readiness.get("event_validation_ready", False)):
        blockers.append("Task 1 does not certify a sufficient event-independent 72-hour validation population.")

    blocking_items = [
        item for item in readiness.get("blocking_issues", [])
        if str(item.get("severity", "")).upper() == "BLOCKER"
    ]
    if blocking_items:
        blockers.append(
            "Task 1 still records blocker(s): "
            + "; ".join(str(item.get("issue", "unspecified")) for item in blocking_items)
        )

    required_objective = "supervised_72h_binary_flood_presence"
    if not {"modelling_objective", "eligibility"}.issubset(eligibility.columns):
        blockers.append("model_training_eligibility.csv lacks its required columns.")
    else:
        rows = eligibility.loc[eligibility["modelling_objective"].eq(required_objective)]
        if rows.empty:
            blockers.append(f"Eligibility register has no row for {required_objective}.")
        elif not rows.iloc[0]["eligibility"] in {"ELIGIBLE", "READY", "READY_FOR_TRAINING"}:
            blockers.append(
                "Eligibility register does not permit the frozen 72-hour binary objective "
                f"(current value: {rows.iloc[0]['eligibility']!r})."
            )
    return blockers


def group_split(y: pd.Series, groups: pd.Series, seed: int, track_name: str) -> pd.Series:
    """Create deterministic ~60/20/20 group splits, requiring both classes per split."""
    try:
        from sklearn.model_selection import GroupShuffleSplit
    except ImportError as exc:
        raise SystemExit("scikit-learn is required once the Task 1 readiness gate passes.") from exc

    unique_groups = pd.Series(groups).nunique(dropna=True)
    if unique_groups < 3:
        raise ValueError(
            f"{track_name}: need at least 3 distinct groups for train/validation/test; "
            f"found {unique_groups}."
        )

    y_array = y.astype(int).to_numpy()
    group_array = groups.astype(str).to_numpy()
    indices = np.arange(len(y_array))

    for offset in range(250):
        this_seed = seed + offset
        outer = GroupShuffleSplit(n_splits=1, test_size=0.20, random_state=this_seed)
        dev_idx, test_idx = next(outer.split(indices, y_array, group_array))
        inner = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=this_seed + 10000)
        train_rel, val_rel = next(
            inner.split(dev_idx, y_array[dev_idx], group_array[dev_idx])
        )
        train_idx = dev_idx[train_rel]
        val_idx = dev_idx[val_rel]
        split_indices = {"train": train_idx, "validation": val_idx, "test": test_idx}

        if any(len(idx) == 0 or len(np.unique(y_array[idx])) < 2 for idx in split_indices.values()):
            continue
        # Explicitly verify group disjointness.
        group_sets = {
            name: set(group_array[idx].tolist()) for name, idx in split_indices.items()
        }
        if (group_sets["train"] & group_sets["validation"] or
                group_sets["train"] & group_sets["test"] or
                group_sets["validation"] & group_sets["test"]):
            continue

        result = pd.Series(index=np.arange(len(y_array)), dtype="string")
        for name, idx in split_indices.items():
            result.iloc[idx] = name
        return result

    raise ValueError(
        f"{track_name}: no group-disjoint 60/20/20 assignment with both target classes "
        "in every partition was found after 250 deterministic attempts. Review event/block "
        "counts and class support; do not weaken the leakage controls silently."
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--block-cells", type=int, default=None,
        help="Width/height of each spatial block in 100 m grid cells. Set only after "
             "reviewing spatial autocorrelation and block-size sensitivity.",
    )
    parser.add_argument("--seed", type=int, default=42, help="Deterministic split search seed (default: 42).")
    args = parser.parse_args()

    print("Repository root:", ROOT)
    print("Checking Task 1 readiness gate before reading or writing modelling outputs...")

    missing = [str(path.relative_to(ROOT)) for path in PATHS.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError(
            "Required Task 1 / Phase 3 input(s) are missing:\n- " + "\n- ".join(missing)
        )

    readiness = read_json(PATHS["readiness"])
    eligibility = pd.read_csv(PATHS["eligibility"], dtype=str, keep_default_na=False)
    blockers = readiness_blockers(readiness, eligibility)

    print("Task 1 status:", readiness.get("overall_status", "UNKNOWN"))
    labels_summary = readiness.get("labels", {})
    print("Confirmed positives:", f"{int(labels_summary.get('confirmed_positives', 0) or 0):,}")
    print("Provisional positives (not fit-ready labels):", f"{int(labels_summary.get('provisional_positive_candidates', 0) or 0):,}")
    print("Confirmed negatives:", f"{int(labels_summary.get('confirmed_negatives', 0) or 0):,}")
    print("Unknown labels:", f"{int(labels_summary.get('unknown_labels', 0) or 0):,}")

    if blockers:
        print("\nTASK 2 PREPARATION GATE: BLOCKED")
        for item in blockers:
            print("-", item)
        print("\nNo modelling dataset or split assignments were created or modified.")
        for output in (OUTPUT_PARQUET, OUTPUT_SPLITS):
            if output.exists():
                print("WARNING: pre-existing output left untouched; verify its provenance:", output.relative_to(ROOT))
        return 2

    if args.block_cells is None or args.block_cells < 1:
        raise ValueError(
            "--block-cells is required after readiness passes. Determine the block width "
            "from spatial autocorrelation and block-size sensitivity analysis; do not "
            "choose it arbitrarily."
        )

    # Load and validate the approved predictor decision register.
    quality = read_json(PATHS["quality"])
    decisions = {
        str(item.get("feature_name")): str(item.get("classification", ""))
        for item in quality.get("feature_decisions", [])
    }
    not_approved = [name for name in PRIMARY_FEATURES if decisions.get(name) != "APPROVED_FOR_OPERATIONAL_USE"]
    if not_approved:
        raise ValueError("Primary predictors are not explicitly approved by the quality report: " + ", ".join(not_approved))

    dictionary = pd.read_csv(PATHS["dictionary"], dtype=str, keep_default_na=False)
    if "feature_name" not in dictionary.columns:
        raise ValueError("Feature dictionary lacks feature_name.")
    absent_dictionary = [name for name in PRIMARY_FEATURES if name not in set(dictionary["feature_name"])]
    if absent_dictionary:
        raise ValueError("Primary predictors are missing from feature_dictionary.csv: " + ", ".join(absent_dictionary))

    # Read only the fields required for the dataset; the original feature table is retained.
    feature_header = pd.read_csv(PATHS["features"], nrows=0).columns.tolist()
    required_feature_cols = {
        "cell_id", "event_id", "row", "col", "prediction_time_utc",
        "feature_cutoff_time_utc", "target_valid_time_utc", *PRIMARY_FEATURES,
    }
    missing_features = sorted(required_feature_cols - set(feature_header))
    if missing_features:
        raise ValueError("Feature table is missing required columns: " + ", ".join(missing_features))
    features = pd.read_csv(
        PATHS["features"],
        usecols=sorted(required_feature_cols),
        dtype={"cell_id": "string", "event_id": "string"},
        low_memory=False,
    )

    labels = pd.read_csv(PATHS["labels"], dtype={"cell_id": "string", "event_id": "string"}, low_memory=False)
    if "cell_id" not in labels.columns or "event_id" not in labels.columns:
        raise ValueError("Label audit must contain cell_id and event_id.")
    label_time_col = first_existing_column(
        labels, ["prediction_time_utc", "prediction_time"], "label prediction time"
    )
    if label_time_col != "prediction_time_utc":
        labels = labels.rename(columns={label_time_col: "prediction_time_utc"})

    required_label_cols = {"cell_id", "event_id", "prediction_time_utc", "target_label_status"}
    missing_label_cols = sorted(required_label_cols - set(labels.columns))
    if missing_label_cols:
        raise ValueError("Label audit is missing required columns: " + ", ".join(missing_label_cols))

    # Normalize timestamps and keys before any join.
    for frame, name in ((features, "feature table"), (labels, "label audit")):
        frame["cell_id"] = frame["cell_id"].astype("string").str.strip()
        frame["event_id"] = frame["event_id"].astype("string").str.strip()
        if frame[["cell_id", "event_id"]].isna().any().any() or (frame[["cell_id", "event_id"]] == "").any().any():
            raise ValueError(f"{name} contains blank cell_id or event_id values.")
        frame["prediction_time_utc"] = parse_utc(frame["prediction_time_utc"], f"{name}.prediction_time_utc")

    key_cols = ["cell_id", "event_id", "prediction_time_utc"]
    if features.duplicated(key_cols).any():
        raise ValueError("Feature table has duplicate cell/event/prediction-time keys.")
    if labels.duplicated(key_cols).any():
        raise ValueError("Label audit has duplicate cell/event/prediction-time keys.")

    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    labels = labels.loc[statuses.isin(CONFIRMED_POSITIVE | CONFIRMED_NEGATIVE)].copy()
    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    derived_target = np.where(statuses.isin(CONFIRMED_POSITIVE), 1, 0).astype("int8")
    if "target_flood_72h" in labels.columns:
        supplied = pd.to_numeric(labels["target_flood_72h"], errors="coerce")
        mismatch = supplied.notna() & supplied.ne(derived_target)
        if mismatch.any():
            raise ValueError("target_flood_72h values contradict confirmed label statuses.")
    labels["target_flood_72h"] = derived_target

    joined = features.merge(labels[key_cols + ["target_label_status", "target_flood_72h"]],
                            on=key_cols, how="inner", validate="one_to_one")
    if joined.empty:
        raise ValueError("No feature rows matched confirmed labels using cell_id, event_id and prediction_time_utc.")

    unmatched_labels = len(labels.merge(features[key_cols], on=key_cols, how="left", indicator=True).query("_merge == 'left_only'"))
    if unmatched_labels:
        raise ValueError(f"{unmatched_labels:,} confirmed label rows have no matching feature row.")

    # Enforce the frozen target and predictor cutoff.
    joined["feature_cutoff_time_utc"] = parse_utc(joined["feature_cutoff_time_utc"], "feature_cutoff_time_utc")
    joined["target_valid_time_utc"] = parse_utc(joined["target_valid_time_utc"], "target_valid_time_utc")
    if (joined["feature_cutoff_time_utc"] > joined["prediction_time_utc"]).any():
        raise ValueError("At least one feature cutoff occurs after its prediction issue time.")
    expected_target_time = joined["prediction_time_utc"] + pd.Timedelta(hours=72)
    if not joined["target_valid_time_utc"].eq(expected_target_time).all():
        raise ValueError("At least one target_valid_time_utc is not exactly prediction_time_utc + 72 hours.")

    # Preserve missing values; only reject columns that are wholly missing or constant.
    for feature_name in PRIMARY_FEATURES:
        joined[feature_name] = pd.to_numeric(joined[feature_name], errors="coerce")
        if joined[feature_name].notna().sum() == 0:
            raise ValueError(f"Primary predictor {feature_name} is entirely missing in the labelled population.")

    if joined["target_flood_72h"].nunique() != 2:
        raise ValueError("The confirmed modelling population does not contain both target classes.")
    event_counts = joined.groupby("event_id")["target_flood_72h"].nunique()
    if event_counts.index.nunique() < 3:
        raise ValueError(
            "At least three distinct labelled flood events are required for separate "
            "train/validation/test event-held-out evaluation."
        )

    joined["row"] = pd.to_numeric(joined["row"], errors="raise").astype("int64")
    joined["col"] = pd.to_numeric(joined["col"], errors="raise").astype("int64")
    joined["spatial_block_id"] = (
        "r" + (joined["row"] // args.block_cells).astype(str)
        + "_c" + (joined["col"] // args.block_cells).astype(str)
    )

    spatial_split = group_split(joined["target_flood_72h"], joined["spatial_block_id"], args.seed, "Spatial-blocked split")
    event_split = group_split(joined["target_flood_72h"], joined["event_id"], args.seed, "Event-held-out split")

    # Independent split tracks answer different generalisation questions.
    # Each track is checked for its own grouping constraint.
    joined["spatial_block_split"] = spatial_split.to_numpy()
    joined["event_holdout_split"] = event_split.to_numpy()

    def overlap_count(group_col: str, split_col: str) -> int:
        counts = joined.groupby(group_col, dropna=False)[split_col].nunique()
        return int((counts > 1).sum())

    if overlap_count("spatial_block_id", "spatial_block_split") != 0:
        raise AssertionError("Spatial block leakage detected after split assignment.")
    if overlap_count("event_id", "event_holdout_split") != 0:
        raise AssertionError("Event leakage detected after event-held-out assignment.")
    if overlap_count("cell_id", "spatial_block_split") != 0:
        raise AssertionError("Cell leakage detected after spatial-blocked assignment.")

    modelling_cols = [
        "cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc",
        "target_valid_time_utc", "row", "col", "spatial_block_id",
        "target_label_status", "target_flood_72h", *PRIMARY_FEATURES,
    ]
    modelling = joined[modelling_cols].copy()
    assignments = joined[[
        "cell_id", "event_id", "prediction_time_utc", "target_flood_72h",
        "spatial_block_id", "spatial_block_split", "event_holdout_split",
    ]].copy()
    assignments.insert(0, "sample_id", (
        joined["event_id"].astype(str) + "|" + joined["cell_id"].astype(str)
        + "|" + joined["prediction_time_utc"].astype(str)
    ))
    assignments["split_seed"] = args.seed
    assignments["spatial_block_cells"] = args.block_cells

    # Write both files to temporary paths, then replace final outputs only after
    # serialization of both succeeds.
    ML.mkdir(parents=True, exist_ok=True)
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
        raise SystemExit("A Parquet engine is required. Install pyarrow (recommended) and rerun.") from exc
    finally:
        for path in temp_paths:
            if path.exists():
                path.unlink()

    print("\nPHASE 4 TASK 2 — MODELLING DATA PREPARATION")
    print("Status: PREPARED_WITH_SEPARATE_VALIDATION_TRACKS")
    print(f"Confirmed labelled rows: {len(modelling):,}")
    print(f"Independent event IDs: {joined['event_id'].nunique():,}")
    print(f"Spatial blocks: {joined['spatial_block_id'].nunique():,}")
    print("Predictors:", ", ".join(PRIMARY_FEATURES))
    print("Missing feature values imputed: 0")
    print("Spatial block overlap across spatial splits:", overlap_count("spatial_block_id", "spatial_block_split"))
    print("Event overlap across event-held-out splits:", overlap_count("event_id", "event_holdout_split"))
    print("Cells shared across event-held-out splits:", overlap_count("cell_id", "event_holdout_split"))
    print("Outputs:")
    print("-", OUTPUT_PARQUET.relative_to(ROOT))
    print("-", OUTPUT_SPLITS.relative_to(ROOT))
    print("No model was fitted and no performance metrics were calculated.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
