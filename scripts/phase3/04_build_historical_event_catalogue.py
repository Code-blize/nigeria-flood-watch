"""
Build the Phase 3 historical flood-event catalogue and separate model scenarios.

Run from the repository root:
    python scripts/phase3/04_build_historical_event_catalogue.py

The script combines local project evidence with explicitly labelled documentary
candidates. It measures mapped areas only where local geospatial data support
the calculation. It does not create 72-hour training labels.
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
DOCUMENTARY_REFERENCE_FILE = ML_DIR / "documentary_reference_register.csv"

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
    association_map = {row["source_name"]: row for row in associations}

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
        raise ValueError(
            f"Missing expected sources in flood evidence inventory: {missing}"
        )

    for source in ("EMSR314_observed_event_a", "Leeds_DFO_Lokoja"):
        if classification_map.get(source) != "Observed flood evidence":
            raise ValueError(
                f"{source} is not classified as observed flood evidence."
            )
        if source not in association_map:
            raise ValueError(f"{source} has no source-event association record.")

    event_2018 = next(
        (row for row in events if row["event_id"] == "LOKOJA_FLOOD_2018"),
        None,
    )
    if event_2018 is None:
        raise ValueError("LOKOJA_FLOOD_2018 is missing from event_register.csv.")

    return inventory, classification_map, association_map, event_2018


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
    if polygons["dmg_src_id"].isna().any():
        raise ValueError("At least one 2018 flood polygon has no dmg_src_id.")

    source_ids = polygons["dmg_src_id"].astype(str).str.strip()
    source_counts = {
        str(key): int(value)
        for key, value in source_ids.value_counts().sort_index().items()
    }
    if source_counts != {"2": expected_count}:
        raise ValueError(
            "Expected every 2018 flood polygon to reference source ID 2; "
            f"found {source_counts}."
        )

    projected = polygons.to_crs(PROJECTED_CRS)
    union_geometry = projected.geometry.union_all()
    union_area_km2 = float(union_geometry.area / 1_000_000)

    return {
        "status": (
            f"Verified: all {expected_count} polygons have dmg_src_id=2, "
            "linked to COSMO-SkyMed in the EMSR314 source table. "
            "Local area is the projected polygon union."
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
            "projected_wet_pixel_count": None,
            "wet_pixel_area_km2": None,
        }

    with rasterio.open(DFO_2012_FILE) as src:
        values = src.read(1, masked=True)
        wet_mask = (
            (~np.ma.getmaskarray(values)) & (np.asarray(values) == 1)
        ).astype(np.uint8)
        wet_pixel_count = int(np.count_nonzero(wet_mask))

        if src.crs is None:
            return {
                "status": "not calculated; source raster has no CRS",
                "wet_pixel_count": wet_pixel_count,
                "projected_wet_pixel_count": None,
                "wet_pixel_area_km2": None,
            }

        dst_transform, width, height = calculate_default_transform(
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
            src_nodata=0,
            dst_transform=dst_transform,
            dst_crs=PROJECTED_CRS,
            dst_nodata=0,
            resampling=Resampling.nearest,
        )

        pixel_area_m2 = abs(dst_transform.a * dst_transform.e)
        projected_wet_count = int(np.count_nonzero(projected_mask == 1))
        wet_area_km2 = projected_wet_count * pixel_area_m2 / 1_000_000

    return {
        "status": (
            "Area of value-1 pixels after nearest-neighbour reprojection to "
            "EPSG:32632. Zero and masked pixels are excluded and are not "
            "treated as confirmed dry observations."
        ),
        "wet_pixel_count": wet_pixel_count,
        "projected_wet_pixel_count": projected_wet_count,
        "wet_pixel_area_km2": round(float(wet_area_km2), 4),
    }


def build_event_catalogue(inventory, event_2018):
    inventory_map = {row["source_name"]: row for row in inventory}
    extent_2018 = measure_2018_polygon_extent(
        int(event_2018["observed_feature_count"])
    )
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
                "Copernicus reports the Niger and Benue overflow after "
                "heavy rain on 17 September 2018. EMSR314 activation was "
                "18 September 2018 at 21:27 UTC. Activation is not treated "
                "as flood onset; end date remains unknown."
            ),
            "event_reference_time_utc": "unknown",
            "observation_time_or_period": "2018-09-20T05:25:00+00:00",
            "observation_time_confidence": "high",
            "source_datasets": (
                "EMSR314_observed_event_a; EMSR314_COSMO_SkyMed; "
                "EMSR314_Sentinel2; EMSR314_Image_Footprint"
            ),
            "local_source_files": (
                "data/raw/EMSR314_02_extracted/"
                "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp; "
                "data/raw/EMSR314_02_extracted/"
                "EMSR314_02LOKOJA_DEL_v1_source.dbf"
            ),
            "official_reported_mapped_area_km2": "154.666 (converted from 15,466.6 ha)",
            "local_computed_area_km2": (
                str(extent_2018["union_area_km2"])
                if extent_2018["union_area_km2"] is not None
                else "not calculated"
            ),
            "mapped_area_scope": (
                "Union of all mapped flood polygons in EMSR314 AOI 02; "
                "projected to EPSG:32632."
            ),
            "mapped_area_method": (
                "Copernicus reports 15,466.6 ha (154.666 km2 by unit "
                "conversion; approximately 154 km2 as rounded in the "
                "article) for the Lokoja delineation. Local computed area "
                "is the union of the 1,509 mapped polygons projected to "
                "EPSG:32632; values are retained separately."
            ),
            "mapped_feature_count": str(extent_2018["feature_count"] or "not verified"),
            "spatial_coverage": (
                "EMSR314 AOI 02; observed flood polygons bounds: "
                + str(inventory_map["EMSR314_observed_event_a"]["bounds"])
            ),
            "source_mapping_method": (
                "Copernicus EMSR314 Delineation v1; semi-automatic extraction "
                "from post-event COSMO-SkyMed imagery. All local flood "
                "polygons have dmg_src_id=2."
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
                "Flood onset and end are unknown. Map production/publication "
                "dates are not recorded. The footprint layer contains a "
                "Not Analysed - No data feature, not a complete dry-area mask. "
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
            "observation_time_or_period": "2012-09-15 to 2012-10-29 (broad period)",
            "observation_time_confidence": "low",
            "source_datasets": "Leeds_DFO_Lokoja",
            "local_source_files": (
                "data/raw/leeds/extracted/Observed_Flooding/"
                "Lokoja_DFO_Observed_Flooding.tif"
            ),
            "official_reported_mapped_area_km2": "not reported",
            "local_computed_area_km2": (
                str(extent_2012["wet_pixel_area_km2"])
                if extent_2012["wet_pixel_area_km2"] is not None
                else "not calculated"
            ),
            "mapped_area_scope": (
                "Entire source DFO raster extent; not clipped to Lokoja LGA, "
                "ward boundaries or a smaller event AOI."
            ),
            "mapped_area_method": (
                "Local calculation of value-1 wet-coded pixels across the "
                "entire source raster, nearest-neighbour reprojected to "
                "EPSG:32632. The raster was not clipped to Lokoja LGA. "
                "This is not a complete assessed flood extent because "
                "zero/masked pixels cannot be confirmed dry."
            ),
            "mapped_feature_count": (
                str(extent_2012["wet_pixel_count"])
                if extent_2012["wet_pixel_count"] is not None
                else "not calculated"
            ),
            "spatial_coverage": (
                "DFO raster bounds: "
                + str(inventory_map["Leeds_DFO_Lokoja"]["bounds"])
            ),
            "source_mapping_method": (
                "DFO-derived observed-flood raster supplied through the "
                "University of Leeds validation dataset."
            ),
            "event_existence_confidence": "moderate",
            "mapped_extent_confidence": "moderate",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not suitable for exact 72-hour labels",
            "permitted_use": (
                "Historical flood context and cautious analysis of wet-coded "
                "pixels. Do not use zero/masked pixels as confirmed negatives "
                "or assign exact 72-hour labels from the broad imagery period."
            ),
            "known_limitations": (
                "Individual observation dates unavailable. Raster value 1 "
                "indicates wet; value 0 cannot be separated reliably into "
                "dry and unobserved/no-data. "
                + extent_2012["status"]
            ),
            "source_references": "https://doi.org/10.5518/340",
        },
        {
            "event_id": "LOKOJA_FLOOD_2022_CANDIDATE",
            "event_name": "Lokoja 2022 riverine flood",
            "location_aoi": (
                "Lokoja and surrounding riverine communities, "
                "Kogi State, Nigeria"
            ),
            "event_type": "Riverine flood",
            "record_status": (
                "externally documented event candidate; no local geospatial "
                "flood layer in the current inventory"
            ),
            "evidence_class": "External documentary flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "KONGONET reports the Niger and Benue overflowing their "
                "banks around Lokoja on the night of 24 September 2022. "
                "Its planning meeting was held on 30 September and community "
                "assessment visits began on 3 October. These are report/"
                "assessment dates, not satellite acquisition timestamps."
            ),
            "event_reference_time_utc": "unknown",
            "observation_time_or_period": (
                "No georeferenced satellite observation identified in the "
                "current project inventory."
            ),
            "observation_time_confidence": "low",
            "report_assessment_dates": (
                "2022-09-25 (NEMA on-the-spot assessment); "
                "2022-09-30 (KONGONET planning meeting); "
                "2022-10-03 onward (KONGONET community assessment visits)"
            ),
            "source_datasets": (
                "KONGONET flood impact rapid assessment; "
                "NEMA Lokoja on-the-spot assessment (25 September 2022)"
            ),
            "local_source_files": "none; external documentary evidence only",
            "official_reported_mapped_area_km2": "not available",
            "local_computed_area_km2": "not available",
            "mapped_area_scope": "no georeferenced mapped extent available",
            "mapped_area_method": (
                "No georeferenced flood polygon/raster for this episode is "
                "present in the local project inventory."
            ),
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "Reports identify affected areas around Lokoja, including "
                "Kabawa, Sarkin Noma, Adankolo, Gaduma and Ganaja; no "
                "georeferenced inundation boundary available locally."
            ),
            "source_mapping_method": (
                "KONGONET on-the-ground impact assessment using community "
                "visits and interviews; not a satellite delineation."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "moderate",
            "target_72h_suitability": "not currently suitable for supervised labels",
            "permitted_use": (
                "Independent riverine event candidate for future dated "
                "satellite mapping, hydrological review and event-level "
                "evaluation after georeferenced flood extents and valid "
                "observation coverage are obtained."
            ),
            "known_limitations": (
                "Exact onset time/end date, mapped area, satellite observation "
                "timestamp and cell-level valid coverage are unavailable in "
                "the current project inventory."
            ),
            "source_references": (
                "https://www.recefnigeria.org/docs/Report%20of%20KONGONET%20Flood%20assessment.pdf; "
                "https://nema.gov.ng/nema-abuja-operations-office-carries-out-on-the-spot-assessment-of-flood-affected-areas-around-lokoja-kogi-state/"
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2024_CANDIDATE",
            "event_name": "Lokoja 2024 flood impacts documented by IOM/DTM",
            "location_aoi": (
                "Lokoja LGA, Kogi State, Nigeria; Lokoja E Ward / "
                "Ajara Quarters identified in IOM assessment"
            ),
            "event_type": "Flood; mechanism not specified in the cited reports",
            "record_status": (
                "externally documented event candidate; no local geospatial "
                "flood layer in the current inventory"
            ),
            "evidence_class": "External documentary flood evidence",
            "event_start_date_utc": "unknown",
            "event_end_date_utc": "unknown",
            "event_date_precision": (
                "IOM/DTM field identification and assessment took place "
                "4-8 September 2024; the report is dated 17 September 2024. "
                "Its table identifies Ajara Quartees, Lokoja E Ward, with "
                "56 affected individuals in 10 households. These are "
                "assessment/report dates, not event onset/end dates."
            ),
            "event_reference_time_utc": "unknown",
            "observation_time_or_period": (
                "No georeferenced satellite acquisition/observation time "
                "identified for this documentary record."
            ),
            "observation_time_confidence": "low",
            "report_assessment_dates": (
                "2024-09-04 to 2024-09-08 (IOM/DTM field assessment); "
                "2024-09-17 (IOM report date)"
            ),
            "source_datasets": "IOM/DTM Flood Situation Report — Kogi State (17 September 2024)",
            "local_source_files": "none; external documentary evidence only",
            "official_reported_mapped_area_km2": "not available",
            "local_computed_area_km2": "not available",
            "mapped_area_scope": "no georeferenced mapped extent available",
            "mapped_area_method": (
                "IOM report identifies affected LGAs, ward and settlement "
                "and affected population, but does not provide a flood "
                "inundation polygon for model labels."
            ),
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "IOM/DTM Table 1 identifies Ajara Quartees, Lokoja E Ward, "
                "with 56 affected individuals in 10 households. The report "
                "does not supply a georeferenced inundation boundary."
            ),
            "source_mapping_method": (
                "IOM/DTM field assessment with NEMA, KOSEMA and Nigerian "
                "Red Cross partners. Not a satellite flood delineation."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "low",
            "target_72h_suitability": "not currently suitable for supervised labels",
            "permitted_use": (
                "Documented Lokoja flood impact candidate for future "
                "satellite-data acquisition and chronology review. Do not "
                "assume the September and October reports refer to one "
                "continuous event without further evidence."
            ),
            "known_limitations": (
                "IOM/DTM confirms impacts and 56 affected individuals in "
                "Ajara Quartees, Lokoja E Ward, during its Kogi assessment. "
                "No satellite observation timestamp, local inundation "
                "polygon or assessed-not-flooded coverage is supplied."
            ),
            "source_references": (
                "https://dtm.iom.int/sites/g/files/tmzbdl1461/files/reports/"
                "Nigeria%20-%20Flood%20Assessment%20Report_Kogi%20State%2018%20september%202024_final.pdf; "
                "https://logcluster.org/en/documents/nigeria-flood-situation-report-kogi-state-18-september-2024"
            ),
        },
        {
            "event_id": "LOKOJA_FLOOD_2025_OWORO_CANDIDATE",
            "event_name": "Oworo 2025 flash-flood incident",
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
                "IOM/DTM snapshot date is 25 September 2025 and the joint "
                "rapid assessment is dated 27 September 2025; neither date "
                "establishes incident onset or end."
            ),
            "event_reference_time_utc": "unknown",
            "observation_time_or_period": (
                "No georeferenced satellite acquisition/observation time "
                "identified for this documentary record."
            ),
            "observation_time_confidence": "low",
            "report_assessment_dates": (
                "2025-09-25 (IOM/DTM snapshot date); "
                "2025-09-27 (Joint Rapid Assessment/report date)"
            ),
            "source_datasets": "IOM/DTM Nigeria Joint Flood Situation Report — Kogi State",
            "local_source_files": "none; external documentary evidence only",
            "official_reported_mapped_area_km2": "not available",
            "local_computed_area_km2": "not available",
            "mapped_area_scope": "no georeferenced mapped extent available",
            "mapped_area_method": (
                "Report describes affected people, houses and farmland; "
                "no georeferenced flood inundation footprint is supplied."
            ),
            "mapped_feature_count": "not available",
            "spatial_coverage": (
                "A community in the wards of Oworo, Lokoja LGA; "
                "no local inundation polygon/raster in the current inventory."
            ),
            "source_mapping_method": (
                "Joint rapid assessment coordinated by IOM/DTM with KOSEMA, "
                "Nigerian Red Cross and other state agencies; not a "
                "satellite flood delineation."
            ),
            "event_existence_confidence": "high",
            "mapped_extent_confidence": "low",
            "event_timing_confidence": "low",
            "target_72h_suitability": (
                "not suitable for current riverine supervised labels; "
                "candidate only if model scope includes flash floods"
            ),
            "permitted_use": (
                "Candidate event for future field/satellite data collection. "
                "Keep separate from riverine flood events unless the model "
                "scope is explicitly broadened to include flash flooding."
            ),
            "known_limitations": (
                "The assessment/report dates do not establish exact incident "
                "onset/end or satellite observation time. No georeferenced "
                "inundation boundary or assessed-not-flooded mask is supplied. "
                "This is a flash flood, not automatically comparable to "
                "riverine events."
            ),
            "source_references": (
                "https://dtm.iom.int/reports/"
                "nigeria-joint-flood-situation-report-kogi-state-27-september-2025"
            ),
        },
    ]

    # Keep report/assessment dates distinct from event onset and satellite acquisition.
    for row in rows:
        row.setdefault("reported_occurrence_date", "unknown")
        row.setdefault("reported_event_period", "unknown")
        row.setdefault("reported_impact", "not specified")
        row.setdefault("wet_pixel_count", "not applicable")
        row.setdefault("report_assessment_dates", "not recorded")
        row.setdefault("copernicus_activation_time_utc", "not applicable")
        row.setdefault("official_reported_mapped_area_ha", "not available")

    rows[0]["reported_occurrence_date"] = (
        "2018-09-17 (Copernicus-reported Niger/Benue overflow after heavy rain; "
        "exact onset time unknown)"
    )
    rows[0]["copernicus_activation_time_utc"] = (
        "2018-09-18T21:27:00+00:00"
    )
    rows[0]["report_assessment_dates"] = (
        "2018-09-18T21:27:00+00:00 (Copernicus EMS activation time)"
    )
    rows[0]["official_reported_mapped_area_ha"] = "15466.6"
    rows[0]["reported_event_period"] = (
        "Flood onset/end not established; Copernicus news reports river "
        "overflow after heavy rain on 17 September 2018."
    )
    rows[0]["event_timing_confidence"] = "moderate"

    rows[1]["reported_event_period"] = (
        "2012-09-15 to 2012-10-29 (broad imagery period only)"
    )
    rows[1]["mapped_feature_count"] = "not applicable; raster"
    rows[1]["wet_pixel_count"] = (
        str(extent_2012["wet_pixel_count"])
        if extent_2012["wet_pixel_count"] is not None
        else "not calculated"
    )

    rows[2]["reported_occurrence_date"] = (
        "2022-09-24 (KONGONET report: Niger and Benue overflowed in Lokoja "
        "on Saturday night)"
    )
    rows[2]["reported_event_period"] = (
        "Onset/end not bounded; KONGONET assessment visits began 3 October 2022."
    )
    rows[2]["reported_impact"] = (
        "KONGONET reported more than 1,000 houses affected in Lokoja metropolis; "
        "named affected areas include Kabawa, Sarkin Noma, Adankolo, Gaduma and Ganaja."
    )
    rows[2]["event_start_date_utc"] = "unknown"

    rows[3]["location_aoi"] = (
        "Lokoja LGA, Kogi State, Nigeria; Lokoja E Ward, Ajara Quartees "
        "(settlement spelling retained from IOM source)"
    )
    rows[3]["source_datasets"] = "IOM/DTM Flood Situation Report — Kogi State (17 September 2024)"
    rows[3]["event_date_precision"] = (
        "IOM/DTM identified four locations in Kogi State impacted by floods "
        "or receiving flood-displaced persons during field assessments from "
        "4-8 September 2024. Its table lists Ajara Quartees, Lokoja E Ward, "
        "with 56 affected individuals in 10 households. The field-assessment "
        "period and report date are not event onset/end dates."
    )
    rows[3]["observation_time_or_period"] = (
        "No georeferenced satellite acquisition/observation time identified."
    )
    rows[3]["report_assessment_dates"] = (
        "2024-09-04 to 2024-09-08 (IOM/DTM field assessment); "
        "2024-09-17 (IOM report date)"
    )
    rows[3]["observation_time_confidence"] = "low"
    rows[3]["spatial_coverage"] = (
        "Ajara Quartees, Lokoja E Ward; IOM/DTM table lists 56 affected "
        "individuals in 10 households. The report does not provide a "
        "georeferenced flood inundation polygon."
    )
    rows[3]["mapped_area_method"] = (
        "No local georeferenced inundation polygon/raster is present in "
        "the project inventory. The IOM report provides affected-population "
        "counts by settlement, not a flood-area measurement."
    )
    rows[3]["source_mapping_method"] = (
        "IOM/DTM field assessment using key informants and local partners "
        "(NEMA, KOSEMA and Nigerian Red Cross); not a satellite delineation."
    )
    rows[3]["known_limitations"] = (
        "The assessment identifies flood-affected locations and affected "
        "people, but its field-assessment/report dates do not establish "
        "flood onset/end or satellite observation time. No cell-level "
        "inundation boundary or assessed-not-flooded mask is supplied."
    )
    rows[3]["source_references"] = (
        "https://dtm.iom.int/sites/g/files/tmzbdl1461/files/reports/"
        "Nigeria%20-%20Flood%20Assessment%20Report_Kogi%20State%2018%20september%202024_final.pdf; "
        "https://logcluster.org/en/documents/nigeria-flood-situation-report-kogi-state-18-september-2024"
    )
    rows[3]["reported_impact"] = (
        "IOM/DTM Table 1 lists 56 affected individuals in 10 households "
        "at Ajara Quartees, Lokoja E Ward."
    )
    rows[3]["spatial_coverage"] = (
        "Ajara Quartees, Lokoja E Ward; 56 affected individuals in "
        "10 households according to IOM/DTM Table 1. No georeferenced "
        "inundation polygon is provided."
    )

    rows[4]["event_date_precision"] = (
        "IOM/DTM snapshot date: 25 September 2025; assessment/report date: "
        "27 September 2025. The report documents a flash-flood incident "
        "affecting a community in the wards of Oworo, Lokoja LGA; these dates "
        "do not identify the precise incident onset."
    )
    rows[4]["observation_time_or_period"] = (
        "No georeferenced satellite acquisition/observation time identified."
    )
    rows[4]["report_assessment_dates"] = (
        "2025-09-25 (IOM/DTM snapshot date); "
        "2025-09-27 (Joint Rapid Assessment/report date)"
    )
    rows[4]["observation_time_confidence"] = "low"
    rows[4]["spatial_coverage"] = (
        "A community in the wards of Oworo, Lokoja LGA; the report does not "
        "provide a georeferenced inundation polygon."
    )
    rows[4]["reported_impact"] = (
        "IOM/DTM identified 960 affected individuals in 160 households; "
        "576 individuals were displaced. Up to 10 hectares of farmland "
        "were reported submerged."
    )
    rows[4]["event_timing_confidence"] = "low"

    return rows, extent_2018, extent_2012


def validate_event_records(rows):
    """Fail early if the generated event catalogue is incomplete or inconsistent."""
    required_fields = {
        "event_id",
        "event_name",
        "location_aoi",
        "event_type",
        "evidence_class",
        "event_start_date_utc",
        "event_end_date_utc",
        "event_date_precision",
        "observation_time_or_period",
        "source_datasets",
        "local_source_files",
        "official_reported_mapped_area_km2",
        "local_computed_area_km2",
        "mapped_area_scope",
        "mapped_area_method",
        "source_mapping_method",
        "spatial_coverage",
        "event_existence_confidence",
        "mapped_extent_confidence",
        "event_timing_confidence",
        "observation_time_confidence",
        "target_72h_suitability",
        "permitted_use",
        "known_limitations",
        "source_references",
    }
    confidence_levels = {"high", "moderate", "low", "unknown"}
    event_ids = [row.get("event_id") for row in rows]

    if len(event_ids) != len(set(event_ids)):
        raise ValueError("Duplicate event_id values found in the event catalogue.")

    for row in rows:
        missing = sorted(field for field in required_fields if not row.get(field))
        if missing:
            raise ValueError(
                f"{row.get('event_id', 'unknown')}: required fields missing: {missing}"
            )

        for field in (
            "event_existence_confidence",
            "mapped_extent_confidence",
            "event_timing_confidence",
            "observation_time_confidence",
        ):
            if row[field].strip().lower() not in confidence_levels:
                raise ValueError(
                    f"{row['event_id']}: invalid {field}={row[field]!r}"
                )

        if row["evidence_class"] == "External documentary flood evidence":
            if "not currently suitable" not in row["target_72h_suitability"] and (
                "not suitable" not in row["target_72h_suitability"]
            ):
                raise ValueError(
                    f"{row['event_id']}: documentary-only record must not be "
                    "marked suitable for current supervised labels."
                )


def build_documentary_reference_register():
    """Record documentary material that is not itself a confirmed event record."""
    return [
        {
            "reference_id": "LOKOJA_NEMA_2024_OCT_RESPONSE",
            "document_name": "NEMA Kogi State flood-response update",
            "document_type": "Emergency response / administrative report",
            "report_or_visit_dates": (
                "NEMA Lokoja visit: 17 October 2024; "
                "update publication: 21 October 2024"
            ),
            "location_mentioned": "Lokoja, Kogi State, Nigeria",
            "relationship_to_event_catalogue": "unresolved",
            "event_id": "unknown",
            "is_separate_confirmed_flood_event": "no",
            "reason_for_separation": (
                "The update documents a response visit in relation to the "
                "Kogi flood situation. Available evidence does not establish "
                "whether it describes the same episode as the IOM September "
                "assessment or a distinct October flood event."
            ),
            "mapped_extent_available": "no",
            "permitted_use": (
                "Supporting documentary context only. Do not count as an "
                "additional event or use as cell-level flood labels."
            ),
            "source_reference": (
                "https://nema.gov.ng/kogi-state-government-has-appreciated-the-prompt-response-of-the-national-emergency-management-agency-nema-to-the-flood-situation-in-the-state/"
            ),
        }
    ]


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
            raise ValueError(
                f"{source_name} has no source-event association."
            )

        for period in return_periods.split(";"):
            rows.append({
                "scenario_id": f"{source_name}_{period}y",
                "source_name": source_name,
                "model_or_product": model_name,
                "return_period_years": period,
                "study_context": "University of Leeds Lokoja flood-model comparison study; scenario context only, not an observed event association.",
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
    inventory, classification_map, association_map, event_2018 = (
        verify_local_evidence_registers()
    )

    catalogue, extent_2018, extent_2012 = build_event_catalogue(
        inventory, event_2018
    )
    scenarios = build_model_scenario_register(
        classification_map, association_map
    )
    documentary_references = build_documentary_reference_register()
    validate_event_records(catalogue)

    write_csv(CATALOGUE_FILE, catalogue)
    write_csv(SCENARIO_FILE, scenarios)
    write_csv(DOCUMENTARY_REFERENCE_FILE, documentary_references)

    report = {
        "task": "Phase 3 Task 3 - historical flood-event catalogue",
        "catalogue_file": str(CATALOGUE_FILE),
        "model_scenario_file": str(SCENARIO_FILE),
        "documentary_reference_file": str(DOCUMENTARY_REFERENCE_FILE),
        "event_records": len(catalogue),
        "local_observed_event_records": 2,
        "externally_documented_candidate_event_records": 3,
        "documentary_reference_records_separate": len(documentary_references),
        "event_evidence_counts": {
            "observed_local_geospatial_records": 2,
            "documentary_event_candidates": 3,
            "supporting_documentary_references_not_counted_as_events": len(documentary_references),
            "modelled_scenarios_separate": len(scenarios),
        },
        "model_scenario_records": len(scenarios),
        "methodology_file": "docs/HISTORICAL_EVENT_CATALOGUE_METHODOLOGY.md",
        "2018_polygon_extent": extent_2018,
        "2012_dfo_wet_pixel_extent": {
            **extent_2012,
            "area_scope": (
                "Entire source DFO raster extent; not clipped to Lokoja LGA "
                "or a smaller event AOI."
            ),
        },
        "confidence_fields": [
            "event_existence_confidence",
            "mapped_extent_confidence",
            "event_timing_confidence",
            "observation_time_confidence",
        ],
        "important_separation": (
            "Observed flood records and externally documented candidate "
            "events are in the historical event catalogue. Modelled "
            "return-period scenarios are in a separate register and are "
            "not observed flood events or training labels."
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
    print(f"- {DOCUMENTARY_REFERENCE_FILE} ({len(documentary_references)} supporting references)")
    print(f"- {REPORT_FILE}")
    print()
    print("Local observed-event records: 2")
    print("Externally documented candidate event records: 3")
    print("Supporting documentary references kept separate: 1")
    print("Modelled scenarios are separate and are not observed flood labels.")
    print()
    print("2018 polygon area (union):", extent_2018["union_area_km2"], "km2")
    print("2012 DFO wet-coded area:", extent_2012["wet_pixel_area_km2"], "km2")
    print("No training labels were generated.")


if __name__ == "__main__":
    main()
