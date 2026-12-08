---
date: 3 December 2026
subtitle: NigeriaFloodWatch \| Lokoja, Kogi State, Nigeria \| Phase 2
  --- Flood Evidence Integration
title: Flood Evidence Processing Log
---

# Flood Evidence Processing Log

**Project repository:**
https://github.com/Code-blize/nigeria-flood-watch\
**Prepared:** 3 December 2026\
**Scope:** Consolidated record of work evidenced to date.

## 1. Purpose and scope

This log records the flood evidence identified for the Lokoja pilot,
metadata and verification work completed, processing decisions, known
limitations, and outstanding integration work. It does not mark
unperformed tasks as complete.

## 2. Event register

### LOKOJA_FLOOD_2018

Riverine flood in Lokoja. Copernicus Emergency Management Service
activation EMSR314, AOI 02, Delineation v1. The observed flood layer
contains 1,509 polygons.

-   Post-event COSMO-SkyMed acquisition: 20 September 2018, 05:25 UTC, 5
    m.
-   Pre-event Sentinel-2 acquisition: 23 January 2018, 09:53 UTC.
-   Exact flood onset and end dates are unknown.
-   The satellite acquisition date is not a confirmed flood onset date.

### LOKOJA_FLOOD_2012_VALIDATION

Historical DFO observed-flood raster for Lokoja from the Leeds dataset.
The broad imagery period is 15 September--29 October 2012. Separate
return-period model outputs and aggregated model products are also
available.

-   Individual pixel observation dates are unavailable.
-   Modelled return-period scenarios must not be treated as observed
    flood extents.

## 3. Evidence inventory

The master inventory contains 26 source groups. The evidence
classification register contains 24 entries; `EMSR314_Physiography` and
`Lokoja_LGA_Boundary` are the two additional supporting records. This
difference is intentional.

  -----------------------------------------------------------------------
  Source group            Available evidence      Important limitation
  ----------------------- ----------------------- -----------------------
  EMSR314                 AOI, observed-event     Observed-event layer
                          polygons, image         has 1,509 features.
                          footprints,             Exact flood onset and
                          hydrography, built-up   end dates are unknown.
                          areas, transportation,  
                          facilities and          
                          physiography            

  CHIRPS v3               September 2018 rainfall Monthly raster exactly
                          products; daily         matches the pixel-wise
                          accumulations and       sum of 30 daily
                          monthly raster          rasters. Original daily
                                                  product variant remains
                                                  unverified.

  GloFAS                  Daily average discharge Exact release/version
                          archives for 2015--2020 unresolved. September
                          and September 2018      archive spans 2
                                                  September--1 October
                                                  2018 and matches
                                                  corresponding annual
                                                  archive values.

  Leeds / DFO             Lokoja observed-flood   Individual observation
                          raster and              dates unavailable. DFO
                          analysis-area boundary  zero values may mean
                                                  dry or unobserved.

  Leeds model outputs     Six global flood model  Model outputs are
                          outputs, nominal        scenarios, not observed
                          100-year and 25-year    floods.
                          scenarios, and          `SSBN_Lokoja_20y.tif`
                          aggregated model        is a 20-year output
                          agreement raster        despite being in the
                                                  nominal 25-year folder.

  Sentinel-1              Two local samples,      Acquisition date and
                          4,005 × 4,004, VV/VH    original/recovered file
                          bands, EPSG:32632, 10 m lineage unverified.

  SRTM / NASADEM          Elevation, slope and    Approximately 30 m
                          aspect raster, 1,340 ×  grid; local product
                          1,337, EPSG:4326        lineage unresolved.

  OSM                     Lokoja roads GeoJSON,   Snapshot date and
                          500 features            completeness unknown.

  Lokoja LGA boundary     One polygon, EPSG:32632 Boundary provenance
                                                  unverified.
  -----------------------------------------------------------------------

## 4. Metadata and verification completed

-   Event register, evidence classification, spatial/temporal metadata,
    missing-evidence register and 26-record flood evidence inventory
    created.
-   Source identity and URL verification registers created for all 26
    sources. Official product/documentation URLs were verified where
    available; original download URLs remain unverified.
-   Technical inspection recorded for 23 raster records and 9 GRIB
    files, including CRS, dimensions, bands, resolution, bounds and
    selected product metadata.
-   Source-event association register contains 26 records. Temporal
    uncertainty register contains 12 records and passed its audit.
-   Source metadata register updated for CHIRPS September 2018, GloFAS
    September 2018 and GloFAS 2015--2020. A pre-update backup was
    retained. Temporal QA passed.

## 5. Spatial findings already established

The Lokoja LGA boundary was inspected in EPSG:32632 and transformed to
EPSG:4326. Its geographic bounds are approximately 6.1131°--6.7921° E
and 7.7303°--8.7388° N.

  ------------------------------------------------------------------------
  Raster                CRS / grid               Approximate LGA footprint
                                                                   overlap
  --------------------- --------------------- ----------------------------
  CHIRPS monthly        EPSG:4326; 0.05°; 8 ×                       15.90%
                        8                     

  Sentinel-1 sample     EPSG:32632; 10 m;                           13.91%
                        4,005 × 4,004         

  SRTM combined         EPSG:4326;                                  13.81%
                        approximately 30 m;   
                        1,340 × 1,337         

  Leeds DFO Lokoja      EPSG:4326;                                  55.29%
                        approximately 90 m;   
                        1,370 × 1,272         
  ------------------------------------------------------------------------

