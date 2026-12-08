# NigeriaFloodWatch — Phase 3 Roadmap

## Feature Engineering and Forecast-Ready Dataset Preparation

**Project:** NigeriaFloodWatch  
**Pilot area:** Lokoja, Kogi State, Nigeria  
**Phase objective:** Engineer a defensible, traceable, time-aligned feature dataset that can support the intended operational 72-hour flood forecast.  
**Primary exit condition:** The forecast-time sample schema is frozen; engineered static, observed-dynamic and forecast-dynamic features are traceable; and spatial, temporal, coverage and missingness checks demonstrate which features are eligible for operational forecasting.

---

## 1. Purpose and scope

Phase 3 converts the source data and evidence assembled during the preceding work into a forecast-ready feature dataset. It is not the model-training, model-evaluation or API-deployment phase. The priority is to engineer and validate spatially aligned, time-valid features with traceable provenance. Target evidence remains important for defining the forecast outcome and auditing coverage, but this phase does not claim that the available evidence forms a fit-ready supervised training set.

The phase must keep three things distinct:

1. **Observed flood evidence** — mapped or otherwise documented inundation observations.
2. **Predictor information** — terrain, rainfall, river/discharge information and surface observations that would genuinely have been available at the time a prediction was issued.
3. **Modelled or forecast products** — outputs such as GloFAS forecasts or flood-model scenarios. These must not be treated as observations, and they can only be predictors when their issue time and availability are known.

A dataset must not be created by treating every location outside a mapped flood polygon as dry. Unobserved, unassessed, invalid or no-data areas must remain unknown unless the source establishes that they were assessed and not flooded.

## 2. Recommended modelling design

### 2.1 Prediction unit

**Recommended:** use a fixed grid cell as the model's spatial unit, then aggregate cell-level predictions to ward level for reporting.

This is preferable to training directly on wards because flooding varies within administrative boundaries. Grid cells retain local terrain and inundation patterns; ward aggregation can provide the reporting format required by the eventual API.

**Selected working grid:** use the existing 100 m grid in EPSG:32632 (UTM Zone 32N): `data/processed/ml/candidate_grids/grid_100m.gpkg`. The 250 m alternative remains available for sensitivity/context comparison; do not regenerate either grid as part of Tasks 7–9. The 100 m grid is the modelling unit, not a claim that every source supports 100 m information. The 2012 DFO raster is approximately 90 m; SRTM is approximately 30 m; the local Sentinel-1 sample is 10 m; CHIRPS is approximately 5 km; and the available GloFAS data are much coarser than the local grid. Coarse values repeated across many grid cells do not create independent fine-scale observations.

The existing `docs/MODEL_DESIGN.md` records the 100 m selection, comparison counts, grid origin, cell size, CRS, alignment and grid ID scheme. Preserve that specification when sampling features.

**Reporting unit:** ward-level summaries, once an authoritative and appropriately dated ward-boundary layer has been sourced and validated. The currently inventoried Lokoja LGA polygon is not a substitute for ward boundaries.

### 2.2 What one forecast-time sample should represent

The proposed unit of observation is:

> **One grid cell at one prediction issue time (`cell_id` × `prediction_time`), with predictor values calculated only from information available by the feature cutoff, and a target describing flood presence at the exact forecast-valid instant 72 hours after issue time.**

This is the intended 72-hour forecasting design. The sample schema can be frozen independently of whether the current historical evidence is sufficient for supervised model fitting. The known target-evidence limitations must remain attached to any retrospective sample or coverage audit.

Keep the following timestamps separate:

- `prediction_time`: the time at which the forecast is issued.
- `feature_cutoff_time`: the latest permissible time for predictor information; no later than `prediction_time`.
- `forecast_valid_time`: the exact target instant, equal to `prediction_time + 72 hours`.
- `target_observation_time`: when the flood evidence was actually observed or acquired; this may differ from event onset, map production or publication time.

All timestamps must be timezone-aware and normalised to UTC. The complete sample and feature-lineage contract is defined in [FEATURE_SCHEMA.md](FEATURE_SCHEMA.md).

A post-event image or flood map can be used to establish a target label, but it cannot be included as a predictor for a prediction issued before that image was acquired.

### 2.3 Provisional target definition

The target is `flood_presence_at_72h`: flood presence at one exact instant, 72 hours after prediction issue time.

