# Target Variable Specification

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Status:** Draft — Phase 3, Task 2

## 1. Primary target

Target field: flood_presence_at_72h

Predict whether a 100 m grid cell is inundated at one instant exactly 72 hours after the forecast is issued.

This is a point-in-time forecast. It does not mean flooding occurs at any moment during the 72-hour period.

- prediction_time: when the API issues the forecast.
- forecast_valid_time: prediction_time + 72 hours.
- feature_cutoff_time: latest permitted time for predictor information; no later than prediction_time.
- Target: flood presence at forecast_valid_time.

Existing flooding counts as flood presence.

## 2. Label states

| Value | Meaning | Required evidence |
|---|---|---|
| 1 | Flooded | Reliable observation confirms inundation at the forecast-valid time. |
| 0 | Assessed-not-flooded | Reliable observation covers the cell at that time and confirms no inundation. |
| unknown | Not established | No suitable observation, insufficient coverage or uncertain timing. |

Unknown must never be converted to zero.

## 3. Provisional cell-to-label rules

Working grid: 100 m × 100 m, EPSG:32632.

- Positive candidate: at least 10% of the cell overlaps an observed flood polygon.
- Negative candidate: no mapped flood overlap AND at least 90% of the cell is covered by a valid observation/assessment mask.
- Unknown: all other cases, including cells outside assessed coverage or with invalid/no-data observations.

These thresholds are provisional. Test 5%, 10% and 25% positive overlap before final label generation. Store exact overlap and assessed-coverage fractions for every cell.

## 4. Confidence and traceability

Every label must retain event ID, cell ID, prediction time, forecast-valid time, label, confidence, source ID, observation time, flood overlap fraction, assessed-coverage fraction and label-method version.

Confidence:
- High: time-specific observation, clear coverage mask and verified provenance.
- Moderate: direct observation with material mapping or coverage limitations.
- Low: broad-period, indirect or poorly dated evidence; contextual use unless separately justified.
- Unknown: evidence cannot establish the cell's state at the target time.

Keep confidence in event existence, mapped extent and event timing separate.

## 5. Current event evidence

### LOKOJA_FLOOD_2018

- Source: Copernicus EMSR314, AOI 02, Delineation v1.
- Observed flood layer: 1,509 polygons.
- COSMO-SkyMed post-event image acquisition: 20 September 2018, 05:25 UTC.
- Hypothetical issue time, back-calculated only: 2018-09-17T05:25:00+00:00.
- Candidate target-valid time: 2018-09-20T05:25:00+00:00.
- Flood onset/end: unknown.
- Map production/publication dates: unknown.

The observed flood layer records `dmg_src_id = 2` for all 1,509 polygons. The EMSR314 source table maps `src_id = 2` to the COSMO-SkyMed post-event image acquired at the time above. This verifies the polygon-to-image source link. The image-footprint layer also contains a `Not Analysed - No data` feature for source ID 2; this is not a complete assessed-not-flooded mask. The polygons may provide positive candidates at this single observation time, but confirmed negatives are still unavailable. The back-calculated issue time is not evidence that a forecast was actually issued then.

### LOKOJA_FLOOD_2012_VALIDATION

- Source: Leeds/DFO Lokoja observed-flood raster.
- Documented imagery period: 15 September–29 October 2012.
- Individual pixel observation dates: unavailable.
- Approximate raster resolution: 90 m.
- Value 1 indicates wet; zero may mean dry or unobserved/no-data.

This is useful historical context, but it cannot currently provide labels at an exact forecast-valid time. Zero values cannot be used as confirmed negatives.

## 6. Feasibility decision

The current evidence does not yet provide a complete supervised dataset for flood_presence_at_72h.

- 2018: potential positive-only snapshot; no verified negative coverage.
- 2012: contextual evidence; unsuitable for exact-time 72-hour labels with current metadata.
- No cell-level labels have been generated.

Additional dated observations, valid-observation masks, predictor-availability records and more independent events are required.

## 7. Leakage safeguards

1. Predictors must be available no later than prediction_time.
2. Target imagery/maps are used for labels, never as predictors for an earlier forecast.
3. Historical reanalysis is not assumed to have been operationally available.
4. Rainfall accumulations must end no later than the feature cutoff.
5. Unknown cells are not negative examples.
6. Acquisition, map-production and publication dates remain separate.
7. Every label retains its source and observation time.

## 8. Event catalogue methodology

Event inclusion rules and the independent confidence criteria for event existence, mapped extent, event timing and observation timestamp are documented in [HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md](HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md). Observed events, documentary candidates and modelled scenarios are kept separate. Modelled return-period scenarios must never be treated as observed flood labels.

## 9. Source registers reviewed

- data/processed/flood_evidence/event_register.csv
- data/processed/flood_evidence/evidence_classification.csv
- data/processed/flood_evidence/temporal_uncertainty_register.csv
- data/processed/flood_evidence/source_event_association.csv
- data/processed/flood_evidence/source_metadata_register.csv

Outputs:
- data/processed/ml/task2_target_event_feasibility_catalogue.csv
- data/processed/ml/target_feasibility_audit.json
