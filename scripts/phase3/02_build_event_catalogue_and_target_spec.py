"""
Build the historical flood-event catalogue and target-variable specification.

Run from the repository root:
    python scripts/phase3/02_build_event_catalogue_and_target_spec.py

This script does NOT generate cell-level training labels.
It preserves unknown dates and records the current 72-hour target limitations.
"""

from __future__ import annotations

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(".")
EVIDENCE_DIR = ROOT / "data/processed/flood_evidence"
ML_DIR = ROOT / "data/processed/ml"

EVENT_REGISTER = EVIDENCE_DIR / "event_register.csv"
EVIDENCE_CLASSIFICATION = EVIDENCE_DIR / "evidence_classification.csv"
TEMPORAL_UNCERTAINTY = EVIDENCE_DIR / "temporal_uncertainty_register.csv"
SOURCE_EVENT_ASSOCIATION = EVIDENCE_DIR / "source_event_association.csv"
SOURCE_METADATA = EVIDENCE_DIR / "source_metadata_register.csv"

CATALOGUE_OUTPUT = ML_DIR / "historical_flood_event_catalogue.csv"
SPEC_OUTPUT = ROOT / "docs/TARGET_VARIABLE_SPECIFICATION.md"
AUDIT_OUTPUT = ML_DIR / "target_feasibility_audit.json"

TARGET_NAME = "flood_presence_at_72h"
FORECAST_HORIZON_HOURS = 72

# Provisional spatial label rules. These are documented for review;
# this script does not apply them to create labels.
POSITIVE_CELL_OVERLAP_THRESHOLD = 0.10
NEGATIVE_ASSESSED_COVERAGE_THRESHOLD = 0.90


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"Required input register not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def index_by(rows: list[dict[str, str]], key: str) -> dict[str, dict[str, str]]:
    return {row[key]: row for row in rows if row.get(key)}


def require_record(
    lookup: dict[str, dict[str, str]],
    key: str,
    register_name: str,
) -> dict[str, str]:
    if key not in lookup:
        raise ValueError(f"Missing {key!r} in {register_name}")
    return lookup[key]


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"Refusing to write an empty catalogue: {path}")

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def utc_timestamp(date_text: str, time_text: str) -> str:
    value = datetime.strptime(
        f"{date_text} {time_text}", "%Y-%m-%d %H:%M"
    ).replace(tzinfo=timezone.utc)
    return value.isoformat().replace("+00:00", "Z")


def candidate_issue_time(valid_time_utc: str) -> str:
    valid_time = datetime.fromisoformat(valid_time_utc.replace("Z", "+00:00"))
    issue_time = valid_time - timedelta(hours=FORECAST_HORIZON_HOURS)
    return issue_time.isoformat().replace("+00:00", "Z")


