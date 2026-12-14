# Phase 4 Task 2 — Modelling Dataset and Spatial Validation Audit

**Generated (UTC):** 2026-12-14T13:19:35.203304+00:00
**Status:** `PREPARED_TWO_FOLD_RECIPROCAL_SPATIAL_BLOCK_HOLDOUT`

## Labelled population

- Samples: **22,016**
- Positive: **5,009**
- Assessed-not-flooded: **17,007**
- Events: **1**
- Primary features: **elevation_mean_m, slope_mean_deg, aspect_sin_mean, aspect_cos_mean**
- Missing feature values imputed: **0**

## Predeclared three-way block diagnostics

- 275-cell blocks: **2 occupied; NOT_AVAILABLE: only 2 occupied blocks; at least 5 required**
- 206-cell blocks: **2 occupied; NOT_AVAILABLE: only 2 occupied blocks; at least 5 required**

### 275-cell labelled block distribution

| Block | Samples | Positives | Negatives |
|---|---:|---:|---:|
| r0_c2 | 21,913 | 4,984 | 16,929 |
| r1_c2 | 103 | 25 | 78 |

### 206-cell labelled block distribution

| Block | Samples | Positives | Negatives |
|---|---:|---:|---:|
| r0_c3 | 15,059 | 3,511 | 11,548 |
| r1_c3 | 6,957 | 1,498 | 5,459 |

## Adopted spatial validation design

- Design: **`TWO_FOLD_RECIPROCAL_SPATIAL_BLOCK_HOLDOUT`**
- Two-fold status: **CREATED_AT_206_CELLS_NO_VALIDATION_PARTITION**
- Event-held-out split: **NOT_AVAILABLE_SINGLE_EVENT_OR_INSUFFICIENT_INDEPENDENT_EVENTS**

The labelled footprint occupies only two blocks at both predeclared widths, so a three-way train/validation/test split is not feasible.
The 275-cell design is highly unbalanced (one block has only 103 samples). The 206-cell design is used for reciprocal two-fold train/test holdout because both blocks are substantially larger and each contains both classes.
There is no independent validation partition. Model settings must be fixed in advance; do not use either held-out block for tuning.

| Fold | Partition | Samples | Positives | Negatives |
|---|---|---:|---:|---:|
| Fold 1 | train | 15,059 | 3,511 | 11,548 |
| Fold 1 | test | 6,957 | 1,498 | 5,459 |
| Fold 2 | train | 6,957 | 1,498 | 5,459 |
| Fold 2 | test | 15,059 | 3,511 | 11,548 |

### Spatial block integrity

- Fold 1 block leakage: **0**
- Fold 2 block leakage: **0**
- Fold 1: `r0_c3` train; `r1_c3` test.
- Fold 2: `r1_c3` train; `r0_c3` test.
- Each block is held out once and used for training once.
- The two blocks are adjacent row bands; no extra spatial buffer is applied. Residual spatial dependence across their shared boundary remains possible.
- The two fold scores are reciprocal evaluations of the same two blocks, not independent event replications.

## Interpretation limits

- This is a single-event retrospective spatial benchmark only.
- Only one event has eligible time-specific cell labels; unseen-event validation is unavailable.
- The 17 September 2018 issue time is hypothetical/back-calculated from the 20 September observation. Do not report operational 72-hour forecast skill.
- No feature imputation is performed in Task 2. Any imputer or scaler must be fitted using each fold's training partition only.
- No additional spatial buffer is applied.

## Outputs

- `data/processed/ml/modeling_dataset.parquet`
- `data/processed/ml/split_assignments.csv`
