from pathlib import Path
import pandas as pd

base = Path("data/processed/flood_evidence")

inventory = pd.read_csv(
    base / "flood_evidence_inventory.csv",
    dtype=str
).fillna("")

identity = pd.read_csv(
    base / "source_identity_verification.csv",
    dtype=str
).fillna("")

# Official product/documentation pages.
# These are not automatically the original download URLs.
url_map = {
    "EMSR314_observed_event_a": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_COSMO_SkyMed": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Sentinel2": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_AOI": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Built_Up": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Facilities": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Hydrography": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Image_Footprint": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Physiography": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "EMSR314_Transportation": (
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/",
        "Official activation page",
        "Verified"
    ),
    "GloFAS_2015_2020": (
        "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical",
        "Official product catalogue",
        "Verified"
    ),
    "GloFAS_September_2018": (
        "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical",
        "Official product catalogue",
        "Verified"
    ),
    "CHIRPS_September_2018": (
        "https://www.chc.ucsb.edu/data/chirps3",
        "Official product documentation",
        "Verified"
    ),
    "Leeds_DFO_Lokoja": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_Analysis_Area": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_CaMa_Flood": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_CIMA_UNEP": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_ECMWF": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_GLOFRIS": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_JRC": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_SSBN": (
        "https://doi.org/10.5518/340",
        "Official dataset DOI",
        "Verified"
    ),
    "Leeds_Aggregated_Lokoja": (
        "https://doi.org/10.5518/96",
        "Official dataset DOI",
        "Verified"
    ),
    "Sentinel1_Lokoja_sample": (
        "https://dataspace.copernicus.eu/data-collections/copernicus-sentinel-missions/sentinel-1",
        "Official mission/product information",
        "Mission page verified; local file lineage unresolved"
    ),
    "SRTM_NASADEM": (
        "https://doi.org/10.5067/MEaSURES/NASADEM/NASADEM_HGT.001",
        "Official candidate product DOI",
        "Candidate only; local file lineage unresolved"
    ),
    "OSM_Roads_Sample": (
        "https://www.openstreetmap.org/copyright",
        "Official copyright and licence page",
        "Licence page verified; extraction URL unknown"
    ),
    "Lokoja_LGA_Boundary": (
        "",
        "No original publisher identified",
        "Unknown"
    ),
}

rows = []

for _, item in inventory.iterrows():
    name = item["source_name"]
    url, url_type, status = url_map.get(
        name,
        ("", "Not identified", "Unknown")
    )

    rows.append({
        "source_name": name,
        "official_product_or_documentation_url": url,
        "url_type": url_type,
        "url_verification_status": status,
        "original_download_url": "Unknown",
        "local_download_location": item.get("file_paths", ""),
        "notes": (
            "Official reference page does not establish the original "
            "download endpoint for the local file."
        )
    })

result = pd.DataFrame(rows)

output = base / "source_url_verification.csv"
result.to_csv(output, index=False)

print("SOURCE URL REGISTER CREATED")
print("Output:", output)
print("Records:", len(result))

print("\nURL status:")
print(result["url_verification_status"].value_counts().to_string())

print("\nSources with no official URL identified:")
print(
    result.loc[
        result["official_product_or_documentation_url"] == "",
        "source_name"
    ].to_string(index=False)
)

print("\nOriginal download URLs still unknown:",
      (result["original_download_url"] == "Unknown").sum())