- `1` — reliable evidence confirms inundation at the exact `forecast_valid_time`.
- `0` — reliable evidence assesses the cell at that instant and confirms no inundation.
- `unknown` — evidence is absent, ambiguous, outside assessed coverage, invalid or cannot establish the cell's state at that instant.

Unknown must never be converted to zero. Retain label confidence, source, observation time and coverage information. Whether the available evidence can support a later supervised modelling dataset is a separate feasibility decision.

Also consider a separate `flooded_at_prediction_time` field if the project later needs to distinguish existing inundation (nowcasting) from new inundation (forecasting). Do not combine an already-flooded cell with a new-onset label without an explicit decision.

**Critical feasibility gate:** the presently documented 2018 EMSR314 evidence is based on a post-event COSMO-SkyMed acquisition on 20 September 2018, while the exact flood onset and end are unknown. The 2012 DFO raster covers a broad 15 September–29 October 2012 period, and per-pixel observation dates are unavailable; its zero values also do not distinguish dry from unobserved/no-data. These products are valuable historical evidence, but they do not automatically provide labels for successive forecast issue times. The target means presence at a single future instant, not any-time flooding across a 72-hour interval. Do not manufacture prediction-time labels from event-wide maps.

---

## 3. Execution roadmap

Work through the nine tasks in order. Each task has a purpose, actions, outputs and a pass condition. Do not advance past a hard data-feasibility issue by filling it with assumptions.

### Task 1 — Define the prediction unit

**Purpose:** determine the geographic object represented by one model record.

**Actions:**

1. Adopt the existing grid cells as the spatial unit for feature sampling and cell-level prediction; aggregate to wards for reporting only after authoritative ward boundaries are validated.
2. Confirm the working CRS. Use EPSG:32632 for grid creation and metric distance calculations unless a documented reason requires otherwise.
3. Generate candidate 100 m and 250 m grids over the validated Lokoja modelling AOI.
4. Compare candidate cell sizes with flood-label resolution, geometry precision, raster resolution, and the amount of valid coverage in each source.
5. Define stable identifiers (`cell_id`) and record grid origin, resolution, CRS, extent and alignment.
6. Identify and source an authoritative ward-boundary dataset for later reporting. Record its date, provenance, CRS and limitations.

**Outputs:**
- `docs/MODEL_DESIGN.md` — prediction-unit decision and rationale.
- Existing candidate grids: `data/processed/ml/candidate_grids/grid_100m.gpkg` and `data/processed/ml/candidate_grids/grid_250m.gpkg`.
- A grid specification or metadata record.

**Pass condition:** one modelling grid is selected with a written resolution rationale; every cell has a reproducible ID; the reporting geography is identified or explicitly recorded as a dependency.

### Task 2 — Define event dates and the target variable

**Purpose:** establish what counts as a flood event and what outcome the model is expected to predict.

**Actions:**

1. Review the existing `event_register.csv`, `evidence_classification.csv`, `temporal_uncertainty_register.csv` and `source_event_association.csv`.
2. Separate event onset, event duration, image acquisition time, map production time and source publication time. Do not use one as a substitute for another.
3. Define event windows with explicit precision: exact timestamp, known date, bounded date range, broad period, or unknown.
4. Apply the frozen target `flood_presence_at_72h`: flood presence at the exact forecast-valid instant, 72 hours after prediction issue time. Do not redefine it as any-time flooding or new flood onset.
5. Establish the three-state label logic: flooded, assessed-not-flooded, and unknown.
6. Define how observed flood polygons and rasters are converted to grid-cell labels, including the overlap/coverage threshold and treatment of boundary cells.
7. Define a confidence field and preserve the supporting source, observation date and spatial coverage for each label.
8. Test whether the available 2012 and 2018 evidence can establish flood presence at the exact forecast-valid instant. If not, retain the affected cells as unknown/contextual and document the evidence gap without changing the target definition.

**Important source constraints already known:**
- `LOKOJA_FLOOD_2018`: EMSR314 AOI 02, Delineation v1; 1,509 observed flood polygons; post-event COSMO-SkyMed acquisition dated 20 September 2018 at 05:25 UTC; exact flood onset/end not established.
- `LOKOJA_FLOOD_2012_VALIDATION`: Leeds/DFO observed-flood raster; broad 15 September–29 October 2012 imagery period; no per-pixel observation dates; zero values cannot presently distinguish confirmed dry from unobserved/no-data.

