#!/usr/bin/env python3
"""Phase 4 Task 2: prepare the single-event modelling dataset and spatial assignments.

The originally planned 60/20/20 three-way spatial split requires at least five
occupied groups. The current assessed 2018 label footprint occupies only two
blocks at both predeclared widths (275 and 206 cells). In that documented case,
this script falls back to a reciprocal two-fold spatial group holdout at the
206-cell width, provided both blocks contain both classes.

Fold 1: block A is train, block B is test.
Fold 2: block B is train, block A is test.

There is no independent validation partition. These folds are a limited,
single-event spatial transfer check, not evidence of operational 72-hour
forecast skill or unseen-event generalisation.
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


def block_ids(rows: pd.Series, cols: pd.Series, width: int) -> pd.Series:
    r = pd.to_numeric(rows, errors="raise").astype("int64") // width
    c = pd.to_numeric(cols, errors="raise").astype("int64") // width
    return "r" + r.astype(str) + "_c" + c.astype(str)


def make_group_split(y: pd.Series, groups: pd.Series, seed: int, name: str,
                     attempts: int = 2000) -> pd.Series:
    """Deterministic 60/20/20 group-disjoint split; requires at least five groups."""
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
        partitions = {"train": dev_idx[train_rel], "validation": dev_idx[val_rel], "test": test_idx}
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
    raise ValueError(f"{name}: no group-disjoint 60/20/20 allocation with both classes in every partition was found.")


def two_fold_group_holdout(y: pd.Series, groups: pd.Series) -> tuple[pd.Series, pd.Series, list[dict[str, Any]]]:
    """Return reciprocal train/test assignments for exactly two mixed-class groups."""
    y_array = y.astype(int).to_numpy()
    group_array = groups.astype(str).to_numpy()
    unique_groups = sorted(pd.unique(group_array).tolist())
    if len(unique_groups) != 2:
        raise ValueError(f"Two-fold fallback requires exactly two occupied blocks; found {len(unique_groups)}.")

    group_stats = []
    for group in unique_groups:
        mask = group_array == group
        positives = int(y_array[mask].sum())
        negatives = int(mask.sum() - positives)
        group_stats.append({"block": group, "samples": int(mask.sum()),
                            "positives": positives, "negatives": negatives})
        if positives == 0 or negatives == 0:
            raise ValueError(f"Two-fold fallback cannot use block {group}: both classes are required.")

    fold1 = pd.Series(np.where(group_array == unique_groups[0], "train", "test"), dtype="string")
    fold2 = pd.Series(np.where(group_array == unique_groups[0], "test", "train"), dtype="string")
    for fold_name, assignment in (("fold 1", fold1), ("fold 2", fold2)):
        for partition in ("train", "test"):
            idx = np.flatnonzero(assignment.to_numpy() == partition)
            if set(np.unique(y_array[idx])) != {0, 1}:
                raise ValueError(f"{fold_name} {partition} partition does not contain both classes.")
    return fold1, fold2, group_stats


def overlap_count(frame: pd.DataFrame, group_col: str, split_col: str) -> int:
    counts = frame.groupby(group_col, dropna=False)[split_col].nunique(dropna=True)
    return int((counts > 1).sum())


def format_class_counts(frame: pd.DataFrame, assignment_col: str, names: list[str]) -> list[str]:
    lines = []
    for name in names:
        subset = frame.loc[frame[assignment_col].eq(name)]
        lines.append(f"| {name} | {len(subset):,} | {int(subset['target_flood_72h'].eq(1).sum()):,} | {int(subset['target_flood_72h'].eq(0).sum()):,} |")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--block-cells", type=int, default=PRIMARY_BLOCK_CELLS_DEFAULT)
    parser.add_argument("--sensitivity-block-cells", type=int, default=SENSITIVITY_BLOCK_CELLS_DEFAULT)
    args = parser.parse_args()
    if args.block_cells < 1 or args.sensitivity_block_cells < 1:
        raise ValueError("Block widths must be positive integers.")
    missing = [str(p.relative_to(ROOT)) for p in PATHS.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required Task 1 / Phase 3 input(s) missing:\n- " + "\n- ".join(missing))

    readiness = read_json(PATHS["readiness"])
    if readiness.get("overall_status") != "READY_FOR_SINGLE_EVENT_SPATIAL_BASELINE_ONLY" or not readiness.get("spatial_baseline_ready", False):
        raise ValueError(f"Task 1 has not certified the spatial benchmark. Current status: {readiness.get('overall_status')!r}.")
    if readiness.get("operational_72h_forecast_ready") is not False:
        raise ValueError("Expected explicit operational forecast readiness=False for the current 2018 snapshot.")

    eligibility = pd.read_csv(PATHS["eligibility"], dtype=str, keep_default_na=False)
    allowed = eligibility.loc[eligibility["modelling_objective"].eq("single_event_retrospective_spatial_baseline")]
    if allowed.empty or allowed.iloc[0]["eligibility"] != "READY_FOR_SPATIAL_BASELINE":
        raise ValueError("Eligibility register does not permit the single-event spatial baseline.")

    quality = read_json(PATHS["quality"])
    decisions = {str(x.get("feature_name")): str(x.get("classification", "")) for x in quality.get("feature_decisions", [])}
    not_approved = [x for x in PRIMARY_FEATURES if decisions.get(x) != "APPROVED_FOR_OPERATIONAL_USE"]
    if not_approved:
        raise ValueError("Primary predictor approval check failed: " + ", ".join(not_approved))
    dictionary = pd.read_csv(PATHS["dictionary"], dtype=str, keep_default_na=False)
    if "feature_name" not in dictionary.columns or not set(PRIMARY_FEATURES).issubset(set(dictionary["feature_name"])):
        raise ValueError("Feature dictionary does not contain every primary predictor.")

    required_feature_cols = {"cell_id", "event_id", "row", "col", "prediction_time_utc",
                             "feature_cutoff_time_utc", "target_valid_time_utc", *PRIMARY_FEATURES}
    feature_header = pd.read_csv(PATHS["features"], nrows=0).columns.tolist()
    if not required_feature_cols.issubset(feature_header):
        raise ValueError("Feature table missing: " + ", ".join(sorted(required_feature_cols - set(feature_header))))
    features = pd.read_csv(PATHS["features"], usecols=sorted(required_feature_cols), low_memory=False,
                           dtype={"cell_id": "string", "event_id": "string"})
    labels = pd.read_csv(PATHS["labels"], low_memory=False,
                         dtype={"cell_id": "string", "event_id": "string", "sample_id": "string"})
    if "prediction_time_utc" not in labels.columns:
        if "prediction_time" not in labels.columns:
            raise ValueError("Label audit lacks prediction_time/prediction_time_utc.")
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
        selected_labels[[*key_cols, "target_label_status", "target_flood_72h"] +
                         (["prediction_time_status"] if "prediction_time_status" in selected_labels.columns else [])],
        on=key_cols, how="inner", validate="one_to_one")
    if joined.empty:
        raise ValueError("No feature rows matched confirmed labels on cell/event/issue time.")
    unmatched = selected_labels.merge(features[key_cols], on=key_cols, how="left", indicator=True).query("_merge == 'left_only'")
    if len(unmatched):
        raise ValueError(f"{len(unmatched):,} confirmed label rows have no matching feature row.")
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
    joined["spatial_block_id_206_sensitivity"] = block_ids(joined["row"], joined["col"], args.sensitivity_block_cells)
    primary_groups = joined["spatial_block_id"].nunique()
    sensitivity_groups = joined["spatial_block_id_206_sensitivity"].nunique()

    # Retain the original three-way design only where the labelled data supports it.
    joined["spatial_block_split"] = "NOT_AVAILABLE"
    primary_status = f"NOT_AVAILABLE: only {primary_groups} occupied blocks; at least 5 required"
    if primary_groups >= 5:
        try:
            joined["spatial_block_split"] = make_group_split(
                joined["target_flood_72h"], joined["spatial_block_id"], args.seed, "Primary spatial split").to_numpy()
            primary_status = "CREATED_60_20_20"
        except ValueError as exc:
            primary_status = f"NOT_AVAILABLE: {exc}"

    joined["spatial_block_split_206_sensitivity"] = "NOT_AVAILABLE"
    sensitivity_status = f"NOT_AVAILABLE: only {sensitivity_groups} occupied blocks; at least 5 required"
    if sensitivity_groups >= 5:
        try:
            joined["spatial_block_split_206_sensitivity"] = make_group_split(
                joined["target_flood_72h"], joined["spatial_block_id_206_sensitivity"],
                args.seed + 50000, "206-cell sensitivity spatial split").to_numpy()
            sensitivity_status = "CREATED_60_20_20"
        except ValueError as exc:
            sensitivity_status = f"NOT_AVAILABLE: {exc}"

    # The observed case: exactly two groups at both widths. Use the 206-cell
    # width for reciprocal train/test folds because both groups are well-sized.
    validation_design = "THREE_WAY_SPATIAL_BLOCKED"
    two_fold_status = "NOT_REQUIRED"
    joined["spatial_cv_block_id"] = ""
    joined["spatial_cv_fold_1_split"] = ""
    joined["spatial_cv_fold_2_split"] = ""
    two_fold_group_stats: list[dict[str, Any]] = []
    if primary_status != "CREATED_60_20_20" and sensitivity_status != "CREATED_60_20_20":
        if sensitivity_groups == 2:
            fold1, fold2, two_fold_group_stats = two_fold_group_holdout(
                joined["target_flood_72h"], joined["spatial_block_id_206_sensitivity"])
            joined["spatial_cv_block_id"] = joined["spatial_block_id_206_sensitivity"].astype(str)
            joined["spatial_cv_fold_1_split"] = fold1.to_numpy()
            joined["spatial_cv_fold_2_split"] = fold2.to_numpy()
            validation_design = "TWO_FOLD_RECIPROCAL_SPATIAL_BLOCK_HOLDOUT"
            two_fold_status = "CREATED_AT_206_CELLS_NO_VALIDATION_PARTITION"
        else:
            raise ValueError(
                "Neither predeclared width supports a three-way split, and the 206-cell design does not have exactly two eligible groups. "
                "Do not substitute a random split; revise the spatial validation design based on the reported block diagnostics."
            )

    event_validation_ready = bool(readiness.get("event_validation_ready", False))
    if event_validation_ready and joined["event_id"].nunique() >= 3:
        joined["event_holdout_split"] = make_group_split(
            joined["target_flood_72h"], joined["event_id"], args.seed, "Event-held-out split").to_numpy()
        event_holdout_status = "CREATED"
    else:
        joined["event_holdout_split"] = ""
        event_holdout_status = "NOT_AVAILABLE_SINGLE_EVENT_OR_INSUFFICIENT_INDEPENDENT_EVENTS"

    if validation_design == "THREE_WAY_SPATIAL_BLOCKED":
        if overlap_count(joined, "spatial_block_id", "spatial_block_split") != 0:
            raise AssertionError("Primary spatial-block leakage detected.")
    else:
        for fold_col in ("spatial_cv_fold_1_split", "spatial_cv_fold_2_split"):
            if joined[fold_col].isna().any() or not joined[fold_col].isin(["train", "test"]).all():
                raise AssertionError(f"Invalid or missing assignment in {fold_col}.")
            if overlap_count(joined, "spatial_cv_block_id", fold_col) != 0:
                raise AssertionError(f"Spatial block leakage detected in {fold_col}.")
    if joined["cell_id"].duplicated().any():
        raise AssertionError("A cell appears more than once in this single-snapshot modelling dataset.")

    joined["benchmark_scope"] = "SINGLE_EVENT_RETROSPECTIVE_SPATIAL_BENCHMARK_ONLY"
    joined["operational_72h_forecast_eligible"] = False
    joined["spatial_validation_design"] = validation_design
    joined["spatial_cv_block_cells"] = args.sensitivity_block_cells if validation_design.startswith("TWO_FOLD") else args.block_cells
    joined["spatial_cv_block_width_m"] = joined["spatial_cv_block_cells"] * 100

    model_cols = [
        "cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc",
        "row", "col", "spatial_block_id", "spatial_block_split", "spatial_block_id_206_sensitivity",
        "spatial_block_split_206_sensitivity", "spatial_cv_block_id", "spatial_cv_fold_1_split",
        "spatial_cv_fold_2_split", "event_holdout_split", "target_label_status", "target_flood_72h",
        *PRIMARY_FEATURES, "benchmark_scope", "operational_72h_forecast_eligible",
        "spatial_validation_design", "spatial_cv_block_cells", "spatial_cv_block_width_m",
    ]
    if "prediction_time_status" in joined.columns:
        model_cols.insert(3, "prediction_time_status")
    modelling = joined[model_cols].copy()
    assignments = joined[[
        "cell_id", "event_id", "prediction_time_utc", "target_flood_72h", "spatial_block_id",
        "spatial_block_split", "spatial_block_id_206_sensitivity", "spatial_block_split_206_sensitivity",
        "spatial_cv_block_id", "spatial_cv_fold_1_split", "spatial_cv_fold_2_split", "event_holdout_split",
    ]].copy()
    assignments.insert(0, "sample_id", joined["event_id"].astype(str) + "|" + joined["cell_id"].astype(str) + "|" + joined["prediction_time_utc"].astype(str))
    assignments["split_seed"] = args.seed
    assignments["spatial_block_cells_primary"] = args.block_cells
    assignments["spatial_block_width_m_primary"] = args.block_cells * 100
    assignments["spatial_block_cells_sensitivity"] = args.sensitivity_block_cells
    assignments["spatial_block_width_m_sensitivity"] = args.sensitivity_block_cells * 100
    assignments["spatial_validation_design"] = validation_design
    assignments["event_holdout_status"] = event_holdout_status
    assignments["benchmark_scope"] = "SINGLE_EVENT_RETROSPECTIVE_SPATIAL_BENCHMARK_ONLY"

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

    lines = [
        "# Phase 4 Task 2 — Modelling Dataset and Spatial Validation Audit", "",
        f"**Generated (UTC):** {pd.Timestamp.now(tz='UTC').isoformat()}",
        f"**Status:** `PREPARED_{validation_design}`", "",
        "## Labelled population", "",
        f"- Samples: **{len(modelling):,}**",
        f"- Positive: **{int(joined['target_flood_72h'].eq(1).sum()):,}**",
        f"- Assessed-not-flooded: **{int(joined['target_flood_72h'].eq(0).sum()):,}**",
        f"- Events: **{joined['event_id'].nunique():,}**",
        f"- Primary features: **{', '.join(PRIMARY_FEATURES)}**",
        "- Missing feature values imputed: **0**", "",
        "## Predeclared three-way block diagnostics", "",
        f"- 275-cell blocks: **{primary_groups} occupied; {primary_status}**",
        f"- 206-cell blocks: **{sensitivity_groups} occupied; {sensitivity_status}**", "",
        "### 275-cell labelled block distribution", "",
        "| Block | Samples | Positives | Negatives |", "|---|---:|---:|---:|",
    ]
    primary_stats = joined.groupby("spatial_block_id")["target_flood_72h"].agg(samples="size", positives="sum")
    primary_stats["negatives"] = primary_stats["samples"] - primary_stats["positives"]
    for block, row in primary_stats.iterrows():
        lines.append(f"| {block} | {int(row['samples']):,} | {int(row['positives']):,} | {int(row['negatives']):,} |")
    lines += ["", "### 206-cell labelled block distribution", "",
              "| Block | Samples | Positives | Negatives |", "|---|---:|---:|---:|"]
    sensitivity_stats = joined.groupby("spatial_block_id_206_sensitivity")["target_flood_72h"].agg(samples="size", positives="sum")
    sensitivity_stats["negatives"] = sensitivity_stats["samples"] - sensitivity_stats["positives"]
    for block, row in sensitivity_stats.iterrows():
        lines.append(f"| {block} | {int(row['samples']):,} | {int(row['positives']):,} | {int(row['negatives']):,} |")

    lines += ["", "## Adopted spatial validation design", "", f"- Design: **`{validation_design}`**",
              f"- Two-fold status: **{two_fold_status}**",
              f"- Event-held-out split: **{event_holdout_status}**", ""]
    if validation_design.startswith("TWO_FOLD"):
        lines += [
            "The labelled footprint occupies only two blocks at both predeclared widths, so a three-way train/validation/test split is not feasible.",
            "The 275-cell design is highly unbalanced (one block has only 103 samples). The 206-cell design is used for reciprocal two-fold train/test holdout because both blocks are substantially larger and each contains both classes.",
            "There is no independent validation partition. Model settings must be fixed in advance; do not use either held-out block for tuning.", "",
            "| Fold | Partition | Samples | Positives | Negatives |", "|---|---|---:|---:|---:|"]
        for fold_col, fold_name in (("spatial_cv_fold_1_split", "Fold 1"), ("spatial_cv_fold_2_split", "Fold 2")):
            for partition in ("train", "test"):
                subset = joined.loc[joined[fold_col].eq(partition)]
                lines.append(
                    f"| {fold_name} | {partition} | {len(subset):,} | "
                    f"{int(subset['target_flood_72h'].eq(1).sum()):,} | "
                    f"{int(subset['target_flood_72h'].eq(0).sum()):,} |"
                )
        lines += [
            "",
            "### Spatial block integrity", "",
            f"- Fold 1 block leakage: **{overlap_count(joined, 'spatial_cv_block_id', 'spatial_cv_fold_1_split')}**",
            f"- Fold 2 block leakage: **{overlap_count(joined, 'spatial_cv_block_id', 'spatial_cv_fold_2_split')}**",
            f"- Fold 1: `{two_fold_group_stats[0]['block']}` train; `{two_fold_group_stats[1]['block']}` test.",
            f"- Fold 2: `{two_fold_group_stats[1]['block']}` train; `{two_fold_group_stats[0]['block']}` test.",
            "- Each block is held out once and used for training once.",
            "- The two blocks are adjacent row bands; no extra spatial buffer is applied. Residual spatial dependence across their shared boundary remains possible.",
            "- The two fold scores are reciprocal evaluations of the same two blocks, not independent event replications.",
        ]
    else:
        lines += [
            f"- Primary block width: **{args.block_cells * 100:,} m ({args.block_cells} cells)**",
            f"- Primary block leakage: **{overlap_count(joined, 'spatial_block_id', 'spatial_block_split')}**",
            "- Both classes are required in every train/validation/test partition.", "",
            "| Partition | Samples | Positives | Negatives |", "|---|---:|---:|---:|",
        ]
        lines += format_class_counts(joined, "spatial_block_split", ["train", "validation", "test"])
    lines += [
        "", "## Interpretation limits", "",
        "- This is a single-event retrospective spatial benchmark only.",
        "- Only one event has eligible time-specific cell labels; unseen-event validation is unavailable.",
        "- The 17 September 2018 issue time is hypothetical/back-calculated from the 20 September observation. Do not report operational 72-hour forecast skill.",
        "- No feature imputation is performed in Task 2. Any imputer or scaler must be fitted using each fold's training partition only.",
        "- No additional spatial buffer is applied.", "", "## Outputs", "",
        f"- `{OUTPUT_PARQUET.relative_to(ROOT)}`", f"- `{OUTPUT_SPLITS.relative_to(ROOT)}`", "",
    ]
    OUTPUT_REPORT.write_text("\n".join(lines), encoding="utf-8")

    print("PHASE 4 TASK 2 — MODELLING DATASET AND SPATIAL VALIDATION")
    print(f"Status: PREPARED_{validation_design}")
    print(f"Samples: {len(modelling):,} | positives: {int(joined['target_flood_72h'].eq(1).sum()):,} | negatives: {int(joined['target_flood_72h'].eq(0).sum()):,}")
    print(f"275-cell occupied blocks: {primary_groups} | {primary_status}")
    print(f"206-cell occupied blocks: {sensitivity_groups} | {sensitivity_status}")
    print(f"Adopted design: {validation_design}")
    if validation_design.startswith("TWO_FOLD"):
        print("Two-fold block assignments: created at 206 cells")
        for i, stats in enumerate(two_fold_group_stats, 1):
            print(f"Block {i}: {stats['block']} | n={stats['samples']} | positives={stats['positives']} | negatives={stats['negatives']}")
        print("Independent validation partition: unavailable")
        print("Fold 1 and Fold 2 block leakage: 0")
    print(f"Event-held-out validation: {event_holdout_status}")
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
