from pathlib import Path
import pandas as pd

base = Path("data/processed/flood_evidence")

inventory = pd.read_csv(
    base / "flood_evidence_inventory.csv",
    dtype="string"
).fillna("")

raster = pd.read_csv(
    base / "product_raster_technical_specs.csv",
    dtype="string"
).fillna("")

grib = pd.read_csv(
    base / "product_grib_technical_specs.csv",
    dtype="string"
).fillna("")

# Official documentation comparisons. Do not infer an exact
# local product version from matching technical characteristics.
specs = {
    "GloFAS_2015_2020": (
        "Daily modelled river discharge; LISFLOOD forced by ERA5; "
        "approximately 0.05 degree grid; GRIB2 supported",
        "Six annual files; 365/366 daily messages per year; avg_dis; "
        "m3/s; 0-24h average; 42 grid points",
        "Broadly consistent",
        "The acquisition scripts specify system_version=version_4_0, LISFLOOD, consolidated, time_mean and avg_dis. The GRIB audit records GRIB2/product metadata but no explicit GloFAS release label. The 2015-2020 script may reuse existing ZIPs, so per-file request receipts are not retained.",
        "https://confluence.ecmwf.int/pages/viewpage.action?pageId=400501522"
    ),
    "GloFAS_September_2018": (
        "Daily modelled river discharge; approximately 0.05 degree grid",
        "30 messages; avg_dis; m3/s; 0-24h average; 42 grid points",
        "Partially consistent",
        "The 30 records match the annual 2018 archive and have validity dates 2018-09-02 to 2018-10-01, not calendar September. The request specifies v4.0, but audited GRIB fields do not independently identify a GloFAS release label.",
        "https://ewds.climate.copernicus.eu/datasets/cems-glofas-historical"
    ),
    "CHIRPS_September_2018": (
        "CHIRPS v3; 0.05 degree rainfall grid; monthly product available; "
        "preliminary and final variants",
        "8 x 8 pixels; approximately 0.05 degree; one band; "
        "band description monthly_precipitation_mm",
        "Broadly consistent",
        "Confirm final/preliminary variant and whether band description and units "
        "come from the original product",
        "https://www.chc.ucsb.edu/data/chirps3"
    ),
    "Sentinel1_Lokoja_sample": (
        "Sentinel-1 GRD can provide VV/VH polarisation; 10 m pixel spacing "
        "available for high-resolution IW/SM products",
        "Two bands labelled VV and VH; 10 m; EPSG:32632; float64",
        "Partially consistent",
        "Original product, acquisition mode, processing level and calibration "
        "are not established",
        "https://documentation.dataspace.copernicus.eu/Data/Sentinel1.html"
    ),
    "SRTM_NASADEM": (
        "NASADEM HGT V001: 1 arc-second, approximately 30 m elevation product",
        "Three-band local raster; elevation, slope and aspect; "
        "approximately 0.0002695 degree pixel size",
        "Partially consistent",
        "Local file lineage and processing history unresolved; cannot confirm "
        "NASADEM V001 solely from resolution",
        "https://doi.org/10.5067/MEaSUREs/NASADEM/NASADEM_HGT.001"
    ),
    "Leeds_DFO_Lokoja": (
        "Observed flooding raster; WGS84; 1/1200 degree, approximately 90 m",
        "1370 x 1272; EPSG:4326; uint8; approximately 0.0008333 degree",
        "Consistent",
        "No explicit NoData; zero values cannot be reliably separated into dry "
        "and unobserved pixels",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_Analysis_Area": (
        "Lokoja, Idah and Chemba study analysis boundaries",
        "Lokoja boundary is included in the archive",
        "Identity consistent",
        "Verify geometry and spatial extent separately; not the entire Lokoja LGA",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_CaMa_Flood": (
        "CaMa-Flood model output; 25-year and 100-year return periods",
        "100-year raster: float32; 25-year raster: uint8",
        "Partially consistent",
        "Inspect value ranges and NoData handling before interpretation",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_CIMA_UNEP": (
        "CIMA-UNEP model output; 25-year and 100-year return periods",
        "100-year raster: float32; 25-year raster: uint8",
        "Partially consistent",
        "Inspect value ranges and NoData handling before interpretation",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_ECMWF": (
        "ECMWF model output; 25-year and 100-year return periods",
        "100-year raster: float32; 25-year raster: uint8",
        "Partially consistent",
        "Inspect value ranges and NoData handling before interpretation",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_GLOFRIS": (
        "GLOFRIS model output; 25-year and 100-year return periods",
        "100-year raster: float32; 25-year raster: uint8",
        "Partially consistent",
        "Inspect value ranges and NoData handling before interpretation",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_JRC": (
        "JRC model output; 25-year and 100-year return periods",
        "100-year raster: float32; 25-year raster: uint8",
        "Partially consistent",
        "Inspect value ranges and NoData handling before interpretation",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_SSBN": (
        "SSBN model output; dataset documentation describes 25-year and "
        "100-year outputs",
        "100-year raster present; local lower return-period file is labelled 20y",
        "Discrepancy",
        "Do not relabel the 20-year raster as 25-year; investigate original archive",
        "https://doi.org/10.5518/340"
    ),
    "Leeds_Aggregated_Lokoja": (
        "WGS84; approximately 90 m; integer value represents agreement "
        "among six models, from 0 to 6; zero means dry/no data",
        "1370 x 1272; EPSG:4326; uint8; approximately 0.0008333 degree",
        "Broadly consistent",
        "No explicit NoData in local raster; zero remains ambiguous between dry "
        "and NoData",
        "https://doi.org/10.5518/96"
    ),
}

