"""
Build the Phase 3 historical flood-event catalogue and target specification.

Run from the repository root:
    python scripts/phase3/02_build_event_catalogue_and_target_spec.py

This script documents event evidence and target feasibility.
It does NOT create grid-cell training labels.
"""

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

EVIDENCE = Path("data/processed/flood_evidence")
ML_OUTPUT = Path("data/processed/ml")
DOC_OUTPUT = Path("docs/TARGET_VARIABLE_SPECIFICATION.md")

INPUTS = {
    "events": EVIDENCE / "event_register.csv",
    "classification": EVIDENCE / "evidence_classification.csv",
    "uncertainty": EVIDENCE / "temporal_uncertainty_register.csv",
    "association": EVIDENCE / "source_event_association.csv",
    "metadata": EVIDENCE / "source_metadata_register.csv",
}

CATALOGUE_OUTPUT = ML_OUTPUT / "historical_flood_event_catalogue.csv"
AUDIT_OUTPUT = ML_OUTPUT / "target_feasibility_audit.json"

TARGET_NAME = "flood_presence_at_72h"
HORIZON_HOURS = 72

# Provisional rules only. They are written to the specification,
# but are NOT applied to create labels in this script.
POSITIVE_OVERLAP = 0.10
NEGATIVE_ASSESSED_COVERAGE = 0.90