def build_catalogue() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    event_rows = read_csv(EVENT_REGISTER)
    classification_rows = read_csv(EVIDENCE_CLASSIFICATION)
    uncertainty_rows = read_csv(TEMPORAL_UNCERTAINTY)
    association_rows = read_csv(SOURCE_EVENT_ASSOCIATION)
    metadata_rows = read_csv(SOURCE_METADATA)

    events = index_by(event_rows, "event_id")
    classifications = index_by(classification_rows, "source_name")
    associations = index_by(association_rows, "source_name")
    metadata = index_by(metadata_rows, "source_name")

    # Confirm the existing 2018 register values before using them.
    event_2018 = require_record(
        events, "LOKOJA_FLOOD_2018", "event_register.csv"
    )
    flood_2018_meta = require_record(
        metadata, "EMSR314_observed_event_a", "source_metadata_register.csv"
    )
    flood_2018_class = require_record(
        classifications, "EMSR314_observed_event_a",
        "evidence_classification.csv",
    )
    flood_2018_association = require_record(
        associations, "EMSR314_observed_event_a",
        "source_event_association.csv",
    )

    dfo_2012_meta = require_record(
        metadata, "Leeds_DFO_Lokoja", "source_metadata_register.csv"
    )
    dfo_2012_class = require_record(
        classifications, "Leeds_DFO_Lokoja",
        "evidence_classification.csv",
    )
    dfo_2012_association = require_record(
        associations, "Leeds_DFO_Lokoja",
        "source_event_association.csv",
    )

    # Validate the key facts against the existing event register.
    if event_2018.get("observation_date") != "2018-09-20":
        raise ValueError(
            "The 2018 observation date differs from the documented value. "
            "Review event_register.csv before proceeding."
        )
    if event_2018.get("observation_time_utc") != "05:25":
        raise ValueError(
            "The 2018 observation time differs from the documented value. "
            "Review event_register.csv before proceeding."
        )
    if event_2018.get("observed_feature_count") != "1509":
        raise ValueError(
            "The 2018 observed feature count differs from 1,509. "
            "Review event_register.csv before proceeding."
        )

    # The 2012 event is present in the source registers but not yet in
    # event_register.csv. The broad period below is the documented
    # imagery period, NOT an asserted event-onset or event-duration range.
    uncertainty_by_source_field = {
        (row.get("source_name", ""), row.get("temporal_field", "")): row
        for row in uncertainty_rows
    }
    dfo_uncertainty = uncertainty_by_source_field.get(
        ("Leeds_DFO_Lokoja", "Individual observation dates")
    )

    event_2018_time = utc_timestamp(
        event_2018["observation_date"],
        event_2018["observation_time_utc"],
    )
    issue_time_2018 = candidate_issue_time(event_2018_time)

    rows: list[dict[str, Any]] = [
        {
            "event_id": "LOKOJA_FLOOD_2018",
            "event_name": "Lokoja 2018 EMSR314 riverine flood",
            "location": "Lokoja, Kogi State, Nigeria",
            "event_type": event_2018.get("event_type", "Riverine flood"),
            "evidence_class": flood_2018_class.get("classification", ""),
            "event_onset_start_utc": "",
            "event_onset_end_utc": "",
            "event_onset_precision": "unknown",
            "event_duration": "unknown",
            "source_observation_period_start_utc": event_2018_time,
            "source_observation_period_end_utc": event_2018_time,
            "source_observation_precision": "exact_image_acquisition_timestamp",
            "image_acquisition_time_utc": event_2018_time,
            "image_sensor": event_2018.get("post_event_sensor", "COSMO-SkyMed"),
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": event_2018.get("observed_feature_count", ""),
            "extraction_method": event_2018.get("extraction_method", ""),
            "source_evidence_path": flood_2018_meta.get("download_location", ""),
            "source_metadata_record": "EMSR314_observed_event_a",
            "event_association_status": flood_2018_association.get(
                "verification_status", ""
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "moderate",
            "event_onset_timing_confidence": "low",
            "72h_target_suitability": "single_valid_time_positive_candidates_only",
            "temporal_limitations": (
                "Image acquisition is dated 2018-09-20 05:25 UTC; "
                "the flood onset and end are unknown. Map production and "
                "source publication dates are not recorded."
            ),
            "spatial_limitations": (
                "1,509 semi-automatically extracted flood polygons. "
                "A validated cell-level observed-not-flooded coverage mask "
                "has not yet been established."
            ),
            "candidate_prediction_time_for_72h_snapshot_utc": issue_time_2018,
            "candidate_target_valid_time_utc": event_2018_time,
            "catalogue_notes": (
                "A possible single-time target snapshot. Positive cells may "
                "be mapped from the observed flood polygons after spatial "
                "rules are approved; absence from the polygons is not a "
                "confirmed negative label."
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2012_VALIDATION",
            "event_name": "Lokoja 2012 DFO historical flood evidence",
            "location": "Lokoja, Kogi State, Nigeria",
            "event_type": "Historical riverine flood evidence",
            "evidence_class": dfo_2012_class.get("classification", ""),
            "event_onset_start_utc": "",
            "event_onset_end_utc": "",
            "event_onset_precision": "unknown",
            "event_duration": "unknown",
            "source_observation_period_start_utc": "2012-09-15",
            "source_observation_period_end_utc": "2012-10-29",
            "source_observation_precision": "broad_imagery_date_range_no_pixel_dates",
            "image_acquisition_time_utc": "unknown",
            "image_sensor": "DFO-derived historical flood mapping",
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": "not_applicable_raster",
            "extraction_method": "DFO-derived observed-flood raster",
            "source_evidence_path": dfo_2012_meta.get("download_location", ""),
            "source_metadata_record": "Leeds_DFO_Lokoja",
            "event_association_status": dfo_2012_association.get(
                "verification_status", ""
            ),
            "event_existence_confidence": "moderate",
            "mapped_extent_confidence": "moderate_for_positive_pixels_only",
            "event_onset_timing_confidence": "low",
            "72h_target_suitability": "not_suitable_for_exact_72h_labels",
            "temporal_limitations": (
                "The documented imagery period is 2012-09-15 to 2012-10-29. "
                "Individual pixel observation dates are unavailable; this "
                "period must not be treated as the event onset or duration."
            ),
            "spatial_limitations": (
                "The raster is approximately 90 m. Value 1 indicates wet; "
                "value 0 may mean dry or unobserved/no-data, so zero cannot "
                "currently support a confirmed negative label."
            ),
            "candidate_prediction_time_for_72h_snapshot_utc": "",
            "candidate_target_valid_time_utc": "",
            "catalogue_notes": (
                "Retain as historical flood evidence and contextual "
                "validation. It cannot currently assign labels at an exact "
                "prediction_time + 72 hours."
            ),
        },
    ]

    audit = {
        "target_name": TARGET_NAME,
        "forecast_horizon_hours": FORECAST_HORIZON_HOURS,
        "target_definition": (
            "Flood presence at one forecast-valid instant exactly 72 hours "
            "after prediction issue time. Existing inundation counts as "
            "flood presence; the target is not limited to new flood onset "
            "and does not mean any flooding at any time during the interval."
        ),
        "inputs_reviewed": [
            str(EVENT_REGISTER),
            str(EVIDENCE_CLASSIFICATION),
            str(TEMPORAL_UNCERTAINTY),
            str(SOURCE_EVENT_ASSOCIATION),
            str(SOURCE_METADATA),
        ],
        "2018_assessment": {
            "event_observation_time_utc": event_2018_time,
            "candidate_prediction_time_utc": issue_time_2018,
            "candidate_target_valid_time_utc": event_2018_time,
            "finding": (
                "Can support a candidate single-time positive spatial "
                "snapshot from the mapped flood polygons. It does not yet "
                "support confirmed negative labels because a validated "
                "assessed-not-flooded mask has not been established."
            ),
            "additional_constraints": [
                "Flood onset and end are unknown.",
                "Dynamic predictor values must be shown to have been available "
                "by 2018-09-17 05:25 UTC.",
                "The Sentinel-1 sample acquisition date is unresolved.",
                "Historical GloFAS discharge does not by itself prove that "
                "forecast values were available at the candidate issue time.",
                "Map production and source publication dates are unknown.",
            ],
        },
        "2012_assessment": {
            "documented_imagery_period": [
                "2012-09-15",
                "2012-10-29",
            ],
            "finding": (
                "Not suitable for exact-time 72-hour target labels because "
                "individual observation dates are unavailable."
            ),
            "additional_constraints": [
                "The broad imagery period is not an event onset/end interval.",
                "Raster zero values cannot distinguish dry from unobserved/no-data.",
            ],
        },
        "overall_conclusion": (
            "The current 2012 and 2018 evidence does not yet provide a "
            "complete supervised dataset for flood_presence_at_72h. The "
            "2018 source may provide one timestamped positive-only snapshot; "
            "the 2012 source is currently contextual-only for this target."
        ),
        "additional_evidence_needed": [
            "Dated flood observations or mapped extents at known acquisition "
            "times across multiple independent events.",
            "A valid-observation or assessed-area mask for each observation, "
            "so confirmed non-flooded cells can be distinguished from "
            "unobserved cells.",
            "Source acquisition, map production and publication timestamps "
            "where available.",
            "Time-valid predictor data with evidence that each product was "
            "available by the historical prediction issue time.",
            "Additional independent flood events to support chronological "
            "evaluation.",
        ],
        "provisional_spatial_label_rules": {
            "positive": (
                f"At least {POSITIVE_CELL_OVERLAP_THRESHOLD:.0%} of a 100 m "
                "cell overlaps a dated observed flood polygon at the target "
                "valid time."
            ),
            "negative": (
                f"No mapped flood overlap AND at least "
                f"{NEGATIVE_ASSESSED_COVERAGE_THRESHOLD:.0%} of the cell is "
                "inside a valid observation/assessment mask at the target "
                "valid time."
            ),
            "unknown": (
                "Insufficient temporal support, no valid observation mask, "
                "invalid/no-data pixels, or spatial overlap below the "
                "positive threshold without adequate assessed-not-flooded "
                "coverage."
            ),
            "status": "provisional; review before label generation",
        },
        "label_generation_performed": False,
    }

    return rows, audit


def write_target_specification(audit: dict[str, Any]) -> None:
    issue_time = audit["2018_assessment"]["candidate_prediction_time_utc"]
    valid_time = audit["2018_assessment"]["candidate_target_valid_time_utc"]

    content = f"""# Target Variable Specification

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Status:** Draft — Phase 3, Task 2

## 1. Primary prediction target

**Target field:** {TARGET_NAME}

The model predicts whether a 100 m grid cell is inundated at one forecast-valid instant exactly **72 hours after the prediction issue time**.

This is a point-in-time forecast. It does not mean any flood occurrence at any moment during the next 72 hours.

- prediction_time: when the API/model issues the forecast.
- forecast_valid_time: prediction_time + 72 hours.
- feature_cutoff_time: latest time allowed for predictor information; no later than prediction_time.
- target: flood presence at forecast_valid_time.

Existing inundation counts as flood presence. The target is not restricted to new flood onset.

## 2. Three-state label logic

| Label | Meaning | Rule |
|---|---|---|
| 1 | Flooded | Reliable observation shows inundation in the cell at the forecast-valid time. |
| 0 | Assessed-not-flooded | Reliable observation covers the cell at the forecast-valid time and confirms no inundation. |
| unknown | Not established | Observation is absent, temporally unsuitable, invalid, or does not establish the cell's condition. |

Unknown must never be converted to zero.

## 3. Proposed cell-to-flood mapping rules

The working grid is 100 m × 100 m in EPSG:32632.

The following thresholds are **provisional** and must be reviewed before labels are generated:

- Positive candidate: at least {POSITIVE_CELL_OVERLAP_THRESHOLD:.0%} of the cell area overlaps a dated observed flood polygon at the forecast-valid time.
- Negative candidate: no flood overlap AND at least {NEGATIVE_ASSESSED_COVERAGE_THRESHOLD:.0%} of the cell area lies within a valid observation/assessment mask at that same time.
- Unknown: all other cases, including cells outside the assessed area, cells with invalid/no-data observations, or cells whose source timing cannot support the forecast-valid time.

Boundary cells will retain their exact percentage of overlap with the modelling AOI and with the observation mask. They will not be silently treated as fully covered.

The thresholds should be tested for sensitivity (for example 5%, 10% and 25% positive overlap) before final label generation.

## 4. Confidence and provenance

Every future cell label must retain:

- event_id
- cell_id
- prediction_time
- forecast_valid_time
- target_label
- target_confidence
- target_source_id
- source_observation_time
- cell_flood_overlap_fraction
- cell_assessed_coverage_fraction
- label_method and method version

Confidence criteria:

- **High:** direct, time-specific observation; documented valid-data/assessment coverage; clear source provenance; label rule fully satisfied.
- **Moderate:** direct, time-specific observed flood evidence, but with material mapping, classification or coverage limitations.
- **Low:** broad-period, indirect, poorly dated or otherwise weak evidence. Low-confidence evidence is contextual unless a task-specific rule justifies its use.
- **Unknown:** evidence cannot establish the cell's condition at the forecast-valid time.

Keep confidence in event existence separate from confidence in event timing and mapped extent.

## 5. Current event evidence and 72-hour suitability

### LOKOJA_FLOOD_2018

- Source: Copernicus EMSR314, AOI 02, Delineation v1.
- Observed flood layer: 1,509 polygons.
- Post-event COSMO-SkyMed acquisition: 20 September 2018, 05:25 UTC.
- Candidate prediction issue time for a 72-hour target at that acquisition: **{issue_time}**.
- Candidate forecast-valid time: **{valid_time}**.
- Flood onset and end dates: unknown.
- Map production and source publication dates: not recorded.
- Extraction method: semi-automatic.

**Assessment:** this source may support one timestamped set of positive cell candidates, subject to the overlap rule and verification of observation coverage. Absence from the flood polygons is not a confirmed negative. The source alone does not provide a complete supervised snapshot.

### LOKOJA_FLOOD_2012_VALIDATION

- Source: Leeds/DFO Lokoja observed-flood raster.
- Documented imagery period: 15 September–29 October 2012.
- Individual pixel observation dates: unavailable.
- Approximate raster resolution: 90 m.
- Value 1 indicates wet; value 0 may mean dry or unobserved/no-data.

**Assessment:** this source is useful historical flood evidence, but it cannot currently assign labels at a precise forecast-valid time. Its zero values cannot be used as confirmed negatives.

## 6. Current feasibility decision

The current evidence does **not** yet provide a complete training dataset for {TARGET_NAME}.

- 2018: candidate single-time positive snapshot only; confirmed negative coverage is not yet established.
- 2012: contextual historical evidence; not suitable for exact-time 72-hour labels with current temporal metadata.
- No cell-level training labels are generated by this specification.

Additional dated flood observations and valid-observation masks are required. Predictor products must also be shown to have been available by each historical prediction issue time.

## 7. Leakage safeguards

1. Predictors must be available no later than prediction_time.
2. The target observation is used only to construct the label, never as a predictor for the earlier issue time.
3. A historical reanalysis or retrospective discharge value is not assumed to have been operationally available.
4. A rainfall accumulation must end no later than the feature cutoff.
5. Unknown or unobserved cells are not negative examples.
6. Map-production and publication times must not be substituted for acquisition time.
7. Every label must retain its evidence source and observation timestamp.

## 8. Source registers used

- data/processed/flood_evidence/event_register.csv
- data/processed/flood_evidence/evidence_classification.csv
- data/processed/flood_evidence/temporal_uncertainty_register.csv
- data/processed/flood_evidence/source_event_association.csv
- data/processed/flood_evidence/source_metadata_register.csv

The consolidated event record is written to:
data/processed/ml/historical_flood_event_catalogue.csv

The automated feasibility summary is written to:
data/processed/ml/target_feasibility_audit.json
"""
    SPEC_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    SPEC_OUTPUT.write_text(content, encoding="utf-8")


def main() -> None:
    catalogue, audit = build_catalogue()
    write_csv(CATALOGUE_OUTPUT, catalogue)

    AUDIT_OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_OUTPUT.write_text(
        json.dumps(audit, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    write_target_specification(audit)

    print("Task 2 event catalogue and target specification created.")
    print(f"Catalogue: {CATALOGUE_OUTPUT}")
    print(f"Target specification: {SPEC_OUTPUT}")
    print(f"Feasibility audit: {AUDIT_OUTPUT}")
    print("")
    print("Event records:")
    for row in catalogue:
        print(
            f"- {row['event_id']}: "
            f"onset={row['event_onset_precision']}; "
            f"observation={row['source_observation_precision']}; "
            f"72h suitability={row['72h_target_suitability']}"
        )
    print("")
    print("Overall feasibility:")
    print(audit["overall_conclusion"])
    print("")
    print("No cell-level labels were generated.")


if __name__ == "__main__":
    main()
