# Feature Engineering Quality Report

**Project:** NigeriaFloodWatch — Lokoja pilot  
**Phase:** Phase 3 — Feature Engineering and ML Dataset  
**Task:** Task 9 — Validate and profile the engineered features  
**Status:** `DRAFT — final machine audit must be run in the project Codespace`  
**Prepared:** 9 December 2026

## 1. Purpose and scope

This report documents the current engineered feature snapshot, its lineage and its known temporal, spatial and target limitations. It is a draft based on the Task 8/Task 7 execution outputs and the Notebook 02 distribution figure supplied during the project review. The integrated validation script must be run against the current repository data before this report is treated as the final Task 9 result.

Task 9 validates the technical and operational suitability of the engineered predictors. Model fitting and train/validation/test splitting remain deferred to the later Model Development and Evaluation phase.

## 2. Current engineered dataset

Task 8 generated:

- `data/processed/ml/forecast_feature_table.csv`
- `data/processed/ml/forecast_feature_table.gpkg`
- `data/processed/ml/feature_value_lineage.csv`
- `data/processed/ml/forecast_feature_generation_report.json`

The feature CSV contains 320,626 candidate-grid rows. The engineered table includes seven SRTM-derived static predictors, four CHIRPS rainfall accumulation columns, and one GloFAS forecast column. The Task 8 generation log reported zero valid values for all five dynamic feature columns and zero dynamic predictors admitted to the 2018 snapshot. No arbitrary imputation was performed by the feature-generation script.

The Task 7 sample constructor then intersected the grid with the validated Lokoja LGA and generated 320,625 label-audit rows. It retained 5,009 provisional positive candidates, 315,616 unknown labels, and zero confirmed negatives. The resulting positive-only sample archive is not ready for binary supervised model fitting.

## 3. Static feature EDA — preliminary visual findings

The Notebook 02 histogram figure supplied for review supports the following descriptive observations:

- **Elevation:** provisional positive candidates are concentrated at lower elevation values than the full LGA candidate population. The full candidate population has a much broader upper-elevation tail.
- **Slope:** distributions are strongly right-skewed and overlap substantially. Most cells in both groups have relatively low slope values, while the full candidate population has a longer steep-slope tail.
- **Aspect:** sine, cosine and circular-mean aspect are circular encodings. They should be interpreted jointly or with circular statistics, not as ordinary linear variables.
- **Aspect resultant length:** the positive-candidate distribution appears broader than the full candidate distribution. This should be considered together with source support counts, missingness and spatial coverage.
- **HydroRIVERS distance:** the positive-candidate distribution is more concentrated at shorter channel distances in the supplied figure. This is a descriptive association only; HydroRIVERS distance is excluded from the strict September 2018 predictor set because availability of the source vintage by the hypothetical issue time has not been demonstrated.

These are visual observations from the supplied figure, not causal claims or evidence of predictive performance. The numerical distribution, missingness, range and correlation tables produced by the reproducible notebook should accompany the final report.

## 4. Temporal validity and source-availability decisions

The current 2018 target schedule uses an issue time back-calculated to 17 September 2018 from the observed COSMO-SkyMed acquisition time on 20 September 2018. It is therefore a hypothetical issue time, not an observed operational forecast issuance. The target is flood presence at one valid instant 72 hours after that hypothetical issue time; it is not new flood onset or any-time flooding during the interval.

Current feature decisions:

| Feature family | Current decision | Reason |
|---|---|---|
| Seven SRTM static terrain predictors | Approved for the strict 2018 snapshot, subject to coverage/missingness checks | SRTM source availability predates the hypothetical 2018 issue time. |
| HydroRIVERS channel distance | Excluded for strict 2018 use | Retained technical documentation is dated October 2019; pre-issue availability is not established. |
| CHIRPS v3 DAILY_RNL rainfall accumulations | Retrospective-only for 2018 | The product became operational in 2025; 2018 values are later back-processed and are not as-issued predictors. |
| CHIRPS v2 preliminary daily rainfall | Conditional / not approved | A valid as-issued vintage and historical publication/ingestion time have not been established. |
| GloFAS historical consolidated discharge | Excluded pending availability evidence | Per-file publication or ingestion timestamps are not retained. |
| GloFAS operational forecast | Excluded for the 2018 issue time | The retained operational forecast archive begins after the hypothetical 2018 issue time; no valid local 2018 run is established. |
| GloFAS medium-range reforecast | Retrospective-only for 2018 operational prediction | The reforecast archive was generated later and cannot be represented as available at the original issue time. |

