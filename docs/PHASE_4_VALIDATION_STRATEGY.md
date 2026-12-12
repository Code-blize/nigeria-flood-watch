# Phase 4 — Task 2: Modelling Dataset and Validation Strategy

**Project:** NigeriaFloodWatch  
**Study area:** Lokoja, Kogi State, Nigeria  
**Target:** `flood_presence_at_72h`  
**Strategy status (12 December 2026):** DESIGN DOCUMENTED; DATASET AND SPLITS BLOCKED BY TASK 1 READINESS

## 1. Purpose and current decision

Task 2 defines how the modelling table, missing-value handling and validation partitions will be prepared. It must not bypass the Task 1 readiness decision.

The latest Task 1 audit reports `NOT_READY_FOR_SUPERVISED_72H_TRAINING`: 5,009 provisional positive candidates, zero confirmed negatives and 315,616 unknown labels. The 2018 issue time is reconstructed rather than an observed operational issuance, and no event-independent 72-hour test set is established.

Therefore, at this stage:

- Do not create `modeling_dataset.parquet` as a supervised dataset.
- Do not create `split_assignments.csv`.
- Do not convert unknown or provisional labels into confirmed classes.
- Do not impute feature values or fit a model.
- Prepare and review this validation strategy; rerun the Task 2 script only after Task 1 is updated and passes its readiness gate.

The preparation script intentionally exits before writing either modelling output when Task 1 is not ready. Existing files, if any, are left untouched and must not be assumed valid for the current audit.

## 2. Modelling unit and frozen target

The intended modelling unit is **one 100 m grid cell × one prediction issue time × one flood event**.

The frozen target remains `flood_presence_at_72h`:

- `prediction_time_utc` is the forecast issue time.
- `feature_cutoff_time_utc` must be no later than `prediction_time_utc`.
- `target_valid_time_utc` must equal `prediction_time_utc + 72 hours` exactly.
- `target_flood_72h = 1` only for a confirmed flood-presence label at that exact valid time.
- `target_flood_72h = 0` only for a confirmed assessed-not-flooded label supported by valid observation coverage at that same time.
- Every other case remains unknown and is excluded from binary supervised fitting.

This is flood presence at one exact forecast-valid instant. It is not new flood onset and not any-time flooding during the 72-hour interval.

## 3. Predictor selection

### Primary baseline candidate set

The first baseline will use a small, predeclared set of Phase 3 features explicitly classified `APPROVED_FOR_OPERATIONAL_USE`:

| Feature | Role | Decision |
|---|---|---|
| `elevation_mean_m` | Mean SRTM elevation | Primary candidate |
| `slope_mean_deg` | Mean Horn slope | Primary candidate |
| `aspect_sin_mean` | Circular aspect component | Primary candidate |
| `aspect_cos_mean` | Circular aspect component | Primary candidate |

These are the initial candidates, not a claim that the current labels permit training. Their missing values remain null in the modelling table.

### Sensitivity/alternative features

`elevation_min_m`, `aspect_circular_mean_deg` and `aspect_resultant_length` are retained in the Phase 3 feature register as approved terrain descriptors. They should be assessed in separate sensitivity or ablation runs rather than automatically adding every related representation to the first baseline. In particular, mean/minimum elevation are alternative summaries, while circular aspect descriptors are mathematically related.

### Excluded from the strict 2018 baseline

- `distance_to_hydrorivers_channel_m`: excluded because the retained HydroRIVERS source-vintage evidence does not establish availability by the hypothetical 2018 issue time.
- `rain_1d_mm`, `rain_3d_mm`, `rain_7d_mm`, `rain_14d_mm`: retrospective-only CHIRPS v3 DAILY_RNL values; no 2018 as-issued availability time has been established.
- `glofas_discharge_forecast_t72h_ensemble_mean_m3s`: no locally validated operational forecast run is demonstrated for the 2018 issue time.
- `elevation_sample_count`, `slope_sample_count`, `aspect_sample_count`: QA-only support diagnostics, not predictors.

Any later event/prediction-time dataset must repeat predictor availability checks for that event's issue time. A feature's presence in a table does not prove it was available at prediction time.

