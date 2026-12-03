from pathlib import Path
import re
import pandas as pd

BASE = Path("data/processed/flood_evidence")

classification_file = BASE / "evidence_classification.csv"
metadata_file = BASE / "source_spatial_temporal_metadata.csv"
missing_file = BASE / "missing_evidence_register.csv"

output_file = BASE / "flood_evidence_inventory.csv"
unmatched_file = BASE / "inventory_unmatched_metadata.csv"
missing_metadata_file = BASE / "inventory_sources_without_spatial_metadata.csv"

classification = pd.read_csv(classification_file).fillna("")
metadata = pd.read_csv(metadata_file).fillna("")
missing = pd.read_csv(missing_file).fillna("")

# Match inspected files to the source groups in evidence_classification.csv.
# Matching uses both the filename and its recorded location.
def identify_source(row):
    name = str(row["source_file"]).lower()
    location = str(row["location"]).lower()
    value = f"{name} {location}"

    # Exclude other study locations from the Lokoja inventory.
    if "chemba" in value or "idah" in value:
        return None

    rules = [
        ("EMSR314_observed_event_a", ["observed_event_a"]),
        ("EMSR314_COSMO_SkyMed", ["cosmo", "sky-med", "skymed"]),
        ("EMSR314_Sentinel2", ["sentinel-2", "sentinel2"]),
        ("Sentinel1_Lokoja_sample", ["sentinel1", "sentinel-1"]),
        ("CHIRPS_September_2018", ["chirps"]),
        ("Leeds_DFO_Lokoja", ["lokoja_dfo_observed_flooding"]),
        ("Leeds_Aggregated_Lokoja", ["lokoja_25y_aggregated"]),
        ("Leeds_CaMa_Flood", ["cama-flood", "cama_flood"]),
        ("Leeds_CIMA_UNEP", ["cima-unep", "cima_unep"]),
        ("Leeds_ECMWF", ["ecmwf"]),
        ("Leeds_GLOFRIS", ["glofris"]),
        ("Leeds_JRC", ["jrc"]),
        ("Leeds_SSBN", ["ssbn"]),
        ("Leeds_Analysis_Area", ["analysis_area", "analysis_areas"]),
        ("EMSR314_AOI", ["area_of_interest_a"]),
        ("EMSR314_Hydrography", ["hydrography_a", "hydrography_l"]),
        ("EMSR314_Built_Up", ["built_up_a"]),
        ("EMSR314_Transportation", ["transportation_l", "transportation_p"]),
        ("EMSR314_Facilities", ["facilities_p"]),
        ("EMSR314_Image_Footprint", ["image_footprint_a"]),
        ("SRTM_NASADEM", ["srtm", "nasadem"]),
        ("OSM_Roads_Sample", ["osm_roads", "roads_sample"]),
    ]

    for source_name, patterns in rules:
        if any(pattern in value for pattern in patterns):
            return source_name

    if "physiography" in value:
        return "EMSR314_Physiography"

    if "lokoja_lga" in value:
        return "Lokoja_LGA_Boundary"

    return None


metadata["matched_source_name"] = metadata.apply(identify_source, axis=1)

# Keep unmatched Lokoja metadata visible for manual review.
unmatched = metadata[
    metadata["matched_source_name"].isna()
].copy()

unmatched.to_csv(unmatched_file, index=False)

# Exclude Chemba/Idah records and retain all matched Lokoja metadata.
matched = metadata[
    metadata["matched_source_name"].notna()
].copy()

# Aggregate multiple inspected files belonging to one source dataset.
def combine_values(series):
    values = []
    for value in series:
        value = str(value).strip()
        if value and value not in values:
            values.append(value)
    return " | ".join(values)

metadata_columns = [
    "location", "format", "crs", "bounds", "width", "height",
    "bands", "resolution", "feature_count", "geometry_types",
    "nodata", "acquisition_date", "inspection_status"
]

if not matched.empty:
    aggregated = (
        matched.groupby("matched_source_name")[metadata_columns]
        .agg(combine_values)
        .reset_index()
        .rename(columns={"matched_source_name": "source_name"})
    )
else:
    aggregated = pd.DataFrame(columns=["source_name"] + metadata_columns)

# Start with all classified source groups, including those without
# a spatial metadata record (for example, GRIB discharge archives).
inventory = classification.merge(
    aggregated,
    on="source_name",
    how="left"
)

# Add inspected Lokoja datasets that were not in the original
# 24-group classification list.
extra_sources = [
    "EMSR314_Physiography",
    "Lokoja_LGA_Boundary",
]

