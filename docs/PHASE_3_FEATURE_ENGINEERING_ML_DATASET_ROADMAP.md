# NigeriaFloodWatch — Phase 3 Roadmap

## Feature Engineering and ML Dataset Development

**Project:** NigeriaFloodWatch  
**Pilot area:** Lokoja, Kogi State, Nigeria  
**Phase objective:** Build a defensible, traceable dataset that represents the flood problem the project intends to predict.  
**Primary exit condition:** We can explain precisely what one training example represents, how its target was assigned, which information was available at prediction time, and how generalisation will be evaluated.

---

## 1. Purpose and scope

Phase 3 converts the flood evidence and source data assembled during the preceding work into a modelling dataset. It is not yet the model-training or API-deployment phase. The priority is to establish that the prediction unit, target labels, features, temporal cut-offs and validation design are scientifically defensible.

The phase must keep three things distinct:

1. **Observed flood evidence** — mapped or otherwise documented inundation observations.
2. **Predictor information** — terrain, rainfall, river/discharge information and surface observations that would genuinely have been available at the time a prediction was issued.
3. **Modelled or forecast products** — outputs such as GloFAS forecasts or flood-model scenarios. These must not be treated as observations, and they can only be predictors when their issue time and availability are known.

A dataset must not be created by treating every location outside a mapped flood polygon as dry. Unobserved, unassessed, invalid or no-data areas must remain unknown unless the source establishes that they were assessed and not flooded.

## 2. Recommended modelling design

### 2.1 Prediction unit

**Recommended:** use a fixed grid cell as the model's spatial unit, then aggregate cell-level predictions to ward level for reporting.

This is preferable to training directly on wards because flooding varies within administrative boundaries. Grid cells retain local terrain and inundation patterns; ward aggregation can provide the reporting format required by the eventual API.

**Working grid proposal:** start with a 100 m grid in the local projected coordinate system (UTM Zone 32N, EPSG:32632), and test it against at least one coarser alternative such as 250 m before locking the resolution. The 100 m value is a candidate, not a claim that every source supports 100 m information. The 2012 DFO raster is approximately 90 m; SRTM is approximately 30 m; the local Sentinel-1 sample is 10 m; CHIRPS is approximately 5 km; and the available GloFAS data are much coarser than the local grid. Coarse values repeated across many grid cells do not create independent fine-scale observations.

The final grid size must be justified by the effective resolution and positional accuracy of the target labels, the coverage of the predictor layers, processing cost and the intended use. Record the grid origin, cell size, CRS, alignment and grid ID scheme so the grid can be regenerated exactly.

**Reporting unit:** ward-level summaries, once an authoritative and appropriately dated ward-boundary layer has been sourced and validated. The currently inventoried Lokoja LGA polygon is not a substitute for ward boundaries.

### 2.2 What one training example should represent

The proposed unit of observation is:

> **One grid cell at one prediction issue time (`cell_id` × `prediction_time`), with predictor values calculated only from information available at or before that time, and a target describing whether the cell becomes inundated during the following 72 hours.**

This is the intended 72-hour forecasting design. It is not yet confirmed that the current historical evidence can support labels at that temporal precision. That must be tested before a training table is populated.

Keep the following concepts separate:

- `prediction_time`: the time at which the model is notionally asked to issue a prediction.
- `feature_cutoff_time`: the latest time at which information may be used; normally equal to or earlier than `prediction_time`.
- `target_window_start`: the beginning of the future label window.
- `target_window_end`: 72 hours after the start, according to the agreed target definition.
- `observation_time`: when the flood evidence was actually observed or acquired; this may differ from the event's onset time.

A post-event image or flood map can be used to establish a target label, but it cannot be included as a predictor for a prediction issued before that image was acquired.

### 2.3 Provisional target definition

The target candidate is `flood_inundation_within_72h`:

- `1` — the grid cell is reliably observed to become inundated during the 72-hour target window.
- `0` — the grid cell is reliably observed and assessed as not inundated throughout the target window.
- `unknown` — evidence is absent, ambiguous, outside the assessed area, invalid, or cannot establish the cell's status over the required period.

Only confirmed `1` and `0` records can enter a binary training run. Unknown records must not be silently converted to zero. Store target confidence and the evidence source for every labelled sample.

Also consider a separate `flooded_at_prediction_time` field if the project later needs to distinguish existing inundation (nowcasting) from new inundation (forecasting). Do not combine an already-flooded cell with a new-onset label without an explicit decision.

