# Phase 4 — Spatial Block-Width Assessment

**Generated (UTC):** 2026-12-12T07:27:36.228252+00:00
**Status:** PRELIMINARY_PREDICTOR_ONLY_DIAGNOSTIC

## Dataset

- Feature rows: **320,626**
- Unique cells: **320,626**
- Grid dimensions: **1,120 rows × 746 columns**
- Grid cell size: **100 m**

## Method

- Primary predictors: elevation_mean_m, slope_mean_deg, aspect_sin_mean, aspect_cos_mean
- Maximum lag: 500 cells
- Absolute correlation threshold: 0.1
- Consecutive lags required below threshold: 3
- Directions: east-west, north-south and both diagonals.

## Estimated ranges

- All feature-direction ranges resolved: **False**
- Maximum resolved range: **49400.0 m**
- Sensitivity widths to review (cells): **[494, 741, 988]**

| Feature | Direction | Range (cells) | Range (m) | Resolved |
|---|---|---:|---:|---|
| elevation_mean_m | east_west | 494 | 49400.0 | True |
| elevation_mean_m | north_south | 227 | 22700.0 | True |
| elevation_mean_m | diagonal_down | 167 | 23617.366 | True |
| elevation_mean_m | diagonal_up | n/a | n/a | False |
| slope_mean_deg | east_west | 61 | 6100.0 | True |
| slope_mean_deg | north_south | 211 | 21100.0 | True |
| slope_mean_deg | diagonal_down | 70 | 9899.495 | True |
| slope_mean_deg | diagonal_up | 41 | 5798.276 | True |
| aspect_sin_mean | east_west | 5 | 500.0 | True |
| aspect_sin_mean | north_south | 13 | 1300.0 | True |
| aspect_sin_mean | diagonal_down | 6 | 848.528 | True |
| aspect_sin_mean | diagonal_up | 6 | 848.528 | True |
| aspect_cos_mean | east_west | 18 | 1800.0 | True |
| aspect_cos_mean | north_south | 6 | 600.0 | True |
| aspect_cos_mean | diagonal_down | 7 | 989.949 | True |
| aspect_cos_mean | diagonal_up | 7 | 989.949 | True |

## Interpretation safeguards

This diagnostic does not use labels and does not generate block assignments. Terrain autocorrelation is only a preliminary guide; it cannot prove that flood-target or model-residual dependence has been controlled. Review multiple candidate block widths and repeat the assessment when reliable labels become available.

## Reproducibility

```bash
python scripts/phase4/02_assess_spatial_block_width.py
```

The full lag-by-direction correlations are in `reports/phase4/spatial_autocorrelation_lag_correlations.csv`; the machine-readable assessment is in `data/processed/ml/spatial_block_width_assessment.json`.
