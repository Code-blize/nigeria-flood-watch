import pandas as pd
from pathlib import Path

base = Path("data/processed/flood_evidence")
source_file = base / "source_metadata_register.csv"

df = pd.read_csv(source_file)

records = {
    "CHIRPS_September_2018": (
        "LOKOJA_FLOOD_2018",
        "Event-period rainfall context",
        "September 2018; exact flood overlap unknown",
        "Partially verified"
    ),
    "EMSR314_AOI": (
        "LOKOJA_FLOOD_2018",
        "Emergency mapping study area",
        "2018 activation; acquisition date unknown",
        "Event association verified"
    ),
    "EMSR314_Built_Up": (
        "LOKOJA_FLOOD_2018",
        "Emergency mapping thematic layer",
        "2018 activation; source acquisition date unknown",
        "Event association verified"
    ),
    "EMSR314_COSMO_SkyMed": (
        "LOKOJA_FLOOD_2018",
        "Post-event satellite observation",
        "2018-09-20 05:25 UTC",
        "Date verified"
    ),
    "EMSR314_Facilities": (
        "LOKOJA_FLOOD_2018",
        "Emergency mapping thematic layer",
        "2018 activation; source acquisition date unknown",
        "Event association verified"
    ),
    "EMSR314_Hydrography": (
        "LOKOJA_FLOOD_2018",
        "Emergency mapping thematic layer",
        "2018 activation; source acquisition date unknown",
        "Event association verified"
    ),
    "EMSR314_Image_Footprint": (
        "LOKOJA_FLOOD_2018",
        "Satellite image coverage reference",
        "Associated with EMSR314; individual dates require source-table confirmation",
        "Partially verified"
    ),
    "EMSR314_Physiography": (
        "LOKOJA_FLOOD_2018",
        "Supporting physiographic reference",
        "Underlying source date unknown",
        "Partially verified"
    ),
    "EMSR314_Sentinel2": (
        "LOKOJA_FLOOD_2018",
        "Pre-event satellite reference",
        "2018-01-23 09:53 UTC",
        "Date verified"
    ),
    "EMSR314_Transportation": (
        "LOKOJA_FLOOD_2018",
        "Emergency mapping thematic layer",
        "2018 activation; source acquisition date unknown",
        "Event association verified"
    ),
    "EMSR314_observed_event_a": (
        "LOKOJA_FLOOD_2018",
        "Mapped post-event flood extent",
        "Derived from EMSR314 post-event observation dated 2018-09-20",
        "Date association verified"
    ),
    "GloFAS_2015_2020": (
        "LOKOJA_FLOOD_2018",
        "Historical hydrological time series",
        "2015-01-01 to 2020-12-31",
        "Temporal coverage verified"
    ),
    "GloFAS_September_2018": (
        "LOKOJA_FLOOD_2018",
        "Event-period hydrological evidence",
        "2018-09-02 to 2018-10-01 by validity date",
        "Temporal coverage verified; v4.0 retrieval configuration documented; GRIB release not independently identified"
    ),
    "Leeds_Aggregated_Lokoja": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model-agreement evidence",
        "Return-period scenario; not an observation date",
        "Event association verified"
    ),
    "Leeds_Analysis_Area": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical validation spatial reference",
        "No acquisition date applicable",
        "Event association verified"
    ),
    "Leeds_CIMA_UNEP": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "25-year and 100-year scenarios",
        "Event association verified"
    ),
    "Leeds_CaMa_Flood": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "25-year and 100-year scenarios",
        "Event association verified"
    ),
    "Leeds_DFO_Lokoja": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical observed flood evidence",
        "Reported imagery period 2012-09-15 to 2012-10-29",
        "Period verified; individual dates unavailable"
    ),
    "Leeds_ECMWF": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "25-year and 100-year scenarios",
        "Event association verified"
    ),
    "Leeds_GLOFRIS": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "25-year and 100-year scenarios",
        "Event association verified"
    ),
    "Leeds_JRC": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "25-year and 100-year scenarios",
        "Event association verified"
    ),
    "Leeds_SSBN": (
        "LOKOJA_FLOOD_2012_VALIDATION",
        "Historical model scenario",
        "100-year and 20-year local outputs",
        "Event association verified; 20-year qualification retained"
    ),
    "Lokoja_LGA_Boundary": (
        "GENERAL_REFERENCE",
        "Administrative boundary",
        "Boundary source date unknown",
        "Temporal provenance unresolved"
    ),
    "OSM_Roads_Sample": (
        "GENERAL_REFERENCE",
        "Infrastructure reference",
        "Snapshot date unknown",
        "Temporal provenance unresolved"
    ),
    "SRTM_NASADEM": (
        "GENERAL_REFERENCE",
        "Terrain reference",
        "Underlying source date and local lineage unknown",
        "Temporal provenance unresolved"
    ),
    "Sentinel1_Lokoja_sample": (
        "UNVERIFIED",
        "Potential satellite observation",
        "Filename contains 2018; acquisition date not established",
        "Event association unverified"
    ),
}

rows = []

for _, source in df.iterrows():
    name = source["source_name"]

    if name not in records:
        raise ValueError(f"Missing classification for {name}")

    event, role, period, status = records[name]

    rows.append({
        "source_name": name,
        "associated_event": event,
        "evidence_role": role,
        "verified_temporal_association": period,
        "verification_status": status
    })

out = pd.DataFrame(rows)
destination = base / "source_event_association.csv"
out.to_csv(destination, index=False)

print("EVENT ASSOCIATION REGISTER CREATED")
print("File:", destination)
print("Records:", len(out))
print("\nAssociation summary:")
print(out["associated_event"].value_counts().to_string())
print("\nVerification summary:")
print(out["verification_status"].value_counts().to_string())
