# NigeriaFloodWatch — Model Design

**Status:** Draft — Phase 3, Task 1  
**Pilot area:** Lokoja LGA, Kogi State, Nigeria

## 1. Prediction unit

The model's spatial prediction unit will be a **100 m × 100 m grid cell** in EPSG:32632 (WGS 84 / UTM zone 32N).

The model will produce cell-level estimates. For reporting, cell estimates can later be summarised to ward boundaries once an authoritative ward-boundary dataset has been obtained and checked.

## 2. Why 100 m

Two candidate resolutions were compared using the Lokoja LGA boundary, the provisional EMSR314 local analysis extent and the 2018 observed flood polygons.

| Measure | 100 m | 250 m |
|---|---:|---:|
| Grid cells intersecting Lokoja LGA | 320,626 | 51,903 |
| Cells with at least 50% of their area inside the LGA | 318,123 | 50,886 |
| Cells intersecting the EMSR314 local analysis extent | 22,771 | 3,747 |
| Cells overlapping the 2018 flood polygons | 5,499 | 1,067 |
| Cells with at least 10% overlap with 2018 flood polygons | 4,963 | 929 |

The 2012 DFO observed-flood raster has an approximate native resolution of 90 m. A 100 m grid is therefore closer to the spatial scale of this historical evidence than a 250 m grid. It also retains more local detail in the 2018 mapped flood extent.

The 100 m grid is a modelling unit, not a claim that every predictor has 100 m information. CHIRPS rainfall and GloFAS discharge are much coarser; their values will be shared across multiple grid cells where appropriate. Resampling them does not create finer information.

## 3. Study extent and evidence coverage

The candidate grids were generated over the full Lokoja LGA boundary:

- `data/processed/lokoja_lga_boundary.geojson`

The EMSR314 local analysis extent is a separate, provisional event-mapping area:

- `data/processed/lokoja_local_analysis_extent.geojson`
- Reported area: approximately 947.54 km².

The 2018 flood polygons are:

- `data/processed/lokoja_2018_flood_extent.geojson`

The EMSR314 extent does not cover the full LGA. Cells outside the mapped or assessed coverage must not automatically be labelled as non-flooded. The cell-overlap counts above are geometric coverage checks only; they are not final target labels.

## 4. Grid specification

| Property | Decision |
|---|---|
| Prediction unit | Grid cell |
| Cell dimensions | 100 m × 100 m |
| Cell area | 10,000 m² (1 hectare) |
| CRS | EPSG:32632 |
| Grid origin X | 182,000 m |
| Grid origin Y | 855,100 m |
| Stable cell ID | `g100_r{row}_c{col}` |
| Grid-generation script | `scripts/phase3/01_compare_candidate_grids.py` |
| Candidate output | `data/processed/ml/candidate_grids/grid_100m.gpkg` |

The comparison script also creates the 250 m alternative and the summary table `data/processed/ml/candidate_grids/candidate_grid_comparison.csv`.

## 5. Decisions still required before sample construction

1. Decide how to treat cells intersecting the LGA boundary (for example, retain all intersecting cells with an area-coverage field, or apply a documented minimum-coverage threshold).
2. Confirm the final modelling mask/AOI. The EMSR314 event extent is provisional and must not be mistaken for the permanent flood-risk prediction boundary.
3. Obtain and validate ward boundaries before producing ward-level summaries.
4. In the target-definition task, determine which cells are actually observed/assessed by each historical flood source. Do not convert uncovered cells into dry labels.

## 6. Current decision

**Selected working resolution: 100 m.**

The grid-cell prediction unit and working resolution are selected for Phase 3 dataset design. The spatial mask, edge-cell rule and ward reporting boundaries remain to be finalised before the training sample universe is frozen.