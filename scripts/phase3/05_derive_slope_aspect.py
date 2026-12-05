#!/usr/bin/env python3
"""
Derive slope and aspect from the validated 30 m Lokoja SRTM elevation raster.

Method:
- Horn 3x3 finite-difference method.
- Horizontal and vertical units: metres.
- Output CRS/grid: inherited unchanged from the projected elevation raster.
- Slope: degrees from horizontal (0-90).
- Aspect: degrees clockwise from north (0-360); flat cells are NoData.
- A one-pixel border and any cell whose 3x3 neighbourhood contains NoData
  are marked NoData because a complete Horn neighbourhood is unavailable.

Run from the repository root:
    python scripts/phase3/05_derive_slope_aspect.py
"""

from pathlib import Path

import numpy as np
import rasterio


INPUT = Path("data/raw/srtm/lokoja_srtm_elevation_30m_utm32n.tif")
OUTPUT_DIR = Path("data/processed/ml/features/static")
SLOPE_OUTPUT = OUTPUT_DIR / "slope_horn_30m.tif"
ASPECT_OUTPUT = OUTPUT_DIR / "aspect_horn_30m.tif"

NODATA = -9999.0
EXPECTED_CRS = "EPSG:32632"
EXPECTED_RESOLUTION_M = 30.0
FLAT_GRADIENT_TOLERANCE = 1e-8


def describe_values(name: str, array: np.ndarray, valid: np.ndarray) -> None:
    values = array[valid]
    if values.size == 0:
        print(f"{name}: no valid pixels")
        return

    percentiles = np.percentile(values, [2, 25, 50, 75, 98])
    print(f"{name}:")
    print(f"  Valid pixels: {values.size:,}")
    print(f"  Minimum: {float(values.min()):.6f}")
    print(f"  Maximum: {float(values.max()):.6f}")
    print(f"  Mean: {float(values.mean()):.6f}")
    print(f"  Percentiles (2, 25, 50, 75, 98): "
          f"{[round(float(v), 6) for v in percentiles]}")


def write_raster(
    path: Path,
    values: np.ndarray,
    source_profile: dict,
    description: str,
    tags: dict,
) -> None:
    profile = source_profile.copy()
    profile.update(
        driver="GTiff",
        count=1,
        dtype="float32",
        nodata=NODATA,
        compress="deflate",
        predictor=3,
        tiled=True,
        blockxsize=256,
        blockysize=256,
    )

    path.parent.mkdir(parents=True, exist_ok=True)

    with rasterio.open(path, "w", **profile) as dst:
        dst.write(values.astype(np.float32, copy=False), 1)
        dst.set_band_description(1, description)
        dst.update_tags(**tags)
        dst.update_tags(1, units="degrees", description=description)


