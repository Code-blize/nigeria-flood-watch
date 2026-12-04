"""
Create the Phase 3 event catalogue and 72-hour target specification.

Run from the repository root:
    python scripts/phase3/02_build_event_catalogue_and_target_spec.py

This script documents evidence and feasibility. It does not create labels.
"""

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import geopandas as gpd

EVIDENCE_DIR = Path("data/processed/flood_evidence")
OUTPUT_DIR = Path("data/processed/ml")
FLOOD_POLYGON_FILE = Path(
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp"
)

INPUT_FILES = {
    "events": EVIDENCE_DIR / "event_register.csv",
    "classification": EVIDENCE_DIR / "evidence_classification.csv",
    "uncertainty": EVIDENCE_DIR / "temporal_uncertainty_register.csv",
    "association": EVIDENCE_DIR / "source_event_association.csv",
    "metadata": EVIDENCE_DIR / "source_metadata_register.csv",
}

CATALOGUE_FILE = OUTPUT_DIR / "task2_target_event_feasibility_catalogue.csv"
AUDIT_FILE = OUTPUT_DIR / "target_feasibility_audit.json"
SPEC_FILE = Path("docs/TARGET_VARIABLE_SPECIFICATION.md")

TARGET_NAME = "flood_presence_at_72h"
HORIZON_HOURS = 72

# Provisional only. These thresholds are documented but not applied here.
POSITIVE_OVERLAP_THRESHOLD = 0.10
NEGATIVE_ASSESSED_COVERAGE_THRESHOLD = 0.90


def read_csv(path):
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def index_rows(rows, key):
    return {row[key]: row for row in rows if row.get(key)}


def require_record(records, key, register_name):
    if key not in records:
        raise ValueError(f"Missing record {key!r} in {register_name}")
    return records[key]


def parse_utc(date_text, time_text):
    return datetime.strptime(
        f"{date_text} {time_text}", "%Y-%m-%d %H:%M"
    ).replace(tzinfo=timezone.utc)


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def verify_2018_polygon_source_link(expected_count):
    """Verify that every 2018 mapped flood polygon references source ID 2."""
    if not FLOOD_POLYGON_FILE.exists():
        raise FileNotFoundError(
            f"2018 observed flood polygon layer not found: {FLOOD_POLYGON_FILE}"
        )

    polygons = gpd.read_file(FLOOD_POLYGON_FILE)
    if len(polygons) != expected_count:
        raise ValueError(
            f"Expected {expected_count} flood polygons, found {len(polygons)}."
        )
    if "dmg_src_id" not in polygons.columns:
        raise ValueError("The flood polygon layer has no 'dmg_src_id' field.")
    if polygons["dmg_src_id"].isna().any():
        raise ValueError("Some flood polygons have a missing dmg_src_id.")

    source_ids = polygons["dmg_src_id"].astype(str).str.strip()
    counts = {
        str(key): int(value)
        for key, value in source_ids.value_counts().sort_index().items()
    }
    if counts != {"2": expected_count}:
        raise ValueError(
            "Expected every flood polygon to reference source ID 2; "
            f"found {counts}."
        )

    return {
        "feature_count": len(polygons),
        "source_id_field": "dmg_src_id",
        "source_id_counts": counts,
        "source_id": "2",
        "source_name": "COSMO-SkyMed",
        "status": (
            f"Verified: all {expected_count} flood polygons reference "
            "source ID 2, mapped to COSMO-SkyMed in the EMSR314 source table."
        ),
    }


