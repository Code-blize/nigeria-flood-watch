import geopandas as gpd

path = (
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp"
)

gdf = gpd.read_file(path)

print("FEATURE COUNT:", len(gdf))
print("CRS:", gdf.crs)
print("FIELDS:", gdf.columns.tolist())
print("\nFIRST 10 ATTRIBUTE RECORDS:")

attributes = gdf.drop(columns=gdf.geometry.name)
print(attributes.head(10).to_string(index=False))

print("SOURCE ID COUNTS:")
print(gdf["dmg_src_id"].value_counts(dropna=False))

all_linked = (
    gdf["dmg_src_id"].notna().all()
    and gdf["dmg_src_id"].astype(str).str.strip().eq("2").all()
)

print("\nAre all 1,509 polygons linked to COSMO-SkyMed source ID 2?")
print(all_linked)