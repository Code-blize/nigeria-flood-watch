import pandas as pd
from pathlib import Path

base = Path("data/processed/flood_evidence")

items = [
    ["2018 flood event", "Flood onset date",
     "Unknown", "Exact onset date not established",
     "Event chronology and satellite association"],

    ["2018 flood event", "Flood end date",
     "Unknown", "Exact end date not established",
     "Event chronology and satellite association"],

    ["Sentinel1_Lokoja_sample", "Acquisition date and time",
     "Unknown", "No embedded acquisition metadata; filename is insufficient",
     "Original source product or download record"],

    ["Sentinel1_Lokoja_sample_recovered", "Acquisition date and time",
     "Unknown", "No embedded acquisition metadata",
     "Original source product and recovery provenance"],

    ["Sentinel1_Lokoja_sample_recovered", "Relationship to original raster",
     "Unverified", "Shared band structure does not establish file lineage",
     "File checksums and recovery documentation"],

    ["OSM_Roads_Sample", "Extraction or snapshot date",
     "Unknown", "GeoJSON contains no timestamp or source metadata",
     "Original Overpass query or download record"],

    ["SRTM_NASADEM", "Product lineage and temporal provenance",
     "Unverified", "Local raster tags do not establish NASADEM product identity",
     "Original source archive and processing record"],

    ["Leeds_DFO_Lokoja", "Individual observation dates",
     "Unavailable", "Only broad imagery period is documented",
     "Original DFO observation metadata or author documentation"],

    ["EMSR314 thematic layers", "Individual source acquisition dates",
     "Unknown", "Layer membership in EMSR314 does not establish acquisition date",
     "Original EMSR314 source table and product metadata"],

    ["EMSR314_Image_Footprint", "Individual footprint acquisition dates",
     "Partially verified", "Three footprint records; individual date association requires source-table review",
     "Original EMSR314 source table"],

    ["GloFAS_September_2018", "Calendar-month coverage",
     "Not complete", "Validity dates are 2018-09-02 through 2018-10-01",
     "Preserve actual validity dates; do not label as complete September coverage"],

    ["CHIRPS_September_2018", "Original daily product variant",
     "Unverified", "Monthly raster matches daily sum but original product variant is unknown",
     "Original CHIRPS download metadata"],
]

columns = [
    "source_name",
    "temporal_field",
    "status",
    "evidence_or_limitation",
    "required_follow_up"
]

df = pd.DataFrame(items, columns=columns)

output = base / "temporal_uncertainty_register.csv"
df.to_csv(output, index=False)

print("TEMPORAL UNCERTAINTY REGISTER CREATED")
print("File:", output)
print("Records:", len(df))
print("\nStatus summary:")
print(df["status"].value_counts().to_string())
print("\nRegister:")
print(df.to_string(index=False))
