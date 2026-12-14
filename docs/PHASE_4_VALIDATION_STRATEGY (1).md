# Phase 4 — Task 2: Modelling Dataset and Validation Strategy

**Project:** NigeriaFloodWatch  
**Study area:** Lokoja, Kogi State, Nigeria  
**Frozen target:** `flood_presence_at_72h`  
**Current scope:** single-event retrospective spatial benchmark using the 2018 EMSR314 observation snapshot

## 1. Current evidence and label decision

The EMSR314 assessed-mask geometry audit returned `GEOMETRY_AUDIT_PASS_CANDIDATE_MASK_READY_FOR_REVIEW` and passed all geometry checks. It derived the candidate assessment mask as the COSMO-SkyMed image footprint inside the EMSR314 analysis AOI, excluding the explicit `Not Analysed - No data` polygon.

| Audit item | Result |
|---|---:|
| Image footprint coverage of AOI | 99.554% |
| Explicit no-data area | 0.441% |
| Unclassified AOI gap | 0.005% |
| Flood area outside assessed mask | 0.000447% |
| Positive candidates at 5% / 10% / 25% overlap | 5,176 / 5,009 / 4,550 |
| Assessed-not-flooded candidates at ≥90% coverage | 17,007 |

The primary label rules are frozen for this single-snapshot benchmark:

- `CONFIRMED_POSITIVE` (`target_flood_72h = 1`): at least 10% of the 100 m cell overlaps the COSMO-SkyMed observed flood polygons.
- `ASSESSED_NOT_FLOODED` (`target_flood_72h = 0`): at least 90% of the cell is inside the derived assessed mask and the cell has zero mapped flood overlap.
- All remaining cells stay unknown. In particular, cells with nonzero overlap below 10%, insufficient assessed coverage, or unclassified/no-data coverage are not forced into either class.

The mask audit covers one more grid cell than the existing Task 7 label audit. Any mask-only cell is excluded from the labelled sample table and reported in the reconciliation; it is not silently added.

## 2. Temporal interpretation and claim boundary

The target observation is 20 September 2018 at 05:25 UTC. The corresponding 17 September 2018 at 05:25 UTC issue time is back-calculated and hypothetical, not an observed operational forecast issuance.

The static SRTM predictors were available before that hypothetical issue time. The strict-2018 dynamic CHIRPS/GloFAS candidates remain excluded because as-issued availability has not been established.

Accordingly, the resulting dataset can support a **single-event retrospective spatial benchmark** at the 2018 observation snapshot. It cannot establish operational 72-hour forecast skill, temporal forecasting skill, or generalisation to unseen flood events. Reports and figures must retain this limitation.

## 3. Primary predictors

The predeclared baseline set remains:

- `elevation_mean_m`
- `slope_mean_deg`
- `aspect_sin_mean`
- `aspect_cos_mean`

`elevation_min_m`, `aspect_circular_mean_deg`, and `aspect_resultant_length` remain alternative/sensitivity descriptors, not additional primary inputs. HydroRIVERS distance, retrospective CHIRPS values, and unavailable GloFAS forecast values remain excluded from the strict 2018 predictor set. QA counts are not predictors.

## 4. Missing-value policy

- Preserve null feature values in the modelling dataset.
- Do not impute during label finalisation or Task 2 dataset preparation.
- Any imputer, scaler, or missingness indicator must be fitted inside the model pipeline using training rows only.
- Apply fitted preprocessing unchanged to validation and test data.
- Report missingness by partition.

## 5. Validation design

### Primary: spatial-blocked evaluation

- Primary block width: **275 × 100 m cells = 27.5 km**.
- Deterministic seed: **42**.
- Target allocation: approximately **60% train / 20% validation / 20% test**, subject to whole-block grouping and both-class support.
- Every cell from a spatial block remains in one partition.
- Both classes must occur in train, validation, and test.
- No block or cell may be shared between the three partitions.

The block width is a pragmatic design choice based on the previous directional correlation, rebound, empirical variogram, regional heterogeneity, and block-feasibility diagnostics. Those predictor-only diagnostics did not establish a universal spatial independence range. The 27.5 km width is therefore a conservative validation unit, not proof that all spatial dependence has been removed.

### Sensitivity: 206-cell blocks

A second split using **206 × 100 m cells = 20.6 km** is attempted as a block-size sensitivity check. It is not the primary evaluation. If the class/group support is insufficient, the sensitivity split is reported as unavailable and the primary split is retained without weakening its constraints.

### Event-held-out evaluation

Only one event currently has time-specific, cell-level labels suitable for this target. Event-held-out train/validation/test partitions therefore cannot be created. This is recorded as unavailable, not treated as a blocker to the spatial benchmark. Do not claim unseen-event generalisation.

### Spatial-buffer limitation

The primary design assigns whole spatial blocks to partitions, but does not remove an additional buffer between blocks assigned to different partitions. Adjacent held-out and training blocks may border one another. This limitation must be stated in the Task 2 report and considered when interpreting metrics.

## 6. Task 2 outputs

- `data/processed/ml/modeling_dataset.parquet`
- `data/processed/ml/split_assignments.csv`
- `docs/PHASE_4_VALIDATION_STRATEGY.md`
- `scripts/phase4/01_prepare_modeling_dataset.py`

Supporting evidence and checks:

- `data/processed/ml/emsr314_2018_assessed_mask_audit.json`
- `reports/phase4/emsr314_2018_assessed_mask_cell_audit.csv`
- `reports/phase4/TASK2_SPATIAL_SPLIT_AUDIT.md`

## 7. Task 2 completion criteria

Task 2 is complete for the single-event spatial benchmark when:

1. The assessed-mask rules have been integrated into the Task 7 label audit and both confirmed classes are present.
2. The feature-label join is one-to-one on cell, event, and prediction time.
3. The 72-hour target-time and feature-cutoff checks pass.
4. The primary 27.5 km spatial split has train, validation, and test partitions with both classes.
5. Spatial block and cell overlap checks pass.
6. Missing features remain unaltered and all split settings are reproducible.
7. The Parquet dataset, split assignments, and split audit report are written successfully.
8. The single-event, hypothetical-issue-time, no-event-holdout, and no-buffer limitations remain documented.

Completion of this scoped Task 2 does **not** certify an operational forecasting model. It establishes an honest spatial baseline dataset for the current evidence. Additional independently labelled events and documented issue-time/forecast-vintage evidence are still required for operational 72-hour forecast validation.
