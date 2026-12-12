# Spatial Correlation Rebound Audit

**Generated (UTC):** 2026-12-12T07:57:46.935370+00:00
**Status:** DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL

## Purpose

Audit the first-crossing rule for late-lag correlation rebounds. A first run of three low correlations is not treated as a stable range if correlations subsequently rise above the threshold.

## Configuration

- Absolute Pearson threshold: **0.1**
- First-crossing persistence: **3 lags**
- Required terminal below-threshold tail: **20 consecutive lags**
- Minimum valid pairs: **100**
- Raw predictor maximum lag: **500**
- Elevation surface maximum lag: **500**

## Results

- Groups audited: **28**
- Groups with a late rebound (status-based): **18**
- Groups with post-crossing exceedances: **18**
- Groups with a valid low terminal tail: **8**
- Groups without a valid low terminal tail: **20**

| group_type | feature_or_surface | direction | first_crossing_lag_cells | lags_above_threshold_after_first_crossing | last_lag_above_threshold | terminal_tail_all_below_threshold | terminal_tail_start_lag_cells | terminal_tail_max_abs_r | last_valid_abs_r | status |
|---|---|---|---|---|---|---|---|---|---|---|
| elevation_surface | linear_plane_residuals | diagonal_down | 97.0 | 232 | 404 | False |  |  | 0.16172734760793642 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | linear_plane_residuals | diagonal_up | 73.0 | 195 | 500 | False |  | 0.429055565842849 | 0.429055565842849 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | linear_plane_residuals | east_west | 134.0 | 248 | 500 | False |  | 0.3350485369869658 | 0.10945464343474695 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | linear_plane_residuals | north_south | 98.0 | 252 | 500 | False |  | 0.2665492184614974 | 0.2056761763848417 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | quadratic_trend_residuals | diagonal_down | 93.0 | 212 | 404 | False |  |  | 0.16160114192888442 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | quadratic_trend_residuals | diagonal_up | 78.0 | 218 | 500 | False |  | 0.242318140656191 | 0.2381318785272406 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | quadratic_trend_residuals | east_west | 133.0 | 258 | 490 | False |  | 0.19546867548330685 | 0.028092527809646415 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | quadratic_trend_residuals | north_south | 105.0 | 246 | 500 | False |  | 0.3571889999079467 | 0.3270177406213535 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | raw_elevation | diagonal_down | 167.0 | 144 | 404 | False |  |  | 0.10628269216097662 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| elevation_surface | raw_elevation | diagonal_up |  | 0 | 500 | False |  | 0.6735714669671928 | 0.6735714669671928 | NO_INITIAL_THRESHOLD_CROSSING |
| elevation_surface | raw_elevation | east_west | 494.0 | 0 | 493 | False |  | 0.20815611859280927 | 0.02867286680515924 | INITIAL_CROSSING_BUT_TERMINAL_TAIL_NOT_RESOLVED |
| elevation_surface | raw_elevation | north_south | 227.0 | 108 | 500 | False |  | 0.5187146785592611 | 0.47461976441630566 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | aspect_cos_mean | diagonal_down | 7.0 | 4 | 403 | False |  |  | 0.26789054852452365 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | aspect_cos_mean | diagonal_up | 7.0 | 0 | 6 | True | 481.0 | 0.04187604096363451 | 0.0031222238150207045 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | aspect_cos_mean | east_west | 18.0 | 0 | 17 | True | 481.0 | 0.03906267990313367 | 0.014521740513111529 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | aspect_cos_mean | north_south | 6.0 | 0 | 5 | True | 481.0 | 0.021421512050840728 | 0.00023978022198542466 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | aspect_sin_mean | diagonal_down | 6.0 | 6 | 403 | False |  |  | 0.3450827112196221 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | aspect_sin_mean | diagonal_up | 6.0 | 0 | 5 | True | 481.0 | 0.025934989680335155 | 0.02144191781854486 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | aspect_sin_mean | east_west | 5.0 | 0 | 4 | True | 481.0 | 0.05743071476601557 | 0.05168095752215925 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | aspect_sin_mean | north_south | 13.0 | 0 | 12 | True | 481.0 | 0.005805715172685788 | 0.004784841319651246 | NO_REBOUND_LOW_TERMINAL_TAIL |
| raw_predictor | elevation_mean_m | diagonal_down | 167.0 | 144 | 404 | False |  |  | 0.10628269216097662 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | elevation_mean_m | diagonal_up |  | 0 | 500 | False |  | 0.6735714669671928 | 0.6735714669671928 | NO_INITIAL_THRESHOLD_CROSSING |
| raw_predictor | elevation_mean_m | east_west | 494.0 | 0 | 493 | False |  | 0.20815611859280927 | 0.02867286680515924 | INITIAL_CROSSING_BUT_TERMINAL_TAIL_NOT_RESOLVED |
| raw_predictor | elevation_mean_m | north_south | 227.0 | 108 | 500 | False |  | 0.5187146785592611 | 0.47461976441630566 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | slope_mean_deg | diagonal_down | 70.0 | 103 | 404 | False |  |  | 0.17667775645823589 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | slope_mean_deg | diagonal_up | 41.0 | 136 | 270 | True | 481.0 | 0.03335587217112844 | 0.03335587217112844 | REBOUND_THEN_LOW_TERMINAL_TAIL |
| raw_predictor | slope_mean_deg | east_west | 61.0 | 98 | 486 | False |  | 0.10458746667775222 | 0.07962426654823139 | REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY |
| raw_predictor | slope_mean_deg | north_south | 211.0 | 9 | 371 | True | 481.0 | 0.03913641995206117 | 0.02254522995048728 | REBOUND_THEN_LOW_TERMINAL_TAIL |

## Interpretation

A group with a first threshold crossing followed by a later above-threshold correlation is classified as a rebound. The final terminal-tail check requires the last configured number of consecutive lags to have valid pair counts and remain below threshold. This is more conservative than the original first-crossing estimate, but remains a diagnostic heuristic.

Do not choose spatial block widths from these predictor-only correlations alone. Because the study AOI is irregular and pair composition changes with lag, inspect spatial maps and consider an empirical variogram or distance-binned pair analysis. Ultimately, flood-label and residual dependence require valid labels and fitted models.

## Reproducibility

```bash
python scripts/phase4/04_audit_spatial_correlation_rebounds.py
```