def build_event_catalogue():
    events = index_rows(read_csv(INPUT_FILES["events"]), "event_id")
    classifications = index_rows(
        read_csv(INPUT_FILES["classification"]), "source_name"
    )
    associations = index_rows(
        read_csv(INPUT_FILES["association"]), "source_name"
    )
    metadata = index_rows(
        read_csv(INPUT_FILES["metadata"]), "source_name"
    )

    uncertainty_rows = read_csv(INPUT_FILES["uncertainty"])
    uncertainty = {
        (row["source_name"], row["temporal_field"]): row
        for row in uncertainty_rows
    }

    # Required 2018 event and source records.
    event_2018 = require_record(
        events, "LOKOJA_FLOOD_2018", "event_register.csv"
    )
    class_2018 = require_record(
        classifications, "EMSR314_observed_event_a",
        "evidence_classification.csv"
    )
    assoc_2018 = require_record(
        associations, "EMSR314_observed_event_a",
        "source_event_association.csv"
    )
    meta_2018 = require_record(
        metadata, "EMSR314_observed_event_a",
        "source_metadata_register.csv"
    )

    # Required 2012 source records. This event is missing from the
    # original event_register.csv, so it is added to the catalogue here.
    class_2012 = require_record(
        classifications, "Leeds_DFO_Lokoja",
        "evidence_classification.csv"
    )
    assoc_2012 = require_record(
        associations, "Leeds_DFO_Lokoja",
        "source_event_association.csv"
    )
    meta_2012 = require_record(
        metadata, "Leeds_DFO_Lokoja",
        "source_metadata_register.csv"
    )

    onset_uncertainty = require_record(
        uncertainty,
        ("2018 flood event", "Flood onset date"),
        "temporal_uncertainty_register.csv"
    )
    end_uncertainty = require_record(
        uncertainty,
        ("2018 flood event", "Flood end date"),
        "temporal_uncertainty_register.csv"
    )
    dfo_uncertainty = require_record(
        uncertainty,
        ("Leeds_DFO_Lokoja", "Individual observation dates"),
        "temporal_uncertainty_register.csv"
    )

    # Guard against accidental changes to the previously verified facts.
    if event_2018["observation_date"] != "2018-09-20":
        raise ValueError("Unexpected 2018 observation date in event_register.csv.")
    if event_2018["observation_time_utc"] != "05:25":
        raise ValueError("Unexpected 2018 observation time in event_register.csv.")
    if event_2018["observed_feature_count"] != "1509":
        raise ValueError("Expected 1,509 mapped features for the 2018 event.")

    polygon_source_link = verify_2018_polygon_source_link(
        int(event_2018["observed_feature_count"])
    )

    observed_time = parse_utc(
        event_2018["observation_date"],
        event_2018["observation_time_utc"]
    )
    # Back-calculated only to illustrate a 72-hour forecast pair.
    # It is not evidence that an operational forecast was issued then.
    hypothetical_issue_time = observed_time - timedelta(hours=HORIZON_HOURS)

    catalogue = [
        {
            "event_id": "LOKOJA_FLOOD_2018",
            "event_name": "Lokoja 2018 EMSR314 riverine flood",
            "location": "Lokoja, Kogi State, Nigeria",
            "evidence_type": class_2018["classification"],
            "event_onset_start_utc": "unknown",
            "event_onset_end_utc": "unknown",
            "event_duration": "unknown",
            "observation_period_start_utc": observed_time.isoformat(),
            "observation_period_end_utc": observed_time.isoformat(),
            "observation_period_precision": "exact image acquisition timestamp",
            "image_acquisition_time_utc": observed_time.isoformat(),
            "image_sensor": event_2018["post_event_sensor"],
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": "1509",
            "flood_polygon_source_id": polygon_source_link["source_id"],
            "flood_polygon_source_name": polygon_source_link["source_name"],
            "flood_polygon_source_link_status": polygon_source_link["status"],
            "extraction_method": event_2018["extraction_method"],
            "source_file": meta_2018["download_location"],
            "source_metadata_record": "EMSR314_observed_event_a",
            "source_association_status": assoc_2018["verification_status"],
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "moderate",
            "event_timing_confidence": "low",
            "target_72h_suitability": "candidate single-time positive snapshot only",
            "hypothetical_prediction_time_utc": hypothetical_issue_time.isoformat(),
            "target_valid_time_utc": observed_time.isoformat(),
            "temporal_limitations": (
                onset_uncertainty["evidence_or_limitation"] + "; "
                + end_uncertainty["evidence_or_limitation"]
                + ". Map production and publication dates are not recorded."
            ),
            "spatial_limitations": (
                "Flood polygons show mapped inundation, but an independent "
                "assessed-not-flooded mask has not been verified."
            ),
            "permitted_use": (
                "Potential positive target candidates at this one mapped "
                "observation time, after spatial validation."
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2012_VALIDATION",
            "event_name": "Lokoja 2012 DFO historical flood evidence",
            "location": "Lokoja, Kogi State, Nigeria",
            "evidence_type": class_2012["classification"],
            "event_onset_start_utc": "unknown",
            "event_onset_end_utc": "unknown",
            "event_duration": "unknown",
            "observation_period_start_utc": "2012-09-15",
            "observation_period_end_utc": "2012-10-29",
            "observation_period_precision": "broad imagery period; no pixel dates",
            "image_acquisition_time_utc": "unknown",
            "image_sensor": "DFO-derived historical flood mapping",
            "map_production_date": "unknown",
            "source_publication_date": "unknown",
            "mapped_feature_count": "not applicable; raster",
            "flood_polygon_source_id": "not applicable",
            "flood_polygon_source_name": "not applicable",
            "flood_polygon_source_link_status": "not applicable",
            "extraction_method": "DFO-derived observed-flood raster",
            "source_file": meta_2012["download_location"],
            "source_metadata_record": "Leeds_DFO_Lokoja",
            "source_association_status": assoc_2012["verification_status"],
            "event_existence_confidence": "moderate",
            "mapped_extent_confidence": "moderate for positive pixels only",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not suitable for exact 72-hour labels",
            "hypothetical_prediction_time_utc": "unknown",
            "target_valid_time_utc": "unknown",
            "temporal_limitations": dfo_uncertainty["evidence_or_limitation"],
            "spatial_limitations": (
                "Raster value 1 indicates wet. Value 0 may mean dry or "
                "unobserved/no-data, so it cannot currently confirm negatives."
            ),
            "permitted_use": (
                "Historical flood context; not an exact-time 72-hour target "
                "with current temporal and validity-mask information."
            ),
        },
    ]

    audit = {
        "target_name": TARGET_NAME,
        "forecast_horizon_hours": HORIZON_HOURS,
        "target_definition": (
            "Flood presence in a grid cell at one forecast-valid instant "
            "exactly 72 hours after prediction issue time. Existing flooding "
            "counts. This is not new flood onset and not any-time flooding "
            "during the 72-hour interval."
        ),
        "2018": {
            "observation_time_utc": observed_time.isoformat(),
            "polygon_source_link": polygon_source_link,
            "hypothetical_issue_time_utc": hypothetical_issue_time.isoformat(),
            "interpretation": (
                "All 1,509 mapped flood polygons reference `dmg_src_id = 2`, "
                "which the EMSR314 source table identifies as COSMO-SkyMed. The image acquisition time anchors one candidate target snapshot, but does not establish flood onset or duration."
            ),
            "label_feasibility": (
                "Potential positives only. Confirmed negatives require a valid "
                "assessed-area mask at the same observation time."
            ),
            "warning": (
                "The issue time is back-calculated and hypothetical. Predictor "
                "data must be proven available by that time. The polygon-to-image source link is verified for all 1,509 polygons."
            ),
        },
        "2012": {
            "observation_period_start": "2012-09-15",
            "observation_period_end": "2012-10-29",
            "interpretation": (
                "This is a broad imagery period, not event onset/end or "
                "individual pixel acquisition dates."
            ),
            "label_feasibility": (
                "Cannot support an exact forecast-valid-time label with "
                "the current temporal metadata."
            ),
            "negative_label_warning": (
                "Zero values cannot be separated into dry and unobserved/no-data."
            ),
        },
        "label_states": {
            "1": "Observed flooded at the forecast-valid time.",
            "0": "Observed and assessed-not-flooded at the forecast-valid time.",
            "unknown": "No suitable observation, timing or coverage.",
        },
        "provisional_spatial_rules": {
            "positive_overlap_fraction": POSITIVE_OVERLAP_THRESHOLD,
            "negative_assessed_coverage_fraction": NEGATIVE_ASSESSED_COVERAGE_THRESHOLD,
            "negative_also_requires": "No mapped flood overlap.",
            "other_cases": "unknown",
            "status": "provisional; review before label generation",
        },
        "additional_evidence_needed": [
            "Time-stamped flood observations across multiple events.",
            "Valid-observation masks that distinguish dry from unobserved areas.",
            "Acquisition, map-production and publication dates where available.",
            "Predictor data proven available at each historical issue time.",
            "Additional independent events for chronological validation.",
        ],
        "training_labels_generated": False,
        "conclusion": (
            "Current evidence does not provide a complete supervised dataset "
            "for flood_presence_at_72h. 2018 may provide one positive-only "
            "snapshot; 2012 is contextual evidence for this target."
        ),
    }

    return catalogue, audit


def write_target_specification(audit):
    issue_time = audit["2018"]["hypothetical_issue_time_utc"]
    valid_time = audit["2018"]["observation_time_utc"]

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

Existing flooding counts as flood presence.

## 2. Label states

| Value | Meaning | Required evidence |
|---|---|---|
| 1 | Flooded | Reliable observation confirms inundation at the forecast-valid time. |
| 0 | Assessed-not-flooded | Reliable observation covers the cell at that time and confirms no inundation. |
| unknown | Not established | No suitable observation, insufficient coverage or uncertain timing. |

Unknown must never be converted to zero.

## 3. Provisional cell-to-label rules

Working grid: 100 m × 100 m, EPSG:32632.

- Positive candidate: at least {POSITIVE_OVERLAP_THRESHOLD:.0%} of the cell overlaps an observed flood polygon.
- Negative candidate: no mapped flood overlap AND at least {NEGATIVE_ASSESSED_COVERAGE_THRESHOLD:.0%} of the cell is covered by a valid observation/assessment mask.
- Unknown: all other cases, including cells outside assessed coverage or with invalid/no-data observations.

These thresholds are provisional. Test 5%, 10% and 25% positive overlap before final label generation. Store exact overlap and assessed-coverage fractions for every cell.

## 4. Confidence and traceability

Every label must retain event ID, cell ID, prediction time, forecast-valid time, label, confidence, source ID, observation time, flood overlap fraction, assessed-coverage fraction and label-method version.

Confidence:
- High: time-specific observation, clear coverage mask and verified provenance.
- Moderate: direct observation with material mapping or coverage limitations.
- Low: broad-period, indirect or poorly dated evidence; contextual use unless separately justified.
- Unknown: evidence cannot establish the cell's state at the target time.

Keep confidence in event existence, mapped extent and event timing separate.

## 5. Current event evidence

### LOKOJA_FLOOD_2018

- Source: Copernicus EMSR314, AOI 02, Delineation v1.
- Observed flood layer: 1,509 polygons.
- COSMO-SkyMed post-event image acquisition: 20 September 2018, 05:25 UTC.
- Hypothetical issue time, back-calculated only: {issue_time}.
- Candidate target-valid time: {valid_time}.
- Flood onset/end: unknown.
- Map production/publication dates: unknown.

The observed flood layer records `dmg_src_id = 2` for all 1,509 polygons. The EMSR314 source table maps `src_id = 2` to the COSMO-SkyMed post-event image acquired at the time above. This verifies the polygon-to-image source link. The image-footprint layer also contains a `Not Analysed - No data` feature for source ID 2; this is not a complete assessed-not-flooded mask. The polygons may provide positive candidates at this single observation time, but confirmed negatives are still unavailable. The back-calculated issue time is not evidence that a forecast was actually issued then.

### LOKOJA_FLOOD_2012_VALIDATION

- Source: Leeds/DFO Lokoja observed-flood raster.
- Documented imagery period: 15 September–29 October 2012.
- Individual pixel observation dates: unavailable.
- Approximate raster resolution: 90 m.
- Value 1 indicates wet; zero may mean dry or unobserved/no-data.

This is useful historical context, but it cannot currently provide labels at an exact forecast-valid time. Zero values cannot be used as confirmed negatives.

## 6. Feasibility decision

The current evidence does not yet provide a complete supervised dataset for {TARGET_NAME}.

- 2018: potential positive-only snapshot; no verified negative coverage.
- 2012: contextual evidence; unsuitable for exact-time 72-hour labels with current metadata.
- No cell-level labels have been generated.

Additional dated observations, valid-observation masks, predictor-availability records and more independent events are required.

## 7. Leakage safeguards

1. Predictors must be available no later than prediction_time.
2. Target imagery/maps are used for labels, never as predictors for an earlier forecast.
3. Historical reanalysis is not assumed to have been operationally available.
4. Rainfall accumulations must end no later than the feature cutoff.
5. Unknown cells are not negative examples.
6. Acquisition, map-production and publication dates remain separate.
7. Every label retains its source and observation time.

## 8. Event catalogue methodology

Event inclusion rules and the independent confidence criteria for event existence, mapped extent, event timing and observation timestamp are documented in [HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md](HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md). Observed events, documentary candidates and modelled scenarios are kept separate. Modelled return-period scenarios must never be treated as observed flood labels.

## 9. Source registers reviewed

- data/processed/flood_evidence/event_register.csv
- data/processed/flood_evidence/evidence_classification.csv
- data/processed/flood_evidence/temporal_uncertainty_register.csv
- data/processed/flood_evidence/source_event_association.csv
- data/processed/flood_evidence/source_metadata_register.csv

Outputs:
- data/processed/ml/task2_target_event_feasibility_catalogue.csv
- data/processed/ml/target_feasibility_audit.json
"""

    SPEC_FILE.parent.mkdir(parents=True, exist_ok=True)
    SPEC_FILE.write_text(document, encoding="utf-8")


def main():
    catalogue, audit = build_event_catalogue()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(CATALOGUE_FILE, catalogue)

    AUDIT_FILE.write_text(
        json.dumps(audit, indent=2),
        encoding="utf-8"
    )
    write_target_specification(audit)

    print("Phase 3 Task 2 files created:")
    print(f"- {CATALOGUE_FILE}")
    print(f"- {SPEC_FILE}")
    print(f"- {AUDIT_FILE}")
    print()

    for event in catalogue:
        print(f"{event['event_id']}: {event['target_72h_suitability']}")

    print()
    print(audit["conclusion"])
    print()
    print("2018 polygon source link: verified for all 1,509 features (dmg_src_id=2 -> COSMO-SkyMed).")
    print("No training labels were generated.")


if __name__ == "__main__":
    main()
