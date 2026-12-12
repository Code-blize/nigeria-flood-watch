#!/usr/bin/env python3
"""Phase 4 Task 1: strict modelling-readiness audit for NigeriaFloodWatch.

Run from the repository root:
    python scripts/phase4/01_audit_model_readiness.py

This audit is read-only with respect to source evidence. It writes:
    data/processed/ml/model_readiness_audit.json
    data/processed/ml/model_training_eligibility.csv
    docs/PHASE_4_MODEL_READINESS_REPORT.md

Readiness is based on confirmed (not provisional) target labels, exact 72-hour
observation timing, documented issue-time provenance, a same-time assessed-
not-flooded mask, and enough event-level class support for event-held-out
train/validation/test evaluation. Missing evidence remains a blocker.
"""
from __future__ import annotations

import hashlib
import json
import platform
from datetime import datetime, timezone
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
    "feature_table": ML / "forecast_feature_table.csv",
    "training_samples": ML / "training_samples.csv",
    "label_audit": ML / "sample_label_audit.csv",
    "feature_availability": ML / "feature_availability_audit.csv",
    "feature_quality_report": ML / "feature_quality_report.json",
    "target_feasibility_audit": ML / "target_feasibility_audit.json",
    "event_catalogue": ML / "historical_flood_event_catalogue.csv",
}
OUTPUT_JSON = ML / "model_readiness_audit.json"
OUTPUT_ELIGIBILITY = ML / "model_training_eligibility.csv"
OUTPUT_REPORT = DOCS / "PHASE_4_MODEL_READINESS_REPORT.md"

# Only these controlled statuses count as confirmed supervised classes.
CONFIRMED_POSITIVE_STATUSES = {"CONFIRMED_POSITIVE"}
CONFIRMED_NEGATIVE_STATUSES = {"CONFIRMED_NEGATIVE", "ASSESSED_NOT_FLOODED"}
PROVISIONAL_POSITIVE_STATUSES = {"PROVISIONAL_POSITIVE_CANDIDATE"}
MIN_EVENTS_FOR_EVENT_HELD_OUT = 3
REQUIRED_PRIMARY_FEATURES = [
    "elevation_mean_m", "slope_mean_deg", "aspect_sin_mean", "aspect_cos_mean",
]

# These fields must be populated in the event catalogue before an event can
# support the frozen target. Do not infer them from report dates or imagery periods.
REQUIRED_EVENT_EVIDENCE_FIELDS = [
    "target_72h_suitability",
    "prediction_issue_time_utc",
    "prediction_issue_time_provenance",
    "observation_time_utc",
    "assessed_not_flooded_mask_path",
    "assessed_mask_observation_time_utc",
]
READY_EVENT_STATUS = "READY_FOR_EXACT_72H_LABELS"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def read_selected_csv(path: Path, columns: list[str], **kwargs: Any) -> pd.DataFrame:
    header = pd.read_csv(path, nrows=0).columns.tolist()
    usecols = [column for column in columns if column in header]
    return pd.read_csv(path, usecols=usecols, low_memory=False, **kwargs)


def id_set(series: pd.Series) -> set[str]:
    return set(series.astype("string").str.strip().dropna().tolist())


def parse_utc_scalar(value: Any) -> pd.Timestamp | None:
    if value is None or pd.isna(value) or not str(value).strip():
        return None
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    if pd.isna(parsed):
        return None
    return pd.Timestamp(parsed)


