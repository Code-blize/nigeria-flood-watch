# Phase 4 — Spatial Non-stationarity Assessment

**Generated (UTC):** 2026-12-12T08:19:06.691816+00:00
**Status:** `DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL`

## Purpose and scope

This predictor-only assessment compares regional terrain distributions, circular-aspect summaries and local directional empirical variograms. Regions are rectangular partitions of the grid envelope, but statistics and pair estimates use only actual occupied cells and valid feature pairs. Empty grid positions remain missing; no cells are fabricated.

## Input grid

- Feature records / unique occupied cells: **320,626**
- Grid envelope: **1,120 rows × 746 columns**
- Cell size: **100 m**
- Local variogram maximum lag: **20 cells**
- Lag schedule: **1–10 by 1 cell, then 5-cell increments (including max lag)**
- Minimum valid pairs per local variogram estimate: **100**

## Elevation trend fits

- Global linear-plane R²: **0.543733
- Global quadratic-trend R²: **0.572734
- Detrended surfaces are diagnostics only and do not replace original elevation predictors.

## Spatial partition occupancy

| Scheme | Regions | Non-empty regions | Minimum occupied cells | Median occupied cells | Maximum occupied cells |
|---|---:|---:|---:|---:|---:|
| coarse_4x3 | 12 | 11 | 5581 | 32688 | 54963 |
| fine_8x5 | 40 | 30 | 15 | 11086 | 20860 |
| medium_6x4 | 24 | 19 | 914 | 18805 | 33863 |

Only occupied cells contribute to summaries and local variograms. The occupied-slot fraction is reported for every region in `spatial_subregion_feature_summary.csv` and the regional register embedded in the JSON.

## Regional terrain contrasts

| Scheme | Feature | Regions with data | Min region mean | Median region mean | Max region mean | Between-region SD of means | Median within-region SD |
|---|---|---:|---:|---:|---:|---:|---:|
| coarse_4x3 | elevation_mean_m | 11 | 52.1415 | 168.5180 | 399.1250 | 111.5242 | 50.4246 |
| coarse_4x3 | slope_mean_deg | 11 | 2.0789 | 3.9866 | 6.6141 | 1.4184 | 3.4308 |
| fine_8x5 | elevation_mean_m | 30 | 41.6407 | 129.1867 | 406.3299 | 99.5408 | 31.9897 |
| fine_8x5 | slope_mean_deg | 30 | 1.8925 | 3.5137 | 6.6296 | 1.5013 | 2.4395 |
| medium_6x4 | elevation_mean_m | 19 | 50.2504 | 139.6778 | 428.8890 | 128.0966 | 42.5857 |
| medium_6x4 | slope_mean_deg | 19 | 1.9354 | 3.9258 | 6.5552 | 1.4417 | 2.7185 |

These are descriptive comparisons. They do not constitute a formal test of spatial stationarity.

## Circular aspect summaries

Aspect direction is summarized using paired sine/cosine components. The script does not take arithmetic means of angle degrees. Near-zero regional mean resultant length is treated as an undefined mean direction.