**Outputs:**
- `docs/TARGET_VARIABLE_SPECIFICATION.md`.
- Updated historical event catalogue, retaining links to source evidence and uncertainty.
- Label-generation rules and confidence criteria.

**Pass condition:** the target has an unambiguous written definition and each label can be traced to evidence. If the available evidence cannot support a 72-hour target, the limitation and required additional data are explicitly recorded before sample construction.

### Task 3 — Build a historical flood-event catalogue with confidence levels

**Purpose:** create a consistent event-level record across different sources and levels of certainty.

**Actions:**

1. Consolidate confirmed Lokoja flood events and candidate events from the existing evidence inventory.
2. For each event, record event ID, event name, location/AOI, start and end dates, date precision, observation dates, source datasets, mapped area, event type, source method, spatial coverage and known limitations.
3. Assign confidence using documented criteria, not intuition. A suggested scheme is:
   - **High:** dated, direct observation or a well-documented authoritative mapped extent with clear coverage and method.
   - **Moderate:** credible source and useful spatial evidence, but with material temporal, coverage or method uncertainty.
   - **Low:** indirect, modelled, poorly dated, incompletely documented or spatially uncertain evidence.
4. Keep confidence in event existence separate from confidence in the exact flood boundary and exact timing.
5. Distinguish observed events from modelled scenarios, forecast products and broad historical summaries.
6. Record which events are suitable for target generation, contextual analysis only, or excluded from supervised labels.
7. Identify additional historical events needed to support chronological testing and independent event-level evaluation.

**Outputs:**
- `data/processed/ml/historical_flood_event_catalogue.csv`.
- Confidence criteria in `docs/TARGET_VARIABLE_SPECIFICATION.md` or a linked methodology note.

**Pass condition:** every event has an evidence-backed confidence rating and an explicit permitted use. Model scenarios are not presented as observed flood labels.

### Task 4 — Create static features

**Purpose:** describe the relatively persistent physical characteristics that influence where flooding can occur.

**Core candidate features:**

| Feature | Description | Candidate source / method | Main checks |
|---|---|---|---|
| `elevation_m` | Ground elevation | SRTM-derived elevation | Source lineage, vertical units/datum, valid coverage, resampling method |
| `slope_deg` | Local terrain gradient | Existing SRTM slope or recomputed DEM derivative | Algorithm, neighbourhood size, edge effects |
| `aspect_deg` | Direction of slope | Existing SRTM aspect or recomputed derivative | Flat-area handling; circular variable treatment |
| `relative_elevation_m` | Cell elevation relative to nearby drainage/floodplain | DEM plus a documented terrain method | Scale/neighbourhood, hydrological conditioning and sensitivity |
| `distance_to_river_m` | Distance to the nearest mapped river channel | Validated river/hydrography network | Source date, network completeness, channel definition |
| `flow_accumulation` / `drainage_proximity` | Terrain-derived indicators of water convergence | DEM hydrological processing | Sink treatment, flow algorithm, drainage validation |

**Actions:**
1. Validate the source DEM and its provenance. The current combined SRTM elevation/slope/aspect file has metadata limitations; preserve that uncertainty until its lineage is confirmed.
2. Decide whether slope and aspect should be recomputed consistently from the same DEM rather than mixing products produced with unknown settings.
3. Obtain and validate a river/waterway network. The currently inventoried OSM sample is a roads sample and does not establish a suitable river network.
4. Derive distance-to-river and terrain features using metric units in the projected CRS.
5. Consider additional terrain metrics only where they have a clear hydrological interpretation and reproducible method.
6. Aggregate or sample continuous static rasters to each candidate grid using a documented method (for example, mean elevation or minimum elevation); test sensitivity where the choice matters.
7. Preserve source resolution and resampling method in the feature dictionary.

**Outputs:**
- Static feature layers under `data/processed/ml/features/static/`.
- `data/processed/ml/feature_dictionary.csv`.
- Reproducible processing scripts/notebooks.

**Pass condition:** each static feature has a definition, unit, source, spatial resolution, method, coverage assessment and missing-data rule. No unsupported river-distance feature is produced without a validated river network.

### Task 5 — Create dynamic features