for source_name in extra_sources:
    if source_name in aggregated["source_name"].values:
        if source_name not in inventory["source_name"].values:
            extra = aggregated[aggregated["source_name"] == source_name].copy()
            extra["classification"] = "Supporting geographical data"
            extra["event_association"] = "Event-unspecified"
            extra["notes"] = "Additional Lokoja supporting dataset identified during metadata inspection"
            inventory = pd.concat([inventory, extra], ignore_index=True)

# Add the exact paths for every inspected file to the relevant source group.
path_map = (
    matched.groupby("matched_source_name")["location"]
    .agg(combine_values)
    .to_dict()
)

inventory["file_paths"] = inventory["source_name"].map(path_map).fillna("")

# Record spatial metadata availability without implying that
# missing spatial metadata means the source itself is unavailable.
inventory["spatial_metadata_status"] = inventory["source_name"].apply(
    lambda name: (
        "Available"
        if name in set(aggregated["source_name"])
        else "No spatial metadata record in current inspection"
    )
)

# Add a suitability field based on the established source classification.
def suitability(row):
    source = row["source_name"]
    category = row["classification"]

    if source == "EMSR314_observed_event_a":
        return "Primary observed flood evidence for 2018"
    if source == "Leeds_DFO_Lokoja":
        return "Historical observed flood evidence for 2012; not the 2018 event"
    if category == "Modelled discharge":
        return "Modelled discharge; keep separate from observed flood evidence"
    if category == "Modelled flood hazard":
        return "Historical modelled hazard; use for comparison, not as observed flooding"
    if category == "Satellite imagery":
        return "Supporting imagery; acquisition and band metadata must be verified"
    if category == "Rainfall evidence":
        return "Rainfall context; units and temporal aggregation require verification"
    if category == "Supporting geographical data":
        return "Supporting spatial context"
    return "Review before analytical use"

inventory["recommended_use"] = inventory.apply(suitability, axis=1)

# Attach relevant missing-evidence notes to each source group.
def related_gaps(source_name):
    if source_name == "Sentinel1_Lokoja_sample":
        terms = ["Sentinel-1"]
    elif source_name == "CHIRPS_September_2018":
        terms = ["CHIRPS"]
    elif source_name.startswith("Leeds_DFO"):
        terms = ["DFO"]
    elif source_name.startswith("EMSR314"):
        terms = ["EMSR314"]
    elif source_name.startswith("GloFAS"):
        terms = ["GloFAS"]
    else:
        terms = []

    selected = missing[
        missing["related_source"].apply(
            lambda value: any(term.lower() in str(value).lower() for term in terms)
        )
    ]

    return " | ".join(
        f'{row["item"]}: {row["status"]}'
        for _, row in selected.iterrows()
    )

inventory["documented_gaps"] = inventory["source_name"].apply(related_gaps)

# Add inventory-level review status.
inventory["inventory_review_status"] = inventory.apply(
    lambda row: (
        "Review: spatial metadata not inspected"
        if row["spatial_metadata_status"] != "Available"
        else "Metadata inspected; source-specific validation still required"
    ),
    axis=1
)

# Arrange the most useful columns first.
columns = [
    "source_name",
    "classification",
    "event_association",
    "notes",
    "file_paths",
    "location",
    "format",
    "crs",
    "bounds",
    "width",
    "height",
    "bands",
    "resolution",
    "feature_count",
    "geometry_types",
    "nodata",
    "acquisition_date",
    "inspection_status",
    "spatial_metadata_status",
    "recommended_use",
    "documented_gaps",
    "inventory_review_status",
]

inventory = inventory[columns]
inventory = inventory.sort_values("source_name").reset_index(drop=True)

inventory.to_csv(output_file, index=False)

# Report what was produced and what still needs attention.
print("\n" + "=" * 70)
print("FLOOD EVIDENCE INVENTORY GENERATED")
print("=" * 70)
print("Output:", output_file)
print("Inventory rows:", len(inventory))
print("Original classified source groups:", len(classification))
print("Additional supporting datasets:", len(extra_sources))
print("Matched metadata records:", len(matched))
print("Unmatched metadata records:", len(unmatched))
print("Sources without spatial metadata:", (inventory["spatial_metadata_status"] != "Available").sum())

print("\nClassification summary:")
print(inventory["classification"].value_counts().to_string())

print("\nUnmatched metadata:")
if unmatched.empty:
    print("None")
else:
    print(unmatched[["source_file", "location"]].to_string(index=False))

print("\nSources without spatial metadata:")
print(
    inventory.loc[
        inventory["spatial_metadata_status"] != "Available",
        ["source_name", "classification"]
    ].to_string(index=False)
)

print("\nSaved supporting review file:", unmatched_file)
print("Inventory generation complete.")
