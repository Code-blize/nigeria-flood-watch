# Task 5 — Dynamic feature outputs (rainfall)

## Included outputs

- `data/processed/ml/features/dynamic/rainfall/chirps_v3_rnl_201809/`
  - Four 30-band GeoTIFFs: `rain_1d_mm`, `rain_3d_mm`, `rain_7d_mm`, and `rain_14d_mm`.
  - `rainfall_dynamic_layer_manifest.csv` describes each native-grid layer.
- `data/processed/ml/feature_dictionary.csv`
  - Updated master feature dictionary: existing static entries retained and four dynamic rainfall entries added. The file includes temporal-window and availability columns.
- `data/processed/ml/dynamic_feature_availability_2018.csv`
  - One row per rainfall feature and September 2018 band date (120 rows), retaining rolling-window dates and the earlier issue-time availability assessment.

## Raster checks

The four layers were extracted from `chirps_recalculated_accumulations_201809.zip` and checked during packaging:

- 30 bands per layer, with band labels `20180901` through `20180930`.
- Each layer is 8 x 8 pixels in EPSG:4326 on the existing CHIRPS source grid.
- All 64 source-grid cells are valid in every band; values are finite.
- Band date is the final inclusive date of each trailing accumulation window.
- Units are millimetres accumulated over the stated window.

The 100% valid-cell figure refers only to the 8 x 8 rainfall source grid. It does not mean the whole Lokoja LGA or every 100 m modelling cell has been covered.

## Temporal availability decision

The feature layers use CHIRPS v3 DAILY_RNL. This is a later historical reanalysis vintage and must not be treated as an operationally available September 2018 predictor. The `dynamic_feature_availability_2018.csv` therefore marks all v3 RNL rows as retrospective-only for the hypothetical issue time `2018-09-17T05:25:00Z`.

The earlier CHIRPS v2 Preliminary daily archive review is retained in the availability table as a **conditional candidate**, not as a confirmed as-issued vintage. HTTP `Last-Modified` values do not prove first publication or actual ingestion time. Do not promote these candidates to strict hindcast predictors without that evidence.

For the hypothetical 2018-09-17 05:25 UTC issue time, the latest supported rainfall endpoint in the earlier cutoff review was 2018-09-10. Candidate windows are:

| Feature | Window start | Window end |
|---|---|---|
| `rain_1d_mm` | 2018-09-10 | 2018-09-10 |
| `rain_3d_mm` | 2018-09-08 | 2018-09-10 |
| `rain_7d_mm` | 2018-09-04 | 2018-09-10 |
| `rain_14d_mm` | 2018-08-28 | 2018-09-10 |

These windows satisfy the date cutoff. The v3 RNL data vintage itself is still retrospective-only; satisfying the date cutoff does not prove product availability.

## Exclusions and deferrals

- `rain_30d_mm`: excluded from the approved feature set. The required 30-day source span and a validated accumulation were not established for the selected cutoff.
- Rainfall climatological anomaly: deferred. The 1981-2010 CHIRPS v3 DAILY_RNL baseline has now been downloaded and audited (10,957 bands; six of six chunks passed), but anomaly values/layers have not been calculated. The baseline's reanalysis vintage is also retrospective for 2018.
- Sentinel-1 VV/VH, VV/VH ratio, pre-event change, and independent surface-water indicator: no predictor layers are generated under the decision to leave Sentinel-1 exploratory and exclude it from time-dependent training. Do not infer or assign acquisition times to the local sample.
- 2012: do not backfill Sentinel-1 observations from later years.

## Spatial transfer to the model grid

These outputs intentionally retain the original 8 x 8 CHIRPS grid (approximately 0.05 degrees, about 5.6 km). The selected model grid is 100 m in EPSG:32632, but resampling the coarse rainfall rasters does not create 100 m rainfall information. The later sample-building step should assign the rainfall value from the source cell covering each model-cell centroid using a documented nearest-neighbour/source-cell lookup. Store the source rainfall cell ID or row/column with the sampled value. Do not report native rainfall resolution as 100 m.

## Task 5 status

These files provide the retained retrospective rainfall layers, dynamic dictionary additions, and dated feature availability table. They do not establish an operationally valid 2018 rainfall predictor. Strict training eligibility remains conditional on source-vintage availability evidence and the prediction-time cutoff.
