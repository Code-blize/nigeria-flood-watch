# Target Variable Specification

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Status:** Frozen — Phase 3, Task 7 target definition; evidence/label feasibility remains provisional  
**Controlling feature/sample schema:** [FEATURE_SCHEMA.md](FEATURE_SCHEMA.md)

## 1. Primary target

**Target field:** `flood_presence_at_72h`

Predict whether a 100 m × 100 m grid cell is inundated at one exact instant, 72 hours after the forecast is issued.

This is a point-in-time target. It does not mean flooding occurs at any moment during the 72-hour period, and it does not mean new flood onset. Existing inundation at the forecast-valid time counts as flood presence.

For each sample, retain these three separate timestamps:

| Field | Definition | Rule |
|---|---|---|
| `prediction_time` | Time at which the forecast is issued | Timezone-aware UTC timestamp |
| `feature_cutoff_time` | Latest permissible time for predictor information | Must be equal to or earlier than `prediction_time` |
| `forecast_valid_time` | Exact instant described by the target | Must equal `prediction_time + 72 hours` |

The feature cutoff will normally equal the prediction time in the initial design. Keep both fields so a stricter operational cutoff can be represented where needed.

Record `target_observation_time` separately. It is the actual acquisition/observation time of the evidence used to assign the target. It must not be confused with event onset, map production, publication or forecast issue time.

All timestamps must be timezone-aware and normalised to UTC. Unknown timestamps must remain unknown rather than being inferred.

## 2. Label states

| Value | Meaning | Required evidence |
|---|---|---|
| `1` | Flooded | Reliable observation confirms inundation at the exact `forecast_valid_time`. |
| `0` | Assessed-not-flooded | Reliable observation/assessment covers the cell at that time and confirms no inundation. |
| `unknown` | Not established | No suitable observation, insufficient coverage, ambiguous timing or invalid/no-data evidence. |

Unknown must never be converted to zero. A cell outside mapped flood polygons is not automatically dry.

Only confirmed `1` and `0` labels may be considered known binary outcomes in a later modelling phase. Unknown records and their reasons must remain visible in label-coverage audits.

## 3. Provisional cell-to-label rules

Working grid: 100 m × 100 m, EPSG:32632, using the existing stable cell IDs.

- **Positive candidate:** at least 10% of the cell overlaps an observed flood polygon whose observation time supports the exact forecast-valid instant.
- **Negative candidate:** no mapped flood overlap **and** at least 90% of the cell is covered by a valid observation/assessment mask for that same time.
- **Unknown:** all other cases, including cells outside assessed coverage, invalid/no-data observations, or evidence that cannot establish the cell's state at the forecast-valid instant.

The thresholds are provisional. Test 5%, 10% and 25% positive-overlap thresholds before finalising label-generation rules. Store the exact flood-overlap and assessed-coverage fractions for every evaluated cell.

An observation acquired at the forecast-valid time may support a point-in-time label only to the extent justified by its acquisition timing, footprint, processing and evidence. It does not establish when flooding began or how long it persisted.

## 4. Confidence and traceability

Every target record must retain, where applicable:

- `event_id`
- `cell_id`
- `prediction_time`
- `feature_cutoff_time`
- `forecast_valid_time`
- `flood_presence_at_72h`
- `target_confidence`
- `target_source_id`
- `target_observation_time`
- `target_review_status`
- `target_overlap_fraction`
- `assessed_coverage_fraction`
- `label_method_version`

Confidence:

- **High:** time-specific observation, clear valid coverage mask and verified provenance.
- **Moderate:** direct observation with material mapping, acquisition or coverage limitations.
- **Low:** broad-period, indirect or poorly dated evidence; contextual use unless separately justified.
- **Unknown:** evidence cannot establish the cell's state at the target time.

Keep confidence in event existence, mapped extent and event timing separate.

## 5. Current event evidence

### LOKOJA_FLOOD_2018

- Source: Copernicus EMSR314, AOI 02, Delineation v1.
- Observed flood layer: 1,509 polygons.
- COSMO-SkyMed post-event image acquisition: 20 September 2018, 05:25 UTC.
- Hypothetical issue time, back-calculated only: 2018-09-17T05:25:00+00:00.
- Candidate forecast-valid time: 2018-09-20T05:25:00+00:00.
- Flood onset/end: unknown.
- Map production/publication dates: unknown.

The observed flood layer records `dmg_src_id = 2` for all 1,509 polygons. The EMSR314 source table maps `src_id = 2` to the COSMO-SkyMed post-event image acquired at the time above. This verifies the polygon-to-image source link. The image-footprint layer also contains a `Not Analysed - No data` feature for source ID 2; this is not a complete assessed-not-flooded mask.

The mapped polygons may provide provisional positive candidates for the single observation snapshot. Confirmed negatives remain unavailable. The 17 September issue time is back-calculated and hypothetical; it is not evidence that a forecast was actually issued then. Each proposed predictor must independently pass its historical availability cutoff.

### LOKOJA_FLOOD_2012_VALIDATION

- Source: Leeds/DFO Lokoja observed-flood raster.
- Documented imagery period: 15 September–29 October 2012.
- Individual pixel observation dates: unavailable.
- Approximate raster resolution: 90 m.
- Value 1 indicates wet; zero may mean dry or unobserved/no-data.

This is useful historical context, but it cannot currently provide labels at an exact forecast-valid time. Zero values cannot be used as confirmed negatives.

## 6. Current feasibility decision

The current evidence does not provide a complete supervised dataset for `flood_presence_at_72h`.

- **2018:** potential positive-only snapshot; no verified negative coverage. Its hypothetical issue time is not a documented historical forecast.
- **2012:** contextual evidence; unsuitable for exact-time 72-hour labels with current temporal metadata.
- **Current label status:** no complete fit-ready set of cell-level 72-hour labels is established.

The 2018 evidence can be used for a controlled, clearly marked label-construction demonstration and coverage audit. It must not be presented as a complete supervised training dataset.

## 7. Predictor-time and leakage safeguards

1. Every predictor must satisfy `available_at <= feature_cutoff_time` where actual pipeline availability is known and relevant.
2. For a forecast predictor, its `reference_time` and `available_at` must be no later than the feature cutoff; its `valid_time` may be in the future but must match the feature definition.
3. Observed accumulations must end no later than the feature cutoff.
4. Target imagery/maps are used to assign labels, never as predictors for an earlier forecast.
5. Historical reanalysis and reforecasts are not assumed to have been operationally available at their represented valid/reference dates.
6. Acquisition, event, map-production, publication, ingestion and forecast-availability times remain distinct.
7. Unknown target observations remain unknown, not negative.
8. Missing predictor values remain missing unless a later, documented, feature-specific and leakage-safe treatment is approved.
9. Every label and feature retains its source and processing lineage.

## 8. Event catalogue methodology

Event inclusion rules and the independent confidence criteria for event existence, mapped extent, event timing and observation timestamp are documented in [HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md](HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md). Observed events, documentary candidates and modelled scenarios are kept separate. Modelled return-period scenarios must never be treated as observed flood labels.

## 9. Source registers reviewed

- `data/processed/flood_evidence/event_register.csv`
- `data/processed/flood_evidence/evidence_classification.csv`
- `data/processed/flood_evidence/temporal_uncertainty_register.csv`
- `data/processed/flood_evidence/source_event_association.csv`
- `data/processed/flood_evidence/source_metadata_register.csv`

Outputs:
- `data/processed/ml/task2_target_event_feasibility_catalogue.csv`
- `data/processed/ml/target_feasibility_audit.json`
