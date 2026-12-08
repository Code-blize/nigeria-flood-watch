from pathlib import Path
import pandas as pd

base = Path("data/processed/flood_evidence")
inventory = pd.read_csv(
    base / "flood_evidence_inventory.csv",
    dtype=str
).fillna("")

# Evidence URLs point to official product or repository documentation.
records = {
    "EMSR314_observed_event_a": (
        "Copernicus Emergency Management Service",
        "EMSR314 Floods in Nigeria - Lokoja Delineation Map, v1",
        "Verified",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Observed flood delineation layer within EMSR314 AOI 02 vector package"
    ),
    "EMSR314_COSMO_SkyMed": (
        "COSMO-SkyMed mission; imagery supplied through Copernicus EMS",
        "COSMO-SkyMed post-event satellite imagery",
        "Partially verified",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Mission and EMSR314 association documented; original imagery distributor and scene metadata require confirmation"
    ),
    "EMSR314_Sentinel2": (
        "European Space Agency / Copernicus",
        "Sentinel-2 pre-event satellite imagery",
        "Verified",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Source table documents Sentinel-2 acquisition on 2018-01-23"
    ),
    "EMSR314_AOI": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Area of Interest layer",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting vector layer within the Lokoja delineation package"
    ),
    "EMSR314_Built_Up": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Built-up Area layer",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting vector layer within the Lokoja delineation package"
    ),
    "EMSR314_Facilities": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Facilities layer",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting vector layer within the Lokoja delineation package"
    ),
    "EMSR314_Hydrography": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Hydrography layers",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting waterbody and river network layers"
    ),
    "EMSR314_Image_Footprint": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Image Footprint layer",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting vector layer describing imagery coverage"
    ),
    "EMSR314_Physiography": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Physiography layer",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting topographic contour layer"
    ),
    "EMSR314_Transportation": (
        "Copernicus Emergency Management Service",
        "EMSR314 Lokoja Transportation layers",
        "Verified as EMSR314 component",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Supporting transportation vector layers"
    ),
    "GloFAS_2015_2020": (
        "Copernicus Emergency Management Service; EWDS hosted by ECMWF",
        "GloFAS Historical - River discharge and related data",
        "Product family verified; v4.0 retrieval configuration documented; GRIB release not independently identified",
        "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical",
        "EWDS request configuration: dataset=cems-glofas-historical; system_version=version_4_0; hydrological_model=lisflood; product_type=consolidated; timespan=time_mean; variable=average_river_discharge_in_the_last_24_hours. The independent GRIB audit records edition=2, centre=ecmf, subCentre=0, class=gf, stream=rfsd, type=sfo, expver=0001, dataType=sfo, generatingProcessIdentifier=41, productDefinitionTemplateNumber=72, localDefinitionNumber=44, experimentVersionNumber=0001, shortName=avg_dis, and units=m**3 s**-1. The audited GRIB keys do not contain an explicit GloFAS release label such as v4.0. expver=0001 and experimentVersionNumber=0001 must not be interpreted as the GloFAS release. The 2015-2020 acquisition script reuses an existing valid ZIP without submitting a new CDS request. Its request block documents the settings used for a fresh retrieval, but is not a per-file retrieval receipt for ZIPs already present. No per-file CDS request receipt is retained."
    ),
    "GloFAS_September_2018": (
        "Copernicus Emergency Management Service; EWDS hosted by ECMWF",
        "GloFAS Historical - September 2018 discharge archive",
        "Product family verified; v4.0 retrieval configuration documented; GRIB release not independently identified",
        "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical",
        "The September request script specifies system_version=version_4_0, LISFLOOD, consolidated and time_mean. The 30 records match the annual 2018 archive and have validity dates 2018-09-02 to 2018-10-01. The audited GRIB fields do not expose an explicit GloFAS release label."
    ),
    "CHIRPS_September_2018": (
        "Climate Hazards Center, University of California, Santa Barbara",
        "Climate Hazards Center Infrared Precipitation with Stations, version 3",
        "Product family verified; local product variant unresolved",
        "https://www.chc.ucsb.edu/data/chirps3",
        "Monthly product available; final/preliminary status and local raster lineage require confirmation"
    ),
    "Leeds_DFO_Lokoja": (
        "University of Leeds; observed flood source attributed to Dartmouth Flood Observatory",
        "Analysis inputs for validation of six global flood models against observed flood events in Nigeria and Mozambique",
        "Verified",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "DFO-derived observed flooding raster; dataset DOI 10.5518/340"
    ),
    "Leeds_Analysis_Area": (
        "University of Leeds",
        "Lokoja analysis area boundary from Global Flood Model validation dataset",
        "Verified",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Study comparison boundary; not the Lokoja LGA boundary"
    ),
    "Leeds_CaMa_Flood": (
        "University of Leeds dataset; CaMa-Flood model output",
        "CaMa-Flood Lokoja 25-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Model-specific release/version not established"
    ),
    "Leeds_CIMA_UNEP": (
        "University of Leeds dataset; CIMA-UNEP model output",
        "CIMA-UNEP Lokoja 25-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Model-specific release/version not established"
    ),
    "Leeds_ECMWF": (
        "University of Leeds dataset; ECMWF model output",
        "ECMWF Lokoja 25-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Model-specific release/version not established"
    ),
    "Leeds_GLOFRIS": (
        "University of Leeds dataset; GLOFRIS model output",
        "GLOFRIS Lokoja 25-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Model-specific release/version not established"
    ),
    "Leeds_JRC": (
        "University of Leeds dataset; JRC model output",
        "JRC Lokoja 25-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Model-specific release/version not established"
    ),
    "Leeds_SSBN": (
        "University of Leeds dataset; SSBN model output",
        "SSBN Lokoja 20-year and 100-year return-period outputs",
        "Verified as dataset component",
        "https://archive.researchdata.leeds.ac.uk/411/",
        "Local archive includes a 20-year file, not a 25-year SSBN file"
    ),
    "Leeds_Aggregated_Lokoja": (
        "University of Leeds; Global Flood Partnership",
        "Aggregated fluvial flood hazard output for six Global Flood Models for the African Continent",
        "Verified",
        "https://archive.researchdata.leeds.ac.uk/79/",
        "Separate dataset DOI 10.5518/96; aggregated model agreement, not observed flooding"
    ),
    "SRTM_NASADEM": (
        "NASA LP DAAC, if NASADEM lineage is confirmed",
        "NASADEM Merged DEM Global 1 arc second V001 - candidate identity",
        "Provisional; local file lineage unresolved",
        "https://search.earthdata.nasa.gov/search?q=NASADEM",
        "Verify original DEM input and processing history before assigning NASADEM V001 to the local raster"
    ),
    "OSM_Roads_Sample": (
        "OpenStreetMap contributors, subject to source confirmation",
        "OpenStreetMap road data - Lokoja sample",
        "Provisional; extraction provenance unresolved",
        "https://www.openstreetmap.org/copyright",
        "500 road features; extraction date, query and original download endpoint not recorded"
    ),
    "Sentinel1_Lokoja_sample": (
        "Unknown; Sentinel-1 identity inferred from filename only",
        "Two-band Lokoja GeoTIFF sample - claimed Sentinel-1",
        "Unverified",
        "https://sentinels.copernicus.eu/",
        "Original SAFE product, acquisition date, polarisation and processing level not established"
    ),
    "Lokoja_LGA_Boundary": (
        "Unknown",
        "Lokoja LGA boundary shapefile",
        "Unverified",
        "",
        "Local boundary exists; original publisher and source dataset not established"
    ),
}

rows = []

for _, item in inventory.iterrows():
    name = item["source_name"]
    details = records.get(name)

    if details is None:
        raise ValueError(f"No identity verification entry for: {name}")

    provider, product, status, evidence_url, notes = details

    rows.append({
        "source_name": name,
        "provider_or_responsible_organisation": provider,
        "product_or_dataset_identity": product,
        "identity_status": status,
        "official_evidence_url": evidence_url,
        "verification_notes": notes,
        "local_file_paths": item.get("file_paths", "")
    })

result = pd.DataFrame(rows)

output = base / "source_identity_verification.csv"
result.to_csv(output, index=False)

print("SOURCE IDENTITY VERIFICATION SAVED")
print("File:", output)
print("Records:", len(result))

print("\nStatus summary:")
print(result["identity_status"].value_counts().to_string())

print("\nSources without an established identity:")
print(
    result.loc[
        result["identity_status"].str.contains(
            "Unverified|unresolved|Provisional", case=False
        ),
        ["source_name", "identity_status"]
    ].to_string(index=False)
)

print("\nAll inventory sources accounted for:",
      set(inventory["source_name"]) == set(result["source_name"]))
