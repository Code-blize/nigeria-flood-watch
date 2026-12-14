# EMSR314 2018 Assessed-Mask Audit

**Status:** `GEOMETRY_AUDIT_PASS_CANDIDATE_MASK_READY_FOR_REVIEW`

## Coverage geometry

- AOI area: **947.541 km²**
- COSMO-SkyMed image footprint coverage: **99.554%**
- Explicit Not Analysed coverage: **0.441%**
- Unclassified AOI gap: **0.005%**
- Derived assessed mask: **99.554%**
- Flood polygon area outside derived mask: **0.000447%**
- Flood polygon source: `data/processed/ml/derived/emsr314_2018_flood_polygons_repaired.gpkg`

## Cell audit

- Grid cells: **320,626**
- Positive candidates (5% / 10% / 25% overlap): **5,176 / 5,009 / 4,550**
- Assessed-not-flooded candidates (at least 90% coverage): **17,007**
- Unknown at 10% threshold: **298,610**

## Geometry checks

- PASS — `cosmo_source_id_2_present`
- PASS — `image_footprint_present`
- PASS — `not_analysed_polygon_present`
- PASS — `aoi_covered_by_image_or_explicit_not_analysed_area`
- PASS — `mapped_flood_extent_inside_assessed_mask`
- PASS — `valid_assessed_area_nonzero`

## Interpretation

The derived mask is the overlap of the EMSR314 AOI with the COSMO-SkyMed image footprint, excluding areas explicitly marked Not Analysed. A candidate dry label is retained only when at least 90% of the cell is in that assessed mask and the cell has no mapped flood overlap. These labels are candidates until the geometry checks pass and the product interpretation is accepted in the project evidence register. The 17 September 2018 prediction time remains hypothetical; it is not an observed operational forecast issuance.

## Reproducibility

```bash
python scripts/phase3/18_assess_emsr314_assessment_mask.py
```
