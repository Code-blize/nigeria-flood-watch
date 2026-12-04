# Historical Flood-Event Catalogue Methodology

**Project:** NigeriaFloodWatch  
**Pilot:** Lokoja, Kogi State, Nigeria  
**Phase:** 3 — Task 3  
**Status:** Draft methodology

## 1. Purpose and evidence classes

The catalogue records documented flood events and event candidates relevant to the Lokoja pilot. It separates event occurrence evidence from the datasets used to describe, model or contextualise flooding.

Use these evidence classes:

| Evidence class | Meaning | Permitted use |
|---|---|---|
| Observed flood evidence | A mapped or remotely observed flood extent attributed to a dated event or documented observation period. | Potential label source only when observation time and valid coverage support the target definition. |
| External documentary flood evidence | An authoritative or credible field report confirms flood impacts, but no suitable georeferenced inundation layer is available in the project. | Event chronology, data-acquisition planning and future independent evaluation after spatial observations are obtained. |
| Modelled flood hazard | A modelled return-period extent or hazard scenario. | Model comparison and hazard context only; never an observed flood label. |
| Supporting geographical data | Administrative, terrain, waterway, infrastructure or image-footprint information. | Feature generation or spatial context; not a flood event record. |
| Unverified candidate source | A file or source whose event identity, time or provenance is not yet demonstrated. | Investigation only; not a confirmed event or label. |

A source file is not itself an event. Multiple datasets may describe the same event, and a single report may describe several communities or reporting dates.

## 2. Event catalogue fields

Each event record should retain:

- Stable event ID and event name.
- Location and AOI, including the administrative level or mapped study footprint.
- Flood mechanism/type where stated; otherwise use 'unknown' or a qualified description.
- Evidence class and record status (local observed map, local raster, documentary candidate).
- Event onset and end dates, with 'unknown' where unsupported.
- Date precision and separately stored report, event-reference and observation timestamps.
- Source datasets, mapping/assessment method, mapped feature count and spatial coverage.
- Officially reported mapped area and locally computed area in separate fields, each with its method.
- Separate confidence values for event existence, mapped extent, event timing and observation timestamp.
- Explicit target suitability, permitted use and known limitations.
- Source URLs and local file references.

Do not substitute report publication dates, satellite acquisition times, Copernicus activation times or hydrological validity dates for flood onset/end. Preserve each timestamp's meaning.

## 3. Confidence criteria

Confidence is evidence-specific, not a subjective overall score. Assign it independently for each dimension.

### Event existence

- **High:** direct, event-specific observation or a clear event report from an authoritative emergency agency or a well-documented humanitarian assessment; event and location association are explicit.
- **Moderate:** credible secondary or derived evidence supports an event, but the local event association, source lineage or temporal scope is materially qualified.
- **Low:** indirect references, unverified reports, filename-only associations or evidence that does not clearly distinguish an actual event from a hazard scenario.
- **Unknown:** evidence is insufficient to determine whether the event occurred in the stated AOI.

### Mapped extent

- **High:** georeferenced, event-specific inundation mapping has clear spatial provenance, observation coverage and a defensible valid/assessed-area mask.
- **Moderate:** direct flood mapping exists, but one or more material limitations remain, such as semi-automatic extraction, incomplete assessment coverage, unresolved no-data or uncertain map production date.
- **Low:** reports describe impacts without a georeferenced inundation boundary, or the available spatial layer is only contextual or highly uncertain.
- **Unknown:** no reliable spatial evidence is available.

A polygon area or the area of wet-coded raster pixels is not automatically the full flood footprint. Record the exact area method and limitations. Never interpret zero/no-data as dry unless the source provides a valid observation mask.

### Event timing

- **High:** the event onset/interval is independently documented with precise event-time evidence.
- **Moderate:** a credible report provides a specific occurrence date or narrow event period, but exact onset/end or times remain uncertain.
- **Low:** only a broad observation/reporting period or indirect temporal association is available; event onset/end cannot be isolated.
- **Unknown:** no event-time evidence is available.

### Observation timestamp

- **High:** source metadata gives an acquisition/observation timestamp and the mapped layer is explicitly linked to that source.
- **Moderate:** a dated observation or assessment is established, but the time, spatial linkage or source provenance is incomplete.
- **Low:** only a broad observation/report period is available, or the date refers to publication/assessment rather than a particular mapped observation.
- **Unknown:** no observation date can be established.

A high-confidence event existence score does not imply a high-confidence boundary or event date. For example, a field report may establish that flooding occurred while providing no flood polygon or satellite observation timestamp.

## 4. Rules for event inclusion and separation

1. Create a core observed-event record only when the source identifies observed inundation or an observed flood product.
2. Keep documentary-only events in the catalogue, but label them as candidates and prohibit supervised-label use until a georeferenced observation and temporal validity evidence are acquired.
3. Do not create a separate event for a rainfall dataset, discharge series, satellite sample or supporting boundary.
4. A modelled return-period map is a scenario, not an observed event. Keep scenarios in model_scenario_evidence_register.csv.
5. Do not merge separate reports into one continuous event unless the sources establish that they describe the same episode.
6. Keep riverine and flash-flood mechanisms distinct. A flash-flood candidate is not automatically comparable to a riverine flood target.
7. A documented event without cell-level coverage may support chronology or future data acquisition, but not positive/negative cell labels.
8. Preserve unknown values instead of inventing start/end dates, mapped areas or observation times.

