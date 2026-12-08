# NigeriaFloodWatch — Forecast Feature Schema

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Status:** Frozen — Phase 3, Task 7 schema v1.0  
**Schema version:** 1.0

## 1. Purpose

This document defines the common record structure for the Phase 3 forecast-ready feature dataset. It aligns the spatial sample, prediction timestamps, target field and predictor provenance.

Phase 3 is the feature-engineering phase. This schema does not define model fitting, train/validation/test splits, class balancing or model evaluation. Those activities belong to the later Model Development and Evaluation phase.

## 2. Sample unit

One sample represents:

> One 100 m × 100 m grid cell at one prediction issue time, with predictor values restricted to information available by the feature cutoff, and a target describing flood presence at the exact forecast-valid instant 72 hours after prediction issue time.

The sample's spatial identity must use the existing grid ID. Do not regenerate grid IDs as part of sample construction.

- Working grid: `data/processed/ml/candidate_grids/grid_100m.gpkg`
- CRS: EPSG:32632
- Stable cell ID pattern: the existing `g100_r{row}_c{col}` IDs in the grid.
- Reporting aggregation to wards is outside this table's spatial record definition and requires validated ward boundaries.

## 3. Required sample fields

| Field | Type | Required | Definition / rule |
|---|---|---:|---|
| `sample_id` | string | Yes | Deterministic unique ID derived from `cell_id` and canonical UTC `prediction_time`. |
| `cell_id` | string | Yes | Existing stable ID from the 100 m grid. |
| `event_id` | string / null | Conditional | Event association when supported by the evidence; otherwise null. |
| `prediction_time` | timezone-aware datetime | Yes | Forecast issue time, stored in UTC. |
| `feature_cutoff_time` | timezone-aware datetime | Yes | Latest time permitted for predictor information; must be no later than `prediction_time`. |
| `forecast_valid_time` | timezone-aware datetime | Yes | Exactly `prediction_time + 72 hours`. |
| `flood_presence_at_72h` | nullable integer / category | Yes | `1`, `0` or `unknown`, according to the target specification. |
| `target_confidence` | category / null | Conditional | Confidence in the label evidence; null when target is unknown. |
| `target_source_id` | string / null | Conditional | Source evidence supporting the target label. |
| `target_observation_time` | timezone-aware datetime / null | Conditional | Actual observation/acquisition time supporting the target. |
| `target_review_status` | category | Yes | For example: `provisional`, `reviewed`, `unknown`. |
| `target_overlap_fraction` | float / null | Conditional | Fraction of cell area intersecting observed flood polygons, where applicable. |
| `assessed_coverage_fraction` | float / null | Conditional | Fraction of cell area covered by valid assessment evidence, where available. |
| `label_method_version` | string / null | Conditional | Version of the cell-to-label method. |
| `schema_version` | string | Yes | Version of this record schema; initially `1.0`. |
| `geometry` | polygon | GeoPackage only | Geometry of the existing grid cell in EPSG:32632. |

### 3.1 Time rules

All timestamps must be timezone-aware and normalised to UTC (ISO 8601, with an explicit `Z` or `+00:00` offset).

Enforce these invariants for every sample:

1. `feature_cutoff_time <= prediction_time`.
2. `forecast_valid_time = prediction_time + 72 hours`.
3. `target_observation_time` records the actual observation time; it must not be substituted with an event-onset, map-production or publication date.
4. A forecast predictor may have a future `valid_time`, but its forecast reference/issue time and `available_at` must be no later than the feature cutoff.
5. Unknown source or availability timestamps remain unknown. Do not infer availability from a valid date alone.

For the initial operational design, `feature_cutoff_time` will normally equal `prediction_time`. Keeping both fields allows stricter cutoffs to be represented where a source or processing workflow requires them.

### 3.2 Stable sample identity

Create `sample_id` deterministically from the existing `cell_id` and the canonical UTC `prediction_time`. The same cell and issue time must always produce the same sample ID. Do not include mutable feature values or target labels in the ID.

Duplicate `sample_id` values and duplicate `cell_id` × `prediction_time` combinations are not permitted.

## 4. Target semantics

The controlling target definition is in [TARGET_VARIABLE_SPECIFICATION.md](TARGET_VARIABLE_SPECIFICATION.md).

Target field: `flood_presence_at_72h`.

- `1`: reliable evidence confirms inundation at the exact `forecast_valid_time`.
- `0`: reliable assessment covers the cell at that time and confirms no inundation.
- `unknown`: evidence is absent, ambiguous, insufficiently timed, outside valid assessment coverage or otherwise unable to establish the cell's state.

Unknown is not a negative class. Do not convert cells outside mapped flood polygons into zero unless a valid assessed-not-flooded mask supports that conclusion.

The target describes flood presence at one instant. It does not mean any flooding at any time during the 72-hour period, and it does not mean new flood onset. Existing inundation at the forecast-valid time counts as flood presence.

The September 2018 hypothetical issue time is an illustrative reconstruction only. It must never be represented as an actual forecast issue.

## 5. Feature columns

The forecast feature table uses a wide format: one row per `sample_id`, with approved feature values as columns.

Feature columns are grouped by meaning:

### 5.1 Static features

Examples include elevation, slope, aspect and other approved terrain or persistent contextual features.

For each static feature, document:

- source name, source asset/file and source version where known;
- native spatial resolution and units;
- derivation method and processing version;
- aggregation/resampling method used for the 100 m cell;
- spatial coverage and missing-value rule;
- source availability evidence where historical as-issued replay is intended.