**Critical feasibility gate:** the presently documented 2018 EMSR314 evidence is based on a post-event COSMO-SkyMed acquisition on 20 September 2018, while the exact flood onset and end are unknown. The 2012 DFO raster covers a broad 15 September–29 October 2012 period, and per-pixel observation dates are unavailable; its zero values also do not distinguish dry from unobserved/no-data. These products are valuable historical evidence, but they do not automatically provide cell-level labels for successive 72-hour windows. Task 2 must determine whether additional dated observations or events are needed. If the available evidence cannot support a genuine 72-hour target, document that limitation and do not manufacture prediction-time labels from event-wide maps.

---

## 3. Execution roadmap

Work through the nine tasks in order. Each task has a purpose, actions, outputs and a pass condition. Do not advance past a hard data-feasibility issue by filling it with assumptions.

### Task 1 — Define the prediction unit

**Purpose:** determine the geographic object represented by one model record.

**Actions:**

1. Adopt grid cells for model training and ward-level aggregation for reporting.
2. Confirm the working CRS. Use EPSG:32632 for grid creation and metric distance calculations unless a documented reason requires otherwise.
3. Generate candidate 100 m and 250 m grids over the validated Lokoja modelling AOI.
4. Compare candidate cell sizes with flood-label resolution, geometry precision, raster resolution, and the amount of valid coverage in each source.
5. Define stable identifiers (`cell_id`) and record grid origin, resolution, CRS, extent and alignment.
6. Identify and source an authoritative ward-boundary dataset for later reporting. Record its date, provenance, CRS and limitations.

**Outputs:**
- `docs/MODEL_DESIGN.md` — prediction-unit decision and rationale.
- `data/processed/ml/grid_100m.gpkg` and `grid_250m.gpkg` — candidate grids, if generated.
- A grid specification or metadata record.

**Pass condition:** one modelling grid is selected with a written resolution rationale; every cell has a reproducible ID; the reporting geography is identified or explicitly recorded as a dependency.

### Task 2 — Define event dates and the target variable

**Purpose:** establish what counts as a flood event and what outcome the model is expected to predict.

**Actions:**

1. Review the existing `event_register.csv`, `evidence_classification.csv`, `temporal_uncertainty_register.csv` and `source_event_association.csv`.
2. Separate event onset, event duration, image acquisition time, map production time and source publication time. Do not use one as a substitute for another.
3. Define event windows with explicit precision: exact timestamp, known date, bounded date range, broad period, or unknown.
4. Specify the target window and whether the target means any inundation during the next 72 hours, new flood onset, or flood presence at a future time. Select one primary definition.
5. Establish the three-state label logic: flooded, assessed-not-flooded, and unknown.
6. Define how observed flood polygons and rasters are converted to grid-cell labels, including the overlap/coverage threshold and treatment of boundary cells.
7. Define a confidence field and preserve the supporting source, observation date and spatial coverage for each label.
8. Test whether the available 2012 and 2018 evidence can support the selected target window. If not, identify the additional event evidence or observation data required.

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

**Pass condition:** every dynamic feature has a known timestamp or interval, time window, source, unit, coverage and availability cutoff. Features with unresolved dates are excluded from time-dependent training samples or retained only as clearly marked exploratory data.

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

### Task 7 — Construct training samples using only information available at each prediction time

**Purpose:** combine the target labels and approved predictors into a reproducible sample table without temporal leakage.

**Proposed sample schema:**

| Field | Meaning |
|---|---|
| `sample_id` | Stable unique record identifier |
| `cell_id` | Stable modelling-grid cell identifier |
| `event_id` | Associated flood event or event window |
| `prediction_time` | Time at which a prediction is issued |
| `feature_cutoff_time` | Latest permissible time for predictor data |
| `target_window_start` / `target_window_end` | Future interval described by the label |
| `target_flood_72h` | 1, 0 or unknown before eligible-sample filtering |
| `target_confidence` | Confidence in this cell's label |
| `target_source_id` | Source evidence supporting the target |
| `spatial_block_id` | Spatial validation grouping |
| `temporal_group_id` | Event/time validation grouping |
| feature columns | Approved static and time-valid dynamic predictors |