**Purpose:** represent changing conditions that may precede or accompany flooding.

**A. Rainfall and rainfall anomalies**

Candidate features include rolling rainfall accumulations over 1, 3, 7, 14 and 30 days, plus calendar-season or climatology-based anomalies where suitable reference data exist. Candidate names include `rain_1d_mm`, `rain_3d_mm`, `rain_7d_mm`, `rain_14d_mm`, `rain_30d_mm` and corresponding anomaly features.

Actions:
1. Verify the exact CHIRPS v3 daily product variant, time convention, units, accumulation period, completeness and processing lineage. The monthly September 2018 raster has been verified as the exact pixel-wise sum of 30 local daily rasters, but the original daily product variant remains unverified.
2. Confirm the raster dates and ensure rolling windows end no later than the prediction-time feature cutoff.
3. Obtain a sufficiently long, consistent rainfall record before calculating climatological anomalies. A single September 2018 month is not enough to define a robust seasonal anomaly baseline.
4. Document missing dates, preliminary/final product status, spatial resolution and how rainfall values are transferred to the modelling grid.

**B. Observed surface conditions**

Candidate features may include Sentinel-1 VV and VH backscatter, VV/VH ratio, change from a pre-event baseline, or an independently generated surface-water indicator. Use only acquisitions with verified acquisition times and processing lineage.

Actions:
1. Resolve the acquisition date and lineage of the current local Sentinel-1 sample. Its current metadata does not establish an acquisition date; it must not be assigned to an event or prediction time by assumption.
2. For each usable acquisition, document orbit direction, acquisition time, polarisation, processing steps, resolution and valid-data mask where available.
3. Create time-stamped observations and ensure that a predictor acquisition occurred at or before the prediction-time cutoff.
4. Keep post-event flood delineations and other target evidence out of the predictors for earlier prediction times.
5. Recognise that Sentinel-1 cannot provide an observation for the 2012 event; do not backfill 2012 with later sensor data.

**Outputs:**
- Dynamic feature layers/tables under `data/processed/ml/features/dynamic/`.
- Feature dictionary entries with time windows and availability rules.
- A dated observation/feature availability table.

**Pass condition:** every dynamic feature has a known timestamp or interval, time window, source, unit, coverage and availability cutoff. Features with unresolved dates are excluded from strict time-valid forecast samples or retained only as clearly marked exploratory/contextual data.

### Task 6 — Investigate historical GloFAS discharge and forecast availability

**Purpose:** determine whether river-discharge information can be used as a legitimate predictor for the intended 72-hour forecast.

**Actions:**
1. Document the currently available GloFAS historical archive: daily `avg_dis` discharge, 2015–2020 annual archives, plus the September 2018 archive.
2. Preserve the known temporal detail: the September archive contains 30 records with validity dates from 2 September to 1 October 2018, and its records match the corresponding annual 2018 archive records. Do not describe it as a complete calendar September series.
3. Map the GloFAS grid points/cells to the relevant Lokoja river reaches and upstream basin context. The current local extract is a coarse 7 × 6 grid; do not imply ward-scale discharge resolution.
4. Verify product identity/version and distinguish historical reanalysis/simulation from operational forecasts.
5. Investigate whether archived forecasts are available for the historical dates, including forecast issue time, reference time, lead time, valid time, variable, units, grid and product version.
6. Establish which forecast values would have been available at each hypothetical prediction time. A retrospective discharge value or reanalysis is not automatically an operationally available predictor.
7. Determine whether GloFAS can support 2018 samples, later events, and the operational 72-hour horizon. It cannot directly supply 2012 historical values from the currently inventoried 2015–2020 archive.
8. If suitable archived forecasts cannot be obtained, keep GloFAS as contextual/validation evidence or exclude it from the operational predictor set; document the decision.

**Outputs:**
- `data/processed/ml/glofas_availability_assessment.csv`.
- A GloFAS feature decision and time-availability rules in `docs/MODEL_DESIGN.md`.

**Pass condition:** every proposed GloFAS feature is classified as operationally available predictor, retrospective-only/contextual variable, or excluded, with evidence for the classification.

### Task 7 — Define the forecast-time sample and feature schema

**Purpose:** freeze exactly what one record in the forecast-ready feature dataset represents, which time fields it contains, and how the target and predictor information are recorded.

