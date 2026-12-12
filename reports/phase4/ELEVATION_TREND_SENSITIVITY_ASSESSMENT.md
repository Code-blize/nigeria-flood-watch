# Elevation Trend Sensitivity Assessment

**Generated (UTC):** 2026-12-12T07:45:10.696561+00:00
**Status:** DIAGNOSTIC_ONLY_NOT_A_BLOCK_WIDTH_APPROVAL

## Purpose

Investigate whether the strong increase in raw elevation correlation at long diagonal-up lags reflects a broad spatial trend rather than a finite local correlation range.

## Trend fits

- Linear-plane R²: **0.543733**
- Quadratic-trend R²: **0.572734**

## Directional range comparison

| Surface | Resolved directions | Unresolved directions | Maximum resolved range (m) |
|---|---:|---|---:|
| linear_plane_residuals | 4/4 | none | 13717.872 |
| quadratic_trend_residuals | 4/4 | none | 13300.0 |
| raw_elevation | 3/4 | diagonal_up | 49400.0 |

## Diagonal-up long-lag correlations

| Surface | Lag | Distance (m) | Pair count | Pearson r |
|---|---:|---:|---:|---:|
| raw_elevation | 470 | 66468.037 | 45934 | 0.486219 |
| raw_elevation | 475 | 67175.144 | 44909 | 0.522431 |
| raw_elevation | 480 | 67882.251 | 43929 | 0.559028 |
| raw_elevation | 485 | 68589.358 | 42984 | 0.585878 |
| raw_elevation | 490 | 69296.465 | 42056 | 0.615746 |
| raw_elevation | 495 | 70003.571 | 41147 | 0.648210 |
| raw_elevation | 500 | 70710.678 | 40244 | 0.673571 |
| linear_plane_residuals | 470 | 66468.037 | 45934 | 0.211821 |
| linear_plane_residuals | 475 | 67175.144 | 44909 | 0.258916 |
| linear_plane_residuals | 480 | 67882.251 | 43929 | 0.307674 |
| linear_plane_residuals | 485 | 68589.358 | 42984 | 0.337709 |
| linear_plane_residuals | 490 | 69296.465 | 42056 | 0.370992 |
| linear_plane_residuals | 495 | 70003.571 | 41147 | 0.406437 |
| linear_plane_residuals | 500 | 70710.678 | 40244 | 0.429056 |
| quadratic_trend_residuals | 470 | 66468.037 | 45934 | 0.187084 |
| quadratic_trend_residuals | 475 | 67175.144 | 44909 | 0.206583 |
| quadratic_trend_residuals | 480 | 67882.251 | 43929 | 0.227210 |
| quadratic_trend_residuals | 485 | 68589.358 | 42984 | 0.228824 |
| quadratic_trend_residuals | 490 | 69296.465 | 42056 | 0.234442 |
| quadratic_trend_residuals | 495 | 70003.571 | 41147 | 0.242130 |
| quadratic_trend_residuals | 500 | 70710.678 | 40244 | 0.238132 |

## Interpretation safeguards

Do not select a final spatial block width from the raw elevation range alone. If raw elevation correlations rise at long distances but detrended residual correlations decay, the raw result is likely dominated by broad spatial trend/non-stationarity. If residual correlations also remain high or unresolved, investigate AOI shape, pair composition and topographic structure; do not simply declare a very large block width.

The detrended surfaces are diagnostic residuals only. They must not replace the original elevation predictor in a future model without a separate modelling rationale and train-only transformation design.

## Reproducibility

```bash
python scripts/phase4/03_assess_elevation_trend_sensitivity.py
```
