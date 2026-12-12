#!/usr/bin/env python3
"""Phase 4 Task 1: audit whether NigeriaFloodWatch is ready for modelling.

Run from the repository root:
    python scripts/phase4/01_audit_model_readiness.py

Read-only with respect to source data. Writes:
    data/processed/ml/model_readiness_audit.json
    data/processed/ml/model_training_eligibility.csv
    docs/PHASE_4_MODEL_READINESS_REPORT.md

This script does NOT create labels, impute features, split data, or train models.
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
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

EXPECTED_STATIC = [
    "elevation_mean_m", "elevation_min_m", "slope_mean_deg",
    "aspect_sin_mean", "aspect_cos_mean", "aspect_circular_mean_deg",
    "aspect_resultant_length",
]
EXPECTED_DYNAMIC = [
    "rain_1d_mm", "rain_3d_mm", "rain_7d_mm", "rain_14d_mm",
    "glofas_discharge_forecast_t72h_ensemble_mean_m3s",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        obj = json.load(f)
    if not isinstance(obj, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return obj


def read_csv_selected(path: Path, wanted: list[str], **kwargs: Any) -> pd.DataFrame:
    header = pd.read_csv(path, nrows=0).columns.tolist()
    usecols = [c for c in wanted if c in header]
    if not usecols:
        return pd.DataFrame()
    return pd.read_csv(path, usecols=usecols, low_memory=False, **kwargs)


def id_set(series: pd.Series) -> set[str]:
    return set(series.astype("string").str.strip().dropna().tolist())


def safe_int(value: Any, default: int = 0) -> int:
    try:
        if pd.isna(value):
            return default
        return int(value)
    except (TypeError, ValueError):
        return default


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
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    if value is pd.NA or (not isinstance(value, (list, dict, tuple, set)) and pd.isna(value)):
        return None
    return value


def classify_event(row: pd.Series) -> tuple[str, str]:
    event_id = str(row.get("event_id", ""))
    suitability = str(row.get("target_72h_suitability", "")).lower()
    permitted = str(row.get("permitted_use", "")).lower()
    limitations = str(row.get("known_limitations", "")).lower()
    combined = " ".join([suitability, permitted, limitations])
    if "candidate single-time positive snapshot only" in suitability:
        return (
            "POSITIVE_ONLY_CANDIDATE_NOT_BINARY_TRAINING_READY",
            "2018 EMSR314 evidence supports provisional positive candidates for one observed snapshot; no verified assessed-not-flooded mask or actual forecast issue time.",
        )
    if "not suitable for exact 72-hour labels" in combined or "individual observation dates unavailable" in combined:
        return (
            "CONTEXTUAL_ONLY_NOT_EXACT_72H_LABELS",
            "Broad observation period or missing per-pixel observation dates prevent exact forecast-valid-time labels; zero/no-data cannot be treated as confirmed dry.",
        )
    if "not currently suitable for supervised labels" in suitability or "no georeferenced" in combined:
        return (
            "DOCUMENTARY_CANDIDATE_NOT_LABEL_READY",
            "Documentary event evidence does not currently provide a local georeferenced cell-level flood extent and time-specific assessment mask.",
        )
    if "not suitable" in suitability or "context" in permitted:
        return ("CONTEXTUAL_OR_EXCLUDED", "Catalogue does not establish a time-specific cell-level supervised target.")
    return ("REVIEW_REQUIRED", "Event requires manual review of its mapped evidence, target timing and assessment coverage.")


def build_report_md(report: dict[str, Any]) -> str:
    lines = [
        "# Phase 4 — Model Readiness Report",
        "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        f"**Readiness status:** `{report['overall_status']}`",
        "",
        "## Executive decision",
        "",
        report["decision"],
        "",
        "## Dataset and label audit",
        "",
        f"- Engineered feature rows: **{report['datasets']['feature_rows']:,}**",
        f"- Unique feature-table cell IDs: **{report['datasets']['feature_unique_cell_ids']:,}**",
        f"- Task 7 label-audit rows: **{report['labels']['label_audit_rows']:,}**",
        f"- Provisional positive candidates: **{report['labels']['provisional_positive_candidates']:,}**",
        f"- Confirmed negatives: **{report['labels']['confirmed_negatives']:,}**",
        f"- Unknown labels: **{report['labels']['unknown_labels']:,}**",
        f"- Positive sample export rows: **{report['labels']['positive_sample_rows']:,}**",
        f"- Binary supervised fit ready: **{report['labels']['binary_supervised_fit_ready']}**",
        "",
        "## Cell-ID reconciliation",
        "",
        f"- Feature IDs absent from Task 7 label audit: **{report['reconciliation']['feature_ids_absent_from_label_audit']}**",
        f"- Label-audit IDs absent from feature table: **{report['reconciliation']['label_ids_absent_from_feature_table']}**",
        f"- Positive sample IDs not marked provisional positive: **{report['reconciliation']['sample_ids_not_positive_in_label_audit']}**",
        f"- Unmatched feature IDs: `{', '.join(report['reconciliation']['unmatched_feature_cell_ids']) or 'none'}`",
        "",
        "## Feature eligibility snapshot",
        "",
        "| Feature | Classification | Coverage |",
        "|---|---|---:|",
    ]
    for item in report.get("feature_eligibility", []):
        cov = item.get("coverage_pct")
        cov_text = f"{cov:.3f}%" if isinstance(cov, (int, float)) else "n/a"
        lines.append(f"| {item['feature_name']} | `{item['classification']}` | {cov_text} |")
    lines += ["", "## Historical event evidence", "", "| Event | Readiness classification | Reason |", "|---|---|---|"]
    for item in report.get("event_assessments", []):
        lines.append(f"| {item['event_id']} | `{item['classification']}` | {item['reason']} |")
    lines += ["", "## Blocking issues and limitations", ""]
    for issue in report.get("blocking_issues", []):
        lines.append(f"- **{issue['severity']} — {issue['issue']}**: {issue['detail']}")
    lines += ["", "## Recommended modelling decision", ""]
    for item in report.get("recommended_next_steps", []):
        lines.append(f"{item['order']}. {item['action']}")
    lines += [
        "", "## Scope safeguards", "",
        "- No unknown labels were converted to negatives.",
        "- No feature values were imputed.",
        "- No training/validation/test splits were created.",
        "- No model was fitted and no performance metrics were calculated.",
        "- Positive-only presence evidence is not treated as a binary classification dataset.",
        "- Retrospective CHIRPS and unverified GloFAS records are not promoted to as-issued 2018 predictors.",
        "",
        "## Reproducibility",
        "",
        "Run from the repository root:",
        "```bash",
        "python scripts/phase4/01_audit_model_readiness.py",
        "```",
        "",
        "The JSON audit records input paths, hashes, counts, software versions and detailed checks.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ML.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    print("Repository root:", ROOT)
    print("Checking Phase 3 modelling-readiness inputs...")

    missing = [str(p.relative_to(ROOT)) for p in PATHS.values() if not p.is_file()]
    if missing:
        raise FileNotFoundError("Required Phase 3 readiness input(s) are missing:\n- " + "\n- ".join(missing))

    # Read only ID/target columns from the large artifacts.
    feature = read_csv_selected(PATHS["feature_table"], ["cell_id", "event_id", "prediction_time_utc", "feature_cutoff_time_utc", "target_valid_time_utc"], dtype={"cell_id": "string"})
    sample = read_csv_selected(PATHS["training_samples"], ["sample_id", "cell_id", "event_id", "target_flood_72h", "prediction_time", "feature_cutoff_time"], dtype={"cell_id": "string", "sample_id": "string"})
    labels = read_csv_selected(PATHS["label_audit"], ["sample_id", "cell_id", "event_id", "target_flood_72h", "target_label_status", "target_label_reason", "prediction_time", "feature_cutoff_time"], dtype={"cell_id": "string", "sample_id": "string", "target_label_status": "string"})
    availability = pd.read_csv(PATHS["feature_availability"], low_memory=False)
    quality = read_json(PATHS["feature_quality_report"])
    target = read_json(PATHS["target_feasibility_audit"])
    events = pd.read_csv(PATHS["event_catalogue"], dtype=str, keep_default_na=False)

    required_label_cols = {"cell_id", "target_label_status"}
    if not required_label_cols.issubset(labels.columns):
        raise ValueError(f"Label audit missing required columns: {sorted(required_label_cols - set(labels.columns))}")
    if "cell_id" not in feature.columns or "cell_id" not in sample.columns:
        raise ValueError("Feature snapshot or positive sample export lacks cell_id.")

    feature_ids = id_set(feature["cell_id"])
    label_ids = id_set(labels["cell_id"])
    sample_ids = id_set(sample["cell_id"])
    positive_statuses = {"PROVISIONAL_POSITIVE_CANDIDATE", "CONFIRMED_POSITIVE", "POSITIVE"}
    negative_statuses = {"CONFIRMED_NEGATIVE", "ASSESSED_NOT_FLOODED", "NEGATIVE"}
    statuses = labels["target_label_status"].fillna("UNKNOWN").astype(str).str.upper()
    positive_mask = statuses.isin(positive_statuses)
    negative_mask = statuses.isin(negative_statuses)
    unknown_mask = ~positive_mask & ~negative_mask
    positives = int(positive_mask.sum())
    negatives = int(negative_mask.sum())
    unknowns = int(unknown_mask.sum())

    sample_target = pd.to_numeric(sample.get("target_flood_72h", pd.Series(dtype=float)), errors="coerce")
    sample_all_positive = bool(len(sample_target) > 0 and sample_target.notna().all() and sample_target.eq(1).all())
    positive_label_ids = id_set(labels.loc[positive_mask, "cell_id"])
    sample_ids_not_positive = len(sample_ids - positive_label_ids)
    feature_unmatched = sorted(feature_ids - label_ids)
    label_unmatched = sorted(label_ids - feature_ids)

    # Feature approvals are pulled from the Phase 3 machine-readable report, not guessed from column names.
    decisions = quality.get("feature_decisions", [])
    feature_eligibility = []
    for d in decisions:
        feature_eligibility.append({
            "feature_name": d.get("feature_name"),
            "classification": d.get("classification", "UNSPECIFIED"),
            "coverage_pct": d.get("coverage_pct"),
            "decision_reason": d.get("decision_reason", ""),
        })
    decision_by_name = {x["feature_name"]: x for x in feature_eligibility if x.get("feature_name")}

    # Summarise event-level suitability from the project's own event catalogue.
    event_assessments = []
    for _, row in events.iterrows():
        event_id = str(row.get("event_id", "")).strip()
        if not event_id:
            continue
        classification, reason = classify_event(row)
        event_assessments.append({
            "event_id": event_id,
            "event_name": row.get("event_name", ""),
            "event_existence_confidence": row.get("event_existence_confidence", ""),
            "mapped_extent_confidence": row.get("mapped_extent_confidence", ""),
            "event_timing_confidence": row.get("event_timing_confidence", ""),
            "target_72h_suitability": row.get("target_72h_suitability", ""),
            "classification": classification,
            "reason": reason,
        })

    checks = []
    checks.append({"check": "required_inputs_present", "passed": True, "severity": "CRITICAL", "detail": "All seven Phase 3 readiness inputs exist."})
    checks.append({"check": "feature_table_cell_ids_unique", "passed": feature["cell_id"].notna().all() and not feature["cell_id"].duplicated().any(), "severity": "WARNING", "detail": "Feature snapshot cell IDs should be non-null and unique."})
    checks.append({"check": "label_audit_cell_ids_unique", "passed": labels["cell_id"].notna().all() and not labels["cell_id"].duplicated().any(), "severity": "CRITICAL", "detail": "Label audit should have one record per candidate cell."})
    checks.append({"check": "positive_export_contains_only_positive_targets", "passed": sample_all_positive, "severity": "CRITICAL", "detail": "Training-sample export is currently a provisional-positive-only candidate archive."})
    checks.append({"check": "positive_samples_match_positive_label_audit", "passed": sample_ids_not_positive == 0 and len(sample_ids) == positives and len(sample_ids) == len(sample), "severity": "WARNING", "detail": "Positive sample cell IDs should match the provisional-positive label-audit cell IDs, with no duplicate sample cell IDs."})
    checks.append({"check": "no_confirmed_negative_labels", "passed": negatives == 0, "severity": "INFO", "detail": "This confirms the documented limitation; it is not a positive readiness result."})
    quality_critical = quality.get("critical_failures", [])
    if isinstance(quality_critical, list):
        quality_critical_count = len(quality_critical)
    else:
        quality_critical_count = safe_int(quality_critical, 999)
    checks.append({"check": "feature_quality_report_has_no_critical_failures", "passed": quality_critical_count == 0, "severity": "CRITICAL", "detail": "Phase 3 integrated feature-quality audit must report zero critical failures.", "observed": quality_critical_count})

    # Dataset counts and known cell reconciliation.
    labels_count = {
        "label_audit_rows": int(len(labels)),
        "label_audit_unique_cell_ids": int(len(label_ids)),
        "provisional_positive_candidates": positives,
        "confirmed_negatives": negatives,
        "unknown_labels": unknowns,
        "positive_sample_rows": int(len(sample)),
        "positive_sample_unique_cell_ids": int(len(sample_ids)),
        "positive_sample_target_values_all_one": sample_all_positive,
        "binary_supervised_fit_ready": bool(positives > 0 and negatives > 0 and sample_all_positive),
    }

    # Event feasibility from the authoritative target audit.
    target_2018 = target.get("2018", {})
    target_2012 = target.get("2012", {})
    event_feasibility = {
        "target_name": target.get("target_name"),
        "forecast_horizon_hours": target.get("forecast_horizon_hours"),
        "2018_observation_time_utc": target_2018.get("observation_time_utc"),
        "2018_hypothetical_issue_time_utc": target_2018.get("hypothetical_issue_time_utc"),
        "2018_issue_time_is_hypothetical": True,
        "2018_label_feasibility": target_2018.get("label_feasibility"),
        "2012_label_feasibility": target_2012.get("label_feasibility"),
        "additional_evidence_needed": target.get("additional_evidence_needed", []),
    }

    blocking_issues = []
    if negatives == 0:
        blocking_issues.append({"severity": "BLOCKER", "issue": "No confirmed negative labels", "detail": f"The label audit contains {positives:,} provisional positive candidates and zero confirmed negatives. Unknown cells ({unknowns:,}) must not be treated as dry."})
    if unknowns > 0:
        blocking_issues.append({"severity": "LIMITATION", "issue": "Most candidate cells remain unknown", "detail": f"{unknowns:,} cells do not have a supported positive or assessed-not-flooded label."})
    if event_feasibility["2018_issue_time_is_hypothetical"]:
        blocking_issues.append({"severity": "BLOCKER", "issue": "2018 issue time is reconstructed, not observed", "detail": "The 2018 issue time is back-calculated from the COSMO-SkyMed observation time; it is not a documented operational forecast issuance."})
    blocking_issues.append({"severity": "BLOCKER", "issue": "No event-independent 72-hour supervised validation set established", "detail": "The current evidence supports one 2018 positive-only snapshot; 2012 is contextual and other catalogue candidates lack suitable local time-stamped cell-level labels."})
    dynamic_coverage = []
    for name in EXPECTED_DYNAMIC:
        d = decision_by_name.get(name, {})
        dynamic_coverage.append({
            "feature_name": name,
            "classification": d.get("classification", "NOT_DOCUMENTED"),
            "coverage_pct": d.get("coverage_pct"),
            "decision_reason": d.get("decision_reason", "No matching feature decision found in Phase 3 quality report."),
        })

    reconciliation = {
        "feature_unique_cell_ids": len(feature_ids),
        "label_audit_unique_cell_ids": len(label_ids),
        "positive_sample_unique_cell_ids": len(sample_ids),
        "feature_ids_absent_from_label_audit": len(feature_unmatched),
        "label_ids_absent_from_feature_table": len(label_unmatched),
        "unmatched_feature_cell_ids": feature_unmatched[:50],
        "sample_ids_not_positive_in_label_audit": sample_ids_not_positive,
        "known_one_cell_difference": feature_unmatched == ["g100_r00788_c00186"] and not label_unmatched,
    }

    # The training eligibility export makes the modelling gate explicit.
    eligibility_rows = [
        {"modelling_objective": "supervised_72h_binary_flood_presence", "eligibility": "NOT_READY", "reason": "No confirmed negatives; one hypothetical positive-only event snapshot; no independent event test labels."},
        {"modelling_objective": "random_forest_or_xgboost_binary_classifier", "eligibility": "NOT_READY", "reason": "A classifier cannot be honestly trained/evaluated without defensible positive and negative labels and independent validation."},
        {"modelling_objective": "class_imbalance_sampling_experiment", "eligibility": "DEFERRED", "reason": "Sampling is not meaningful or safe before valid binary target classes exist. Never manufacture negatives from unknown cells."},
        {"modelling_objective": "historical_susceptibility_classifier", "eligibility": "NOT_READY_FROM_CURRENT_LABELS", "reason": "Current labels remain positive-only/unknown. A susceptibility classifier also needs defensible presence/absence or another explicitly designed target and independent validation."},
        {"modelling_objective": "presence_only_or_positive_unlabelled_research", "eligibility": "RESEARCH_DESIGN_ONLY", "reason": "Could be investigated as a separately scoped research method, but cannot be reported as validated binary flood forecasting or supervised susceptibility performance."},
        {"modelling_objective": "descriptive_terrain_and_historical_hazard_analysis", "eligibility": "ELIGIBLE_FOR_DESCRIPTIVE_ANALYSIS", "reason": "Static terrain and documented flood evidence can support descriptive, non-predictive analysis with current uncertainty labels retained."},
    ]

    critical_failed = [c for c in checks if c["severity"] == "CRITICAL" and not c["passed"]]
    # Model readiness is deliberately independent from feature-pipeline PASS_WITH_LIMITATIONS.
    supervised_ready = labels_count["binary_supervised_fit_ready"] and not critical_failed
    overall_status = "READY_FOR_SUPERVISED_MODELING" if supervised_ready else "NOT_READY_FOR_SUPERVISED_72H_TRAINING"
    decision = (
        "The Phase 3 feature pipeline passed its technical quality audit, but the current evidence is not a fit-ready supervised dataset for the frozen 72-hour flood-presence target. Do not train or score binary classifiers yet. First obtain time-specific assessed-not-flooded coverage and additional independently observed flood events, or formally scope a different research target and validation design."
    )

    input_manifest = {}
    for name, path in PATHS.items():
        input_manifest[name] = {"path": str(path.relative_to(ROOT)), "size_bytes": path.stat().st_size, "sha256": sha256(path)}

    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 1 — Modelling Data Feasibility and Readiness Audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "repository_root": str(ROOT),
        "overall_status": overall_status,
        "decision": decision,
        "datasets": {
            "feature_rows": int(len(feature)),
            "feature_unique_cell_ids": int(len(feature_ids)),
            "training_sample_rows": int(len(sample)),
            "label_audit_rows": int(len(labels)),
            "feature_columns_read": feature.columns.tolist(),
        },
        "labels": labels_count,
        "reconciliation": reconciliation,
        "feature_eligibility": feature_eligibility,
        "dynamic_feature_eligibility": dynamic_coverage,
        "target_and_event_feasibility": event_feasibility,
        "event_assessments": event_assessments,
        "checks": checks,
        "blocking_issues": blocking_issues,
        "recommended_next_steps": [
            {"order": 1, "action": "Recover or acquire a valid assessed-not-flooded mask tied to the same observation time as each flood extent; preserve unknown coverage separately."},
            {"order": 2, "action": "Acquire additional georeferenced flood observations across independent Lokoja events, with acquisition time, mapping method and valid-observation footprint."},
            {"order": 3, "action": "Define feasible prediction issue times for each event and prove every predictor's available_at is no later than its feature cutoff."},
            {"order": 4, "action": "Reassess whether the evidence supports the frozen 72-hour target; if not, specify a separate susceptibility/historical-hazard target before constructing labels."},
            {"order": 5, "action": "Only after target feasibility passes, design spatial/event-blocked partitions and begin baseline modelling."},
        ],
        "safeguards": {
            "unknown_labels_converted_to_negative": False,
            "feature_imputation_performed": False,
            "data_splits_created": False,
            "models_fitted": False,
            "performance_metrics_calculated": False,
        },
        "software": {
            "python": platform.python_version(),
            "pandas": pd.__version__,
            "numpy": np.__version__,
        },
        "input_manifest": input_manifest,
        "outputs": [str(p.relative_to(ROOT)) for p in [OUTPUT_JSON, OUTPUT_ELIGIBILITY, OUTPUT_REPORT]],
    }

    # Export compact eligibility register and machine-readable report.
    pd.DataFrame(eligibility_rows).to_csv(OUTPUT_ELIGIBILITY, index=False)
    OUTPUT_JSON.write_text(json.dumps(json_safe(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    OUTPUT_REPORT.write_text(build_report_md(report), encoding="utf-8")

    print("\nPHASE 4 TASK 1 — MODEL READINESS AUDIT")
    print("Status:", overall_status)
    print(f"Feature rows: {len(feature):,}")
    print(f"Label-audit rows: {len(labels):,}")
    print(f"Provisional positive candidates: {positives:,}")
    print(f"Confirmed negatives: {negatives:,}")
    print(f"Unknown labels: {unknowns:,}")
    print(f"Positive sample rows: {len(sample):,}")
    print("Feature IDs absent from label audit:", len(feature_unmatched))
    print("Critical input/consistency failures:", len(critical_failed))
    print("Binary 72-hour supervised training ready:", supervised_ready)
    print("\nOutputs:")
    for path in [OUTPUT_JSON, OUTPUT_ELIGIBILITY, OUTPUT_REPORT]:
        print("-", path.relative_to(ROOT))
    print("\nNo labels, features, splits or models were created or modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
