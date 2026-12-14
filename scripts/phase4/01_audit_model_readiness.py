#!/usr/bin/env python3
"""Phase 4 Task 1: assess readiness for the currently supportable benchmark.

Run from repository root:
    python scripts/phase4/01_audit_model_readiness.py

This version distinguishes a single-event retrospective spatial benchmark from
an operational 72-hour forecast. It permits Task 2 spatial-blocked preparation
when both audited classes and time-valid predictors are available, while keeping
event-held-out and operational-forecast readiness explicitly false.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next((p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
             if all((p / marker).is_dir() for marker in ROOT_MARKERS)), None)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/ and scripts/).")

ML = ROOT / "data/processed/ml"
DOCS = ROOT / "docs"
PATHS = {
    "feature_table": ML / "forecast_feature_table.csv",
    "training_samples": ML / "training_samples.csv",
    "label_audit": ML / "sample_label_audit.csv",
    "feature_quality_report": ML / "feature_quality_report.json",
    "target_feasibility_audit": ML / "target_feasibility_audit.json",
    "event_catalogue": ML / "historical_flood_event_catalogue.csv",
    "assessed_mask_audit": ML / "emsr314_2018_assessed_mask_audit.json",
}
OUTPUT_JSON = ML / "model_readiness_audit.json"
OUTPUT_ELIGIBILITY = ML / "model_training_eligibility.csv"
OUTPUT_REPORT = DOCS / "PHASE_4_MODEL_READINESS_REPORT.md"
PRIMARY_FEATURES = ["elevation_mean_m", "slope_mean_deg", "aspect_sin_mean", "aspect_cos_mean"]
POSITIVE = {"CONFIRMED_POSITIVE"}
NEGATIVE = {"CONFIRMED_NEGATIVE", "ASSESSED_NOT_FLOODED"}
EXPECTED_ISSUE = "2018-09-17T05:25:00+00:00"
EXPECTED_VALID = "2018-09-20T05:25:00+00:00"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    obj = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(obj, dict):
        raise ValueError(f"Expected JSON object: {path}")
    return obj


def read_csv(path: Path, **kwargs: Any) -> pd.DataFrame:
    return pd.read_csv(path, low_memory=False, **kwargs)


def main() -> int:
    DOCS.mkdir(parents=True, exist_ok=True)
    ML.mkdir(parents=True, exist_ok=True)
    missing = [str(p.relative_to(ROOT)) for p in PATHS.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required readiness input(s) missing:\n- " + "\n- ".join(missing))

    features = read_csv(PATHS["feature_table"], dtype={"cell_id": "string", "event_id": "string"})
    samples = read_csv(PATHS["training_samples"], dtype={"cell_id": "string", "event_id": "string", "sample_id": "string"})
    labels = read_csv(PATHS["label_audit"], dtype={"cell_id": "string", "event_id": "string"})
    quality = read_json(PATHS["feature_quality_report"])
    target = read_json(PATHS["target_feasibility_audit"])
    mask = read_json(PATHS["assessed_mask_audit"])
    events = read_csv(PATHS["event_catalogue"], dtype=str, keep_default_na=False)

    required_feature_cols = {"cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc", *PRIMARY_FEATURES}
    required_label_cols = {"cell_id", "event_id", "prediction_time", "feature_cutoff_time", "target_label_status", "target_flood_72h"}
    if not required_feature_cols.issubset(features.columns):
        raise ValueError("Feature table missing: " + ", ".join(sorted(required_feature_cols - set(features.columns))))
    if not required_label_cols.issubset(labels.columns):
        raise ValueError("Label audit missing: " + ", ".join(sorted(required_label_cols - set(labels.columns))))
    if not {"cell_id", "event_id", "sample_id", "target_flood_72h", "target_label_status"}.issubset(samples.columns):
        raise ValueError("Training sample export does not contain the expected labelled-sample fields.")
    if features["cell_id"].duplicated().any() or labels["cell_id"].duplicated().any() or samples["sample_id"].duplicated().any():
        raise ValueError("Duplicate cell/sample identifiers detected in readiness inputs.")

    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    positive_count = int(statuses.isin(POSITIVE).sum())
    negative_count = int(statuses.isin(NEGATIVE).sum())
    provisional_count = int(statuses.eq("PROVISIONAL_POSITIVE_CANDIDATE").sum())
    unknown_count = int((~statuses.isin(POSITIVE | NEGATIVE | {"PROVISIONAL_POSITIVE_CANDIDATE"})).sum())
    sample_statuses = samples["target_label_status"].astype(str).str.upper().str.strip()
    sample_targets = pd.to_numeric(samples["target_flood_72h"], errors="coerce")
    sample_binary_valid = bool(
        len(samples) > 0
        and sample_targets.notna().all()
        and set(sample_targets.astype(int).unique()) == {0, 1}
        and sample_statuses.isin(POSITIVE | NEGATIVE).all()
    )

    # Temporal checks: the feature snapshot must obey the frozen point-in-time
    # target and feature cut-off rules, even for this retrospective benchmark.
    pred = pd.to_datetime(features["prediction_time_utc"], utc=True, errors="coerce")
    cutoff = pd.to_datetime(features["feature_cutoff_time_utc"], utc=True, errors="coerce")
    valid = pd.to_datetime(features["target_valid_time_utc"], utc=True, errors="coerce")
    invalid = pred.isna() | cutoff.isna() | valid.isna()
    temporal = {
        "rows_checked": int(len(features)),
        "invalid_timestamp_rows": int(invalid.sum()),
        "rows_not_exactly_72h": int((~invalid & valid.ne(pred + pd.Timedelta(hours=72))).sum()),
        "feature_cutoff_after_issue_rows": int((~invalid & cutoff.gt(pred)).sum()),
    }
    temporal_pass = all(temporal[k] == 0 for k in ("invalid_timestamp_rows", "rows_not_exactly_72h", "feature_cutoff_after_issue_rows"))

    decisions = {str(x.get("feature_name")): x.get("classification") for x in quality.get("feature_decisions", [])}
    predictors_approved = all(decisions.get(name) == "APPROVED_FOR_OPERATIONAL_USE" for name in PRIMARY_FEATURES)
    critical = quality.get("critical_failures", [])
    critical_failure_count = len(critical) if isinstance(critical, list) else int(critical or 0)

    unique_events = sorted(samples["event_id"].dropna().astype(str).unique().tolist())
    unique_issue_times = sorted(samples["prediction_time"].dropna().astype(str).unique().tolist())
    issue_statuses = sorted(samples.get("prediction_time_status", pd.Series(dtype=str)).dropna().astype(str).unique().tolist())
    issue_is_hypothetical = any("HYPOTHETICAL" in s.upper() for s in issue_statuses)
    issue_time_matches = (target.get("2018", {}).get("hypothetical_issue_time_utc") == EXPECTED_ISSUE
                          and target.get("2018", {}).get("observation_time_utc") == EXPECTED_VALID)
    mask_geometry_pass = (
        mask.get("status") == "GEOMETRY_AUDIT_PASS_CANDIDATE_MASK_READY_FOR_REVIEW"
        and bool(mask.get("geometry_checks"))
        and all(v is True for v in mask.get("geometry_checks", {}).values())
    )

    class_support = positive_count > 0 and negative_count > 0 and sample_binary_valid
    # Task 2's primary track is spatial blocking. Event-held-out evaluation is
    # conditional on independent, fully labelled events; it is not a hard gate
    # for this single-event spatial benchmark.
    spatial_baseline_ready = all([
        class_support,
        predictors_approved,
        temporal_pass,
        critical_failure_count == 0,
        mask_geometry_pass,
        issue_time_matches,
    ])
    event_validation_ready = False  # One event has time-specific cell labels.
    operational_forecast_ready = False  # Issue time is back-calculated, not an observed issuance.

    feature_ids = set(features["cell_id"].astype(str))
    label_ids = set(labels["cell_id"].astype(str))
    sample_ids = set(samples["cell_id"].astype(str))
    reconciliation = {
        "feature_rows": int(len(features)),
        "label_audit_rows": int(len(labels)),
        "labelled_sample_rows": int(len(samples)),
        "feature_cells_without_label_audit": int(len(feature_ids - label_ids)),
        "label_cells_without_feature": int(len(label_ids - feature_ids)),
        "labelled_sample_cells_without_feature": int(len(sample_ids - feature_ids)),
        "labelled_sample_cells_without_label_audit": int(len(sample_ids - label_ids)),
    }

    blockers: list[str] = []
    warnings: list[str] = []
    if positive_count == 0:
        blockers.append("No confirmed positive labels are present.")
    if negative_count == 0:
        blockers.append("No assessed-not-flooded labels are present.")
    if not sample_binary_valid:
        blockers.append("The labelled sample export does not contain exactly the confirmed binary classes 0 and 1.")
    if not predictors_approved:
        blockers.append("One or more primary terrain predictors are not explicitly approved in the Phase 3 quality report.")
    if not temporal_pass:
        blockers.append(f"Feature timestamp checks failed: {temporal}.")
    if critical_failure_count:
        blockers.append(f"Phase 3 feature-quality report contains {critical_failure_count} critical failure(s).")
    if not mask_geometry_pass:
        blockers.append("The EMSR314 assessed-mask geometry audit did not pass.")
    if not issue_time_matches:
        blockers.append("The 2018 hypothetical issue/observation schedule no longer matches the frozen target audit.")
    if len(unique_events) < 1 or len(unique_issue_times) < 1:
        blockers.append("The labelled sample export lacks event or prediction-time identifiers.")
    if not event_validation_ready:
        warnings.append("Event-held-out evaluation is unavailable: only one event has suitable time-specific cell labels.")
    if issue_is_hypothetical:
        warnings.append("The 2018 issue time is back-calculated, not an observed operational issuance; do not claim operational 72-hour forecast skill.")
    warnings.append("The baseline evaluation is a single-event, spatially blocked retrospective benchmark. It does not establish generalisation to unseen flood events.")

    overall_status = "READY_FOR_SINGLE_EVENT_SPATIAL_BASELINE_ONLY" if spatial_baseline_ready else "NOT_READY_FOR_SPATIAL_BASELINE"
    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 1 — Modelling Data Feasibility and Readiness Audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT),
        "overall_status": overall_status,
        "spatial_baseline_ready": bool(spatial_baseline_ready),
        "binary_supervised_fit_ready": bool(spatial_baseline_ready),
        "event_validation_ready": bool(event_validation_ready),
        "operational_72h_forecast_ready": bool(operational_forecast_ready),
        "benchmark_scope": "single_event_retrospective_spatial_benchmark_only",
        "decision": (
            "The audited 2018 labels and time-valid static predictors support Task 2 preparation for a single-event spatially blocked retrospective benchmark. "
            "Event-held-out validation is unavailable and the issue time is hypothetical; do not claim operational 72-hour forecast skill."
            if spatial_baseline_ready else
            "The current evidence does not yet pass the single-event spatial-baseline readiness checks. Resolve the listed blockers before Task 2 preparation."
        ),
        "labels": {
            "label_audit_rows": int(len(labels)),
            "confirmed_positives": positive_count,
            "provisional_positive_candidates": provisional_count,
            "confirmed_negatives": negative_count,
            "unknown_labels": unknown_count,
            "labelled_sample_rows": int(len(samples)),
            "sample_binary_valid": sample_binary_valid,
            "unique_event_ids": unique_events,
            "unique_prediction_times": unique_issue_times,
            "spatial_baseline_ready": bool(spatial_baseline_ready),
        },
        "predictors": {"primary_features": PRIMARY_FEATURES, "approved": predictors_approved, "decisions": decisions},
        "temporal_checks": temporal,
        "event_validation": {"ready": False, "reason": "Only one event currently has suitable time-specific cell-level labels."},
        "operational_forecast": {"ready": False, "issue_time_status": issue_statuses, "reason": "The 2018 issue time is hypothetical/back-calculated."},
        "assessed_mask": {
            "status": mask.get("status"),
            "image_coverage_pct_of_aoi": mask.get("image_coverage_pct_of_aoi"),
            "explicit_not_analysed_pct_of_aoi": mask.get("explicit_not_analysed_pct_of_aoi"),
            "unclassified_aoi_gap_pct": mask.get("unclassified_aoi_gap_pct"),
            "flood_area_outside_assessed_mask_pct": mask.get("flood_area_outside_assessed_mask_pct"),
        },
        "reconciliation": reconciliation,
        "blockers": blockers,
        "warnings": warnings,
        "input_manifest": {
            name: {"path": str(path.relative_to(ROOT)), "size_bytes": path.stat().st_size, "sha256": sha256(path)}
            for name, path in PATHS.items()
        },
    }

    eligibility = pd.DataFrame([
        {"modelling_objective": "single_event_retrospective_spatial_baseline", "eligibility": "READY_FOR_SPATIAL_BASELINE" if spatial_baseline_ready else "NOT_READY", "reason": "Both confirmed classes, approved predictors and target-time checks passed; limited to one-event spatial evaluation." if spatial_baseline_ready else "; ".join(blockers)},
        {"modelling_objective": "event_held_out_72h_validation", "eligibility": "NOT_READY", "reason": "Only one independently labelled event is currently available."},
        {"modelling_objective": "operational_72h_flood_forecast", "eligibility": "NOT_READY", "reason": "The prediction issue time is hypothetical/back-calculated and dynamic operational forecast predictors are not established."},
        {"modelling_objective": "random_forest_or_xgboost_comparison", "eligibility": "DEFERRED_UNTIL_AFTER_BASELINE" if spatial_baseline_ready else "NOT_READY", "reason": "Establish and document Dummy/Logistic Regression spatial baselines first."},
    ])
    eligibility.to_csv(OUTPUT_ELIGIBILITY, index=False)

    lines = [
        "# Phase 4 — Model Readiness Report", "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        f"**Readiness status:** `{overall_status}`", "",
        "## Decision", "", report["decision"], "",
        "## Label population", "",
        f"- Confirmed positive: **{positive_count:,}**",
        f"- Assessed-not-flooded: **{negative_count:,}**",
        f"- Unknown: **{unknown_count:,}**",
        f"- Labelled sample rows: **{len(samples):,}**", "",
        "## Validation scope", "",
        "- Primary track: spatially blocked evaluation within the 2018 snapshot.",
        "- Event-held-out evaluation: unavailable with one eligible event.",
        "- Operational 72-hour forecast: not established because the issue time is hypothetical.",
        "- No model has been fitted and no performance metrics have been calculated.", "",
        "## Temporal checks", "",
        f"- Rows checked: {temporal['rows_checked']:,}",
        f"- Invalid timestamp rows: {temporal['invalid_timestamp_rows']:,}",
        f"- Rows not exactly 72 hours: {temporal['rows_not_exactly_72h']:,}",
        f"- Feature cutoff after issue time: {temporal['feature_cutoff_after_issue_rows']:,}", "",
        "## Blockers", "",
    ]
    lines += ([f"- {x}" for x in blockers] if blockers else ["- None for the single-event spatial benchmark."])
    lines += ["", "## Limitations", ""] + [f"- {x}" for x in warnings]
    lines += ["", "## Reproduction", "", "```bash", "python scripts/phase4/01_audit_model_readiness.py", "```", ""]
    OUTPUT_JSON.write_text(json.dumps(report, indent=2), encoding="utf-8")
    OUTPUT_REPORT.write_text("\n".join(lines), encoding="utf-8")

    print("PHASE 4 TASK 1 — MODEL READINESS")
    print("Status:", overall_status)
    print(f"Confirmed positives: {positive_count:,}")
    print(f"Assessed-not-flooded: {negative_count:,}")
    print(f"Unknown: {unknown_count:,}")
    print("Spatial baseline ready:", spatial_baseline_ready)
    print("Event-held-out validation ready:", event_validation_ready)
    print("Operational 72-hour forecast ready:", operational_forecast_ready)
    print("Blockers:", len(blockers))
    print("Outputs:")
    print("-", OUTPUT_JSON.relative_to(ROOT))
    print("-", OUTPUT_ELIGIBILITY.relative_to(ROOT))
    print("-", OUTPUT_REPORT.relative_to(ROOT))
    return 0 if spatial_baseline_ready else 2


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
