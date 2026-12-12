# Phase 4 — Empirical Spatial Variogram Assessment

**Generated (UTC):** 2026-12-12T08:00:58.457691+00:00
**Status:** `DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL`

## Dataset and method

- Feature rows: **320,626**
- Unique cells: **320,626**
- Grid dimensions: **1,120 rows × 746 columns**
- Grid cell size: **100 m**
- Lag schedule: **1–100 by 1 cell, then every 5 cells up to 500**
- Minimum valid pairs: **100**
- Estimator: **Matheron empirical semivariance**

## Elevation trend fits

- Linear-plane R²: **0.543733**
- Quadratic-trend R²: **0.572734**

## Directional summaries

| Surface | Direction | Valid lags | Maximum valid distance (m) | Terminal semivariance / variance | Terminal pair count |
|---|---|---:|---:|---:|---:|
| raw_elevation | east_west | 180 | 50000.0 | 3.1279 | 16056 |
| raw_elevation | north_south | 180 | 50000.0 | 1.8825 | 40035 |
| raw_elevation | diagonal_down | 160 | 56568.542 | 1.5493 | 222 |
| raw_elevation | diagonal_up | 180 | 70710.678 | 0.2677 | 40244 |
| linear_plane_residuals | east_west | 180 | 50000.0 | 1.5558 | 16056 |
| linear_plane_residuals | north_south | 180 | 50000.0 | 0.7215 | 40035 |
| linear_plane_residuals | diagonal_down | 160 | 56568.542 | 1.1192 | 222 |
| linear_plane_residuals | diagonal_up | 180 | 70710.678 | 0.6130 | 40244 |
| quadratic_trend_residuals | east_west | 180 | 50000.0 | 1.5745 | 16056 |
| quadratic_trend_residuals | north_south | 180 | 50000.0 | 0.5700 | 40035 |
| quadratic_trend_residuals | diagonal_down | 160 | 56568.542 | 0.4873 | 222 |
| quadratic_trend_residuals | diagonal_up | 180 | 70710.678 | 0.7593 | 40244 |
| slope_mean_deg | east_west | 180 | 50000.0 | 1.6925 | 16056 |
| slope_mean_deg | north_south | 180 | 50000.0 | 0.4918 | 40035 |
| slope_mean_deg | diagonal_down | 160 | 56568.542 | 1.1169 | 222 |
| slope_mean_deg | diagonal_up | 180 | 70710.678 | 1.0108 | 40244 |
| aspect_sin_mean | east_west | 180 | 50000.0 | 1.1595 | 15531 |
| aspect_sin_mean | north_south | 180 | 50000.0 | 1.0221 | 39615 |
| aspect_sin_mean | diagonal_down | 160 | 56568.542 | 0.8899 | 207 |
| aspect_sin_mean | diagonal_up | 180 | 70710.678 | 0.9818 | 39277 |
| aspect_cos_mean | east_west | 180 | 50000.0 | 1.0661 | 15531 |
| aspect_cos_mean | north_south | 180 | 50000.0 | 1.0693 | 39615 |
| aspect_cos_mean | diagonal_down | 160 | 56568.542 | 1.1653 | 207 |
| aspect_cos_mean | diagonal_up | 180 | 70710.678 | 0.9605 | 39277 |

## Interpretation safeguards

No spatial range or block width is approved by this script. Review empirical semivariance curves alongside pair counts, pair coverage and pair-midpoint summaries. A rising or non-plateauing variogram may indicate trend, non-stationarity or scale-dependent structure. The rectangular grid envelope is not the same as the irregular AOI support.

Predictor-only variograms cannot establish spatial independence of flood labels or model residuals. The frozen 72-hour supervised objective remains blocked by the Task 1 label and event evidence gates.

## Reproducibility

```bash
python scripts/phase4/05_empirical_spatial_variogram_diagnostic.py
```

Full pair-level lag summaries are in `reports/phase4/empirical_spatial_variograms.csv`. Machine-readable results are in `data/processed/ml/empirical_spatial_variogram_assessment.json`.
