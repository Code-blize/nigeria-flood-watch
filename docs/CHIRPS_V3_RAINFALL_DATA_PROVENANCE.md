# Task 5A — CHIRPS Rainfall Data Documentation

**Status:** Action 3 passed; Action 4 documentation prepared  
**Study area:** Lokoja, Kogi State, Nigeria  
**Reference period:** 1981-01-01 to 2010-12-31

## 1. Dataset identity and lineage

| Field | Recorded value |
|---|---|
| Dataset | CHIRPS version 3 daily reanalysis |
| Google Earth Engine collection | `UCSB-CHC/CHIRPS/V3/DAILY_RNL` |
| Daily variant | `DAILY_RNL` (`rnl`) |
| Band | `precipitation` |
| Units | mm/day |
| Temporal coverage audited | 1981-01-01 through 2010-12-31, inclusive |
| Expected daily records | 10,957 |
| Audited daily bands | 10,957 |
| Five-year chunks passed | 6 of 6 |
| Missing / duplicate / unexpected dates | None reported by the passing audit |

The daily RNL series is derived from CHIRPS v3 pentadal totals. ERA5 daily precipitation is used to distribute each five-day CHIRPS total across its constituent days. It is therefore a temporal disaggregation of a pentadal rainfall estimate, not an independent daily station-blended product. RNL and SAT share the same pentadal CHIRPS total but can allocate rainfall differently among days.

Daily band labels use the consistent date convention supplied by CHIRPS. The date is a UTC calendar-day label for the ERA5-based disaggregation; it must not be interpreted as a uniform local observation window for every station contributing to the pentadal CHIRPS estimate.

## 2. Completeness and missing-date record

The local raster audit reports:

- Expected daily observations: **10,957**
- GeoTIFF bands read: **10,957**
- Five-year chunks passing validation: **6/6**
- Overall audit status: **PASS**

No missing dates, duplicate dates, or unexpected dates were reported by the date-completeness checks. The six raster chunks cover 1981–1985, 1986–1990, 1991–1995, 1996–2000, 2001–2005, and 2006–2010.

Audit outputs are stored in:

`data/raw/chirps/v3_rnl_climatology_1981_2010/`

- `chirps_v3_rnl_1981_2010_raster_audit.json`
- `chirps_v3_rnl_1981_2010_raster_audit.csv`
- `chirps_v3_rnl_1981_2010_band_index.csv`

## 3. Preliminary/final status and historical availability

The selected collection is **DAILY_RNL (reanalysis)**. It must not be labelled as the operational CHIRPS Preliminary daily product or as an as-issued historical Preliminary archive.

CHIRPS v3 provides two daily disaggregation variants:

- `rnl`: uses ERA5 daily precipitation and is available from 1981 onward.
- `sat`: uses NASA IMERG Late V07 daily precipitation and is available from 1998 onward.

CHC documentation states that the current operational CHIRPS Preliminary daily product uses the IMERG-based `sat` disaggregation; Preliminary products are replaced by the corresponding Final product when available. The RNL archive used here is the ERA5-based reanalysis series. Accordingly, the 1981–2010 RNL record is suitable as a consistent retrospective reference series, but it is not evidence that these exact v3 rainfall values were available to an operational model in 2012 or 2018.

**Modelling restriction:** Do not present CHIRPS v3 RNL values as strictly as-issued 2012/2018 predictors. For historical hindcast experiments, mark the v3 RNL features as retrospective/reanalysis inputs. Any strict issue-time experiment must use a data vintage demonstrably available by the historical feature cutoff.

## 4. Native spatial resolution and exported Lokoja grid

CHIRPS v3 is distributed on a **0.05° grid**. The Google Earth Engine catalogue reports a nominal pixel size of approximately **5,566 m**. This is a rainfall grid of roughly 5.6 km, not a 100 m rainfall observation grid.

The exported Lokoja reference rasters use the existing local grid:

- CRS: `EPSG:4326`
- Dimensions: `8 × 8` pixels
- Affine transform: `[0.050000228714092564, 0, 6.550029961546126, 0, -0.050000228714092564, 8.00003659425481]`
- Number of spatial cells: 64

The daily RNL product's 0.05° grid spacing should not be interpreted as independent 0.05° detail in the ERA5 temporal-disaggregation input. CHC states that ERA5 is approximately 0.25° and is resampled to the CHIRPS 0.05° grid for daily disaggregation.

## 5. Transfer to the 100 m modelling grid

The project model specification defines 100 m prediction cells in `EPSG:32632`. The CHIRPS source cells are much coarser. Aligning rainfall to the 100 m grid is a grid-transfer operation; it does **not** create new 100 m rainfall information.

**Recommended transfer rule for rainfall features:** sample the native CHIRPS raster at each 100 m model-cell centroid using nearest-neighbour/source-cell lookup, or perform an equivalent nearest-neighbour reprojection to the exact 100 m model-grid template. Use the same method for every daily rainfall raster and every rolling accumulation. Retain the source dataset, source date/window, source pixel identifier where practical, and native 0.05° resolution in the feature metadata.

A number of adjacent 100 m model cells will therefore inherit the same CHIRPS source-cell value. This is expected. Do not describe the resulting feature as having 100 m spatial resolution, and do not apply bilinear interpolation merely to make the raster appear finer. If an area-weighted method is adopted later, document and validate it as a different transfer rule.

The exact 100 m target-grid transform and dimensions must come from the project's authoritative model-grid template at feature-generation time; they are not inferred from the CHIRPS export grid.

## 6. Feature use and availability notes

- Daily rainfall values are in `mm/day`.
- Rolling accumulation windows must end no later than the feature cutoff / prediction time.
- Rolling totals must be calculated from the daily RNL series with the date labels documented above.
- Daily RNL is a temporal disaggregation of pentadal rainfall. Daily event timing and daily extremes have greater uncertainty than the pentadal totals; CHC recommends pentadal or monthly totals where the research question permits.
- The 1981–2010 record may be used as a retrospective climatological reference. Its existence does not make the v3 RNL archive an as-issued historical predictor for 2012 or 2018.

## 7. Source references

1. Climate Hazards Center, **CHIRPS v3 product page**: https://www.chc.ucsb.edu/data/chirps3
2. Climate Hazards Center, **CHIRPS v3 Daily README**: https://data.chc.ucsb.edu/products/CHIRPS/v3.0/daily/readme.txt
3. Google Earth Engine Data Catalog, **CHIRPS v3 DAILY_RNL**: https://developers.google.com/earth-engine/datasets/catalog/UCSB-CHC_CHIRPS_V3_DAILY_RNL

Documentation checked: 2026-12-07.