**Actions:**
1. Define one record as one existing 100 m grid cell at one prediction issue time.
2. Freeze `prediction_time`, `feature_cutoff_time` and `forecast_valid_time`.
3. Enforce `forecast_valid_time = prediction_time + 72 hours`.
4. Retain `flood_presence_at_72h` as the target field, with values `1`, `0` or `unknown`.
5. Define the required identifiers, target evidence fields and feature provenance fields.
6. Establish separate rules for static features, observed dynamic features and forecast dynamic features.
7. Specify how unavailable predictor values and unknown target labels are represented.
8. Document the schema and automated temporal-leakage rules.

**Outputs:**
- `docs/TARGET_VARIABLE_SPECIFICATION.md`.
- `docs/FEATURE_SCHEMA.md`.

**Pass condition:** one sample record has an unambiguous spatial identity, prediction time, feature cutoff, forecast-valid time, target definition and feature-provenance requirements. The schema distinguishes a hypothetical historical reconstruction from a verified as-issued forecast.

### Task 8 — Engineer the operational forecast-aligned features

**Purpose:** transform the already acquired and assessed source datasets into features aligned with the frozen forecast-time schema.

**Actions:**
1. Prepare the existing approved static features for the selected 100 m grid, preserving the native resolution and source-cell identity of each input.
2. Prepare eligible observed dynamic features using only observations and products that meet the feature-cutoff rule.
3. Prepare rainfall forecast features only where the specific forecast product, run, issue/reference time, availability time, valid time, lead and spatial coverage are validated.
4. Prepare operational GloFAS discharge forecast features only where the specific run passes the same availability, valid-time, lead-time and spatial-alignment checks.
5. Calculate rolling rainfall and other derived features using time windows that end no later than the feature cutoff.
6. Preserve source resolution and spatial identifiers when transferring coarse data to the 100 m grid; resampling must not be described as creating finer source information.
7. Retain missing feature values as missing and record a reason where known; do not apply blanket mean filling.
8. Build a reproducible feature-generation workflow with source, configuration and processing lineage.
9. Keep retrospective-only features distinguishable from operationally eligible features; do not silently combine them in the operational feature table.

**Outputs:**
- `data/processed/ml/forecast_feature_table.gpkg`.
- `data/processed/ml/forecast_feature_table.csv`.
- `data/processed/ml/feature_value_lineage.csv`.
- Reproducible feature-generation scripts/configuration.

**Pass condition:** features are generated reproducibly; their source, processing and time information are traceable; and no feature enters an operational forecast record using information unavailable by its prediction-time cutoff. Features that cannot pass remain explicitly conditional, retrospective-only or excluded.

### Task 9 — Validate and profile the engineered features

**Purpose:** establish that the engineered feature dataset is technically sound, temporally valid, spatially aligned and adequately documented for the next project phase.

**Actions:**
1. Check required fields, data types, duplicate sample IDs and duplicate cell/time combinations.
2. Verify timestamp timezone handling, `feature_cutoff_time <= prediction_time`, and the exact 72-hour forecast-valid-time calculation.
3. Audit each dynamic feature's observation window, `available_at`, forecast reference time, valid time and lead where applicable.
4. Verify units, valid ranges, native spatial resolutions, coordinate systems and spatial alignment.
5. Measure feature coverage and missingness across the study area and available prediction times.
6. Identify constant, redundant, suspicious, poorly supported or unresolved features.
7. Examine feature distributions and spatial patterns to detect processing artefacts and unexpected values.
8. Confirm that missing values remain identifiable and have not been silently imputed.
9. Classify each feature as approved for operational use, conditional, retrospective-only or excluded, with a reason.
10. Record known limitations and the exact inputs/configuration needed to reproduce the quality report.

**Outputs:**
- `data/processed/ml/feature_availability_audit.csv`.
- `data/processed/ml/feature_quality_report.json`.
- `reports/phase3/FEATURE_ENGINEERING_REPORT.md`.
- Reproducible feature-engineering EDA notebook(s).

**Pass condition:** the project has a reproducible, time-aligned feature dataset with documented coverage, missingness, provenance, spatial/temporal validity and unresolved limitations. Model fitting and train/validation/test splitting are explicitly deferred to the later Model Development and Evaluation phase.

---

## 4. Cross-cutting feature and temporal-integrity rules

