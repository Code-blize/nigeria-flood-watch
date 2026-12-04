"""
Build the Phase 3 historical flood-event catalogue and separate model scenarios.

Run from the repository root:
    python scripts/phase3/04_build_historical_event_catalogue.py

The script uses local evidence registers, measures the local mapped extents where
possible, and keeps externally documented event candidates separate from local
geospatial observations. It does not generate training labels.
"""

import csv
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling

EVIDENCE_DIR = Path("data/processed/flood_evidence")
ML_DIR = Path("data/processed/ml")

INVENTORY_FILE = EVIDENCE_DIR / "flood_evidence_inventory.csv"
CLASSIFICATION_FILE = EVIDENCE_DIR / "evidence_classification.csv"
ASSOCIATION_FILE = EVIDENCE_DIR / "source_event_association.csv"
EVENT_REGISTER_FILE = EVIDENCE_DIR / "event_register.csv"

FLOOD_2018_FILE = Path(
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp"
)
DFO_2012_FILE = Path(
    "data/raw/leeds/extracted/Observed_Flooding/"
    "Lokoja_DFO_Observed_Flooding.tif"
)

CATALOGUE_FILE = ML_DIR / "historical_flood_event_catalogue.csv"
SCENARIO_FILE = ML_DIR / "model_scenario_evidence_register.csv"
REPORT_FILE = ML_DIR / "event_catalogue_quality_report.json"

PROJECTED_CRS = "EPSG:32632"