def resolve_repo_path(value: str) -> Path | None:
    raw = str(value or "").strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def classify_event(row: pd.Series) -> tuple[str, str]:
    suitability = str(row.get("target_72h_suitability", "")).lower()
    permitted = str(row.get("permitted_use", "")).lower()
    limitations = str(row.get("known_limitations", "")).lower()
    combined = " ".join([suitability, permitted, limitations])
    if "candidate single-time positive snapshot only" in suitability:
        return (
            "POSITIVE_ONLY_CANDIDATE_NOT_BINARY_TRAINING_READY",
            "One observed positive snapshot; no verified assessed-not-flooded mask or documented operational issue time.",
        )
    if "not suitable for exact 72-hour labels" in combined or "individual observation dates unavailable" in combined:
        return (
            "CONTEXTUAL_ONLY_NOT_EXACT_72H_LABELS",
            "Broad observation period or missing per-pixel observation dates cannot establish an exact 72-hour target.",
        )
    if "not currently suitable for supervised labels" in suitability or "no georeferenced" in combined:
        return (
            "DOCUMENTARY_CANDIDATE_NOT_LABEL_READY",
            "No local georeferenced cell-level flood extent and time-specific assessment mask are established.",
        )
    if "not suitable" in suitability or "context" in permitted:
        return ("CONTEXTUAL_OR_EXCLUDED", "The catalogue does not establish a time-specific cell-level supervised target.")
    return ("REVIEW_REQUIRED", "Event requires manual review of its mapped evidence, target timing and assessment coverage.")


def assess_event_readiness(row: pd.Series, event_labels: pd.DataFrame) -> dict[str, Any]:
    event_id = str(row.get("event_id", "")).strip()
    missing_fields = [
        name for name in REQUIRED_EVENT_EVIDENCE_FIELDS
        if name not in row.index or not str(row.get(name, "")).strip()
    ]
    reasons: list[str] = []
    if missing_fields:
        reasons.append("Missing required event evidence fields: " + ", ".join(missing_fields))

    status = str(row.get("target_72h_suitability", "")).strip().upper()
    if status != READY_EVENT_STATUS:
        reasons.append(f"target_72h_suitability must be {READY_EVENT_STATUS!r} after evidence review")

    issue_time = parse_utc_scalar(row.get("prediction_issue_time_utc"))
    observation_time = parse_utc_scalar(row.get("observation_time_utc"))
    mask_time = parse_utc_scalar(row.get("assessed_mask_observation_time_utc"))
    provenance = str(row.get("prediction_issue_time_provenance", "")).strip().lower()
    if issue_time is None:
        reasons.append("No valid documented prediction_issue_time_utc")
    if not any(token in provenance for token in ("observed", "documented", "operational", "official")):
        reasons.append("Prediction issue-time provenance is not identified as observed/documented/operational/official")
    if observation_time is None:
        reasons.append("No exact observation_time_utc")
    if mask_time is None:
        reasons.append("No exact assessed_mask_observation_time_utc")
    if issue_time is not None and observation_time is not None:
        if observation_time != issue_time + pd.Timedelta(hours=72):
            reasons.append("Observation time is not exactly 72 hours after the documented prediction issue time")
    if observation_time is not None and mask_time is not None and observation_time != mask_time:
        reasons.append("Assessed-not-flooded mask time does not match the flood-observation time")

    mask_path_text = str(row.get("assessed_not_flooded_mask_path", "")).strip()
    mask_path = resolve_repo_path(mask_path_text)
    if mask_path is None or not mask_path.is_file():
        reasons.append("Assessed-not-flooded mask path is missing or does not resolve to an existing file")

    if "event_id" in event_labels.columns and not event_labels.empty:
        event_statuses = event_labels["target_label_status"].astype(str).str.upper().str.strip()
        event_positive = int(event_statuses.isin(CONFIRMED_POSITIVE_STATUSES).sum())
        event_negative = int(event_statuses.isin(CONFIRMED_NEGATIVE_STATUSES).sum())
    else:
        event_positive = event_negative = 0
    if event_positive == 0 or event_negative == 0:
        reasons.append("Event does not contain both confirmed positive and confirmed assessed-not-flooded labels")

    return {
        "event_id": event_id,
        "classification": "READY_FOR_EXACT_72H_LABELS" if not reasons else "NOT_READY",
        "confirmed_positive_labels": event_positive,
        "confirmed_negative_labels": event_negative,
        "required_fields_missing": missing_fields,
        "readiness_reasons": reasons,
        "prediction_issue_time_utc": issue_time.isoformat() if issue_time is not None else None,
        "observation_time_utc": observation_time.isoformat() if observation_time is not None else None,
        "assessed_mask_observation_time_utc": mask_time.isoformat() if mask_time is not None else None,
        "assessed_not_flooded_mask_path": mask_path_text or None,
    }