**Qualification:** These are approximate polygon-area overlap ratios
based on raster rectangular footprints, not valid-pixel coverage. They
were calculated against the full LGA boundary, not the Leeds analysis
area or EMSR314 AOI.

## 6. Licence and attribution position

The Leeds validation dataset (DOI
[10.5518/340](https://doi.org/10.5518/340)) and aggregated model dataset
(DOI [10.5518/96](https://doi.org/10.5518/96)) were identified as CC BY
4.0. OpenStreetMap attribution requirements were identified through its
[copyright page](https://www.openstreetmap.org/copyright).

Do not infer licences for sources whose terms remain unverified. Retain
source-specific licence status and uncertainty notes in the metadata
register.

## 7. Unresolved issues and limitations

1.  2018 flood onset and end dates are unknown.
2.  Sentinel-1 acquisition date, file lineage and relationship between
    original and recovered rasters are unverified.
3.  CHIRPS original daily product variant remains unverified.
4.  GloFAS retrieval scripts specify `system_version=version_4_0`,
    LISFLOOD, consolidated and `time_mean`. The independent GRIB audit
    records GRIB2/product metadata but no explicit GloFAS release label;
    v4.0 is request-side provenance, not GRIB-confirmed release identity.
    The 2015-2020 script may reuse pre-existing ZIPs, and no per-file CDS
    request receipts are retained. The September archive spans validity
    dates 2018-09-02 to 2018-10-01, not calendar September.
5.  Leeds DFO individual pixel dates are unavailable; zero values may
    represent dry or unobserved pixels.
6.  OSM extraction date and completeness are unknown.
7.  SRTM/NASADEM local product lineage and Lokoja LGA boundary
    provenance are unresolved.
8.  The 12-record missing-evidence register uses some grouped
    related-source labels that do not exactly match canonical source
    names.
9.  Leeds model outputs are return-period scenarios, not observed flood
    extents; `SSBN_Lokoja_20y.tif` retains its 20-year qualification.

## 8. Processing safeguards and decisions

-   Preserve original downloads under `data/raw`; do not overwrite raw
    evidence.
-   Write cleaned, clipped, reprojected or resampled products to
    separate working/processed locations.
-   Preserve source identifiers, original attributes and
    source-to-output traceability.
-   Keep observed flood extent, rainfall, discharge, terrain and
    modelled scenarios as distinct evidence types.
-   Do not infer flood onset from an image acquisition date or treat
    modelled return-period maps as observations.
-   Record the method, parameters, CRS transformations, resampling and
    output paths for every processing operation.

## 9. Workflow status

  -----------------------------------------------------------------------
  Step                                Status evidenced
  ----------------------------------- -----------------------------------
  Steps 1--3: event definition,       Completed to the extent documented
  inventory and source metadata       in existing registers and audits.

  Step 4: inspect and validate each   Technical inspections exist; a
  layer                               complete layer-by-layer validation
                                      deliverable is not yet recorded.

  Step 5: standardize and preserve    Not yet recorded as completed.
  raw evidence                        

  Step 6: clip and assess spatial     Initial LGA footprint comparisons
  coverage                            completed for four rasters.
                                      AOI-specific and valid-pixel
                                      coverage remain outstanding.

  Step 7: event and temporal          Temporal metadata and event
  alignment                           associations documented; direct
                                      event-to-GloFAS alignment remains
                                      outstanding.

  Step 8: integrate evidence for      Not yet recorded as completed.
  analysis                            

  Step 9: validate integrated outputs Not yet recorded as completed.

  Step 10: record workflow            This log records work evidenced so
                                      far. Update it as processing and
                                      integration proceed.
  -----------------------------------------------------------------------

## 10. Existing project records

### Core registers

-   `event_register.csv`
-   `evidence_classification.csv`
-   `source_spatial_temporal_metadata.csv`
-   `missing_evidence_register.csv`
-   `flood_evidence_inventory.csv`
-   `source_metadata_register.csv`
-   `source_identity_verification.csv`
-   `source_url_verification.csv`
-   `source_event_association.csv`
-   `temporal_uncertainty_register.csv`

### Technical records

-   `product_raster_technical_specs.csv`
-   `product_grib_technical_specs.csv`
-   `product_version_grib_metadata.csv`
-   `product_version_metadata_files.csv`
-   `product_specification_comparison.csv`
-   `inventory_unmatched_metadata.csv`

### Relevant scripts

-   `build_flood_evidence_inventory.py`
-   `build_source_identity_verification.py`
-   `build_source_url_register.py`
-   `inspect_product_technical_specs.py`
-   `audit_product_version_metadata.py`
-   `update_product_specification_comparison.py`
-   `build_event_association_register.py`
-   `build_temporal_uncertainty_register.py`
-   `update_temporal_metadata_register.py`

## 11. Reproducibility note

This narrative log does not replace raw source files, CSV registers,
scripts or command outputs. Full reproduction of later integration
requires recording exact commands, software versions, parameters and
output paths.