def read_csv(path):
    if not path.exists():
        raise FileNotFoundError(f"Required evidence register not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"No rows supplied for {path}")
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


def verify_local_evidence_registers():
    inventory = read_csv(INVENTORY_FILE)
    classifications = read_csv(CLASSIFICATION_FILE)
    associations = read_csv(ASSOCIATION_FILE)
    events = read_csv(EVENT_REGISTER_FILE)

    inventory_names = {row["source_name"] for row in inventory}
    classification_map = {
        row["source_name"]: row["classification"] for row in classifications
    }
    association_map = {
        row["source_name"]: row for row in associations
    }

    required = {
        "EMSR314_observed_event_a",
        "Leeds_DFO_Lokoja",
        "Leeds_CaMa_Flood",
        "Leeds_CIMA_UNEP",
        "Leeds_ECMWF",
        "Leeds_GLOFRIS",
        "Leeds_JRC",
        "Leeds_SSBN",
        "Leeds_Aggregated_Lokoja",
    }
    missing = sorted(required - inventory_names)
    if missing:
        raise ValueError(f"Missing expected sources in flood evidence inventory: {missing}")

    for source in ("EMSR314_observed_event_a", "Leeds_DFO_Lokoja"):
        if classification_map.get(source) != "Observed flood evidence":
            raise ValueError(f"{source} is not classified as observed flood evidence.")
        if source not in association_map:
            raise ValueError(f"{source} has no source-event association record.")

    event_2018 = next(
        (row for row in events if row["event_id"] == "LOKOJA_FLOOD_2018"),
        None,
    )
    if event_2018 is None:
        raise ValueError("LOKOJA_FLOOD_2018 is missing from event_register.csv.")
    if event_2018["observed_feature_count"] != "1509":
        raise ValueError("The 2018 event register no longer reports 1,509 features.")

    return inventory, classification_map, association_map


def measure_2018_polygon_extent(expected_count):
    if not FLOOD_2018_FILE.exists():
        return {
            "status": "not calculated; local flood polygon file not found",
            "feature_count": None,
            "source_id_counts": {},
            "union_area_km2": None,
        }

    polygons = gpd.read_file(FLOOD_2018_FILE)
    if len(polygons) != expected_count:
        raise ValueError(
            f"Expected {expected_count} 2018 polygons; found {len(polygons)}."
        )
    if "dmg_src_id" not in polygons.columns:
        raise ValueError("2018 observed flood layer has no dmg_src_id field.")

    source_ids = polygons["dmg_src_id"].astype(str).str.strip()
    source_counts = {
        str(key): int(value)
        for key, value in source_ids.value_counts().sort_index().items()
    }
    if source_counts != {"2": expected_count}:
        raise ValueError(
            "The 2018 flood polygon source link has changed. "
            f"Expected source ID 2 for every feature; found {source_counts}."
        )

    projected = polygons.to_crs(PROJECTED_CRS)
    union_geometry = projected.geometry.unary_union
    union_area_km2 = float(union_geometry.area / 1_000_000)

    return {
        "status": (
            f"Verified: all {expected_count} polygons have dmg_src_id=2 "
            "and link to COSMO-SkyMed. Area is the projected polygon union."
        ),
        "feature_count": len(polygons),
        "source_id_counts": source_counts,
        "union_area_km2": round(union_area_km2, 4),
    }


def measure_2012_wet_pixel_area():
    if not DFO_2012_FILE.exists():
        return {
            "status": "not calculated; local DFO raster not found",
            "wet_pixel_count": None,
            "wet_pixel_area_km2": None,
        }

    with rasterio.open(DFO_2012_FILE) as src:
        values = src.read(1)
        wet_mask = (values == 1).astype(np.uint8)
        wet_pixel_count = int(np.count_nonzero(wet_mask))

        if src.crs is None:
            return {
                "status": "not calculated; source raster has no CRS",
                "wet_pixel_count": wet_pixel_count,
                "wet_pixel_area_km2": None,
            }

        transform, width, height = calculate_default_transform(
            src.crs,
            PROJECTED_CRS,
            src.width,
            src.height,
            *src.bounds,
        )
        projected_mask = np.zeros((height, width), dtype=np.uint8)

        reproject(
            source=wet_mask,
            destination=projected_mask,
            src_transform=src.transform,
            src_crs=src.crs,
            dst_transform=transform,
            dst_crs=PROJECTED_CRS,
            src_nodata=0,
            dst_nodata=0,
            resampling=Resampling.nearest,
        )

        pixel_area_m2 = abs(transform.a * transform.e)
        projected_wet_count = int(np.count_nonzero(projected_mask == 1))
        wet_area_km2 = projected_wet_count * pixel_area_m2 / 1_000_000

    return {
        "status": (
            "Area of value-1 pixels after nearest-neighbour reprojection to "
            "EPSG:32632. This is wet-coded pixel area only; it is not a "
            "complete assessed flood extent because zero and unobserved "
            "pixels cannot be distinguished."
        ),
        "wet_pixel_count": wet_pixel_count,
        "projected_wet_pixel_count": projected_wet_count,
        "wet_pixel_area_km2": round(float(wet_area_km2), 4),
    }


def build_event_catalogue(inventory):
    inventory_map = {row["source_name"]: row for row in inventory}

    extent_2018 = measure_2018_polygon_extent(1509)
    extent_2012 = measure_2012_wet_pixel_area()

    rows = [
        {
            "event_id": "LOKOJA_FLOOD_2018",
            "event_name": "Lokoja 2018 EMSR314 riverine flood",
            "location_aoi": "Lokoja, Kogi State, Nigeria; EMSR314 AOI 02",
            "event_type": "Riverine flood",
            "record_status": "local observed flood map; source link verified",
            "evidence_class": "Observed flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "Official EMSR activation metadata records event reference "
                "time 2018-09-18 17:00 UTC; this is not a verified onset time."
            ),
            "event_reference_time_utc": "2018-09-18T17:00:00+00:00",
            "observation_dates_utc": "2018-09-20T05:25:00+00:00",
            "observation_time_confidence": "high",
            "source_datasets": (
                "EMSR314_observed_event_a; EMSR314_COSMO_SkyMed; "
                "EMSR314_Sentinel2; EMSR314_Image_Footprint"
            ),
            "mapped_area_km2": "154.666 (official Copernicus map-reported area); "
                + str(extent_2018["union_area_km2"]),
            "mapped_area_basis": (
                "First value is the official 15,466.6 ha Lokoja delineation "
                "area. Second value is the independently calculated union "
                "of the local 1,509 flood polygons in EPSG:32632, km2."
            ),
            "mapped_feature_count": "1509",
            "spatial_coverage": (
                "EMSR314 AOI 02 and observed flood polygon footprint; "
                + str(inventory_map["EMSR314_observed_event_a"]["bounds"])
            ),
            "source_mapping_method": (
                "Copernicus EMSR314 Delineation v1; semi-automatic extraction "
                "from post-event COSMO-SkyMed imagery."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "moderate",
            "event_timing_confidence": "low",
            "target_72h_suitability": (
                "candidate single-time positive snapshot only; not a complete "
                "label set"
            ),
            "permitted_use": (
                "Potential positive target candidates at the 20 September "
                "image observation time, after grid intersection checks. "
                "Do not assign negatives outside a verified assessed mask."
            ),
            "known_limitations": (
                "Flood onset and end are unknown. Map production and publication "
                "dates are not recorded. The image footprint contains a "
                "Not Analysed - No data feature; it is not a full dry-area mask. "
                + extent_2018["status"]
            ),
            "source_references": (
                "https://mapping.emergency.copernicus.eu/activations/EMSR314/; "
                "https://mapping.emergency.copernicus.eu/news/"
                "copernicus-ems-monitors-floods-in-nigeria/; "
                "https://data.europa.eu/data/datasets/"
                "7f90da76-474c-4fcd-819b-57753dca264c"
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2012_VALIDATION",
            "event_name": "Lokoja 2012 DFO historical flood evidence",
            "location_aoi": "Lokoja, Kogi State, Nigeria; Leeds study footprint",
            "event_type": "Riverine flood",
            "record_status": "local observed flood raster; temporal limits remain",
            "evidence_class": "Observed flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "Broad documented imagery period only; not event onset/end "
                "and no per-pixel observation dates."
            ),
            "event_reference_time_utc": "unknown",
            "observation_dates_utc": "2012-09-15 to 2012-10-29 (broad period)",
            "observation_time_confidence": "low",
            "source_datasets": "Leeds_DFO_Lokoja",
            "mapped_area_km2": (
                str(extent_2012["wet_pixel_area_km2"])
                if extent_2012["wet_pixel_area_km2"] is not None
                else "not calculated"
            ),
            "mapped_area_basis": (
                "Area of value-1 wet-coded pixels only after reprojection "
                "to EPSG:32632. It is not a complete assessed area; zero "
                "pixels may be dry or unobserved/no-data. "
                + extent_2012["status"]
            ),
            "mapped_feature_count": "raster; pixel count reported in QC JSON",
            "spatial_coverage": (
                "DFO raster extent; "
                + str(inventory_map["Leeds_DFO_Lokoja"]["bounds"])
            ),
            "source_mapping_method": (
                "DFO-derived observed-flood raster supplied through the "
                "University of Leeds validation dataset."
            ),
            "event_existence_confidence": "moderate",
            "mapped_extent_confidence": "moderate for wet-coded pixels only",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not suitable for exact 72-hour labels",
            "permitted_use": (
                "Historical flood context and cautious review of wet-coded "
                "pixels. Do not use zero pixels as confirmed negatives or "
                "assign exact 72-hour labels from the broad imagery period."
            ),
            "known_limitations": (
                "Individual observation dates are unavailable. Raster value "
                "1 indicates wet; value 0 cannot be separated reliably into "
                "dry and unobserved/no-data. "
                + extent_2012["status"]
            ),
            "source_references": "https://doi.org/10.5518/340",
        },
        {
            "event_id": "LOKOJA_FLOOD_2022_CANDIDATE",
            "event_name": "Lokoja 2022 riverine flood",
            "location_aoi": "Lokoja and surrounding communities, Kogi State, Nigeria",
            "event_type": "Riverine flood",
            "record_status": (
                "externally documented event candidate; no local geospatial "
                "flood layer in the current inventory"
            ),
            "evidence_class": "External documentary flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "NEMA field assessment dated 25 September 2022; Kogi State "
                "Government statement dated 1 October 2022. Report dates are "
                "not event onset or end dates."
            ),
            "event_reference_time_utc": "unknown",
            "observation_dates_utc": "2022-09-25 (NEMA assessment); 2022-10-01 (state report)",
            "observation_time_confidence": "moderate for report/assessment dates only",
            "source_datasets": "NEMA Lokoja flood assessment; Kogi State Government flood statement",
            "mapped_area_km2": "not available",
            "mapped_area_basis": "No georeferenced flood polygon or raster is in the current project inventory.",
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "Documented affected areas around Lokoja; no mapped boundary "
                "available in the local project inventory."
            ),
            "source_mapping_method": (
                "NEMA on-the-spot field assessment and state-level reporting; "
                "no satellite delineation identified in the current inventory."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not currently suitable for supervised labels",
            "permitted_use": (
                "Independent event candidate for future imagery acquisition, "
                "hydrological review and chronological evaluation after a "
                "dated flood extent and valid observation mask are obtained."
            ),
            "known_limitations": (
                "Event existence is documented, but exact onset/end, mapped "
                "area, image acquisition time and cell-level valid coverage "
                "are not available in the current local inventory."
            ),
            "source_references": (
                "https://nema.gov.ng/nema-abuja-operations-office-carries-out-on-the-spot-assessment-of-flood-affected-areas-around-lokoja-kogi-state/; "
                "https://kogistate.gov.ng/62-years-independence-day-celebrations-extraordinary-statements-of-gov-yahaya-bello/"
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2024_CANDIDATE",
            "event_name": "Lokoja 2024 flood-season impacts",
            "location_aoi": "Lokoja, Kogi State, Nigeria; riverine communities",
            "event_type": "Riverine flood / high river conditions",
            "record_status": (
                "externally documented event candidate; no local geospatial "
                "flood layer in the current inventory"
            ),
            "evidence_class": "External documentary flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "NEMA report published 21 October 2024 refers to flood impacts, "
                "displaced residents and response activity in/around Lokoja; "
                "the report also references 17 October. These are reporting "
                "dates, not event onset/end."
            ),
            "event_reference_time_utc": "unknown",
            "observation_dates_utc": "2024-10-17 (date referenced in NEMA report); 2024-10-21 (publication/response report)",
            "observation_time_confidence": "moderate for report dates only",
            "source_datasets": "NEMA Lokoja flood-response report",
            "mapped_area_km2": "not available",
            "mapped_area_basis": "No georeferenced flood polygon or raster is in the current project inventory.",
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "Flood-affected communities and IDP support around Lokoja; "
                "specific inundation boundary not supplied in the cited report."
            ),
            "source_mapping_method": (
                "NEMA field response and situation reporting; no local "
                "satellite flood delineation identified in the inventory."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not currently suitable for supervised labels",
            "permitted_use": (
                "Independent event candidate for future imagery acquisition "
                "and chronological evaluation after dated inundation mapping "
                "and valid observation coverage are obtained."
            ),
            "known_limitations": (
                "The reporting establishes flood impacts and response in "
                "Lokoja but not the exact event start/end, cell-level extent, "
                "observation timestamp or assessed-not-flooded coverage."
            ),
            "source_references": (
                "https://nema.gov.ng/kogi-state-government-has-appreciated-the-prompt-response-of-the-national-emergency-management-agency-nema-to-the-flood-situation-in-the-state/; "
                "https://nema.gov.ng/situation-reports/"
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2025_OWORO_CANDIDATE",
            "event_name": "Oworo Ward 2025 flash-flood incident",
            "location_aoi": "Oworo Ward, Lokoja LGA, Kogi State, Nigeria",
            "event_type": "Flash flooding",
            "record_status": (
                "externally documented event candidate; no local geospatial "
                "flood layer in the current inventory"
            ),
            "evidence_class": "External documentary flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "IOM DTM snapshot dated 25 September 2025 and joint rapid "
                "assessment/report dated 27 September 2025; these are report "
                "dates, not confirmed incident onset/end."
            ),
            "event_reference_time_utc": "unknown",
            "observation_dates_utc": "2025-09-25 (snapshot); 2025-09-27 (assessment/report)",
            "observation_time_confidence": "moderate for report dates only",
            "source_datasets": "IOM Displacement Tracking Matrix joint rapid flood assessment",
            "mapped_area_km2": "not available",
            "mapped_area_basis": "The report describes affected people and infrastructure, not a georeferenced flood footprint.",
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "One affected community in Oworo Ward, Lokoja LGA; no "
                "inundation polygon/raster supplied in the cited report."
            ),
            "source_mapping_method": (
                "Joint rapid assessment with KOSEMA, Red Cross and other "
                "local agencies; no remote-sensing flood delineation."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not currently suitable for supervised labels",
            "permitted_use": (
                "Candidate independent/local flash-flood event for future "
                "field and satellite data collection. Keep separate from "
                "riverine flood events unless the target scope explicitly "
                "includes both flood mechanisms."
            ),
            "known_limitations": (
                "The incident date and geospatial inundation boundary are "
                "not established by the report metadata; it is a local flash "
                "flood, not automatically comparable to the riverine events."
            ),
            "source_references": (
                "https://dtm.iom.int/reports/nigeria-joint-flood-situation-report-kogi-state-27-september-2025"
            ),
        },
    ]

    return rows, extent_2018, extent_2012