| Scheme | Region | Valid paired cells | Mean direction (°) | Mean resultant length |
|---|---|---:|---:|---:|
| coarse_4x3 | r00_c00 | 5581 | 55.18 | 0.1323 |
| coarse_4x3 | r00_c01 | 34867 | 137.29 | 0.0799 |
| coarse_4x3 | r00_c02 | 42697 | 118.20 | 0.1061 |
| coarse_4x3 | r01_c00 | 13495 | 166.18 | 0.0561 |
| coarse_4x3 | r01_c01 | 32688 | 75.01 | 0.0807 |
| coarse_4x3 | r01_c02 | 51631 | 39.78 | 0.1173 |
| coarse_4x3 | r02_c00 | 11256 | 36.95 | 0.2451 |
| coarse_4x3 | r02_c01 | 45525 | 44.16 | 0.1360 |
| coarse_4x3 | r02_c02 | 7057 | 24.10 | 0.1246 |
| coarse_4x3 | r03_c00 | 54659 | 31.59 | 0.0989 |
| coarse_4x3 | r03_c01 | 17217 | 97.25 | 0.0112 |
| medium_6x4 | r00_c01 | 11758 | 162.18 | 0.1234 |
| medium_6x4 | r00_c02 | 5829 | 142.49 | 0.0539 |
| medium_6x4 | r00_c03 | 17463 | 128.90 | 0.1110 |
| medium_6x4 | r01_c00 | 4795 | 160.54 | 0.0940 |
| medium_6x4 | r01_c01 | 22322 | 110.23 | 0.0936 |
| medium_6x4 | r01_c02 | 33863 | 319.74 | 0.0245 |
| medium_6x4 | r01_c03 | 32918 | 73.28 | 0.1569 |
| medium_6x4 | r02_c00 | 2558 | 337.17 | 0.2070 |
| medium_6x4 | r02_c01 | 914 | 24.07 | 0.1897 |
| medium_6x4 | r02_c02 | 30146 | 78.01 | 0.0831 |
| medium_6x4 | r02_c03 | 18393 | 53.83 | 0.1424 |
| medium_6x4 | r03_c01 | 11144 | 44.41 | 0.1321 |
| medium_6x4 | r03_c02 | 27122 | 37.14 | 0.1281 |
| medium_6x4 | r03_c03 | 1095 | 85.35 | 0.2582 |
| medium_6x4 | r04_c00 | 22757 | 23.31 | 0.2102 |
| medium_6x4 | r04_c01 | 31266 | 48.80 | 0.1321 |
| medium_6x4 | r04_c02 | 1726 | 20.44 | 0.0601 |
| medium_6x4 | r05_c00 | 22335 | 37.30 | 0.0486 |
| medium_6x4 | r05_c01 | 18269 | 65.76 | 0.0152 |
| fine_8x5 | r00_c01 | 3343 | 128.97 | 0.1435 |
| fine_8x5 | r00_c02 | 1809 | 265.85 | 0.1300 |
| fine_8x5 | r00_c03 | 296 | 248.77 | 0.1103 |
| fine_8x5 | r00_c04 | 8881 | 127.65 | 0.1012 |
| fine_8x5 | r01_c01 | 11734 | 85.85 | 0.0865 |
| fine_8x5 | r01_c02 | 18008 | 115.84 | 0.1037 |
| fine_8x5 | r01_c03 | 18915 | 165.21 | 0.0953 |
| fine_8x5 | r01_c04 | 20159 | 99.11 | 0.1264 |
| fine_8x5 | r02_c00 | 2189 | 327.06 | 0.0696 |
| fine_8x5 | r02_c01 | 13640 | 177.88 | 0.1050 |
| fine_8x5 | r02_c02 | 10438 | 78.14 | 0.0973 |
| fine_8x5 | r02_c03 | 20860 | 2.36 | 0.1310 |
| fine_8x5 | r02_c04 | 17581 | 55.43 | 0.1693 |
| fine_8x5 | r03_c02 | 5916 | 78.05 | 0.1389 |
| fine_8x5 | r03_c03 | 20850 | 68.56 | 0.0828 |
| fine_8x5 | r03_c04 | 6340 | 54.39 | 0.1290 |
| fine_8x5 | r04_c01 | 170 | 28.63 | 0.3955 |
| fine_8x5 | r04_c02 | 16077 | 40.33 | 0.1573 |
| fine_8x5 | r04_c03 | 14002 | 35.72 | 0.1273 |
| fine_8x5 | r04_c04 | 11 | 218.23 | 0.5127 |
| fine_8x5 | r05_c00 | 5000 | 27.11 | 0.2874 |
| fine_8x5 | r05_c01 | 12695 | 44.43 | 0.1866 |
| fine_8x5 | r05_c02 | 15370 | 51.24 | 0.1073 |
| fine_8x5 | r05_c03 | 513 | 56.32 | 0.0643 |
| fine_8x5 | r06_c00 | 18138 | 11.58 | 0.1582 |
| fine_8x5 | r06_c01 | 20860 | 51.80 | 0.1042 |
| fine_8x5 | r06_c02 | 6041 | 95.86 | 0.0152 |
| fine_8x5 | r07_c00 | 10165 | 56.10 | 0.0344 |
| fine_8x5 | r07_c01 | 16138 | 57.32 | 0.0255 |
| fine_8x5 | r07_c02 | 534 | 32.36 | 0.0410 |

## Local variogram coverage

- Local region/surface/direction groups with at least one estimate meeting the pair threshold: **720/720**
- Total local variogram records: **8,640**
- Review individual lag pair counts, valid-pair fractions and pair-midpoint coordinates in `local_spatial_variograms.csv`.
- Low pair coverage at long lags must not be interpreted as evidence of a sill or spatial independence.

## Interpretation safeguards

- The grid is partitioned by row/column coordinates, but only source cells actually present in the feature table are analysed. Empty slots are not treated as dry, zero-valued or observed.
- Partition layouts are sensitivity views, not validation folds and not approved block widths.
- Local variograms are exploratory Matheron estimates. They are reported with pair counts, pair coverage and pair-midpoint summaries; no automatic sill or range is declared.
- Pair composition can vary with lag even within a region. Inspect midpoint shifts and coverage before comparing local curves.
- Global trend residuals are used only for sensitivity diagnostics. Any model transformation must be fitted on training data only after valid labels and splits exist.
- This script does not use flood labels. It cannot establish spatial independence of target labels or model residuals.
- The frozen 72-hour supervised objective remains subject to the Task 1 label and independent-event readiness gates.

## Outputs

- `reports/phase4/spatial_subregion_feature_summary.csv`
- `reports/phase4/spatial_subregion_aspect_summary.csv`
- `reports/phase4/local_spatial_variograms.csv`
- `reports/phase4/local_spatial_variogram_summary.csv`
- `data/processed/ml/spatial_nonstationarity_assessment.json`

## Reproducibility

```bash
python scripts/phase4/06_assess_spatial_nonstationarity.py
```

No labels, modelling datasets, imputations, split assignments or models were created or modified.