def main() -> None:
    if not INPUT.exists():
        raise FileNotFoundError(
            f"Input DEM not found: {INPUT}\n"
            "Place the exported DEM at the expected path and rerun."
        )

    print("Opening elevation raster:", INPUT)
    with rasterio.open(INPUT) as src:
        if src.count != 1:
            raise ValueError(f"Expected one elevation band; found {src.count}.")

        if src.crs is None or src.crs.to_string() != EXPECTED_CRS:
            raise ValueError(
                f"Expected {EXPECTED_CRS}; found {src.crs}."
            )

        pixel_x = abs(float(src.transform.a))
        pixel_y = abs(float(src.transform.e))
        if not np.isclose(pixel_x, EXPECTED_RESOLUTION_M, atol=1e-6):
            raise ValueError(f"Expected 30 m x resolution; found {pixel_x}.")
        if not np.isclose(pixel_y, EXPECTED_RESOLUTION_M, atol=1e-6):
            raise ValueError(f"Expected 30 m y resolution; found {pixel_y}.")
        if not np.isclose(src.transform.b, 0.0) or not np.isclose(
            src.transform.d, 0.0
        ):
            raise ValueError("Rotated rasters are not supported by this script.")

        profile = src.profile.copy()
        elevation = src.read(1).astype(np.float32, copy=False)
        source_nodata = src.nodata

    valid = np.isfinite(elevation)
    if source_nodata is not None:
        valid &= elevation != np.float32(source_nodata)

    if not valid.any():
        raise ValueError("The elevation raster contains no valid pixels.")

    height, width = elevation.shape
    if height < 3 or width < 3:
        raise ValueError("The raster is too small for a 3x3 terrain method.")

    print(f"Raster dimensions: {width:,} x {height:,}")
    print(f"Pixel size: {pixel_x:g} m x {pixel_y:g} m")
    print(f"Valid elevation pixels: {int(valid.sum()):,}")
    print("Calculating Horn 3x3 derivatives...")

    # Require all nine elevation cells in the 3x3 neighbourhood to be valid.
    neighbourhood_valid = valid[1:-1, 1:-1].copy()
    for neighbour in (
        valid[:-2, :-2],
        valid[:-2, 1:-1],
        valid[:-2, 2:],
        valid[1:-1, :-2],
        valid[1:-1, 2:],
        valid[2:, :-2],
        valid[2:, 1:-1],
        valid[2:, 2:],
    ):
        neighbourhood_valid &= neighbour

    z = elevation
    # x increases eastward; array columns increase eastward.
    dz_dx = (
        z[:-2, 2:]
        + 2.0 * z[1:-1, 2:]
        + z[2:, 2:]
        - z[:-2, :-2]
        - 2.0 * z[1:-1, :-2]
        - z[2:, :-2]
    ) / (8.0 * pixel_x)

    # y increases northward; array rows increase southward.
    dz_dy = (
        z[:-2, :-2]
        + 2.0 * z[:-2, 1:-1]
        + z[:-2, 2:]
        - z[2:, :-2]
        - 2.0 * z[2:, 1:-1]
        - z[2:, 2:]
    ) / (8.0 * pixel_y)

    gradient = np.hypot(dz_dx, dz_dy)
    slope_inner = np.degrees(np.arctan(gradient))
    aspect_inner = np.mod(
        np.degrees(np.arctan2(-dz_dx, -dz_dy)),
        360.0,
    )

    flat = gradient <= FLAT_GRADIENT_TOLERANCE
    aspect_valid_inner = neighbourhood_valid & ~flat

    slope = np.full((height, width), NODATA, dtype=np.float32)
    aspect = np.full((height, width), NODATA, dtype=np.float32)

    slope_view = slope[1:-1, 1:-1]
    aspect_view = aspect[1:-1, 1:-1]

    slope_view[neighbourhood_valid] = slope_inner[neighbourhood_valid]
    aspect_view[aspect_valid_inner] = aspect_inner[aspect_valid_inner]

    common_tags = {
        "source_dem": str(INPUT),
        "source_dataset": "USGS/SRTMGL1_003",
        "source_provider": "NASA / USGS / JPL-Caltech",
        "source_native_resolution": "1 arc-second (approximately 30 m)",
        "source_export_crs": EXPECTED_CRS,
        "source_export_pixel_size": "30 m",
        "source_export_resampling": "Bilinear in Google Earth Engine export",
        "derivative_method": "Horn 3x3 finite-difference method",
        "horizontal_units": "metres",
        "vertical_units": "metres",
        "edge_and_nodata_rule": (
            "NoData where the complete 3x3 neighbourhood is unavailable"
        ),
        "flat_gradient_tolerance": str(FLAT_GRADIENT_TOLERANCE),
    }

    write_raster(
        SLOPE_OUTPUT,
        slope,
        profile,
        "slope_deg",
        {
            **common_tags,
            "feature_name": "slope_deg",
            "definition": "Terrain gradient measured from the horizontal",
            "units": "degrees",
            "value_range": "0 to 90",
        },
    )

    write_raster(
        ASPECT_OUTPUT,
        aspect,
        profile,
        "aspect_deg",
        {
            **common_tags,
            "feature_name": "aspect_deg",
            "definition": (
                "Downslope direction in degrees clockwise from north"
            ),
            "units": "degrees",
            "value_range": "0 to less than 360",
            "flat_cells": "NoData because aspect is undefined on flat terrain",
        },
    )

    print("\nDERIVATIVES CREATED")
    print("-", SLOPE_OUTPUT)
    print("-", ASPECT_OUTPUT)

    slope_valid = slope != NODATA
    aspect_valid = aspect != NODATA
    describe_values("Slope (degrees)", slope, slope_valid)
    describe_values("Aspect (degrees; flat cells excluded)", aspect, aspect_valid)

    flat_count = int((neighbourhood_valid & flat).sum())
    print("\nQUALITY SUMMARY")
    print(f"Input valid pixels: {int(valid.sum()):,}")
    print(f"Valid slope pixels: {int(slope_valid.sum()):,}")
    print(f"Valid aspect pixels: {int(aspect_valid.sum()):,}")
    print(f"Flat cells with undefined aspect: {flat_count:,}")
    print(
        "Slope NoData pixels (including outer border): "
        f"{int((~slope_valid).sum()):,}"
    )
    print(
        "Aspect NoData pixels (including flat cells and outer border): "
        f"{int((~aspect_valid).sum()):,}"
    )


if __name__ == "__main__":
    main()
