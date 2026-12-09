# Feature Engineering Quality Report

**Generated (UTC):** 2026-12-09T13:43:05.810083+00:00
**Overall status:** `PASS_WITH_LIMITATIONS`

## Scope

This report audits the Task 8 engineered feature snapshot for Task 9. It does not fit a model, create data splits, impute missing values or invent negative labels.

## Dataset summary

- Feature-table rows: **320,626**
- Unique cell IDs: **320,626**
- Unique cell/time combinations: **320,626**
- Forecast horizon: **72.0–72.0 hours**
- Rows with exact 72-hour target validity: **320,626**

## Structural, temporal and spatial checks

| Check | Result | Severity | Detail |
|---|---|---|---|
| required_core_columns | PASS | CRITICAL | Required columns must exist in the engineered feature snapshot. |
| cell_id_unique | PASS | CRITICAL | Cell IDs must be present and unique in this single-time feature snapshot. |
| timestamps_parse_and_include_timezone | PASS | CRITICAL | All required timestamps must parse and carry explicit timezone information. |
| feature_cutoff_not_after_prediction_time | PASS | CRITICAL | feature_cutoff_time_utc must be <= prediction_time_utc. |
| target_valid_time_exactly_72h_after_prediction | PASS | CRITICAL | target_valid_time_utc must equal prediction_time_utc + 72 hours for every row. |
| cell_prediction_time_unique | PASS | CRITICAL | No duplicate cell_id × prediction_time_utc combinations are allowed. |
| task7_sample_id_and_cell_time_uniqueness | PASS | CRITICAL | The positive-candidate sample export must have unique non-null sample_id and unique cell/time pairs. |
| expected_predictor_columns_present | PASS | CRITICAL | Expected engineered static and dynamic feature columns should exist, even when a dynamic column has no valid values. |
| physical_value_range_checks | PASS | WARNING | Broad physical/domain bounds are checked; missing values are not treated as violations. |
| feature_dictionary_documents_predictors | FAIL/WARN | WARNING | The feature dictionary should document units, definitions and source metadata for the engineered predictors. |
| lineage_schema_supports_availability_audit | PASS | WARNING | Lineage should expose output feature, available_at and cutoff evidence. |
| dynamic_lineage_availability_and_windows_documented | PASS | WARNING | Dynamic fields should have lineage records for available_at, observation windows or forecast reference/valid times. |
| static_feature_available_by_prediction_time | PASS | CRITICAL | The documented static feature availability timestamp must parse and precede the prediction time. |
| spatial_geopackage_crs_geometry_and_100m_cells | PASS | CRITICAL | GeoPackage geometries should be valid, non-empty, EPSG:32632, 100 m cells and row-aligned to the CSV. |
| task7_label_grid_reconciliation | PASS | WARNING | The known one-cell difference is documented when the full candidate grid is compared with Task 7's LGA-intersected grid. |

## Feature quality and availability decisions