# Official identity of EMSR314 vector components is established,
# but detailed technical specifications must be checked against
# the actual component files and source product documentation.
for name in [
    "EMSR314_observed_event_a",
    "EMSR314_COSMO_SkyMed",
    "EMSR314_Sentinel2",
    "EMSR314_AOI",
    "EMSR314_Built_Up",
    "EMSR314_Facilities",
    "EMSR314_Hydrography",
    "EMSR314_Image_Footprint",
    "EMSR314_Physiography",
    "EMSR314_Transportation",
]:
    specs[name] = (
        "Component of Copernicus EMSR314 Lokoja delineation product",
        "Local component properties recorded in spatial metadata inspection",
        "Identity consistent; component specification review pending",
        "Refer to original EMSR314 product documentation and source table",
        "https://mapping.emergency.copernicus.eu/activations/EMSR314/"
    )

# Other sources without sufficient official technical specifications.
for name in ["OSM_Roads_Sample", "Lokoja_LGA_Boundary"]:
    specs[name] = (
        "No sufficiently specific technical specification established",
        "Local file properties recorded separately",
        "Not yet comparable",
        "Original extraction or publisher provenance remains unresolved",
        ""
    )

rows = []

for _, item in inventory.iterrows():
    name = item["source_name"]

    official, local, status, notes, url = specs.get(
        name,
        (
            "Not established",
            "Local technical inspection available where applicable",
            "Not yet comparable",
            "Official product specification research still required",
            ""
        )
    )

    rows.append({
        "source_name": name,
        "official_specification": official,
        "local_observed_specification": local,
        "comparison_status": status,
        "discrepancies_and_follow_up": notes,
        "official_reference": url
    })

result = pd.DataFrame(rows)

output = base / "product_specification_comparison.csv"
result.to_csv(output, index=False)

print("PRODUCT SPECIFICATION COMPARISON CREATED")
print("Output:", output)
print("Records:", len(result))

print("\nComparison status:")
print(result["comparison_status"].value_counts().to_string())

print("\nDiscrepancies requiring attention:")
print(
    result.loc[
        result["comparison_status"].isin(
            ["Discrepancy", "Partially consistent", "Not yet comparable"]
        ),
        ["source_name", "comparison_status", "discrepancies_and_follow_up"]
    ].to_string(index=False)
)

print("\nAll inventory sources accounted for:",
      set(inventory["source_name"]) == set(result["source_name"]))
