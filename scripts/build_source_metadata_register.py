from pathlib import Path
import pandas as pd

base = Path("data/processed/flood_evidence")
inventory_path = base / "flood_evidence_inventory.csv"
output_path = base / "source_metadata_register.csv"

inventory = pd.read_csv(inventory_path, dtype=str).fillna("")

# Only enter information already established by our inspection or
# documented source records. Leave unverified information as Unknown.
verified = {
    "EMSR314_observed_event_a": {
        "provider": "Copernicus Emergency Management Service",
        "product": "EMSR314 Lokoja Delineation",
        "version": "v1",
        "acquisition_date": "2018-09-20",
        "event_date": "2018; exact onset and end unknown",
        "temporal_coverage": "Post-event observation on 2018-09-20 05:25 UTC",
        "license": "Not verified",
        "notes": "1509 riverine flood polygons; semi-automatic extraction; COSMO-SkyMed post-event imagery"
    },
    "EMSR314_COSMO_SkyMed": {
        "provider": "Copernicus EMS source imagery",
        "product": "COSMO-SkyMed",
        "acquisition_date": "2018-09-20 05:25 UTC",
        "event_date": "2018; exact onset and end unknown",
        "temporal_coverage": "Single post-event acquisition",
        "license": "Not verified",
        "notes": "Source date documented in the EMSR314 source table; separate original imagery metadata not inspected"
    },
    "EMSR314_Sentinel2": {
        "provider": "Copernicus EMS source imagery",
        "product": "Sentinel-2",
        "acquisition_date": "2018-01-23 09:53 UTC",
        "event_date": "Pre-event reference imagery for 2018 event",
        "temporal_coverage": "Single pre-event acquisition",
        "license": "Not verified",
        "notes": "10 m resolution as documented in the EMSR314 source table"
    },
    "Sentinel1_Lokoja_sample": {
        "provider": "European Space Agency",
        "product": "Sentinel-1 sample GeoTIFF",
        "acquisition_date": "Unknown",
        "event_date": "2018 association unverified",
        "license": "Not verified",
        "notes": "Two-band sample; acquisition date and band meanings not established from TIFF tags"
    },
    "CHIRPS_September_2018": {
        "provider": "CHIRPS data product",
        "product": "CHIRPS v3 monthly raster",
        "acquisition_date": "Not applicable; gridded rainfall product",
        "event_date": "September 2018",
        "temporal_coverage": "September 2018; monthly aggregation indicated by filename, product documentation still to be checked",
        "license": "Not verified",
        "notes": "8 x 8 pixels at approximately 0.05 degrees; rainfall units and accumulation definition unverified"
    },
    "GloFAS_2015_2020": {
        "provider": "Copernicus Emergency Management Service",
        "product": "GloFAS historical river discharge GRIB archives",
        "version": "Requested system_version=version_4_0 (retrieval configuration; not independently confirmed by a GloFAS release field in the GRIB)",
        "acquisition_date": "Not applicable; modelled daily discharge",
        "event_date": "Includes 2018",
        "temporal_coverage": "2015-01-01 to 2020-12-31; 2192 daily records across six annual archives",
        "license": "Not verified",
        "notes": "avg_dis; m3/s; 0-24 hour mean; 42 grid points; no missing calendar days in annual archive checks. Request configuration specifies v4.0; audited GRIB fields do not independently identify the GloFAS release. Existing ZIPs may be reused without a new request."
    },
    "GloFAS_September_2018": {
        "provider": "Copernicus Emergency Management Service",
        "product": "GloFAS historical consolidated river discharge GRIB archive",
        "version": "Requested system_version=version_4_0 (retrieval configuration; not independently confirmed by a GloFAS release field in the GRIB)",
        "acquisition_date": "Not applicable; modelled daily discharge",
        "event_date": "September 2018",
        "temporal_coverage": "30 daily records; validity dates 2018-09-02 to 2018-10-01; records match corresponding annual 2018 archive records",
        "license": "Not verified",
        "notes": "The September request specifies v4.0, LISFLOOD, consolidated and time_mean; audited GRIB fields do not independently identify the GloFAS release. The 30 records match the annual 2018 archive."
    },
    "Leeds_DFO_Lokoja": {
        "provider": "University of Leeds; flood observation source attributed to DFO",
        "product": "Lokoja DFO Observed Flooding raster",
        "acquisition_date": "Historical imagery period reported as 2012-09-15 to 2012-10-29",
        "event_date": "2012 Nigeria floods",
        "temporal_coverage": "Historical 2012 flood mapping period; exact per-pixel observation dates unavailable",
        "license": "Not verified",
        "notes": "Binary raster; 1=wet and 0=dry/no data according to supplied README; zeros cannot be separated reliably into dry and NoData"
    },
    "Leeds_Analysis_Area": {
        "provider": "University of Leeds",
        "product": "Lokoja Analysis Area boundary",
        "event_date": "2012 validation dataset",
        "license": "Not verified",
        "notes": "Study comparison boundary; not assumed to represent the entire Lokoja LGA"
    },
    "Leeds_Aggregated_Lokoja": {
        "provider": "University of Leeds",
        "product": "Lokoja 25-year Aggregated Flood Models",
        "event_date": "2012 validation dataset",
        "temporal_coverage": "Modelled return-period scenario; not an observed event date",
        "license": "Not verified",
        "notes": "Aggregated agreement among six models; modelled hazard, not observed flooding"
    },
    "OSM_Roads_Sample": {
        "provider": "OpenStreetMap contributors",
        "product": "Lokoja roads GeoJSON sample",
        "acquisition_date": "Unknown",
        "event_date": "Event-unspecified",
        "temporal_coverage": "Snapshot date unknown",
        "license": "Verify applicable OpenStreetMap ODbL attribution and terms",
        "notes": "500 LineString features; EPSG:4326; extent 6.6975-6.7462079 E, 7.775789-7.8261451 N"
    },
    "SRTM_NASADEM": {
        "provider": "NASA",
        "product": "NASADEM elevation and terrain derivatives",
        "acquisition_date": "Underlying elevation mission data; product-specific metadata not yet recorded",
        "event_date": "Event-unspecified",
        "license": "Verify product-specific terms",
        "notes": "Three-band elevation, slope and aspect raster; EPSG:4326"
    },
}

