from pathlib import Path
import csv
import zipfile
import rasterio
import geopandas as gpd
from rasterio.io import MemoryFile

ROOT = Path("data/raw")
OUT = Path("data/processed/flood_evidence")
OUT.mkdir(parents=True, exist_ok=True)

records = []

def add_raster(name, location, src):
    bounds = src.bounds
    records.append({
        "source_file": name,
        "location": location,
        "format": "GeoTIFF",
        "crs": str(src.crs),
        "bounds": str(bounds),
        "width": src.width,
        "height": src.height,
        "bands": src.count,
        "resolution": str(src.res),
        "feature_count": "",
        "geometry_types": "",
        "nodata": str(src.nodata),
        "acquisition_date": "Unknown unless separately documented",
        "inspection_status": "Inspected"
    })

# Inspect standalone GeoTIFFs
for path in ROOT.rglob("*"):
    if path.is_file() and path.suffix.lower() in [".tif", ".tiff"]:
        try:
            with rasterio.open(path) as src:
                add_raster(path.name, str(path), src)
        except Exception as e:
            records.append({
                "source_file": path.name,
                "location": str(path),
                "format": "GeoTIFF",
                "inspection_status": f"Inspection failed: {e}"
            })

# Inspect shapefiles
for path in ROOT.rglob("*.shp"):
    try:
        gdf = gpd.read_file(path)
        records.append({
            "source_file": path.name,
            "location": str(path),
            "format": "Shapefile",
            "crs": str(gdf.crs),
            "bounds": str(gdf.total_bounds),
            "width": "",
            "height": "",
            "bands": "",
            "resolution": "",
            "feature_count": len(gdf),
            "geometry_types": str(gdf.geom_type.value_counts().to_dict()),
            "nodata": "",
            "acquisition_date": "Unknown unless separately documented",
            "inspection_status": "Inspected"
        })
    except Exception as e:
        records.append({
            "source_file": path.name,
            "location": str(path),
            "format": "Shapefile",
            "inspection_status": f"Inspection failed: {e}"
        })

# Inspect GeoTIFFs inside ZIP archives without extracting them
for archive in ROOT.rglob("*.zip"):
    try:
        with zipfile.ZipFile(archive) as z:
            for member in z.namelist():
                if member.lower().endswith((".tif", ".tiff")):
                    try:
                        with MemoryFile(z.read(member)) as mem:
                            with mem.open() as src:
                                add_raster(
                                    Path(member).name,
                                    f"{archive}!/{member}",
                                    src
                                )
                    except Exception as e:
                        records.append({
                            "source_file": Path(member).name,
                            "location": f"{archive}!/{member}",
                            "format": "GeoTIFF in ZIP",
                            "inspection_status": f"Inspection failed: {e}"
                        })
    except Exception as e:
        print(f"Could not inspect archive {archive}: {e}")

# Save results
fields = [
    "source_file", "location", "format", "crs", "bounds",
    "width", "height", "bands", "resolution", "feature_count",
    "geometry_types", "nodata", "acquisition_date",
    "inspection_status"
]

output = OUT / "source_spatial_temporal_metadata.csv"

with output.open("w", newline="") as f:
    writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(records)

print("Metadata records:", len(records))
print("Output:", output)
print("\nFormat counts:")
for fmt in sorted({r.get("format", "Unknown") for r in records}):
    print(fmt, sum(r.get("format") == fmt for r in records))

print("\nInspection failures:")
for r in records:
    if "failed" in r.get("inspection_status", "").lower():
        print(r["location"], r["inspection_status"])