def read_csv(path):
    """Read a project CSV and fail clearly if it is missing."""
    if not path.exists():
        raise FileNotFoundError(f"Missing input file: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def lookup(rows, key):
    """Index CSV records by a field."""
    return {row[key]: row for row in rows if row.get(key)}


def required(records, name, register):
    """Return a required record or stop with a useful error."""
    if name not in records:
        raise ValueError(f"{name!r} was not found in {register}")
    return records[name]


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def to_utc(date_text, time_text):
    value = datetime.strptime(
        f"{date_text} {time_text}", "%Y-%m-%d %H:%M"
    ).replace(tzinfo=timezone.utc)
    return value


def build_catalogue():
    events = lookup(read_csv(INPUTS["events"]), "event_id")
    classifications = lookup(
        read_csv(INPUTS["classification"]), "source_name"
    )
    uncertainty_rows = read_csv(INPUTS["uncertainty"])
    associations = lookup(read_csv(INPUTS["association"]), "source_name")
    metadata = lookup(read_csv(INPUTS["metadata"]), "source_name")

    event_2018 = required(
        events, "LOKOJA_FLOOD_2018", "event_register.csv"
    )
    class_2018 = required(
        classifications, "EMSR314_observed_event_a",
        "evidence_classification.csv"
    )
    assoc_2018 = required(
        associations, "EMSR314_observed_event_a",
        "source_event_association.csv"
    )
    meta_2018 = required(
        metadata, "EMSR314_observed_event_a",
        "source_metadata_register.csv"
    )

    class_2012 = required(
        classifications, "Leeds_DFO_Lokoja",
        "evidence_classification.csv"
    )
    assoc_2012 = required(
        associations, "Leeds_DFO_Lokoja",
        "source_event_association.csv"
    )
    meta_2012 = required(
        metadata, "Leeds_DFO_Lokoja",
        "source_metadata_register.csv"
    )

    uncertainty = {
        (row.get("source_name"), row.get("temporal_field")): row
        for row in uncertainty_rows
    }
    onset_2018 = required(
        uncertainty,
        ("2018 flood event", "Flood onset date"),
        "temporal_uncertainty_register.csv"
    )
    end_2018 = required(
        uncertainty,
        ("2018 flood event", "Flood end date"),
        "temporal_uncertainty_register.csv"
    )
    dates_2012 = required(
        uncertainty,
        ("Leeds_DFO_Lokoja", "Individual observation dates"),
        "temporal_uncertainty_register.csv"
    )

    # Stop rather than silently using changed source dates or counts.
    if event_2018.get("observation_date") != "2018-09-20":
        raise ValueError("2018 observation date changed; inspect event_register.csv.")
    if event_2018.get("observation_time_utc") != "05:25":
        raise ValueError("2018 observation time changed; inspect event_register.csv.")
    if event_2018.get("observed_feature_count") != "1509":
        raise ValueError("2018 feature count changed; inspect event_register.csv.")

    observed_time = to_utc(
        event_2018["observation_date"],
        event_2018["observation_time_utc"]
    )
    # Back-calculated reference time only. This does not imply that
    # an operational forecast was actually issued on this date.
    candidate_issue_time = observed_time - timedelta(hours=HORIZON_HOURS)

    rows = [
        {
            "event_id": "LOKOJA_FLOOD_2018",
            "event_name": "Lokoja 2018 EMSR314 riverine flood",
            "location": "Lokoja, Kogi State, Nigeria",
            "event_type": event_2018.get("event_type", "Riverine flood"),
            "evidence_class": class_2018.get("classification", ""),
            "event_onset_start": "unknown",
            "event_onset_end": "unknown",
            "event_duration": "unknown",
            "event_onset_uncertainty": onset_2018.get("evidence_or_limitation", ""),
            "event_end_uncertainty": end_2018.get("evidence_or_limitation", ""),
            "image_acquisition_time_utc": observed_time.isoformat(),
            "image_sensor": event_2018.get("post_event_sensor", ""),
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": 1509,
            "extraction_method": event_2018.get("extraction_method", ""),
            "source_evidence_path": meta_2018.get("download_location", ""),
            "source_metadata_record": "EMSR314_observed_event_a",
            "event_association_status": assoc_2018.get("verification_status", ""),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "moderate",
            "event_timing_confidence": "low",
            "72h_target_suitability": "candidate_single_time_positive_snapshot_only",
            "hypothetical_issue_time_utc": candidate_issue_time.isoformat(),
            "target_valid_time_utc": observed_time.isoformat(),
            "time_note": (
                "Issue time is back-calculated for design discussion only; "
                "it is not evidence that a forecast was issued then."
            ),
            "limitations": (
                "Flood onset/end, map production date and publication date "
                "are unknown. An assessed-not-flooded mask is not yet verified."
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2012_VALIDATION",
            "event_name": "Lokoja 2012 DFO historical flood evidence",
            "location": "Lokoja, Kogi State, Nigeria",
            "event_type": "Historical riverine flood evidence",
            "evidence_class": class_2012.get("classification", ""),
            "event_onset_start": "unknown",
            "event_onset_end": "unknown",
            "event_duration": "unknown",
            "event_onset_uncertainty": (
                "Broad imagery period only; event onset is not established."
            ),
            "event_end_uncertainty": (
                "Broad imagery period only; event end is not established."
            ),
            "image_acquisition_time_utc": "unknown",
            "image_sensor": "DFO-derived historical flood mapping",
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": "not_applicable_raster",
            "extraction_method": "DFO-derived observed-flood raster",
            "source_evidence_path": meta_2012.get("download_location", ""),
            "source_metadata_record": "Leeds_DFO_Lokoja",
            "event_association_status": assoc_2012.get("verification_status", ""),
            "event_existence_confidence": "moderate",
            "mapped_extent_confidence": "moderate_for_positive_pixels_only",
            "event_timing_confidence": "low",
            "72h_target_suitability": "not_suitable_for_exact_72h_labels",
            "hypothetical_issue_time_utc": "unknown",
            "target_valid_time_utc": "unknown",
            "time_note": dates_2012.get("evidence_or_limitation", ""),
            "limitations": (
                "Imagery period is 2012-09-15 to 2012-10-29; individual pixel "
                "dates are unavailable. Raster zero may mean dry or unobserved."
            ),
        },
    ]

    audit = {
        "target_name": TARGET_NAME,
        "forecast_horizon_hours": HORIZON_HOURS,
        "target_definition": (
            "Flood presence in a grid cell at one forecast-valid instant "
            "exactly 72 hours after prediction issue time. Existing flooding "
            "counts as flood presence. This is not an any-time-during-72-hours "
            "or new-onset target."
        ),
        "2018": {
            "observed_time_utc": observed_time.isoformat(),
            "hypothetical_issue_time_utc": candidate_issue_time.isoformat(),
            "temporal_interpretation": (
                "A single post-event scene is dated. This may anchor a "
                "candidate spatial snapshot, but it does not establish event onset."
            ),
            "label_feasibility": (
                "Potential positive spatial candidates only, after confirming "
                "the polygon-to-scene relationship. No confirmed negatives yet."
            ),
            "predictor_cutoff": candidate_issue_time.isoformat(),
            "caution": (
                "All predictors must be proven available by the hypothetical "
                "issue time. Retrospective/reanalysis data are not automatically "
                "operationally available."
            ),
        },
        "2012": {
            "imagery_period_start": "2012-09-15",
            "imagery_period_end": "2012-10-29",
            "temporal_interpretation": (
                "Broad imagery period, not event onset/end and not a per-pixel timestamp."
            ),
            "label_feasibility": (
                "Not suitable for an exact-time 72-hour target with current metadata."
            ),
            "negative_label_issue": (
                "Zero pixels cannot be separated into confirmed dry and unobserved/no-data."
            ),
        },
        "three_state_labels": {
            "1": "Observed inundation at the forecast-valid time.",
            "0": "Observed and assessed as not inundated at the forecast-valid time.",
            "unknown": "No valid observation, insufficient temporal support, or inadequate coverage.",
        },
        "provisional_spatial_rules": {
            "positive_overlap_fraction": POSITIVE_OVERLAP,
            "negative_assessed_coverage_fraction": NEGATIVE_ASSESSED_COVERAGE,
            "negative_also_requires": "No mapped flood overlap.",
            "other_cases": "unknown",
            "status": "provisional; must be reviewed before label generation",
        },
        "additional_evidence_needed": [
            "Dated flood observations across multiple events.",
            "Observation/valid-data masks to distinguish dry from unobserved.",
            "Acquisition, map production and publication timestamps where available.",
            "Predictor data proven available at each historical issue time.",
            "More independent events for chronological model evaluation.",
        ],
        "training_labels_generated": False,
        "overall_conclusion": (
            "The present evidence does not yet support a complete supervised "
            "dataset for flood_presence_at_72h. 2018 may provide a single "
            "positive-only snapshot; 2012 is contextual evidence for this target."
        ),
    }

    return rows, audit


def write_specification(audit):
    issue = audit["2018"]["hypothetical_issue_time_utc"]
    valid = audit["2018"]["observed_time_utc"]

    document = f"""# Target Variable Specification

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Status:** Draft — Phase 3, Task 2

## 1. Primary target

Target field: {TARGET_NAME}

Predict whether a 100 m grid cell is inundated at one instant exactly 72 hours after the forecast is issued.

This is a point-in-time forecast. It does not mean flooding occurs at any moment during the 72-hour period.

- prediction_time: when the API issues the forecast.
- forecast_valid_time: prediction_time + 72 hours.
- feature_cutoff_time: latest permitted time for predictor information; no later than prediction_time.
- Target: flood presence at forecast_valid_time.

Existing flooding counts as flood presence. The target is not limited to new flood onset.

## 2. Label states

| Value | Meaning | Required evidence |
|---|---|---|
| 1 | Flooded | Reliable observation confirms inundation at the forecast-valid time. |
| 0 | Assessed-not-flooded | Reliable observation covers the cell at that time and confirms no inundation. |
| unknown | Not established | No suitable observation, insufficient coverage, or uncertain timing. |

Unknown must never be converted to zero.

## 3. Provisional spatial rules

Working grid: 100 m × 100 m, EPSG:32632.

- Positive candidate: at least {POSITIVE_OVERLAP:.0%} of the cell overlaps an observed flood polygon.
- Negative candidate: no mapped flood overlap AND at least {NEGATIVE_ASSESSED_COVERAGE:.0%} of the cell is covered by a valid observation/assessment mask.
- Unknown: all other cases, including cells outside the assessed area or with invalid/no-data observations.

These thresholds are provisional. Test sensitivity at 5%, 10% and 25% positive overlap before generating final labels. Store the exact overlap and assessed-coverage fractions for every cell.

## 4. Confidence and traceability

Each future label must retain its event ID, cell ID, prediction time, forecast-valid time, label, confidence, evidence source, source observation time, flood overlap fraction, assessed-coverage fraction and label-method version.

Confidence:
- High: time-specific observation, clear coverage mask and verified source provenance.
- Moderate: direct observation with material mapping or coverage limitations.
- Low: broad-period, indirect or poorly dated evidence; contextual use unless separately justified.
- Unknown: evidence cannot establish the cell's condition at the target time.

Keep confidence in event existence, mapped extent and event timing separate.

## 5. Current event assessment

### LOKOJA_FLOOD_2018

- EMSR314 AOI 02, Delineation v1.
- 1,509 semi-automatically extracted observed flood polygons.
- COSMO-SkyMed post-event acquisition: 20 September 2018, 05:25 UTC.
- Hypothetical issue time, back-calculated only: {issue}.
- Candidate target-valid time: {valid}.
- Flood onset/end: unknown.
- Map production/publication dates: unknown.

This may provide a single-time set of positive candidates after verifying the relationship between the mapped polygons and image acquisition. It does not yet provide confirmed negatives. The back-calculated issue time is not evidence that a forecast was actually made then.

### LOKOJA_FLOOD_2012_VALIDATION

- Leeds/DFO Lokoja observed-flood raster.
- Documented imagery period: 15 September–29 October 2012.
- Per-pixel observation dates: unavailable.
- Approximate raster resolution: 90 m.
- Value 1 indicates wet; zero may mean dry or unobserved/no-data.

This is useful historical context, but it cannot currently provide labels at an exact forecast-valid time. Zero pixels cannot be used as confirmed negatives.

## 6. Feasibility decision

The current evidence does not yet provide a complete supervised dataset for {TARGET_NAME}.

- 2018: potential positive-only snapshot; no verified negative coverage.
- 2012: contextual historical evidence; unsuitable for exact-time 72-hour labels with current metadata.
- No cell-level labels have been generated.

Additional dated observations, valid-observation masks, predictor availability records and more independent events are required.

## 7. Leakage safeguards

1. Predictors must be available no later than prediction_time.
2. Target imagery/maps are used for labels, never as predictors for an earlier forecast.
3. Historical reanalysis is not assumed to have been operationally available.
4. Rolling rainfall windows must end no later than the feature cutoff.
5. Unknown cells are not negative examples.
6. Acquisition, map-production and publication dates are kept separate.
7. Every label retains its source and observation time.

## 8. Registers reviewed

- data/processed/flood_evidence/event_register.csv
- data/processed/flood_evidence/evidence_classification.csv
- data/processed/flood_evidence/temporal_uncertainty_register.csv
- data/processed/flood_evidence/source_event_association.csv
- data/processed/flood_evidence/source_metadata_register.csv

Outputs:
- data/processed/ml/historical_flood_event_catalogue.csv
- data/processed/ml/target_feasibility_audit.json
"""
    DOC_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    DOC_OUTPUT.write_text(document, encoding="utf-8")


def main():
    catalogue, audit = build_catalogue()

    ML_OUTPUT.mkdir(parents=True, exist_ok=True)
    write_csv(CATALOGUE_OUTPUT, catalogue)
    AUDIT_OUTPUT.write_text(
        json.dumps(audit, indent=2),
        encoding="utf-8"
    )
    write_specification(audit)

    print("Phase 3 Task 2 records created:")
    print(f"- {CATALOGUE_OUTPUT}")
    print(f"- {DOC_OUTPUT}")
    print(f"- {AUDIT_OUTPUT}")
    print()
    for event in catalogue:
        print(
            f"{event['event_id']}: "
            f"{event['72h_target_suitability']}"
        )
    print()
    print(audit["overall_conclusion"])
    print()
    print("No training labels were generated.")


if __name__ == "__main__":
    main()