columns = [
    "source_name",
    "provider",
    "product",
    "version",
    "source_url",
    "download_location",
    "acquisition_date",
    "event_date",
    "spatial_coverage",
    "temporal_coverage",
    "crs",
    "resolution",
    "license",
    "metadata_status",
    "notes",
]

rows = []

for _, item in inventory.iterrows():
    name = item["source_name"]
    details = verified.get(name, {})

    rows.append({
        "source_name": name,
        "provider": details.get("provider", "Unknown"),
        "product": details.get("product", "Unknown"),
        "version": details.get("version", "Unknown"),
        "source_url": "Not recorded",
        "download_location": item.get("file_paths", ""),
        "acquisition_date": details.get("acquisition_date", "Unknown"),
        "event_date": details.get("event_date", item.get("event_association", "Unknown")),
        "spatial_coverage": item.get("bounds", "Not recorded"),
        "temporal_coverage": details.get("temporal_coverage", "Unknown"),
        "crs": item.get("crs", "Not recorded"),
        "resolution": item.get("resolution", "Not recorded"),
        "license": details.get("license", "Not verified"),
        "metadata_status": (
            "Partially documented"
            if details
            else "Requires source metadata research"
        ),
        "notes": details.get("notes", "Provider, product details, source URL and licence still require verification"),
    })

register = pd.DataFrame(rows, columns=columns)
register.to_csv(output_path, index=False)

print("SOURCE METADATA REGISTER CREATED")
print("File:", output_path)
print("Source records:", len(register))
print("\nMetadata status:")
print(register["metadata_status"].value_counts().to_string())
print("\nSources requiring further research:")
print(
    register.loc[
        register["metadata_status"] == "Requires source metadata research",
        "source_name"
    ].to_string(index=False)
)