Static does not automatically mean historically available. A static layer with an unknown source vintage may remain a candidate but is not eligible for a strict historical replay until its availability is established.

### 5.2 Observed dynamic features

Examples include rainfall observations/accumulations and dated satellite-derived surface observations.

For every feature, document:

- observation start and end times, or acquisition time;
- source publication/availability time when known;
- the time the feature became usable by the forecasting pipeline (`available_at`), where established;
- temporal aggregation/window and units;
- source spatial identifier and native resolution;
- processing method and version.

Observed accumulation windows must end no later than `feature_cutoff_time`. A product that represents a past period but was only published after the cutoff is not an as-issued predictor for that cutoff.

### 5.3 Forecast dynamic features

Examples include validated rainfall forecast fields and operational GloFAS discharge forecasts, if and when the relevant forecast run is available and passes the project eligibility checks.

Retain these fields where applicable:

- `reference_time` — forecast initialisation/reference time;
- `available_at` — time the forecast product was actually available to the forecasting pipeline;
- `valid_time` — time represented by the forecast value;
- `lead_hours` — elapsed time between reference time and valid time;
- `ensemble_member` — member identifier, or a documented ensemble summary;
- source dataset, system version, source file/asset ID and source grid/cell ID.

For a forecast feature to be eligible at a sample's cutoff:

- `reference_time <= feature_cutoff_time`;
- `available_at <= feature_cutoff_time`;
- the forecast's `valid_time` and lead must match the feature definition;
- its temporal convention, units, grid and product version must be documented.

A reforecast generated after the original historical issue time is retrospective evidence, not an as-issued operational predictor for that historical issue.

## 6. Feature-value lineage

Maintain a companion lineage table with one row per sample-feature-source relationship. This table explains where each value in the wide feature table came from.

Recommended fields:

| Field | Definition |
|---|---|
| `sample_id` | Link to the sample record |
| `feature_name` | Feature column name |
| `source_id` | Stable source identifier |
| `source_name` | Human-readable source name |
| `source_version` | Product/version, when known |
| `source_file_or_asset` | File, asset or catalogue item used |
| `source_spatial_id` | Native source pixel, cell, basin or grid identifier |
| `observation_start` / `observation_end` | Observation or accumulation interval, where applicable |
| `reference_time` | Forecast reference time, where applicable |
| `valid_time` | Forecast valid time, where applicable |
| `lead_hours` | Forecast lead, where applicable |
| `ensemble_member` | Ensemble member or summary identifier, where applicable |
| `source_available_at` | Earliest evidenced source publication/availability time, where known |
| `ingested_at` | Time acquired by the project pipeline, where known |
| `available_at` | Time the value was actually usable by the forecasting pipeline, where established |
| `processing_version` | Script/configuration/version used to derive the feature |
| `eligibility_status` | `eligible`, `conditional`, `retrospective_only` or `excluded` |
| `exclusion_reason` | Reason a value is not eligible, where applicable |
| `missing_reason` | Reason a value is missing, where known |

Do not substitute the time a file was inspected or downloaded recently for its historical publication/availability time. If historical availability cannot be established, preserve it as unknown and classify the feature accordingly.

## 7. Missing values and unknowns

- Numeric feature values that are unavailable remain null/NaN in the feature table.
- Retain a missingness reason in the lineage or quality audit when known.
- Do not fill missing daily rainfall or discharge values with a blanket mean.
- Do not treat missing target observations as negative labels.
- Do not create artificial target labels to balance the dataset.
- Any later imputation decision must be feature-specific, documented, leakage-safe and fitted within the training data only during the later modelling phase. It is not part of this Phase 3 schema freeze.

## 8. Expected Phase 3 outputs

The schema supports these planned outputs:

- `data/processed/ml/forecast_feature_table.gpkg` — geospatial feature table with cell geometry.
- `data/processed/ml/forecast_feature_table.csv` — tabular export.
- `data/processed/ml/feature_value_lineage.csv` — feature-level source and time lineage.
- `data/processed/ml/feature_availability_audit.csv` — eligibility and cutoff checks.
- `data/processed/ml/feature_quality_report.json` — structural, spatial, temporal and missingness checks.
- `data/processed/ml/sample_label_audit.csv` — label-state and evidence coverage audit.

These files are planned outputs, not claims that they have already been generated.

## 9. Required validation checks

A build must fail or clearly mark the affected record when any of the following occurs:

1. Missing or invalid `sample_id` or `cell_id`.
2. Duplicate `sample_id` or duplicate `cell_id` × `prediction_time`.
3. Missing timezone information or non-UTC timestamps after normalisation.
4. `feature_cutoff_time > prediction_time`.
5. `forecast_valid_time` is not exactly 72 hours after `prediction_time`.
6. A dynamic predictor has `available_at > feature_cutoff_time`.
7. A forecast predictor has `reference_time > feature_cutoff_time`.
8. A forecast value is joined to an incompatible valid time, lead, unit, source grid or ensemble definition.
9. A target source or post-event observation is included among predictors.
10. An unknown target has been converted to zero.
11. A missing predictor value has been silently replaced.
12. A feature's source, units, spatial mapping or processing method is untraceable.

## 10. Phase boundary

Phase 3 creates and validates the forecast-ready feature dataset. It does not:

- fit or compare predictive models;
- create train/validation/test split assignments;
- balance classes or synthesise target examples;
- claim that the existing 2018 positive-candidate snapshot is a fit-ready supervised dataset;
- claim operational forecast capability from retrospective reanalysis or reforecasts.

Those activities are reserved for the later Model Development and Evaluation phase, once target evidence and operational feature availability support them.