**Actions:**
1. Generate stable grid IDs and intersect candidate cells with the validated AOI.
2. Create the event-time/prediction-time schedule only for dates that the evidence can support.
3. Join the cell labels to the supporting flood evidence, retaining source IDs and confidence.
4. Build predictor snapshots with explicit `available_at` timestamps and feature cutoffs.
5. Enforce `feature_available_time <= feature_cutoff_time` for every dynamic feature.
6. Do not use target polygons, post-event imagery, future rainfall accumulations, future discharge, or products generated after the prediction time as predictors.
7. Exclude unknown labels from binary supervised fitting; retain their counts and reasons in a coverage/label audit.
8. Handle class imbalance only after the label and sample construction are correct. Do not create synthetic negative labels to balance the data.
9. Write the final table in a geospatially suitable format such as GeoParquet, with a non-spatial table export if useful. Keep feature generation code and configuration under version control.
10. Record missingness and valid coverage for every feature and sample.

**Outputs:**
- `data/processed/ml/training_samples.parquet` (or another justified format).
- `data/processed/ml/sample_label_audit.csv`.
- `data/processed/ml/feature_availability_audit.csv`.
- Reproducible sample-construction script/notebook.

**Pass condition:** every row can be traced to a cell, prediction time, target window, evidence source and feature snapshot. No predictor uses information unavailable at the feature cutoff. Unknown labels are not converted into negatives.

### Task 8 — Implement chronological and spatially blocked validation splits

**Purpose:** test performance on later times and geographically separate areas rather than relying on random neighbouring-cell splits.

**Actions:**
1. Define chronological splits by event/date order. Training data must precede validation and test periods.
2. Define spatial blocks using a documented block size and grid origin. Choose a block scale that meaningfully separates neighbouring observations and is informed by the study area and spatial dependence; do not randomly split individual cells.
3. Keep all samples from the same cell/time window and related event observations in the appropriate group to prevent overlap across splits.
4. Where data volume permits, implement a combined spatial-and-temporal holdout.
5. Consider leave-one-event-out evaluation only when enough independent events exist.
6. Fit scalers, imputers, feature selection and any resampling procedure on training data only; apply the fitted transformations to validation/test data without refitting.
7. Inspect label and feature distributions by split, event, geography and class.
8. Document limitations if the event catalogue is too small for a meaningful chronological test. Many cells from one event do not equal many independent flood events.
9. Freeze the split definitions and random seeds/configuration before comparing model algorithms in a later phase.

**Current feasibility warning:** the currently documented 2012 and 2018 evidence consists of a broad-period DFO raster and one dated 2018 post-event delineation. These two records alone may not support a robust independent chronological test of a 72-hour forecast model. The split design must expose this limitation rather than disguise it with a random cell split.

**Outputs:**
- `data/processed/ml/split_assignments.csv`.
- `docs/VALIDATION_AND_LEAKAGE_STRATEGY.md`.
- Split-summary tables/plots in the EDA outputs.

**Pass condition:** train, validation and test assignments are reproducible, spatially/temporally separated as designed, and free of preprocessing leakage. Limitations caused by event scarcity are stated explicitly.

### Task 9 — Build exploratory data analysis notebooks

**Purpose:** understand the constructed dataset, identify data problems and determine whether the target and features are suitable for modelling.

**Recommended notebook sequence:**

1. `notebooks/phase3/01_event_catalogue_and_label_audit.ipynb` — event timeline, confidence, mapped coverage, unknown labels, event counts.
2. `notebooks/phase3/02_static_feature_eda.ipynb` — elevation, slope, terrain, river distance, coverage and spatial patterns.
3. `notebooks/phase3/03_dynamic_feature_eda.ipynb` — rainfall accumulation/anomalies, surface observations, discharge timing and missingness.
4. `notebooks/phase3/04_training_dataset_eda.ipynb` — sample counts, positive/negative/unknown distribution, feature distributions, correlations, class balance and spatial patterns.
5. `notebooks/phase3/05_validation_split_audit.ipynb` — split dates, spatial blocks, event distribution and leakage checks.

**Actions:**
1. Report counts at each stage: candidate cells, cells inside the AOI, assessed cells, positive labels, confirmed negatives, unknowns and final eligible samples.
2. Plot event timelines and source observation dates separately.
3. Map label coverage and confidence; clearly distinguish unobserved areas from confirmed non-flooded areas.
4. Inspect feature distributions, units, ranges, outliers, missingness and spatial patterns.
5. Examine correlations and redundancy, especially among rolling rainfall windows and derived terrain variables.
6. Compare feature coverage and distributions across events and validation splits.
7. Audit whether high apparent performance could be driven by event identity, source artefacts, spatial duplication or post-event information.
8. Save figures and a concise EDA report with findings and unresolved issues.

**Outputs:**
- Reproducible Phase 3 notebooks.
- `reports/phase3/` figures and EDA summary.
- Final updates to the feature dictionary and model design.