## 4. Feature-label join and dataset structure

When the readiness gate passes, construct the modelling table by joining features and labels on all three keys:

1. `cell_id`
2. `event_id`
3. `prediction_time_utc`

Do not join on `cell_id` alone once more than one event or issue time is represented. Reject duplicate join keys, unmatched confirmed labels and inconsistent target timestamps.

The output `data/processed/ml/modeling_dataset.parquet` should contain, at minimum:

- `cell_id`, `event_id`, `prediction_time_utc`
- `feature_cutoff_time_utc`, `target_valid_time_utc`
- grid `row` and `col`
- confirmed `target_label_status` and `target_flood_72h`
- the selected predictor columns
- a derived `spatial_block_id` once the block width has been justified

Only confirmed positive and confirmed assessed-not-flooded labels enter the binary dataset. Provisional positives, unknowns and unassessed cells are retained in source evidence/audit files, not recoded into the modelling target.

## 5. Missing-value policy

No global or pre-split imputation is permitted.

- Preserve null values in `modeling_dataset.parquet`.
- Fit any imputer inside the model's preprocessing pipeline using training rows only.
- Apply the fitted training imputer unchanged to validation and test data.
- For a baseline requiring complete numeric inputs, use training-fold median imputation; assess missingness indicators as a documented sensitivity option.
- Do not infer that missing aspect means a particular direction. Flat or undefined aspect remains missing until the model pipeline handles it.
- Report per-feature missingness for every partition.

The dataset-preparation script itself performs no imputation.

## 6. Two complementary validation tracks

Spatial transfer and event transfer are different evaluation questions. When the dataset contains multiple events over a shared study area, forcing both grouping constraints into one partition can make the split impossible or collapse most observations into one connected group. The project will therefore retain two explicit tracks and report them separately.

### Track A — spatial-blocked evaluation

Purpose: assess transfer to geographically held-out portions of the study area.

- Derive `spatial_block_id` from the 100 m grid `row` and `col` indices.
- Determine block width through spatial autocorrelation analysis and block-size sensitivity, not an arbitrary default.
- Assign every record from the same spatial block to one partition.
- Use approximately 60% train, 20% validation and 20% test as a starting allocation, subject to class and group support.
- Verify that no `spatial_block_id` or `cell_id` occurs in more than one spatial partition.
- Record which `event_id` values occur in multiple spatial partitions. This track measures spatial transfer and must not be described as an unseen-event test when events span partitions.

### Track B — event-held-out evaluation

Purpose: assess generalisation to independent flood events.

- Assign each `event_id` wholly to train, validation or test.
- No event may occur in more than one event-held-out partition.
- Aim for approximately 60/20/20, subject to the number of independent events and class support.
- Require both target classes in each partition for the planned binary evaluation.
- Report any `cell_id` appearing in more than one event-held-out partition. Such overlap is relevant spatial dependence because the same terrain cells may recur across different events; it must be disclosed and not mistaken for a fully spatially independent test.
- Do not claim event-independent performance unless the held-out test event(s) are genuinely independent and have reliable labels.

The two tracks are separate experiments. Do not combine their assignments or pool their metrics. If there are too few independently labelled events or spatial blocks, stop and document the limitation rather than weakening the grouping rules.

## 7. Split assignment and reproducibility

`data/processed/ml/split_assignments.csv` should include:

- stable sample identifier, `cell_id`, `event_id`, `prediction_time_utc`
- target value
- `spatial_block_id`
- `spatial_block_split` (`train`, `validation`, `test`)
- `event_holdout_split` (`train`, `validation`, `test`)
- split seed and spatial block width in grid cells

The preparation script uses a fixed default seed of 42 and records the spatial block width supplied at execution. It attempts deterministic group-disjoint allocations and requires both classes in each partition. If no valid allocation is found, it fails rather than producing a leaky split.

Every run should preserve the Task 1 audit and source file hashes alongside the generated dataset and assignments. Any change to labels, event catalogue, predictors, block width or seed requires a new dataset/split version and a recorded explanation.

## 8. Pass conditions for Task 2

