# GloFAS Candidate Cell — Upstream-Area Context

## Purpose

Add the existing HydroBASINS upstream-area attributes to the seven already-selected GloFAS candidate grid points. This is a join against completed repository outputs; it does not rerun GloFAS extraction, the point-in-polygon tests, or the river overlay.

## Results

- Seven GloFAS candidate points retained.
- Five points intersect one of the two existing target HydroBASINS polygons and inherit that polygon's basin-level attributes.
- Two points (`cell_25` and `cell_32`) do not intersect a polygon in the exported 297-feature HydroBASINS network. Their `UP_AREA` values are left blank rather than inferred from the nearest named river.

| GloFAS cell(s) | Existing HydroBASINS point match | `UP_AREA` (km²) | `SUB_AREA` (km²) |
|---|---|---:|---:|
| `cell_4`, `cell_11`, `cell_18` | `1060909890` — Target A | 1,730,224.9 | 2,639.8 |
| `cell_14`, `cell_19` | `1060909900` — Target B | 338,967.7 | 3,764.9 |
| `cell_25`, `cell_32` | No match in exported 297-feature network | Not assigned | Not assigned |

Both target polygons have `NEXT_DOWN = 1060022420` and `MAIN_BAS = 1060022420` in the existing combined HydroBASINS attribute export.

## Interpretation rules

1. `UP_AREA` is the total directly connected upstream area from the headwaters to the HydroBASINS polygon location, including the polygon. `SUB_AREA` is the area of that individual polygon. Both are in km².
2. These are **HydroBASINS polygon-level** measures. They are not individual GloFAS grid-cell catchment areas and must not be presented as discharge-cell-specific drainage areas.
3. `Target A` and `Target B` are retained as neutral labels. The repository's spatial review does not establish that the two target basins correspond definitively and respectively to the Niger and Benue.
4. The `nearest_named_hydrography` field is retained as a proximity result only. It does not prove hydrological connectivity or identify the river carrying the GloFAS value.
5. The two unmatched Group C cells are not declared to be outside the wider drainage system. They are simply outside the exported 297-feature network at their point locations.
6. The GloFAS grid is 0.05° × 0.05° (approximately 5.5 km spacing). This is coarse hydrological context, not ward-scale discharge information.

## Repository inputs reused

- `data/processed/spatial_verification/lokoja_spatial_verification_inventory.csv`
- `data/processed/hydrobasins_combined_upstream_attributes_lokoja.csv`
- `data/processed/glofas/glofas_hydrological_network_inventory.csv` (supporting context already included in the spatial inventory)

## New output

- `data/processed/glofas/glofas_candidate_upstream_area_context.csv`

## Reproducibility script

Place `build_glofas_upstream_area_context.py` at:

`scripts/phase3/14_build_glofas_upstream_area_context.py`

Then run from the repository root:

```bash
python scripts/phase3/14_build_glofas_upstream_area_context.py
```

The script reads only the two repository inputs listed above and writes the new CSV. It validates the seven-cell inventory, checks that each matched basin ID exists exactly once as a target-basin record, and refuses to assign an arbitrary basin if a point has multiple recorded matches.

## Source definition

HydroBASINS technical documentation defines `UP_AREA` as total upstream area (km²), accumulated from headwaters to the polygon location, including the polygon; `SUB_AREA` is the individual polygon area (km²). See the [HydroBASINS v1c technical documentation](https://data.hydrosheds.org/file/technical-documentation/HydroBASINS_TechDoc_v1c.pdf) and the [HydroSHEDS HydroBASINS product page](https://www.hydrosheds.org/products/hydrobasins).