## 5. Current catalogue interpretation

The Task 3 builder creates five event records and two separate evidence registers.

### Observed flood evidence

- **2018 — EMSR314:** local observed flood delineation. All 1,509 local flood polygons have `dmg_src_id=2`, linked by the EMSR314 source table to the COSMO-SkyMed image acquired on 20 September 2018 at 05:25 UTC. Copernicus reports that the Niger and Benue overflowed after heavy rain on 17 September 2018. EMSR314 activation occurred on 18 September 2018 at 21:27 UTC; activation is not treated as the flood onset. The flood end date remains unknown. Copernicus reports 15,466.6 ha (about 154 km²) for the Lokoja delineation; the local polygon-union area is calculated separately.
- **2012 — Leeds/DFO:** local observed-flood raster. Only the broad imagery period 15 September–29 October 2012 is known; individual pixel observation dates are unavailable. The script measures value-1 wet-coded pixels across the **entire source raster extent**, without clipping to Lokoja LGA or a smaller event AOI. Zero/masked pixels do not establish dry conditions. The resulting area is therefore a raster-wide wet-pixel measurement, not a verified Lokoja event flood area; its scope is recorded in the catalogue and quality JSON.

### Documentary event candidates

- **2022:** NEMA and KONGONET reports document flooding around Lokoja. KONGONET reports the Niger and Benue overflowing on the night of 24 September 2022; its planning and community assessment dates are recorded separately. No georeferenced 2022 inundation layer is currently in the project inventory.
- **2024:** the IOM/DTM assessment records 56 affected people in 10 households at Ajara Quartees, Lokoja E Ward. Field assessment took place 4–8 September 2024 and the report is dated 17 September. These are assessment/report dates, not flood onset or satellite observation dates. No local georeferenced inundation layer is available.
- **2025:** IOM/DTM documents a flash-flood incident affecting a community in the wards of Oworo, Lokoja LGA. The 25 September snapshot and 27 September report/assessment dates do not establish incident onset. No local georeferenced inundation layer is available. Keep this flash-flood candidate separate from riverine events.

The October 2024 NEMA response update is stored in `documentary_reference_register.csv`, not counted as a separate event. Its relationship to the September IOM assessment is unresolved.

### Separate registers

- `historical_flood_event_catalogue.csv`: two locally held observed-flood records and three documentary event candidates.
- `documentary_reference_register.csv`: supporting report references that are not confirmed separate events.
- `model_scenario_evidence_register.csv`: modelled return-period products, explicitly not observed flood events or labels.
- `event_catalogue_quality_report.json`: record counts, geospatial area calculations, and remaining evidence gaps.

The current project still lacks a multi-event, time-aligned, fully assessed geospatial dataset for the 72-hour target.

## 6. Modelled scenario register

The following Leeds model outputs are stored separately:

- CaMa-Flood: 25-year and 100-year scenarios.
- CIMA-UNEP: 25-year and 100-year scenarios.
- ECMWF: 25-year and 100-year scenarios.
- GLOFRIS: 25-year and 100-year scenarios.
- JRC: 25-year and 100-year scenarios.
- SSBN: local files labelled 20-year and 100-year; retain the 20-year qualification.
- Aggregated agreement across six models: 25-year product.

These scenarios are not observed flood events and must never be used as observed labels for `flood_presence_at_72h`.

## 7. Validation and future evidence needs

Before using any event for training or event-level holdout evaluation, obtain:

- Time-stamped georeferenced flood extents for documentary candidates.
- Valid-observation/assessment masks that distinguish dry from unobserved cells.
- Event observation time and, where available, map production/publication time.
- Predictor records demonstrating availability by the historical prediction issue time.
- Independent events with spatial and temporal evidence suitable for chronological testing.

Until those conditions are met, candidate event records are for planning and context only.

## 8. Source references

- Copernicus EMSR314 activation: https://mapping.emergency.copernicus.eu/activations/EMSR314/
- Copernicus EMS article on the Nigeria 2018 flood activation and Lokoja mapped area: https://mapping.emergency.copernicus.eu/news/copernicus-ems-monitors-floods-in-nigeria/
- European data catalogue record for EMSR314 activation metadata: https://data.europa.eu/data/datasets/7f90da76-474c-4fcd-819b-57753dca264c
- University of Leeds Lokoja observed-flood/model validation dataset: https://doi.org/10.5518/340
- NEMA Lokoja assessment, 25 September 2022: https://nema.gov.ng/nema-abuja-operations-office-carries-out-the-on-the-spot-assessment-of-flood-affected-areas-around-lokoja-kogi-state/
- KONGONET 2022 Kogi flood impact assessment: https://www.recefnigeria.org/docs/Report%20of%20KONGONET%20Flood%20assessment.pdf
- IOM Kogi State flood situation report (September 2024), distributed through the Logistics Cluster: https://logcluster.org/en/documents/nigeria-flood-situation-report-kogi-state-18-september-2024
- NEMA 2024 flood response update involving Lokoja, 21 October 2024: https://nema.gov.ng/kogi-state-government-has-appreciated-the-prompt-response-of-the-national-emergency-management-agency-nema-to-the-flood-situation-in-the-state/
- IOM/DTM Kogi State joint flood situation report, 27 September 2025: https://dtm.iom.int/reports/nigeria-joint-flood-situation-report-kogi-state-27-september-2025
