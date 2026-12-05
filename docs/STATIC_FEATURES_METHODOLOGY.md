# Static Feature Dataset — Lokoja Pilot

**Status:** First-version static feature dataset generated  
**Created (UTC):** 2026-12-05T17:40:41.037464+00:00  
**Prediction unit:** 100 m grid cell  
**Grid cells:** 320,626  
**Processing CRS:** EPSG:32632

## Scope decision

The first-version static feature table includes elevation, slope, circularly encoded aspect and distance to the selected HydroRIVERS channel network.

HAND (relative elevation) and flow accumulation are deferred. The available DEM extends 5 km beyond the prediction grid. Edge-outlet routing treats valid DEM boundary cells as outlets, and the current extent has not been demonstrated to contain complete upstream contributing areas. Producing these features now could create misleading values. A separate drainage-proximity feature is not produced because it would duplicate channel distance or depend on the deferred terrain-derived drainage network.

## Input sources

| Input | Source | Native / working resolution |
|---|---|---|
| Elevation | NASA/USGS SRTM V3 / SRTM Plus; Earth Engine collection USGS/SRTMGL1_003 | 1 arc-second (~30 m); exported at 30 m |
| Slope | Horn 3x3 derivative from the projected elevation raster | 30 m |
| Aspect | Horn 3x3 derivative from the same elevation raster | 30 m |
| River network | HydroRIVERS v1.0 Africa, subset intersecting exact 5 km grid buffer | 15 arc-seconds (~500 m) |

The legacy three-band elevation/slope/aspect raster is not used for modelling because its derivative settings were undocumented. Slope and aspect were recomputed consistently from the wider elevation raster.

## Aggregation to 100 m grid

Grid polygons were rasterized onto the 30 m raster using pixel-centre assignment (all_touched=False). Each 30 m source pixel is assigned to the grid cell containing its centre. This is a pixel-centre sampling method, not fractional-area zonal statistics.

- Elevation: mean and minimum of valid assigned pixels.
- Slope: arithmetic mean of valid assigned pixels.
- Aspect: mean sine and cosine of directions; circular mean and resultant length are also reported. Flat pixels have undefined aspect and are excluded.
- River distance: previously validated centroid-to-nearest-channel distance joined by cell_id.

## Included features

| Feature | Unit | Method |
|---|---|---|
| elevation_mean_m | m | Mean SRTM elevation in each cell |
| elevation_min_m | m | Minimum SRTM elevation in each cell |
| slope_mean_deg | degrees | Mean Horn 3x3 slope |
| aspect_sin_mean | dimensionless | Mean sine of aspect |
| aspect_cos_mean | dimensionless | Mean cosine of aspect |
| aspect_circular_mean_deg | degrees clockwise from north | Circular mean from sine/cosine |
| aspect_resultant_length | 0–1 | Magnitude of mean aspect vector |
| distance_to_hydrorivers_channel_m | m | Centroid-to-nearest selected HydroRIVERS line |

Sample-count fields (elevation_sample_count, slope_sample_count, aspect_sample_count) are QA/support fields, not primary predictors.

## Coverage and missing data

Exact coverage counts are in data/processed/ml/features/static/static_feature_coverage_report.json. The build requires one row per grid cell, unique cell IDs, complete elevation/slope/river-distance values, nonnegative river distance, and slope in [0, 90] degrees. Aspect may be missing where all assigned terrain samples have undefined aspect (flat terrain) or no stable circular resultant. Missing aspect is not replaced with zero.

## HydroRIVERS limitations

HydroRIVERS is a regional-scale mapped river network, not a complete local inventory of all minor waterways. The feature measures distance to the nearest mapped HydroRIVERS reach in the selected local candidate network, not distance to every real-world waterway or water edge. Copernicus overlap provides spatial consistency evidence, not proof of complete channel coverage or centreline positional accuracy.

## Deferred features

| Feature | Status | Reason |
|---|---|---|
| relative_elevation_m / HAND | Deferred | Requires defensible drainage mask and complete flow paths |
| flow_accumulation | Deferred | Current DEM buffer may truncate upstream contributing areas |
| drainage_proximity | Not separately produced | Redundant with channel distance or dependent on deferred drainage network |

These are explicit scope decisions, not zero-valued features.

## Reproducibility

Processing script: scripts/phase3/13_build_static_grid_feature_dataset.py

Outputs:
- data/processed/ml/features/static/static_grid_features.csv
- data/processed/ml/feature_dictionary.csv
- data/processed/ml/features/static/static_feature_coverage_report.json
- docs/STATIC_FEATURES_METHODOLOGY.md