| Feature | Classification | Coverage | Decision reason |
|---|---|---:|---|
| elevation_mean_m | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| elevation_min_m | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| slope_mean_deg | `APPROVED_FOR_OPERATIONAL_USE` | 100.000% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| aspect_sin_mean | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| aspect_cos_mean | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| aspect_circular_mean_deg | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| aspect_resultant_length | `APPROVED_FOR_OPERATIONAL_USE` | 98.767% | SRTM static terrain source is documented as publicly available before the hypothetical September 2018 issue time. Missing values are retained; this approval does not imply that every grid cell has a valid aspect value. |
| distance_to_hydrorivers_channel_m | `EXCLUDED` | n/a | HydroRIVERS v1.0 source documentation is dated October 2019; the repository does not establish availability by the hypothetical 2018 issue time. Keep as later-period/contextual information, not a strict 2018 predictor. |
| rain_1d_mm | `RETROSPECTIVE_ONLY` | 0.000% | The engineered September 2018 rainfall values originate from CHIRPS v3 DAILY_RNL, which was operational from 2025 and is retrospective for the 2018 issue-time snapshot. The current snapshot reports its values as unavailable/withheld; do not use these columns as as-issued 2018 predictors. |
| rain_3d_mm | `RETROSPECTIVE_ONLY` | 0.000% | The engineered September 2018 rainfall values originate from CHIRPS v3 DAILY_RNL, which was operational from 2025 and is retrospective for the 2018 issue-time snapshot. The current snapshot reports its values as unavailable/withheld; do not use these columns as as-issued 2018 predictors. |
| rain_7d_mm | `RETROSPECTIVE_ONLY` | 0.000% | The engineered September 2018 rainfall values originate from CHIRPS v3 DAILY_RNL, which was operational from 2025 and is retrospective for the 2018 issue-time snapshot. The current snapshot reports its values as unavailable/withheld; do not use these columns as as-issued 2018 predictors. |
| rain_14d_mm | `RETROSPECTIVE_ONLY` | 0.000% | The engineered September 2018 rainfall values originate from CHIRPS v3 DAILY_RNL, which was operational from 2025 and is retrospective for the 2018 issue-time snapshot. The current snapshot reports its values as unavailable/withheld; do not use these columns as as-issued 2018 predictors. |
| glofas_discharge_forecast_t72h_ensemble_mean_m3s | `EXCLUDED` | 0.000% | No locally validated operational forecast run is demonstrated for the 2018 issue time; the retained operational forecast archive begins after the hypothetical issue date. Reforecast products generated later are retrospective and cannot be represented as available at the original issue time. |
| elevation_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% | Per-cell source sample counts are quality diagnostics, not model predictors. |
| slope_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% | Per-cell source sample counts are quality diagnostics, not model predictors. |
| aspect_sample_count | `QA_ONLY_NOT_A_PREDICTOR` | 100.000% | Per-cell source sample counts are quality diagnostics, not model predictors. |

## Static EDA observations

- Notebook 02 histogram output visually shows provisional positive candidates concentrated at lower elevation values than the full LGA candidate population, while the full population has a broader upper-elevation tail.
- Slope distributions are right-skewed and overlap substantially; most cells in both populations are at relatively low slope values, with a longer tail of steeper terrain in the full candidate population.
- Aspect sine and cosine and circular-mean aspect are circular representations; interpret them jointly/circularly rather than as ordinary linear variables.
- The aspect resultant-length distribution appears broader among provisional positives than in the full candidate population; review this alongside missingness and spatial coverage before assigning physical meaning.
- The contextual HydroRIVERS distance histogram appears more concentrated at shorter distances for provisional positives. HydroRIVERS remains excluded from the strict 2018 as-of predictor set because source availability by the issue time is not demonstrated.

The quantitative correlation matrices are recorded in the JSON report; inspect high-correlation pairs before model design.


## Dynamic temporal lineage summary

- Dynamic lineage records: **5**
- Records available by cutoff: **0**
- Records available after cutoff: **4**
- Rainfall windows ending after cutoff: **0**
- Forecast references after cutoff: **0**

Native source spatial/temporal resolutions and CRS are retained in the temporal lineage audit and feature-dictionary metadata in the JSON report.

## Known limitations

- The Task 8 feature snapshot covers 320,626 candidate-grid cells, while Task 7 intersects the grid with the validated LGA and retains 320,625 cells; the known unmatched ID is g100_r00788_c00186.
- The 2018 issue time is hypothetical and back-calculated from the observed COSMO-SkyMed acquisition time; it is not an observed operational forecast issuance.
- The 2018 target evidence supports 5,009 provisional positive candidates but no confirmed negatives; the sample set is not binary supervised-fit ready.
- No dynamic predictors are established as available by the hypothetical 2018 feature cutoff in the current Task 8 snapshot. CHIRPS v3 DAILY_RNL is retrospective for 2018; the retained GloFAS operational forecast evidence does not support a valid 2018 run.
- HydroRIVERS distance is excluded from the strict 2018 snapshot because the retained source-vintage evidence does not demonstrate availability by the hypothetical issue time.
- Aspect-derived features have missing values in some cells; missing values are retained and are not imputed.

## Reproducibility

The script records input file paths, SHA-256 hashes, software versions, row counts and configuration assumptions in `data/processed/ml/feature_quality_report.json`.
Run from the repository root with:
```bash
python scripts/phase3/20_validate_engineered_feature_dataset.py
```

## Modelling boundary

Model fitting and train/validation/test splitting are explicitly deferred to the Model Development and Evaluation phase.