The Task 8 feature snapshot carried the dynamic columns for auditability but reported zero valid rainfall or GloFAS values. These columns must not be treated as usable predictors until source-level temporal and spatial lineage supports inclusion.

## 5. Spatial alignment and resolution

The prediction grid is a 100 m grid in EPSG:32632. The rainfall source rasters retained in the project have an 8 × 8 EPSG:4326 grid and approximately 0.05000023° cell spacing (roughly 5.6 km at Lokoja latitude). The native rainfall resolution is therefore much coarser than the 100 m prediction grid. Source cell IDs, rows and columns must remain attached to mapped 100 m cells so the resampling/join does not imply false 100 m source detail.

Task 8's full feature snapshot has 320,626 cell IDs, while the Task 7 LGA-intersected label audit has 320,625. The reconciliation identified one feature-only ID: `g100_r00788_c00186`. This difference must remain explicitly documented and be rechecked by the integrated audit; it must not be silently dropped or assumed to be a specific geometry problem without evidence.

## 6. Missingness and support

The static feature table previously audited 320,626 cells. Elevation and slope fields had complete coverage. Aspect-derived fields contained missing observations: 3,953 missing values for `aspect_sin_mean`, `aspect_cos_mean` and `aspect_resultant_length`, and 3,954 for `aspect_circular_mean_deg`. These values must remain null unless a documented, justified data-quality treatment is introduced in a later task.

The Task 8 feature-generation log reported zero valid values for `rain_1d_mm`, `rain_3d_mm`, `rain_7d_mm`, `rain_14d_mm` and `glofas_discharge_forecast_t72h_ensemble_mean_m3s`. The final audit must remeasure these counts from the current files and connect them to the lineage records.

## 7. Target and validation limitations

The 2018 EMSR314 layer supports provisional positive candidates based on a 10% polygon-overlap threshold. The current evidence does not provide a verified complete assessed-not-flooded mask. Consequently, zero mapped overlap cannot be labelled as a confirmed negative.

The Task 7 label audit reports:

| Label state | Count |
|---|---:|
| Provisional positive candidates (10% overlap) | 5,009 |
| Confirmed negatives | 0 |
| Unknown / not confirmed negative | 315,616 |
| Total LGA-intersecting candidate cells | 320,625 |

Threshold sensitivity was 5,176 positive candidates at 5% overlap, 5,009 at 10%, and 4,550 at 25%. The 10% threshold remains a provisional operational convention, not a validated optimal threshold.

There is one supported event/time pair. Temporal holdout validation is therefore not possible from the present target evidence. The broad 2012 raster period does not provide exact per-pixel observation times and cannot supply confirmed negative labels for this task.

## 8. Reproducibility and final audit

From the repository root, run:

```bash
python scripts/phase3/20_validate_engineered_feature_dataset.py
```

The script writes or updates:

- `data/processed/ml/feature_availability_audit.csv` (the existing Task 7 audit is backed up once as `feature_availability_audit_task7_backup.csv` before Task 9 dynamic feature rows are added)
- `data/processed/ml/feature_quality_report.json`
- `data/processed/ml/feature_quality_summary.csv`
- `reports/phase3/feature_temporal_lineage_audit.csv`
- `reports/phase3/FEATURE_ENGINEERING_REPORT.md`

The script records input paths and SHA-256 hashes, key validation checks, feature coverage/missingness, broad domain-range checks, correlation matrices, native-resolution/CRS metadata, source availability decisions and limitations. The final Markdown report is generated from the actual Codespaces run and will replace this draft.

## 9. Task 9 completion boundary

Task 9 should only be signed off after:

1. Notebooks 01–04 run from the documented project environment.
2. The integrated validator returns no critical schema, identity, temporal or spatial failures.
3. The feature-availability audit and quality report have been reviewed.
4. All unavailable, retrospective-only and conditional features remain excluded or explicitly marked.
5. Missing values remain identifiable and no arbitrary imputation is performed.
6. The final report documents the single-event target limitation and model-readiness boundary.

**No model fitting or train/validation/test splitting is performed in Task 9.**
