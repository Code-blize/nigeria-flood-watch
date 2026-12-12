# Phase 4 — Model Readiness Report

**Generated (UTC):** 2026-12-12T07:15:12.477413+00:00
**Readiness status:** `NOT_READY_FOR_SUPERVISED_72H_TRAINING`

## Executive decision

The current evidence is not a fit-ready supervised dataset for the frozen 72-hour flood-presence target. Do not train or score binary classifiers. Obtain confirmed positive and assessed-not-flooded labels, documented issue and observation times, matching assessment masks, and enough independent eligible events.

## Dataset and label audit

- Engineered feature rows: **320,626**
- Unique feature-table cell IDs: **320,626**
- Task 7 label-audit rows: **320,625**
- Confirmed positive labels: **0**
- Provisional positive candidates: **5,009**
- Confirmed negatives: **0**
- Unknown labels: **315,616**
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

| Event | Catalogue assessment | Task 1 readiness | Confirmed positives | Confirmed negatives |
|---|---|---|---:|---:|
| LOKOJA_FLOOD_2018 | `POSITIVE_ONLY_CANDIDATE_NOT_BINARY_TRAINING_READY` | `NOT_READY` | 0 | 0 |
| LOKOJA_FLOOD_2012_VALIDATION | `CONTEXTUAL_ONLY_NOT_EXACT_72H_LABELS` | `NOT_READY` | 0 | 0 |
| LOKOJA_FLOOD_2022_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | `NOT_READY` | 0 | 0 |
| LOKOJA_FLOOD_2024_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | `NOT_READY` | 0 | 0 |
| LOKOJA_FLOOD_2025_OWORO_CANDIDATE | `DOCUMENTARY_CANDIDATE_NOT_LABEL_READY` | `NOT_READY` | 0 | 0 |

## Blocking issues and limitations

- **BLOCKER — No confirmed positive labels**: There are 5,009 provisional positive candidates, but zero confirmed positives. Provisional labels cannot satisfy the supervised target gate.
- **BLOCKER — No confirmed negative labels**: There are zero confirmed assessed-not-flooded labels. The 315,616 unknown labels cannot be treated as dry.
- **BLOCKER — No event-independent 72-hour validation population**: Only 0 event(s) satisfy all Task 1 event-evidence checks; at least 3 are required for separate event-held-out train/validation/test partitions.

## Recommended modelling decision

1. Recover or acquire time-specific assessed-not-flooded masks tied to the exact flood observation time.
2. Acquire additional independently observed flood events with georeferenced extents and exact observation times.
3. Document actual prediction issue times and their provenance for every event; do not use reconstructed issue times as operational issuance records.
4. Rebuild confirmed labels only from evidence that supports the frozen flood_presence_at_72h target; preserve all other cells as unknown.
5. Rerun Task 1. Only after it passes should Task 2 create a modelling dataset and spatial/event-held-out assignments.

## Scope safeguards

- Provisional positives were counted separately and were not treated as confirmed positives.
- Unknown labels were not converted to negatives.
- No feature values were imputed.
- No training/validation/test splits were created.
- No model was fitted and no performance metrics were calculated.
- Event-held-out readiness requires at least three separately eligible events, each with both confirmed classes.

## Reproducibility

Run from the repository root:
```bash
python scripts/phase4/01_audit_model_readiness.py
```

The JSON audit records source paths, SHA-256 hashes, counts, event-level checks and software versions.