Task 2 can be marked complete only when all of the following are true:

1. Task 1 reports the frozen 72-hour objective as ready, with confirmed positive and assessed-not-flooded labels.
2. The labelled population includes enough independent events to support the event-held-out track, and the event-held-out train, validation and test partitions each contain both classes.
3. Eligible predictors are selected from the machine-readable Phase 3 feature decisions and pass the event-specific availability checks.
4. The feature-label join is one-to-one on cell, event and issue time, with no unexplained unmatched confirmed labels.
5. The exact 72-hour target-time and feature-cutoff checks pass.
6. Spatial-blocked train, validation and test groups are disjoint; event-held-out groups are disjoint; cell/block/event overlaps are reported for the appropriate track.
7. Missing values remain unaltered in the dataset and no preprocessing statistics are learned outside training data.
8. The dataset and split assignments can be regenerated from documented inputs and settings.

## 9. Task 1 strict readiness gate and required event evidence

The Task 1 audit and Task 2 preparation gate must use the same strict label definitions:

- `CONFIRMED_POSITIVE` is the only positive status admitted to the supervised dataset.
- `CONFIRMED_NEGATIVE` and `ASSESSED_NOT_FLOODED` are the only negative statuses admitted.
- `PROVISIONAL_POSITIVE_CANDIDATE` is counted separately and never satisfies the confirmed-positive requirement.
- Unknown, unassessed, zero/no-data and out-of-footprint cells remain excluded from both classes.

For an event to count toward exact 72-hour event-held-out readiness, its event-catalogue record must include and pass all of the following:

1. `target_72h_suitability` equals `READY_FOR_EXACT_72H_LABELS` after evidence review.
2. `prediction_issue_time_utc` is an exact documented issue time, with `prediction_issue_time_provenance` identifying an observed, documented, operational or official source. A reconstructed timestamp is not sufficient.
3. `observation_time_utc` is exact and equals `prediction_issue_time_utc` plus 72 hours.
4. `assessed_not_flooded_mask_path` resolves to an existing mask file.
5. `assessed_mask_observation_time_utc` equals `observation_time_utc`.
6. The event has at least one confirmed positive and one confirmed assessed-not-flooded label in the label audit.

The Task 1 gate requires at least three separately eligible events with both classes, as the minimum needed to allocate event groups across train, validation and test. This is a minimum structural requirement, not a claim that three events are necessarily sufficient for strong scientific generalisation.

The earlier Task 1 implementation conflated provisional and confirmed positive statuses, did not derive event-held-out readiness from event-level evidence, and hard-coded parts of the eligibility register. The corrected audit separates these classes and derives the readiness decision and eligibility register from the evidence checks above. Task 2 repeats the confirmed-class checks independently before reading or writing modelling outputs.

For the present evidence inventory, these structured event fields are not yet populated and the label audit contains no confirmed classes. The expected decision therefore remains `NOT_READY_FOR_SUPERVISED_72H_TRAINING`; this correction makes the gate reliable for future evidence updates rather than weakening it.

## 10. Outputs

Planned Task 2 outputs:

- `data/processed/ml/modeling_dataset.parquet`
- `data/processed/ml/split_assignments.csv`
- `docs/PHASE_4_VALIDATION_STRATEGY.md`
- `scripts/phase4/01_prepare_modeling_dataset.py`

**Current state:** the strategy document and gated preparation script can be added to the repository now. The Parquet dataset and split CSV must remain absent until Task 1 passes and all Task 2 validation checks succeed.

## 11. Reproduction

From the repository root:

```bash
python scripts/phase4/01_prepare_modeling_dataset.py --block-cells 10
```

The `--block-cells` value shown above is an example of command syntax only, not a recommended block size. Determine the appropriate value from spatial autocorrelation and block-size sensitivity analysis before running after readiness passes. The current Task 1 gate will stop execution before this parameter is used.

Optional seed override:

```bash
python scripts/phase4/01_prepare_modeling_dataset.py --block-cells <validated_block_width> --seed 42
```

Required packages for a successful preparation run include pandas, NumPy, scikit-learn and a Parquet engine such as pyarrow.