def build_model_scenario_register(classification_map, association_map):
    scenarios = [
        ("Leeds_CaMa_Flood", "CaMa-Flood", "25;100"),
        ("Leeds_CIMA_UNEP", "CIMA-UNEP", "25;100"),
        ("Leeds_ECMWF", "ECMWF", "25;100"),
        ("Leeds_GLOFRIS", "GLOFRIS", "25;100"),
        ("Leeds_JRC", "JRC", "25;100"),
        ("Leeds_SSBN", "SSBN", "20;100"),
        ("Leeds_Aggregated_Lokoja", "Aggregated agreement across six models", "25"),
    ]

    rows = []
    for source_name, model_name, return_periods in scenarios:
        if classification_map.get(source_name) != "Modelled flood hazard":
            raise ValueError(
                f"{source_name} is not classified as modelled flood hazard."
            )
        if source_name not in association_map:
            raise ValueError(f"{source_name} has no source-event association.")

        for period in return_periods.split(";"):
            rows.append({
                "scenario_id": f"{source_name}_{period}y",
                "source_name": source_name,
                "model_or_product": model_name,
                "return_period_years": period,
                "associated_study": "LOKOJA_FLOOD_2012_VALIDATION",
                "evidence_class": "Modelled flood hazard",
                "is_observed_event": "no",
                "eligible_as_observed_flood_label": "no",
                "permitted_use": (
                    "Model comparison, hazard-context analysis and exploratory "
                    "benchmarking only; never use as observed event labels."
                ),
                "source_association_status": association_map[source_name][
                    "verification_status"
                ],
            })

    return rows


