from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import geopandas as gpd
import pandas as pd
import shapely
from shapely import make_valid
from shapely.ops import unary_union
from shapely.validation import explain_validity

def find_repository_root() -> Path:
    script_path = Path(__file__).resolve()
    for candidate in (script_path.parent, *script_path.parents, Path.cwd().resolve()):
        if (candidate / "data").is_dir() and (candidate / "docs").is_dir() and (candidate / "scripts").is_dir():
            return candidate
    raise RuntimeError(
        "Repository root not found. Run this script from the repository root "
        "or place it under scripts/phase3/."
    )


ROOT = find_repository_root()

SOURCE = Path(
    "data/raw/EMSR314_02_extracted/"
    "EMSR314_02LOKOJA_DEL_v1_observed_event_a.shp"
)
OUTPUT_DIR = Path("data/processed/ml/derived")
OUTPUT_GPKG = OUTPUT_DIR / "emsr314_2018_flood_polygons_repaired.gpkg"
OUTPUT_LAYER = "flood_polygons_repaired"
OUTPUT_AUDIT = OUTPUT_DIR / "emsr314_2018_geometry_repair_audit.csv"
OUTPUT_REPORT = OUTPUT_DIR / "emsr314_2018_geometry_repair_report.json"

EXPECTED_FEATURES = 1509
EXPECTED_INVALID_FEATURES = 104
EXPECTED_SOURCE_IDS = {"2"}
AREA_DIFFERENCE_LIMIT_PCT = 1e-8
TARGET_CRS_FOR_AREA = "EPSG:32632"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def shapefile_bundle_hashes(shp_path: Path) -> dict[str, str]:
    # Hash the principal shapefile components so the repair report records
    # exactly which source bundle was used. .cpg is optional.
    suffixes = (".shp", ".shx", ".dbf", ".prj", ".cpg")
    hashes: dict[str, str] = {}
    for suffix in suffixes:
        component = shp_path.with_suffix(suffix)
        if component.exists():
            hashes[component.name] = sha256_file(component)
    required = {f"{shp_path.stem}{suffix}" for suffix in (".shp", ".shx", ".dbf", ".prj")}
    missing = sorted(required - set(hashes))
    if missing:
        raise FileNotFoundError(
            "The source shapefile bundle is incomplete; missing: " + ", ".join(missing)
        )
    return hashes


def polygon_parts(geom: Any) -> tuple[list[Any], int]:
    """Collect polygonal components and count non-polygon components."""
    if geom is None or geom.is_empty:
        return [], 0
    if geom.geom_type == "Polygon":
        return [geom], 0
    if geom.geom_type in ("MultiPolygon", "GeometryCollection"):
        polygons: list[Any] = []
        non_polygon_count = 0
        for part in geom.geoms:
            found, non_polygons = polygon_parts(part)
            polygons.extend(found)
            non_polygon_count += non_polygons
        return polygons, non_polygon_count
    return [], 1