def build_report(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 4 — Model Readiness Report", "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        f"**Readiness status:** `{report['overall_status']}`", "",
        "## Executive decision", "", report["decision"], "",
        "## Dataset and label audit", "",
        f"- Engineered feature rows: **{report['datasets']['feature_rows']:,}**",
        f"- Unique feature-table cell IDs: **{report['datasets']['feature_unique_cell_ids']:,}**",
        f"- Task 7 label-audit rows: **{report['labels']['label_audit_rows']:,}**",
        f"- Confirmed positive labels: **{report['labels']['confirmed_positives']:,}**",
        f"- Provisional positive candidates: **{report['labels']['provisional_positive_candidates']:,}**",
        f"- Confirmed negatives: **{report['labels']['confirmed_negatives']:,}**",
        f"- Unknown labels: **{report['labels']['unknown_labels']:,}**",
        f"- Binary supervised fit ready: **{report['labels']['binary_supervised_fit_ready']}**", "",
        "## Cell-ID reconciliation", "",
        f"- Feature IDs absent from Task 7 label audit: **{report['reconciliation']['feature_ids_absent_from_label_audit']}**",
        f"- Label-audit IDs absent from feature table: **{report['reconciliation']['label_ids_absent_from_feature_table']}**",
        f"- Positive sample IDs not marked provisional positive: **{report['reconciliation']['sample_ids_not_provisional_positive']}**",
        f"- Unmatched feature IDs: `{', '.join(report['reconciliation']['unmatched_feature_cell_ids']) or 'none'}`", "",
        "## Feature eligibility snapshot", "",
        "| Feature | Classification | Coverage |", "|---|---|---:|",
    ]
    for item in report.get("feature_eligibility", []):
        coverage = item.get("coverage_pct")
        cov_text = f"{coverage:.3f}%" if isinstance(coverage, (int, float)) else "n/a"
        lines.append(f"| {item['feature_name']} | `{item['classification']}` | {cov_text} |")
    lines += ["", "## Historical event evidence", "", "| Event | Catalogue assessment | Task 1 readiness | Confirmed positives | Confirmed negatives |", "|---|---|---|---:|---:|"]
    assess_by_id = {item["event_id"]: item for item in report["event_readiness_assessments"]}
    for item in report.get("event_assessments", []):
        check = assess_by_id.get(item["event_id"], {})
        lines.append(
            f"| {item['event_id']} | `{item['classification']}` | `{check.get('classification', 'NOT_READY')}` | "
            f"{check.get('confirmed_positive_labels', 0):,} | {check.get('confirmed_negative_labels', 0):,} |"
        )
    lines += ["", "## Blocking issues and limitations", ""]
    for issue in report.get("blocking_issues", []):
        lines.append(f"- **{issue['severity']} — {issue['issue']}**: {issue['detail']}")
    lines += ["", "## Recommended modelling decision", ""]
    for index, action in enumerate(report.get("recommended_next_steps", []), start=1):
        lines.append(f"{index}. {action}")
    lines += [
        "", "## Scope safeguards", "",
        "- Provisional positives were counted separately and were not treated as confirmed positives.",
        "- Unknown labels were not converted to negatives.",
        "- No feature values were imputed.",
        "- No training/validation/test splits were created.",
        "- No model was fitted and no performance metrics were calculated.",
        "- Event-held-out readiness requires at least three separately eligible events, each with both confirmed classes.",
        "", "## Reproducibility", "",
        "Run from the repository root:", "```bash",
        "python scripts/phase4/01_audit_model_readiness.py", "```", "",
        "The JSON audit records source paths, SHA-256 hashes, counts, event-level checks and software versions.", "",
    ]
    return "\n".join(lines)