def main():
    inventory, classification_map, association_map = (
        verify_local_evidence_registers()
    )

    catalogue, extent_2018, extent_2012 = build_event_catalogue(inventory)
    scenarios = build_model_scenario_register(
        classification_map, association_map
    )

    write_csv(CATALOGUE_FILE, catalogue)
    write_csv(SCENARIO_FILE, scenarios)

    report = {
        "task": "Phase 3 Task 3 - historical flood-event catalogue",
        "catalogue_file": str(CATALOGUE_FILE),
        "model_scenario_file": str(SCENARIO_FILE),
        "event_records": len(catalogue),
        "local_observed_event_records": 2,
        "externally_documented_candidate_records": 3,
        "model_scenario_records": len(scenarios),
        "2018_polygon_extent": extent_2018,
        "2012_dfo_wet_pixel_extent": extent_2012,
        "important_separation": (
            "Modelled return-period scenarios are stored in a separate "
            "register and are not observed flood events or training labels."
        ),
        "label_generation": "No training labels generated by this script.",
        "additional_evidence_needed": [
            "Date-specific georeferenced flood extents for the 2022, 2024 and 2025 candidates.",
            "Valid-observation masks distinguishing dry from unobserved areas.",
            "Exact event observation timestamps and map production/publication dates.",
            "Original Sentinel-1 sample scene metadata and lineage verification.",
            "Independent dated events suitable for chronological holdout testing.",
        ],
    }

    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    REPORT_FILE.write_text(
        json.dumps(report, indent=2),
        encoding="utf-8",
    )

    print("Phase 3 Task 3 catalogue created.")
    print(f"- {CATALOGUE_FILE} ({len(catalogue)} records)")
    print(f"- {SCENARIO_FILE} ({len(scenarios)} modelled scenarios)")
    print(f"- {REPORT_FILE}")
    print()
    print("Local observed-event records: 2")
    print("Externally documented candidate events: 3")
    print("Modelled scenarios are separate and are not observed flood labels.")
    print()
    print("2018 polygon area (union):", extent_2018["union_area_km2"], "km2")
    print("2012 DFO wet-coded area:", extent_2012["wet_pixel_area_km2"], "km2")
    print("No training labels were generated.")


if __name__ == "__main__":
    main()
