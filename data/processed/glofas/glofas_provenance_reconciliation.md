# GloFAS Retrieval and GRIB Provenance Reconciliation

**Study area:** Lokoja, Kogi State, Nigeria  
**Scope:** Local 2015-2020 historical archives and September 2018 subset  
**Status:** Request-side v4.0 configuration documented; GRIB release not independently identified

## 1. Retrieval-request metadata

The repository acquisition scripts target the EWDS dataset `cems-glofas-historical` with this configuration:

- `system_version`: `version_4_0`
- `hydrological_model`: `lisflood`
- `product_type`: `consolidated`
- `timespan`: `time_mean`
- `variable`: `average_river_discharge_in_the_last_24_hours`
- Output format: GRIB in ZIP archives

This identifies the system version selected in the request configuration. It does not, by itself, prove how every existing local ZIP was originally retrieved.

**Per-file limitation:** `scripts/acquire_glofas_2015_2020.py` reuses an existing valid annual ZIP without making a new request. No per-file CDS retrieval receipts are retained in the repository.

## 2. Independently observed GRIB metadata

The audit output is `data/processed/flood_evidence/product_version_grib_metadata.csv`. The audited files record:

| GRIB key | Recorded value |
|---|---|
| `edition` | `2` |
| `centre` | `ecmf` |
| `subCentre` | `0` |
| `class` | `gf` |
| `stream` | `rfsd` |
| `type` | `sfo` |
| `expver` | `0001` |
| `dataType` | `sfo` |
| `generatingProcessIdentifier` | `41` |
| `productDefinitionTemplateNumber` | `72` |
| `localDefinitionNumber` | `44` |
| `experimentVersionNumber` | `0001` |
| `productionStatusOfProcessedData` | `0` |
| `typeOfProcessedData` | `an` |
| `shortName` | `avg_dis` |
| `name` | `Time-mean discharge from rivers or streams` |
| `units` | `m**3 s**-1` |

The audited fields do **not** contain an explicit GloFAS release label such as `v4.0`. `expver=0001` and `experimentVersionNumber=0001` are not evidence that independently confirms the GloFAS system release.

## 3. Approved provenance wording

> The repository's EWDS acquisition configuration specifies GloFAS system version `version_4_0` for the historical LISFLOOD consolidated daily average-discharge product. The GRIB audit independently records GRIB2 metadata including `class=gf`, `stream=rfsd`, `type=sfo`, `expver=0001`, `experimentVersionNumber=0001`, `shortName=avg_dis` and units of m³/s, but does not expose an explicit GloFAS release identifier. The v4.0 designation is therefore request-side provenance, not a release version independently confirmed from the GRIB headers. Because existing valid ZIPs may be reused without a new request, per-file retrieval receipts would be needed to prove the request configuration for each archived file.

Do not state that the GRIB headers independently confirm GloFAS v4.0. Do not interpret either `0001` field as the GloFAS system release.

## 4. Archive facts kept separate from version provenance

- Six annual archives cover 2015-01-01 to 2020-12-31 and pass the existing 2,192-record date-continuity checks.
- The September 2018 subset contains 30 records with validity dates 2018-09-02 to 2018-10-01; it is not a 1-30 September calendar subset.
- The September records match their corresponding records in the annual 2018 archive.
- The local candidate grid has 42 points; seven candidate cells are used in the existing spatial/time-series analysis.

These temporal and spatial checks do not establish the GloFAS release version or historical operational-forecast availability.

## 5. Repository evidence

- Request configuration: `scripts/acquire_glofas_2015_2020.py`, `scripts/acquire_glofas_september_2018.py` and `scripts/acquire_glofas_historical.py`.
- Independent GRIB audit: `scripts/audit_product_version_metadata.py`.
- Audit output: `data/processed/flood_evidence/product_version_grib_metadata.csv`.
- Historical-series QA: `data/processed/glofas/glofas_2015_2020_quality_report.json`.