def main() -> None:
    source_path = ROOT / SOURCE
    output_dir = ROOT / OUTPUT_DIR
    output_gpkg = ROOT / OUTPUT_GPKG
    output_audit = ROOT / OUTPUT_AUDIT
    output_report = ROOT / OUTPUT_REPORT

    print(f"Repository root: {ROOT}")
    print("Loading original EMSR314 flood polygons...")

    if not source_path.is_file():
        raise FileNotFoundError(f"Source shapefile not found: {source_path}")
    for path in (output_gpkg, output_audit, output_report):
        if path.exists():
            raise FileExistsError(
                f"Output already exists: {path}. Move or rename the existing output "
                "before intentionally regenerating it."
            )

    source_hashes = shapefile_bundle_hashes(source_path)
    source = gpd.read_file(source_path)

    if len(source) != EXPECTED_FEATURES:
        raise ValueError(
            f"Expected {EXPECTED_FEATURES} source features; found {len(source)}. "
            "Re-audit the source before repair."
        )
    if source.crs is None:
        raise ValueError("Source shapefile has no CRS.")
    if "dmg_src_id" not in source.columns:
        raise ValueError("Source polygons do not contain dmg_src_id.")
    source_ids = set(source["dmg_src_id"].astype(str).str.strip().unique())
    if source_ids != EXPECTED_SOURCE_IDS:
        raise ValueError(
            "Expected every source polygon to have dmg_src_id=2; "
            f"found {sorted(source_ids)}."
        )
    if "source_feature_index" in source.columns:
        raise ValueError(
            "Source already contains source_feature_index; choose a distinct "
            "provenance field name before proceeding."
        )

    # Reproduce the audited input state before writing anything.
    null_or_empty = source.geometry.isna() | source.geometry.is_empty
    if bool(null_or_empty.any()):
        raise ValueError(
            f"Source has {int(null_or_empty.sum())} null/empty geometries; "
            "the audited repair plan does not cover these."
        )

    original_invalid = ~source.geometry.is_valid
    invalid_count = int(original_invalid.sum())
    if invalid_count != EXPECTED_INVALID_FEATURES:
        raise ValueError(
            f"Expected {EXPECTED_INVALID_FEATURES} invalid features from the dry-run; "
            f"found {invalid_count}. Re-run the geometry assessment first."
        )

    print(f"Source features: {len(source):,}")
    print(f"Invalid geometries to repair: {invalid_count:,}")
    print("Applying shapely.make_valid only to invalid features...")

    projected_original = source.to_crs(TARGET_CRS_FOR_AREA)
    repaired_geometries: list[Any] = []
    audit_records: list[dict[str, Any]] = []

    for position, geom in enumerate(source.geometry):
        was_valid = bool(geom.is_valid)
        original_reason = "Valid" if was_valid else explain_validity(geom)
        candidate = geom if was_valid else make_valid(geom)
        parts, non_polygon_count = polygon_parts(candidate)

        if not parts:
            raise ValueError(
                f"Feature {position} produced no polygonal component; "
                "no repaired output has been written."
            )
        if non_polygon_count:
            raise ValueError(
                f"Feature {position} produced {non_polygon_count} non-polygon "
                "component(s); no components will be discarded automatically."
            )

        repaired = parts[0] if len(parts) == 1 else unary_union(parts)
        if repaired.is_empty or not repaired.is_valid:
            raise ValueError(
                f"Feature {position} remains empty or invalid after repair."
            )
        if repaired.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError(
                f"Feature {position} produced unexpected geometry type "
                f"{repaired.geom_type}."
            )

        original_area_m2 = float(projected_original.geometry.iloc[position].area)
        repaired_area_m2 = float(
            gpd.GeoSeries([repaired], crs=source.crs)
            .to_crs(TARGET_CRS_FOR_AREA)
            .iloc[0]
            .area
        )
        absolute_area_difference_m2 = abs(repaired_area_m2 - original_area_m2)
        absolute_area_difference_pct = (
            absolute_area_difference_m2 / original_area_m2 * 100.0
            if original_area_m2 > 0
            else 0.0
        )
        if absolute_area_difference_pct > AREA_DIFFERENCE_LIMIT_PCT:
            raise ValueError(
                f"Feature {position} area difference is "
                f"{absolute_area_difference_pct:.12g}% which exceeds the "
                f"{AREA_DIFFERENCE_LIMIT_PCT:.12g}% guard."
            )

        repaired_geometries.append(repaired)
        audit_records.append({
            "source_feature_index": position,
            "dmg_src_id": str(source.iloc[position]["dmg_src_id"]),
            "original_geometry_type": geom.geom_type,
            "original_valid": was_valid,
            "original_validity_reason": original_reason,
            "repair_method": "NONE_ALREADY_VALID" if was_valid else "shapely.make_valid",
            "repaired_geometry_type": repaired.geom_type,
            "polygon_part_count_before_union": len(parts),
            "non_polygon_component_count": non_polygon_count,
            "repaired_valid": bool(repaired.is_valid),
            "original_area_m2": original_area_m2,
            "repaired_area_m2": repaired_area_m2,
            "absolute_area_difference_m2": absolute_area_difference_m2,
            "absolute_area_difference_pct": absolute_area_difference_pct,
        })

    repaired = source.copy()
    repaired = repaired.set_geometry(gpd.GeoSeries(repaired_geometries, index=source.index, crs=source.crs))
    repaired["source_feature_index"] = range(len(repaired))

    if len(repaired) != EXPECTED_FEATURES:
        raise RuntimeError("Feature count changed during repair.")
    if not bool(repaired.geometry.is_valid.all()):
        raise RuntimeError("One or more repaired geometries failed validity checks.")
    if bool((repaired.geometry.isna() | repaired.geometry.is_empty).any()):
        raise RuntimeError("Repaired output contains null or empty geometries.")

    audit = pd.DataFrame(audit_records)
    if len(audit) != EXPECTED_FEATURES:
        raise RuntimeError("Repair audit row count does not match source features.")

    output_dir.mkdir(parents=True, exist_ok=True)
    temp_gpkg = output_gpkg.with_name(f".{output_gpkg.stem}.tmp.gpkg")
    if temp_gpkg.exists():
        temp_gpkg.unlink()

    print("Writing a new derived GeoPackage (original shapefile remains untouched)...")
    repaired.to_file(
        temp_gpkg,
        layer=OUTPUT_LAYER,
        driver="GPKG",
        index=False,
    )

    # Read-back validation before promoting the temporary file to its final name.
    check = gpd.read_file(temp_gpkg, layer=OUTPUT_LAYER)
    if len(check) != EXPECTED_FEATURES:
        raise RuntimeError("GeoPackage read-back feature count mismatch.")
    if check.crs is None or check.crs != source.crs:
        raise RuntimeError("GeoPackage read-back CRS differs from source CRS.")
    if not bool(check.geometry.is_valid.all()):
        raise RuntimeError("GeoPackage read-back contains invalid geometries.")
    if "source_feature_index" not in check.columns:
        raise RuntimeError("GeoPackage read-back lost source_feature_index.")
    if check["source_feature_index"].tolist() != list(range(EXPECTED_FEATURES)):
        raise RuntimeError("GeoPackage read-back source row identity mismatch.")
    if set(check["dmg_src_id"].astype(str).str.strip().unique()) != EXPECTED_SOURCE_IDS:
        raise RuntimeError("GeoPackage read-back dmg_src_id check failed.")

    temp_gpkg.replace(output_gpkg)
    audit.to_csv(output_audit, index=False)

    original_type_counts = source.geom_type.value_counts().to_dict()
    repaired_type_counts = repaired.geom_type.value_counts().to_dict()
    max_area_difference_pct = float(audit["absolute_area_difference_pct"].max())
    max_area_difference_m2 = float(audit["absolute_area_difference_m2"].max())

    report = {
        "task": "Documented repair of EMSR314 2018 observed flood polygon geometries",
        "status": "PASS",
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "source": {
            "path": SOURCE.as_posix(),
            "crs": str(source.crs),
            "feature_count": int(len(source)),
            "geometry_type_counts": {str(k): int(v) for k, v in original_type_counts.items()},
            "shapefile_component_sha256": source_hashes,
            "modified": False,
        },
        "repair": {
            "method": "shapely.make_valid",
            "shapely_version": shapely.__version__,
            "features_examined": int(len(source)),
            "features_repaired": invalid_count,
            "features_already_valid": int(len(source) - invalid_count),
            "features_valid_after_repair": int(repaired.geometry.is_valid.sum()),
            "features_null_or_empty_after_repair": int((repaired.geometry.isna() | repaired.geometry.is_empty).sum()),
            "non_polygon_components_discarded": 0,
            "source_feature_count_preserved": int(len(repaired)) == int(len(source)),
            "repaired_geometry_type_counts": {str(k): int(v) for k, v in repaired_type_counts.items()},
            "area_comparison_crs": TARGET_CRS_FOR_AREA,
            "maximum_absolute_area_difference_m2": max_area_difference_m2,
            "maximum_absolute_area_difference_pct": max_area_difference_pct,
            "area_difference_guard_pct": AREA_DIFFERENCE_LIMIT_PCT,
            "area_guard_passed": max_area_difference_pct <= AREA_DIFFERENCE_LIMIT_PCT,
            "source_attributes_preserved": True,
            "source_row_identity_field": "source_feature_index",
        },
        "outputs": {
            "geopackage": OUTPUT_GPKG.as_posix(),
            "geopackage_layer": OUTPUT_LAYER,
            "feature_level_audit_csv": OUTPUT_AUDIT.as_posix(),
            "repair_report_json": OUTPUT_REPORT.as_posix(),
        },
        "limitations": [
            "make_valid repairs geometric validity; it does not independently verify the thematic correctness of the source flood delineation.",
            "Area preservation is a numerical comparison and is not proof that every boundary vertex is unchanged.",
            "The original EMSR314 shapefile is retained unchanged; downstream processing should explicitly use this derived GeoPackage."
        ],
    }
    output_report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("\nGEOMETRY REPAIR COMPLETED")
    print(f"Original features: {len(source):,}")
    print(f"Invalid features repaired: {invalid_count:,}")
    print(f"Valid features after repair: {int(repaired.geometry.is_valid.sum()):,}")
    print(f"Null/empty output geometries: {int((repaired.geometry.isna() | repaired.geometry.is_empty).sum()):,}")
    print(f"Maximum absolute area difference: {max_area_difference_m2:.12g} m²")
    print(f"Maximum relative area difference: {max_area_difference_pct:.12g}%")
    print("Original shapefile modified: NO")
    print("\nOutputs:")
    print(f"- {OUTPUT_GPKG.as_posix()} (layer: {OUTPUT_LAYER})")
    print(f"- {OUTPUT_AUDIT.as_posix()}")
    print(f"- {OUTPUT_REPORT.as_posix()}")
    print("\nThe repaired GeoPackage passed read-back validation.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