**Pass condition:** notebooks run from the documented project environment and inputs; the report explains sample composition, label limitations, predictor quality, coverage and validation feasibility.

---

## 4. Cross-cutting leakage-prevention rules

These rules apply to every task and must be implemented, not merely mentioned in documentation.

1. **Temporal rule:** no feature may use data acquired, published, issued or otherwise made available after the prediction-time cutoff.
2. **Rolling-window rule:** rainfall and other rolling metrics must end at or before the feature cutoff. A 3-day accumulation that includes rainfall after the prediction time is future leakage.
3. **Forecast rule:** a forecast can only be used if its issue/reference time is no later than the prediction time. Its valid time may be in the future, but the forecast itself must have been available at issue time.
4. **Observation rule:** post-event imagery and mapped flood extents may inform labels, but cannot be predictors for earlier predictions.
5. **Target separation:** target-generation layers and fields must be kept separate from predictor-generation code and tables.
6. **Spatial split rule:** neighbouring cells from the same spatial block must not be scattered across train and test sets.
7. **Event split rule:** related observations from the same event must not create accidental train/test duplication.
8. **Preprocessing rule:** fit imputers, scalers, feature selection and resampling on training data only.
9. **Unknown-label rule:** unobserved or unassessed areas are unknown, not negative.
10. **Provenance rule:** every feature and target must retain its source, method, date/time and processing version.

Implement automated checks for at least: feature timestamp after cutoff, target source included as a predictor, duplicate `sample_id`, duplicate cell/time records, split overlap by spatial block/event, and preprocessing fit performed outside the training split.

## 5. Proposed project structure

Use the repository's existing conventions where possible; avoid moving or renaming the Phase 2 records just to match this suggested layout.

```text
docs/
  MODEL_DESIGN.md
  TARGET_VARIABLE_SPECIFICATION.md
  VALIDATION_AND_LEAKAGE_STRATEGY.md

data/
  processed/
    ml/
      historical_flood_event_catalogue.csv
      feature_dictionary.csv
      glofas_availability_assessment.csv
      grid_100m.gpkg
      grid_250m.gpkg
      training_samples.parquet
      sample_label_audit.csv
      feature_availability_audit.csv
      split_assignments.csv
      features/
        static/
        dynamic/

notebooks/
  phase3/
    01_event_catalogue_and_label_audit.ipynb
    02_static_feature_eda.ipynb
    03_dynamic_feature_eda.ipynb
    04_training_dataset_eda.ipynb
    05_validation_split_audit.ipynb

reports/
  phase3/
    figures/
    PHASE_3_EDA_REPORT.md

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
- [ ] Reproducible training dataset with source traceability
- [ ] Exploratory data analysis notebooks and report
- [ ] Leakage-prevention and validation strategy (`docs/VALIDATION_AND_LEAKAGE_STRATEGY.md`)
- [ ] Sample-label and feature-availability audits
- [ ] Reproducible chronological and spatial split assignments

## 9. Phase exit review

Phase 3 is complete only when all of the following are true:

1. The prediction unit and grid resolution are justified and reproducible.
2. One training example has a precise written definition.
3. The target and its time window are explicit; labels have evidence links and confidence levels.
4. Unknown or unobserved areas have not been mislabelled as non-flooded.
5. Each approved feature has a documented source, unit, resolution, processing method and time-availability rule.
6. The GloFAS assessment distinguishes historical discharge from forecasts and establishes whether forecast data were actually available at prediction time.
7. The training dataset is reproducible and every row is traceable to its cell, time, label and features.
8. Chronological and spatial validation assignments are implemented without leakage; limitations from event scarcity are documented.
9. EDA demonstrates the dataset's composition, coverage, class balance, missingness and important limitations.
10. The team can explain what the dataset can support—and what it cannot support—before beginning model training.

**Do not treat a populated CSV as proof that the phase is complete.** The dataset is defensible only when the target labels, predictor timing, provenance and validation strategy stand up to scrutiny.

---

## 10. Recommended first action when resuming Phase 3

Start with **Task 1: prediction unit and grid specification**, but do not generate a final modelling grid yet. First compare the candidate 100 m and 250 m cell sizes against the actual geometry/resolution of the 2012 and 2018 target evidence and the usable coverage of the predictor layers. Then record the decision in `docs/MODEL_DESIGN.md`.

Immediately after Task 1, move to the target-feasibility check in Task 2. This is an early critical gate: the present evidence may not support a true rolling 72-hour supervised target. Resolve that before spending time engineering a large feature table.
