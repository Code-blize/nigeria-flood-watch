# Phase 4 — Model Readiness Report

**Generated (UTC):** 2026-12-12T06:33:56.385810+00:00
**Readiness status:** `NOT_READY_FOR_SUPERVISED_72H_TRAINING`

## Executive decision

The Phase 3 feature pipeline passed its technical quality audit, but the current evidence is not a fit-ready supervised dataset for the frozen 72-hour flood-presence target. Do not train or score binary classifiers yet. First obtain time-specific assessed-not-flooded coverage and additional independently observed flood events, or formally scope a different research target and validation design.

## Dataset and label audit

- Engineered feature rows: **320,626**
- Unique feature-table cell IDs: **320,626**
- Task 7 label-audit rows: **320,625**
- Provisional positive candidates: **5,009**
- Confirmed negatives: **0**
- Unknown labels: **315,616**
- Positive sample export rows: **5,009**
- Binary supervised fit ready: **False**

## Cell-ID reconciliation

- Feature IDs absent from Task 7 label audit: **1**
- Label-audit IDs absent from feature table: **0**
- Positive sample IDs not marked provisional positive: **0**
- Unmatched feature IDs: `g100_r00788_c00186`

## Feature eligibility snapshot

| Feature | Classification | Coverage |
|---|---|---:|
| elevation_mean_m | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% |
| elevation_min_m | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% |
| slope_mean_deg | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% |
| aspect_sin_mean | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% |
| aspect_cos_mean | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% |
| aspect_circular_mean_deg | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% |
| aspect_resultant_length | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% |
| distance_to_hydrorivers_channel_m | `EXCLUDED` | n/a |
| rain_1d_mm | `RETROSPECTIVE_ONLY` | 0.000% |
| rain_3d_mm | `RETROSPECTIVE_ONLY` | 0.000% |
| rain_7d_mm | `RETROSPECTIVE_ONLY` | 0.000% |
| rain_14d_mm | `RETROSPECTIVE_ONLY` | 0.000% |
| glofas_discharge_forecast_t72h_ensemble_mean_m3s | `EXCLUDED` | 0.000% |
| elevation_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% |
| slope_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% |
| aspect_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% |

## Historical event evidence

| Event | Readiness classification | Reason |
|---|---|---|
| LOKOJA_FLOOD_2018 | `POSITIVE_ONLY_CANDIDATE_NOT_BINARY_TRAINING_READY` | 2018 EMSR314 evidence supports provisional positive candidates for one observed snapshot; no verified assessed-not-flooded mask or actual forecast issue time. |
| LOKOJA_FLOOD_2012_VALIDATION | `CONTEXTUAL_ONLY_NOT_EXACT_72H_LABELS` | Broad observation period or missing per-pixel observation dates prevent exact forecast-valid-time labels; zero/no-data cannot be treated as confirmed dry. |
| LOKOJA_FLOOD_2022_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | Documentary event evidence does not currently provide a local georeferenced cell-level flood extent and time-specific assessment mask. |
| LOKOJA_FLOOD_2024_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | Documentary event evidence does not currently provide a local georeferenced cell-level flood extent and time-specific assessment mask. |
| LOKOJA_FLOOD_2025_OWORO_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | Documentary event evidence does not currently provide a local georeferenced cell-level flood extent and time-specific assessment mask. |

## Blocking issues and limitations

- **BLOCKER — No confirmed negative labels**: The label audit contains 5,009 provisional positive candidates and zero confirmed negatives. Unknown cells (315,616) must not be treated as dry.
- **LIMITATION — Most candidate cells remain unknown**: 315,616 cells do not have a supported positive or assessed-not-flooded label.
- **BLOCKER — 2018 issue time is reconstructed, not observed**: The 2018 issue time is back-calculated from the COSMO-SkyMed observation time; it is not a documented operational forecast issuance.
- **BLOCKER — No event-independent 72-hour supervised validation set established**: The current evidence supports one 2018 positive-only snapshot; 2012 is contextual and other catalogue candidates lack suitable local time-stamped cell-level labels.

## Recommended modelling decision

1. Recover or acquire a valid assessed-not-flooded mask tied to the same observation time as each flood extent; preserve unknown coverage separately.
2. Acquire additional georeferenced flood observations across independent Lokoja events, with acquisition time, mapping method and valid-observation footprint.
3. Define feasible prediction issue times for each event and prove every predictor's available_at is no later than its feature cutoff.
4. Reassess whether the evidence supports the frozen 72-hour target; if not, specify a separate susceptibility/historical-hazard target before constructing labels.
5. Only after target feasibility passes, design spatial/event-blocked partitions and begin baseline modelling.

## Scope safeguards

- No unknown labels were converted to negatives.
- No feature values were imputed.
- No training/validation/test splits were created.
- No model was fitted and no performance metrics were calculated.
- Positive-only presence evidence is not treated as a binary classification dataset.
- Retrospective CHIRPS and unverified GloFAS records are not promoted to as-issued 2018 predictors.

## Reproducibility

Run from the repository root:
```bash
python scripts/phase4/01_audit_model_readiness.py
```

The JSON audit records input paths, hashes, counts, software versions and detailed checks.