def main() -> int:
    ML.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    print("Repository root:", ROOT)
    print("Checking Phase 3 modelling-readiness inputs...")
    missing = [str(path.relative_to(ROOT)) for path in PATHS.values() if not path.is_file()]
    if missing:
        raise FileNotFoundError("Required Phase 3 readiness input(s) are missing:\n- " + "\n- ".join(missing))

    feature = read_selected_csv(
        PATHS["feature_table"],
        ["cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc"],
        dtype={"cell_id": "string", "event_id": "string"},
    )
    sample = read_selected_csv(
        PATHS["training_samples"],
        ["sample_id", "cell_id", "event_id", "target_flood_72h", "prediction_time", "feature_cutoff_time"],
        dtype={"cell_id": "string", "sample_id": "string", "event_id": "string"},
    )
    labels = read_selected_csv(
        PATHS["label_audit"],
        ["sample_id", "cell_id", "event_id", "target_flood_72h", "target_label_status", "target_label_reason", "prediction_time", "feature_cutoff_time"],
        dtype={"cell_id": "string", "sample_id": "string", "event_id": "string", "target_label_status": "string"},
    )
    quality = read_json(PATHS["feature_quality_report"])
    target = read_json(PATHS["target_feasibility_audit"])
    events = pd.read_csv(PATHS["event_catalogue"], dtype=str, keep_default_na=False)

    required = {"cell_id", "target_label_status"}
    if not required.issubset(labels.columns):
        raise ValueError("Label audit is missing required columns: " + ", ".join(sorted(required - set(labels.columns))))
    if not {"cell_id", "event_id"}.issubset(feature.columns) or not {"cell_id", "event_id"}.issubset(sample.columns):
        raise ValueError("Feature table and positive-sample export must contain cell_id and event_id.")
    if "event_id" not in labels.columns:
        raise ValueError("Label audit lacks event_id; event-independent validation cannot be assessed.")

    feature_ids = id_set(feature["cell_id"])
    label_ids = id_set(labels["cell_id"])
    sample_ids = id_set(sample["cell_id"])
    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper().str.strip()
    confirmed_positive_mask = statuses.isin(CONFIRMED_POSITIVE_STATUSES)
    confirmed_negative_mask = statuses.isin(CONFIRMED_NEGATIVE_STATUSES)
    provisional_mask = statuses.isin(PROVISIONAL_POSITIVE_STATUSES)
    known_mask = confirmed_positive_mask | confirmed_negative_mask | provisional_mask
    unknown_mask = ~known_mask

    confirmed_positives = int(confirmed_positive_mask.sum())
    confirmed_negatives = int(confirmed_negative_mask.sum())
    provisional_positives = int(provisional_mask.sum())
    unknown_labels = int(unknown_mask.sum())
    event_label_frame = labels[["event_id", "target_label_status"]].copy()
    event_label_frame["event_id"] = event_label_frame["event_id"].astype("string").str.strip()

    feature_unmatched = sorted(feature_ids - label_ids)
    label_unmatched = sorted(label_ids - feature_ids)
    provisional_label_ids = id_set(labels.loc[provisional_mask, "cell_id"])
    sample_ids_not_provisional = len(sample_ids - provisional_label_ids)
    sample_targets = pd.to_numeric(sample.get("target_flood_72h", pd.Series(dtype=float)), errors="coerce")
    sample_all_one = bool(len(sample_targets) > 0 and sample_targets.notna().all() and sample_targets.eq(1).all())

    feature_decisions = quality.get("feature_decisions", [])
    feature_eligibility = [{
        "feature_name": item.get("feature_name"),
        "classification": item.get("classification", "UNSPECIFIED"),
        "coverage_pct": item.get("coverage_pct"),
        "decision_reason": item.get("decision_reason", ""),
    } for item in feature_decisions]
    decision_by_name = {item.get("feature_name"): item for item in feature_eligibility}
    primary_features_approved = all(
        decision_by_name.get(name, {}).get("classification") == "APPROVED_FOR_OPERATIONAL_USE"
        for name in REQUIRED_PRIMARY_FEATURES
    )

    event_assessments = []
    event_readiness_assessments = []
    for _, row in events.iterrows():
        event_id = str(row.get("event_id", "")).strip()
        if not event_id:
            continue
        classification, reason = classify_event(row)
        event_assessments.append({
            "event_id": event_id,
            "event_name": row.get("event_name", ""),
            "classification": classification,
            "reason": reason,
            "target_72h_suitability": row.get("target_72h_suitability", ""),
        })
        event_readiness_assessments.append(
            assess_event_readiness(row, event_label_frame.loc[event_label_frame["event_id"].astype(str).eq(event_id)])
        )

    ready_events = [item for item in event_readiness_assessments if item["classification"] == "READY_FOR_EXACT_72H_LABELS"]
    event_validation_ready = len(ready_events) >= MIN_EVENTS_FOR_EVENT_HELD_OUT
    class_support_ready = confirmed_positives > 0 and confirmed_negatives > 0

    # Feature snapshot timing checks are required even though current labels are not ready.
    feature_time_checks = {"available": False, "invalid_rows": None, "rows_not_exactly_72h": None, "cutoff_after_issue_rows": None}
    time_cols = {"prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc"}
    if time_cols.issubset(feature.columns):
        pred = pd.to_datetime(feature["prediction_time_utc"], utc=True, errors="coerce")
        cutoff = pd.to_datetime(feature["feature_cutoff_time_utc"], utc=True, errors="coerce")
        target_time = pd.to_datetime(feature["target_valid_time_utc"], utc=True, errors="coerce")
        invalid = pred.isna() | cutoff.isna() | target_time.isna()
        feature_time_checks = {
            "available": True,
            "invalid_rows": int(invalid.sum()),
            "rows_not_exactly_72h": int((~invalid & target_time.ne(pred + pd.Timedelta(hours=72))).sum()),
            "cutoff_after_issue_rows": int((~invalid & cutoff.gt(pred)).sum()),
        }

    quality_critical = quality.get("critical_failures", [])
    critical_failure_count = len(quality_critical) if isinstance(quality_critical, list) else int(quality_critical or 0)
    blockers: list[dict[str, str]] = []

    def add_blocker(issue: str, detail: str) -> None:
        blockers.append({"severity": "BLOCKER", "issue": issue, "detail": detail})

    if confirmed_positives == 0:
        add_blocker("No confirmed positive labels", f"There are {provisional_positives:,} provisional positive candidates, but zero confirmed positives. Provisional labels cannot satisfy the supervised target gate.")
    if confirmed_negatives == 0:
        add_blocker("No confirmed negative labels", f"There are zero confirmed assessed-not-flooded labels. The {unknown_labels:,} unknown labels cannot be treated as dry.")
    if not event_validation_ready:
        add_blocker("No event-independent 72-hour validation population", f"Only {len(ready_events)} event(s) satisfy all Task 1 event-evidence checks; at least {MIN_EVENTS_FOR_EVENT_HELD_OUT} are required for separate event-held-out train/validation/test partitions.")
    if not primary_features_approved:
        add_blocker("Primary baseline predictors not all approved", "One or more predeclared terrain baseline predictors are not marked APPROVED_FOR_OPERATIONAL_USE in the Phase 3 quality report.")
    if not feature_time_checks["available"] or feature_time_checks["invalid_rows"] or feature_time_checks["rows_not_exactly_72h"] or feature_time_checks["cutoff_after_issue_rows"]:
        add_blocker("Feature snapshot temporal checks failed", f"Observed temporal check summary: {feature_time_checks}.")
    if critical_failure_count:
        add_blocker("Phase 3 feature-quality critical failures", f"The Phase 3 quality report contains {critical_failure_count} critical failure(s).")

    overall_status = "READY_FOR_SUPERVISED_MODELING" if not blockers else "NOT_READY_FOR_SUPERVISED_72H_TRAINING"
    binary_fit_ready = not blockers and class_support_ready and event_validation_ready

    event_2018 = target.get("2018", {})
    event_2018_actual_issue = event_2018.get("prediction_issue_time_utc") or event_2018.get("actual_issue_time_utc")
    event_2018_hypothetical_issue = event_2018.get("hypothetical_issue_time_utc")
    if event_2018_actual_issue:
        issue_time_note = "An actual issue-time field is present in target_feasibility_audit.json; event-level provenance checks still apply."
    else:
        issue_time_note = "No actual 2018 prediction issue time is recorded; the available timestamp is hypothetical/reconstructed."

    labels_summary = {
        "label_audit_rows": int(len(labels)),
        "confirmed_positives": confirmed_positives,
        "provisional_positive_candidates": provisional_positives,
        "confirmed_negatives": confirmed_negatives,
        "unknown_labels": unknown_labels,
        "positive_sample_rows": int(len(sample)),
        "positive_sample_target_values_all_one": sample_all_one,
        "binary_supervised_fit_ready": bool(binary_fit_ready),
        "event_validation_ready_count": len(ready_events),
        "minimum_events_for_event_held_out": MIN_EVENTS_FOR_EVENT_HELD_OUT,
    }

    reconciliation = {
        "feature_unique_cell_ids": len(feature_ids),
        "label_audit_unique_cell_ids": len(label_ids),
        "positive_sample_unique_cell_ids": len(sample_ids),
        "feature_ids_absent_from_label_audit": len(feature_unmatched),
        "label_ids_absent_from_feature_table": len(label_unmatched),
        "unmatched_feature_cell_ids": feature_unmatched[:50],
        "sample_ids_not_provisional_positive": sample_ids_not_provisional,
        "known_one_cell_difference": feature_unmatched == ["g100_r00788_c00186"] and not label_unmatched,
    }

    reason_text = "; ".join(item["issue"] for item in blockers) if blockers else "All supervised readiness checks passed."
    eligibility_rows = [
        {"modelling_objective": "supervised_72h_binary_flood_presence", "eligibility": "READY_FOR_TRAINING" if binary_fit_ready else "NOT_READY", "reason": reason_text},
        {"modelling_objective": "random_forest_or_xgboost_binary_classifier", "eligibility": "READY_FOR_TRAINING" if binary_fit_ready else "NOT_READY", "reason": reason_text if not binary_fit_ready else "The frozen binary target and event-held-out validation population passed Task 1; model-specific checks still apply."},
        {"modelling_objective": "class_imbalance_sampling_experiment", "eligibility": "ELIGIBLE_AFTER_BASELINE" if binary_fit_ready else "DEFERRED", "reason": "Run only after a valid binary baseline and evaluation protocol exist." if binary_fit_ready else "Sampling is deferred until confirmed binary classes and independent event validation are available."},
        {"modelling_objective": "historical_susceptibility_classifier", "eligibility": "REQUIRES_SEPARATE_TARGET_DESIGN", "reason": "A susceptibility objective requires its own explicitly defined spatial target and validation design; do not reuse the 72-hour label by assumption."},
        {"modelling_objective": "presence_only_or_positive_unlabelled_research", "eligibility": "RESEARCH_DESIGN_ONLY", "reason": "May be investigated separately, but must not be presented as validated binary 72-hour forecasting."},
        {"modelling_objective": "descriptive_terrain_and_historical_hazard_analysis", "eligibility": "ELIGIBLE_FOR_DESCRIPTIVE_ANALYSIS", "reason": "Descriptive analysis may proceed with provisional and unknown label states preserved."},
    ]

    input_manifest = {
        name: {"path": str(path.relative_to(ROOT)), "size_bytes": path.stat().st_size, "sha256": sha256(path)}
        for name, path in PATHS.items()
    }
    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 1 — Modelling Data Feasibility and Readiness Audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT),
        "overall_status": overall_status,
        "decision": (
            "The current evidence is not a fit-ready supervised dataset for the frozen 72-hour flood-presence target. "
            "Do not train or score binary classifiers. Obtain confirmed positive and assessed-not-flooded labels, "
            "documented issue and observation times, matching assessment masks, and enough independent eligible events."
            if blockers else
            "The target, confirmed classes, temporal provenance and event-held-out validation population passed Task 1. "
            "Proceed to Task 2 checks; this does not authorize model fitting until Task 2 dataset and split checks pass."
        ),
        "datasets": {
            "feature_rows": int(len(feature)),
            "feature_unique_cell_ids": int(len(feature_ids)),
            "training_sample_rows": int(len(sample)),
            "label_audit_rows": int(len(labels)),
        },
        "labels": labels_summary,
        "reconciliation": reconciliation,
        "feature_eligibility": feature_eligibility,
        "primary_features_approved": primary_features_approved,
        "feature_time_checks": feature_time_checks,
        "event_assessments": event_assessments,
        "event_readiness_assessments": event_readiness_assessments,
        "event_validation_ready": event_validation_ready,
        "event_validation_minimum": MIN_EVENTS_FOR_EVENT_HELD_OUT,
        "target_and_event_feasibility": {
            "target_name": target.get("target_name"),
            "forecast_horizon_hours": target.get("forecast_horizon_hours"),
            "2018_observation_time_utc": event_2018.get("observation_time_utc"),
            "2018_hypothetical_issue_time_utc": event_2018_hypothetical_issue,
            "2018_actual_issue_time_utc": event_2018_actual_issue,
            "2018_issue_time_note": issue_time_note,
            "2012_label_feasibility": target.get("2012", {}).get("label_feasibility"),
            "additional_evidence_needed": target.get("additional_evidence_needed", []),
        },
        "checks": [
            {"check": "required_inputs_present", "passed": True, "severity": "CRITICAL"},
            {"check": "confirmed_positive_labels_exist", "passed": confirmed_positives > 0, "severity": "CRITICAL"},
            {"check": "confirmed_negative_labels_exist", "passed": confirmed_negatives > 0, "severity": "CRITICAL"},
            {"check": "minimum_event_held_out_population_exists", "passed": event_validation_ready, "severity": "CRITICAL"},
            {"check": "primary_baseline_features_approved", "passed": primary_features_approved, "severity": "CRITICAL"},
            {"check": "feature_temporal_checks_pass", "passed": not any(feature_time_checks.get(k) for k in ("invalid_rows", "rows_not_exactly_72h", "cutoff_after_issue_rows")) and feature_time_checks.get("available", False), "severity": "CRITICAL", "detail": feature_time_checks},
            {"check": "feature_quality_report_has_no_critical_failures", "passed": critical_failure_count == 0, "severity": "CRITICAL", "observed": critical_failure_count},
        ],
        "blocking_issues": blockers,
        "recommended_next_steps": [
            "Recover or acquire time-specific assessed-not-flooded masks tied to the exact flood observation time.",
            "Acquire additional independently observed flood events with georeferenced extents and exact observation times.",
            "Document actual prediction issue times and their provenance for every event; do not use reconstructed issue times as operational issuance records.",
            "Rebuild confirmed labels only from evidence that supports the frozen flood_presence_at_72h target; preserve all other cells as unknown.",
            "Rerun Task 1. Only after it passes should Task 2 create a modelling dataset and spatial/event-held-out assignments.",
        ],
        "safeguards": {
            "provisional_labels_counted_as_confirmed_positive": False,
            "unknown_labels_converted_to_negative": False,
            "feature_imputation_performed": False,
            "data_splits_created": False,
            "models_fitted": False,
            "performance_metrics_calculated": False,
        },
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
        "input_manifest": input_manifest,
        "outputs": [str(path.relative_to(ROOT)) for path in (OUTPUT_JSON, OUTPUT_ELIGIBILITY, OUTPUT_REPORT)],
    }

    pd.DataFrame(eligibility_rows).to_csv(OUTPUT_ELIGIBILITY, index=False)
    OUTPUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    OUTPUT_REPORT.write_text(build_report(report), encoding="utf-8")

    print("\nPHASE 4 TASK 1 — STRICT MODEL READINESS AUDIT")
    print("Status:", overall_status)
    print(f"Feature rows: {len(feature):,}")
    print(f"Label-audit rows: {len(labels):,}")
    print(f"Confirmed positives: {confirmed_positives:,}")
    print(f"Provisional positive candidates: {provisional_positives:,}")
    print(f"Confirmed negatives: {confirmed_negatives:,}")
    print(f"Unknown labels: {unknown_labels:,}")
    print(f"Events passing exact 72-hour evidence gate: {len(ready_events):,}/{len(event_readiness_assessments):,}")
    print("Binary 72-hour supervised training ready:", binary_fit_ready)
    print("\nOutputs:")
    for path in (OUTPUT_JSON, OUTPUT_ELIGIBILITY, OUTPUT_REPORT):
        print("-", path.relative_to(ROOT))
    print("\nNo labels, features, splits or models were created or modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