These rules apply to Phase 3 and must be implemented, not merely mentioned in documentation.

1. **Temporal rule:** no predictor may use data that became available after the sample's `feature_cutoff_time`.
2. **Rolling-window rule:** rainfall and other observed accumulations must end no later than the feature cutoff. A rolling window that includes observations after the cutoff is future leakage.
3. **Forecast rule:** a forecast predictor's reference/issue time and `available_at` must be no later than the feature cutoff. Its `valid_time` may be in the future, but it must match the feature definition.
4. **Observation rule:** post-event imagery and mapped flood extents may inform target labels, but cannot be predictors for earlier predictions.
5. **Target separation:** target-generation layers and fields must remain separate from predictor-generation code and feature columns.
6. **Unknown-label rule:** unobserved or unassessed areas are unknown, not negative.
7. **Missing-data rule:** missing feature values must remain identifiable; do not blanket-fill rainfall or discharge with means.
8. **Spatial-resolution rule:** assigning a coarse source value to multiple 100 m cells does not create new 100 m information. Preserve native resolution and source-cell identity.
9. **Provenance rule:** every feature and target must retain its source, method, date/time and processing version.
10. **UTC rule:** all issue, cutoff, valid, observation and availability timestamps must be timezone-aware and normalised to UTC.

For Phase 3, implement automated checks for at least: feature timestamp after cutoff, target source included as a predictor, duplicate `sample_id`, duplicate cell/time records, invalid forecast-valid time, missing timezone information, and incompatible forecast reference/valid/lead metadata.

### Later Model Development and Evaluation requirements

The following are deliberately deferred and are not Phase 3 exit criteria:

- Spatially blocked and event/chronologically separated train/validation/test assignments.
- Checks for spatial/event overlap between training and test partitions.
- Fitting imputers, scalers, feature selection and resampling on training data only.
- Model fitting, comparison, calibration and predictive-performance evaluation.

## 5. Proposed project structure

Use the repository's existing conventions where possible; avoid moving or renaming the Phase 2 records just to match this suggested layout.

```text
docs/
  MODEL_DESIGN.md
  TARGET_VARIABLE_SPECIFICATION.md
  FEATURE_SCHEMA.md

data/
  processed/
    ml/
      historical_flood_event_catalogue.csv
      feature_dictionary.csv
      glofas_availability_assessment.csv
      grid_100m.gpkg
      grid_250m.gpkg
      forecast_feature_table.gpkg
      forecast_feature_table.csv
      feature_value_lineage.csv
      feature_availability_audit.csv
      feature_quality_report.json
      sample_label_audit.csv
      features/
        static/
        dynamic/

notebooks/
  phase3/
    01_event_catalogue_and_label_audit.ipynb
    02_static_feature_eda.ipynb
    03_dynamic_feature_eda.ipynb
    04_engineered_feature_dataset_eda.ipynb
    05_feature_quality_and_temporal_audit.ipynb

reports/
  phase3/
    figures/
    FEATURE_ENGINEERING_REPORT.md

src/
  feature_engineering/
  dataset/
  validation/
```

## 6. Feature dictionary specification

Every candidate and approved feature should have these fields:

- `feature_name`
- `description`
- `feature_group` (static/dynamic)
- `data_type`
- `unit`
- `source_name` and `source_file_or_id`
- `source_version` (when known)
- `native_spatial_resolution`
- `native_temporal_resolution`
- `spatial_processing_method`
- `temporal_window`
- `available_at_rule`
- `prediction_time_eligible` (yes/no/conditional)
- `missing_value_rule`
- `known_limitations`
- `processing_script_or_notebook`

A feature with unknown provenance or time availability may remain in the dictionary as a candidate, but it must not silently enter the approved training feature set.

## 7. Known constraints to carry forward

These are existing project findings that Phase 3 must respect:

