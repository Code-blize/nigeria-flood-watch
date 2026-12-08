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

## 5. GloFAS input availability and model-use policy

GloFAS products have different temporal meanings. Historical discharge, operational forecasts and reforecasts must remain separate feature classes. A date represented in a dataset does not, by itself, establish that the value was available at a historical prediction issue time.

The project-level availability assessment is maintained in:

- `data/processed/ml/glofas_availability_assessment.csv`
- `data/processed/glofas/glofas_provenance_reconciliation.md`

Official catalogue references (the assessment CSV records the source URLs and assessment date):

- [GloFAS historical](https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical?tab=overview)
- [GloFAS operational forecast](https://ewds.climate.copernicus.eu/datasets/cems-glofas-forecast?tab=overview)
- [GloFAS reforecast](https://ewds.climate.copernicus.eu/datasets/cems-glofas-reforecast?tab=overview)
- [ECMWF/CEMS model output documentation](https://confluence.ecmwf.int/spaces/CEMS/pages/242067364/Model+Output)

### 5.1 Historical discharge — contextual or lagged input only

The local `cems-glofas-historical` archive covers 2015-01-01 to 2020-12-31 and contains 2,192 daily records for seven candidate grid cells (4, 11, 14, 18, 19, 25 and 32). The retrieval scripts specify `system_version=version_4_0`, LISFLOOD, `consolidated`, `time_mean` and average river discharge over the last 24 hours.

**Permitted use:** historical hydrological description, exploratory analysis, climatology and lagged context. Historical discharge may be considered as an operational lagged feature only when the exact product vintage and its publication/ingestion time are documented as available at or before the model's feature cutoff time.

**Not permitted by current evidence:** treating the retained 2015–2020 archive as an as-issued 2018 predictor or using a daily valid date as proof that the value was available on that date. Consolidated historical data are published with an approximately two-month delay; the actual release/availability time must still be checked. The local archive has no retained per-file CDS retrieval receipts or original download timestamps, so its availability at the hypothetical September 2018 issue time has not been established.

The request-side v4.0 setting is not independently confirmed by the GRIB headers: the audited GRIB keys do not expose an explicit GloFAS release label. `expver=0001` and `experimentVersionNumber=0001` must not be interpreted as GloFAS release identifiers. See the provenance reconciliation note for the full metadata record.

### 5.2 Operational forecasts — conditional direct predictor for live operation

The `cems-glofas-forecast` product is the GloFAS class intended to provide forward-looking ensemble river-discharge forecasts. The operational forecast archive begins on 2019-11-05. The current catalogue describes daily output, 51 ensemble members and forecast lead times extending up to 30 days.

**Permitted use:** an operational forecast run may be used as a direct discharge predictor only after the project acquires and validates the relevant Lokoja data and proves that the specific run was available by the prediction issue time. For every forecast feature, retain at minimum:

- forecast reference/initialisation time;
- actual product publication or retrieval/ingestion time (`available_at`);
- valid time;
- lead time or forecast step;
- ensemble-member identifier (or a documented ensemble summary);
- dataset, system version and source file identity.

At issue time `T`, require both the forecast reference time and actual `available_at` to be no later than the feature cutoff. For the 72-hour target, select a forecast value whose valid time corresponds to `T + 72 hours`, respecting the product's daily time step and documented validity convention. Do not infer an exact sub-daily forecast value from a daily field, and never substitute a later forecast run that was unavailable at `T`.

**Current project status:** no locally validated Lokoja operational forecast archive or as-issued forecast run is recorded in the availability assessment. Operational GloFAS forecast features are therefore **not yet enabled** in the model. They are a conditional future input, not an existing model feature.

The operational forecast archive starts after September 2018. It cannot provide an as-issued forecast predictor for the September 2018 event.

### 5.3 Medium-range reforecasts — retrospective analysis only

The `cems-glofas-reforecast` product contains retrospective ensemble forecast runs. The current catalogue describes 11 members, 24-hour steps and lead times up to 46 days, with Monday/Thursday 00 UTC reference cycles. Its retrospective years represented (2003–2022) must be distinguished from when the reforecast runs became available: the catalogue identifies 2023-03-27 as the first available reforecast reference date.

**Permitted use:** retrospective forecast-skill assessment, research, sensitivity analysis and explicitly labelled hindcast experiments. Reforecast results may help evaluate how the forecast system performs for past reference periods.

**Not permitted:** using a reforecast as though it were an operational forecast available at the original historical issue time. A reforecast generated or published later is hindsight information, even when its reference date or valid date is in the past. It is therefore not an as-issued September 2018 operational predictor.

No locally validated Lokoja reforecast archive is recorded in the project availability assessment. The catalogue also reports an access limitation; confirm current access with ECMWF before planning acquisition.

### 5.4 Spatial interpretation and common time-cutoff rule

The local GloFAS grid is approximately 0.05° (about 5.5 km), much coarser than the 100 m prediction grid. A GloFAS value may be mapped to multiple model cells using a documented source-cell lookup, but this does not create 100 m hydrological information. Preserve the source GloFAS cell identifier and coordinates with every sampled value.

The seven candidate cells and their upstream-area context provide coarse hydrological context only. Catchment-area assignment or proximity to mapped hydrography does not, by itself, prove direct flow-path connectivity or identify a cell as belonging to the Niger or Benue channel. Do not treat uncertain river attribution as verified ground truth.

For every time-varying GloFAS feature, enforce:

`available_at <= feature_cutoff_time_utc`

Keep `reference_time`, `valid_time` and `available_at` as separate fields. A valid date or retrospective reference date is not a substitute for evidence of publication and availability. If the required timestamp or product vintage is unknown, the feature is not eligible for strict as-issued operational training or inference.

### 5.5 GloFAS eligibility summary

| GloFAS information | Operational model decision | Retrospective/contextual decision |
|---|---|---|
| Local 2015–2020 historical discharge archive | Not currently eligible as an as-issued 2018 feature. May become a lagged operational input only with vintage-specific availability evidence. | Permitted for historical hydrological context, exploratory analysis and climatology, with its request-side provenance limitation disclosed. |
| Future operational forecast runs | Conditional direct predictor after local acquisition, run-time/availability validation and `T+72h` valid-time matching. Not yet enabled because no local forecast run is validated. | May be evaluated using only runs and vintages appropriate to the retrospective experiment. |
| Medium-range reforecasts | Not permitted as information available to the operational model at the original historical issue time. | Permitted for explicitly labelled retrospective hindcast and forecast-skill analysis, subject to acquisition and vintage documentation. |
| Candidate-cell and upstream-area context | Static/coarse contextual features only, with source-cell identity and spatial limitations retained. | Permitted for hydrological description and candidate feature analysis; it does not prove river-specific connectivity. |

## 6. Decisions still required before sample construction

1. Decide how to treat cells intersecting the LGA boundary (for example, retain all intersecting cells with an area-coverage field, or apply a documented minimum-coverage threshold).
2. Confirm the final modelling mask/AOI. The EMSR314 event extent is provisional and must not be mistaken for the permanent flood-risk prediction boundary.
3. Obtain and validate ward boundaries before producing ward-level summaries.
4. In the target-definition task, determine which cells are actually observed/assessed by each historical flood source. Do not convert uncovered cells into dry labels.
5. Before enabling GloFAS forecasts, acquire a local operational forecast sample and verify its reference time, actual availability time, valid time, lead time, ensemble members and spatial alignment.
6. Do not use the local historical archive as a strict historical predictor unless per-file publication/availability evidence can be recovered.

## 7. Current decision

**Selected working resolution: 100 m.**

**GloFAS decision:** historical discharge is currently contextual/lagged information only; operational forecasts are a conditional future model input and are not yet enabled; reforecasts are reserved for retrospective evaluation and must not be represented as as-issued operational predictors.

The grid-cell prediction unit and working resolution are selected for Phase 3 dataset design. The spatial mask, edge-cell rule and ward reporting boundaries remain to be finalised before the training sample universe is frozen.