- **2018 flood evidence:** EMSR314 delineation has 1,509 observed flood polygons. The post-event COSMO-SkyMed scene is dated 20 September 2018 at 05:25 UTC, but exact event onset/end remain unknown.
- **2012 flood evidence:** the Leeds/DFO raster represents a broad 15 September–29 October 2012 period. Pixel-level observation dates are unavailable; zeros cannot currently be distinguished from unobserved/no-data.
- **CHIRPS:** the September 2018 monthly raster is exactly the pixel-wise sum of 30 local daily rasters. The original daily product variant remains unverified. The available local monthly raster is only 8 × 8 pixels, approximately 0.05°; it must not be portrayed as high-resolution local rainfall data. A robust anomaly requires a longer consistent reference record.
- **GloFAS:** available local historical archives cover 2015–2020, with a coarse 7 × 6 local grid. The September 2018 archive spans validity dates 2 September to 1 October, not a complete calendar September. The retrieval scripts specify `system_version=version_4_0`, LISFLOOD, consolidated and `time_mean`; the GRIB audit records GRIB2/product metadata but no explicit GloFAS release label. The v4.0 designation is request-side provenance, not independent GRIB confirmation. The 2015–2020 script may reuse pre-existing ZIPs, so per-file retrieval receipts are not available. Historical discharge does not by itself establish archived operational forecast availability.
- **Sentinel-1:** the current local sample is 10 m with VV/VH bands, but its acquisition date and original/recovered file lineage remain unresolved. It cannot be used as a time-valid predictor until those details are resolved. Sentinel-1 is not available for the 2012 event.
- **SRTM:** the current elevation/slope/aspect raster is approximately 30 m, but local product lineage and temporal provenance remain unverified.
- **OSM:** the current local sample contains roads, not a validated river network; snapshot date and completeness are unknown.
- **Administrative reporting:** the known Lokoja LGA boundary is not a ward-boundary dataset. Source and date of ward boundaries must be verified before ward summaries are produced.

These constraints do not invalidate the project. They determine which features and labels are currently defensible, which need more data, and which should remain excluded until verified.

## 8. Phase 3 deliverables checklist

- [ ] `docs/MODEL_DESIGN.md`
- [ ] Feature dictionary (`data/processed/ml/feature_dictionary.csv`)
- [ ] Target-variable specification (`docs/TARGET_VARIABLE_SPECIFICATION.md`)
- [ ] Historical flood-event catalogue with confidence levels
- [ ] Forecast-time sample and feature schema (`docs/FEATURE_SCHEMA.md`)
- [ ] Reproducible forecast-ready feature table with source traceability
- [ ] Feature-value lineage and availability audit
- [ ] Feature quality report and feature-engineering EDA
- [ ] Sample-label/target-coverage audit with unknown labels preserved

## 9. Phase exit review

Phase 3 is complete only when all of the following feature-engineering conditions are met:

1. The prediction unit and grid resolution are justified and reproducible.
2. One forecast-time sample has a precise written definition in `docs/FEATURE_SCHEMA.md`.
3. The exact point-in-time target is explicit; available label evidence has source links, observation times and confidence levels.
4. Unknown or unobserved areas have not been mislabelled as non-flooded.
5. Each approved feature has a documented source, unit, resolution, processing method and time-availability rule.
6. The GloFAS assessment distinguishes historical discharge from forecasts and establishes whether forecast data were actually available at prediction time.
7. The forecast-ready feature table is reproducible and every row is traceable to its cell, prediction time and feature values.
8. Feature availability, temporal cutoffs, spatial alignment, coverage and missingness have been audited.
9. EDA demonstrates feature distributions, spatial patterns, coverage, missingness, redundancy and important limitations.
10. The team can explain which features are approved for operational use, conditional, retrospective-only or excluded before beginning model development.

**Do not treat a populated CSV as proof that the phase is complete.** The feature dataset is defensible only when predictor timing, provenance, spatial alignment, coverage, missingness and quality checks stand up to scrutiny. Label limitations must remain explicit; model-validation readiness is assessed in the later modelling phase.

---

## 10. Next action

**Task 7 — schema definition is complete at the documentation level.** The frozen contract is recorded in `docs/FEATURE_SCHEMA.md` and `docs/TARGET_VARIABLE_SPECIFICATION.md`. The spatial and temporal target-evidence limitations remain explicit; no labels or forecast samples are claimed to have been generated by this documentation update.

Proceed to **Task 8: engineer the operational forecast-aligned features**. Start by mapping the existing approved static feature table to the frozen schema, then prepare the observed and forecast-dynamic feature groups using the already acquired and assessed datasets. Do not repeat completed source acquisition. Keep any feature whose issue/availability time cannot pass the cutoff as conditional, retrospective-only or excluded.

The later Model Development and Evaluation phase will handle train/validation/test splits and model experiments.
