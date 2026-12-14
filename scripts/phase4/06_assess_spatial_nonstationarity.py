#!/usr/bin/env python3
"""Phase 4 Task 2: assess spatial non-stationarity within occupied grid subregions.

Run from the repository root:
    python scripts/phase4/06_assess_spatial_nonstationarity.py

The script uses the existing 100 m feature snapshot and preserves its irregular
occupied-cell footprint. It compares three approximately square partition
layouts, summarizes terrain and circular-aspect distributions, and computes
local directional empirical variograms for coarse and medium partitions.

This is a predictor-only diagnostic. It does NOT read target labels, alter
feature values, impute missing values, create modelling datasets or split
assignments, fit models, or approve a spatial block width.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT_MARKERS = ("data", "docs", "scripts")
ROOT = next(
    (p for p in (Path(__file__).resolve().parent, *Path(__file__).resolve().parents)
     if all((p / marker).is_dir() for marker in ROOT_MARKERS)),
    None,
)
if ROOT is None:
    raise RuntimeError("Could not identify repository root (expected data/, docs/, scripts/).")

INPUT = ROOT / "data/processed/ml/forecast_feature_table.csv"
REPORT_DIR = ROOT / "reports/phase4"
ML_DIR = ROOT / "data/processed/ml"
OUTPUT_FEATURE_SUMMARY = REPORT_DIR / "spatial_subregion_feature_summary.csv"
OUTPUT_ASPECT_SUMMARY = REPORT_DIR / "spatial_subregion_aspect_summary.csv"
OUTPUT_VARIograms = REPORT_DIR / "local_spatial_variograms.csv"
OUTPUT_VARIogram_SUMMARY = REPORT_DIR / "local_spatial_variogram_summary.csv"
OUTPUT_JSON = ML_DIR / "spatial_nonstationarity_assessment.json"
OUTPUT_MD = REPORT_DIR / "SPATIAL_NONSTATIONARITY_ASSESSMENT.md"

CELL_SIZE_M = 100.0
FEATURES = [
    "elevation_mean_m",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
    "aspect_resultant_length",
]
VARIOGRAM_SURFACES = [
    "raw_elevation",
    "linear_plane_residuals",
    "quadratic_trend_residuals",
    "slope_mean_deg",
    "aspect_sin_mean",
    "aspect_cos_mean",
]
DIRECTIONS = {
    "east_west": (0, 1),
    "north_south": (1, 0),
    "diagonal_down": (1, 1),
    "diagonal_up": (1, -1),
}
# Rows x columns. With the project's 1,120 x 746-cell envelope these make
# approximately square spatial regions at progressively finer resolutions.
PARTITIONS = [
    {"scheme": "coarse_4x3", "n_region_rows": 4, "n_region_cols": 3, "local_variograms": True},
    {"scheme": "medium_6x4", "n_region_rows": 6, "n_region_cols": 4, "local_variograms": True},
    {"scheme": "fine_8x5", "n_region_rows": 8, "n_region_cols": 5, "local_variograms": False},
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def json_safe(value: Any) -> Any:
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating,)):
        return None if not np.isfinite(value) else float(value)
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if value is None:
        return None
    return value


def parse_lags(max_lag: int) -> list[int]:
    if max_lag < 1:
        raise ValueError("max-lag must be at least 1")
    dense_end = min(10, max_lag)
    lags = list(range(1, dense_end + 1))
    if max_lag > dense_end:
        lags.extend(range(dense_end + 5, max_lag + 1, 5))
        if lags[-1] != max_lag:
            lags.append(max_lag)
    return sorted(set(lags))


def trend_design(row: np.ndarray, col: np.ndarray, degree: int) -> tuple[np.ndarray, list[str]]:
    """Numerically stable global spatial polynomial design matrix."""
    r_scale = max(float(np.max(np.abs(row))), 1.0)
    c_scale = max(float(np.max(np.abs(col))), 1.0)
    r = row.astype(np.float64) / r_scale
    c = col.astype(np.float64) / c_scale
    if degree == 1:
        return np.column_stack([np.ones_like(r), r, c]), ["intercept", "row", "col"]
    if degree == 2:
        return np.column_stack([np.ones_like(r), r, c, r*r, r*c, c*c]), [
            "intercept", "row", "col", "row_squared", "row_col", "col_squared"
        ]
    raise ValueError("Trend degree must be 1 or 2")


def fit_global_elevation_trend(
    values: np.ndarray, rows: np.ndarray, cols: np.ndarray,
    shape: tuple[int, int], degree: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    valid = np.isfinite(values)
    design, terms = trend_design(rows[valid], cols[valid], degree)
    y = values[valid].astype(np.float64)
    beta, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    fitted = design @ beta
    residual = y - fitted
    ss_res = float(np.sum(residual ** 2))
    ss_tot = float(np.sum((y - np.mean(y)) ** 2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else None
    grid = np.full(shape, np.nan, dtype=np.float64)
    grid[rows[valid], cols[valid]] = residual
    return grid, {
        "degree": degree,
        "basis_terms": terms,
        "rank": int(rank),
        "valid_cells_used": int(valid.sum()),
        "r_squared": r2,
        "residual_std": float(np.std(residual, ddof=1)) if residual.size > 1 else None,
    }


def make_partition_register(
    occupancy: np.ndarray, row_min: int, col_min: int,
    scheme: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, tuple[int, int, int, int]]]:
    """Return all region bounds and actual occupied-cell counts."""
    nr = int(scheme["n_region_rows"])
    nc = int(scheme["n_region_cols"])
    nrows, ncols = occupancy.shape
    row_edges = np.floor(np.linspace(0, nrows, nr + 1)).astype(int)
    col_edges = np.floor(np.linspace(0, ncols, nc + 1)).astype(int)
    register: list[dict[str, Any]] = []
    bounds: dict[str, tuple[int, int, int, int]] = {}
    for ri in range(nr):
        for ci in range(nc):
            r0, r1 = int(row_edges[ri]), int(row_edges[ri + 1])
            c0, c1 = int(col_edges[ci]), int(col_edges[ci + 1])
            region_id = f"r{ri:02d}_c{ci:02d}"
            occupied = int(np.count_nonzero(occupancy[r0:r1, c0:c1]))
            slots = int((r1-r0) * (c1-c0))
            bounds[region_id] = (r0, r1, c0, c1)
            register.append({
                "partition_scheme": scheme["scheme"],
                "region_id": region_id,
                "region_row_index": ri,
                "region_col_index": ci,
                "row_min_inclusive": row_min + r0,
                "row_max_exclusive": row_min + r1,
                "col_min_inclusive": col_min + c0,
                "col_max_exclusive": col_min + c1,
                "grid_height_cells": r1-r0,
                "grid_width_cells": c1-c0,
                "occupied_cells": occupied,
                "rectangular_grid_slots": slots,
                "occupied_slot_fraction": occupied / slots if slots else None,
                "occupied_area_km2": occupied * CELL_SIZE_M**2 / 1_000_000,
                "is_empty_region": occupied == 0,
            })
    return register, bounds


def descriptive_stats(values: np.ndarray) -> dict[str, Any]:
    x = values[np.isfinite(values)]
    if x.size == 0:
        return {
            "valid_cells": 0, "mean": None, "std": None, "variance": None,
            "minimum": None, "q05": None, "q25": None, "median": None,
            "q75": None, "q95": None, "maximum": None,
        }
    qs = np.quantile(x, [0.05, 0.25, 0.50, 0.75, 0.95])
    return {
        "valid_cells": int(x.size),
        "mean": float(np.mean(x)),
        "std": float(np.std(x, ddof=1)) if x.size > 1 else None,
        "variance": float(np.var(x, ddof=1)) if x.size > 1 else None,
        "minimum": float(np.min(x)),
        "q05": float(qs[0]),
        "q25": float(qs[1]),
        "median": float(qs[2]),
        "q75": float(qs[3]),
        "q95": float(qs[4]),
        "maximum": float(np.max(x)),
    }


def pair_slices(height: int, width: int, dr: int, dc: int):
    first = (
        slice(max(0, -dr), height - max(0, dr)),
        slice(max(0, -dc), width - max(0, dc)),
    )
    second = (
        slice(max(0, dr), height - max(0, -dr)),
        slice(max(0, dc), width - max(0, -dc)),
    )
    return first, second


def local_variogram_records(
    tile: np.ndarray, surface_name: str, scheme_name: str, region_id: str,
    tile_row_origin: int, tile_col_origin: int, lags: list[int],
    min_pairs: int,
) -> list[dict[str, Any]]:
    height, width = tile.shape
    finite = np.isfinite(tile)
    valid_values = tile[finite]
    local_variance = float(np.var(valid_values, ddof=1)) if valid_values.size > 1 else None
    records: list[dict[str, Any]] = []
    for direction, (base_dr, base_dc) in DIRECTIONS.items():
        for lag in lags:
            dr, dc = base_dr * lag, base_dc * lag
            if abs(dr) >= height or abs(dc) >= width:
                continue
            first, second = pair_slices(height, width, dr, dc)
            a, b = tile[first], tile[second]
            valid = np.isfinite(a) & np.isfinite(b)
            pair_count = int(valid.sum())
            possible_slots = int(a.size)
            coverage = pair_count / possible_slots if possible_slots else None
            status = "OK" if pair_count >= min_pairs else "INSUFFICIENT_VALID_PAIRS"
            semivariance = None
            normalized = None
            midpoint_row = None
            midpoint_col = None
            if pair_count >= min_pairs:
                delta = a[valid] - b[valid]
                semivariance = float(0.5 * np.mean(delta * delta))
                if local_variance is not None and local_variance > 0:
                    normalized = semivariance / local_variance
                valid_indices = np.nonzero(valid)
                first_rows = np.arange(height)[first[0]]
                first_cols = np.arange(width)[first[1]]
                midpoint_row = float(
                    tile_row_origin + np.mean(first_rows[valid_indices[0]]) + dr / 2.0
                )
                midpoint_col = float(
                    tile_col_origin + np.mean(first_cols[valid_indices[1]]) + dc / 2.0
                )
            records.append({
                "partition_scheme": scheme_name,
                "region_id": region_id,
                "surface": surface_name,
                "direction": direction,
                "lag_cells": lag,
                "row_offset_cells": dr,
                "col_offset_cells": dc,
                "distance_m": CELL_SIZE_M * math.hypot(dr, dc),
                "pair_count": pair_count,
                "possible_pair_slots": possible_slots,
                "valid_pair_fraction_of_local_grid_slots": coverage,
                "local_surface_valid_cells": int(valid_values.size),
                "local_surface_variance": local_variance,
                "semivariance": semivariance,
                "semivariance_over_local_variance": normalized,
                "pair_midpoint_row_mean": midpoint_row,
                "pair_midpoint_col_mean": midpoint_col,
                "minimum_valid_pairs": min_pairs,
                "status": status,
            })
    return records


def circular_aspect_summary(sin_values: np.ndarray, cos_values: np.ndarray) -> dict[str, Any]:
    paired = np.isfinite(sin_values) & np.isfinite(cos_values)
    n = int(paired.sum())
    if n == 0:
        return {
            "aspect_paired_valid_cells": 0,
            "mean_sine_component": None,
            "mean_cosine_component": None,
            "mean_direction_deg_clockwise_from_north": None,
            "mean_resultant_length": None,
        }
    mean_sin = float(np.mean(sin_values[paired]))
    mean_cos = float(np.mean(cos_values[paired]))
    resultant = math.hypot(mean_sin, mean_cos)
    direction = (math.degrees(math.atan2(mean_sin, mean_cos)) + 360.0) % 360.0
    # A near-zero resultant has no stable mean direction; retain the resultant
    # and components but leave the direction undefined rather than inventing one.
    direction_value = direction if resultant > 1e-8 else None
    return {
        "aspect_paired_valid_cells": n,
        "mean_sine_component": mean_sin,
        "mean_cosine_component": mean_cos,
        "mean_direction_deg_clockwise_from_north": direction_value,
        "mean_resultant_length": resultant,
    }


def regional_contrast_rows(feature_summary: pd.DataFrame) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if feature_summary.empty:
        return rows
    numeric_features = ["elevation_mean_m", "slope_mean_deg"]
    for (scheme, feature), group in feature_summary[
        feature_summary["feature_name"].isin(numeric_features)
    ].groupby(["partition_scheme", "feature_name"]):
        means = pd.to_numeric(group["mean"], errors="coerce").dropna().to_numpy()
        within_sd = pd.to_numeric(group["std"], errors="coerce").dropna().to_numpy()
        rows.append({
            "partition_scheme": scheme,
            "feature_name": feature,
            "regions_with_valid_values": int(means.size),
            "minimum_region_mean": float(np.min(means)) if means.size else None,
            "median_region_mean": float(np.median(means)) if means.size else None,
            "maximum_region_mean": float(np.max(means)) if means.size else None,
            "between_region_mean_std": float(np.std(means, ddof=1)) if means.size > 1 else None,
            "median_within_region_std": float(np.median(within_sd)) if within_sd.size else None,
            "interpretation": "Descriptive regional contrast only; not a formal spatial stationarity test.",
        })
    return rows


def markdown_report(
    generated_at: str, n_cells: int, grid_shape: tuple[int, int],
    trend_info: dict[str, Any], partition_register: pd.DataFrame,
    feature_summary: pd.DataFrame, aspect_summary: pd.DataFrame,
    variogram_summary: pd.DataFrame, args: argparse.Namespace,
) -> str:
    lines = [
        "# Phase 4 — Spatial Non-stationarity Assessment", "",
        f"**Generated (UTC):** {generated_at}",
        "**Status:** `DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL`", "",
        "## Purpose and scope", "",
        "This predictor-only assessment compares regional terrain distributions, circular-aspect summaries and local directional empirical variograms. Regions are rectangular partitions of the grid envelope, but statistics and pair estimates use only actual occupied cells and valid feature pairs. Empty grid positions remain missing; no cells are fabricated.",
        "", "## Input grid", "",
        f"- Feature records / unique occupied cells: **{n_cells:,}**",
        f"- Grid envelope: **{grid_shape[0]:,} rows × {grid_shape[1]:,} columns**",
        f"- Cell size: **{CELL_SIZE_M:.0f} m**",
        f"- Local variogram maximum lag: **{args.max_lag} cells**",
        f"- Lag schedule: **1–{min(10, args.max_lag)} by 1 cell, then 5-cell increments (including max lag)**",
        f"- Minimum valid pairs per local variogram estimate: **{args.min_pairs}**", "",
        "## Elevation trend fits", "",
        f"- Global linear-plane R²: **{trend_info['linear_plane']['r_squared']:.6f}",
        f"- Global quadratic-trend R²: **{trend_info['quadratic_polynomial']['r_squared']:.6f}",
        "- Detrended surfaces are diagnostics only and do not replace original elevation predictors.",
        "", "## Spatial partition occupancy", "",
        "| Scheme | Regions | Non-empty regions | Minimum occupied cells | Median occupied cells | Maximum occupied cells |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for scheme, group in partition_register.groupby("partition_scheme"):
        occupied = group.loc[group["occupied_cells"] > 0, "occupied_cells"]
        lines.append(
            f"| {scheme} | {len(group)} | {len(occupied)} | "
            f"{int(occupied.min()) if len(occupied) else 0} | "
            f"{int(occupied.median()) if len(occupied) else 0} | "
            f"{int(occupied.max()) if len(occupied) else 0} |"
        )
    lines += ["", "Only occupied cells contribute to summaries and local variograms. The occupied-slot fraction is reported for every region in `spatial_subregion_feature_summary.csv` and the regional register embedded in the JSON.", "", "## Regional terrain contrasts", ""]
    contrast = regional_contrast_rows(feature_summary)
    if contrast:
        lines += [
            "| Scheme | Feature | Regions with data | Min region mean | Median region mean | Max region mean | Between-region SD of means | Median within-region SD |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ]
        for item in contrast:
            def fmt(v: Any) -> str:
                return "n/a" if v is None or pd.isna(v) else f"{v:.4f}"
            lines.append(
                f"| {item['partition_scheme']} | {item['feature_name']} | {item['regions_with_valid_values']} | "
                f"{fmt(item['minimum_region_mean'])} | {fmt(item['median_region_mean'])} | "
                f"{fmt(item['maximum_region_mean'])} | {fmt(item['between_region_mean_std'])} | "
                f"{fmt(item['median_within_region_std'])} |"
            )
    lines += ["", "These are descriptive comparisons. They do not constitute a formal test of spatial stationarity.", "", "## Circular aspect summaries", "",
              "Aspect direction is summarized using paired sine/cosine components. The script does not take arithmetic means of angle degrees. Near-zero regional mean resultant length is treated as an undefined mean direction.", ""]
    if not aspect_summary.empty:
        lines += [
            "| Scheme | Region | Valid paired cells | Mean direction (°) | Mean resultant length |",
            "|---|---|---:|---:|---:|",
        ]
        for _, item in aspect_summary.iterrows():
            direction = item["mean_direction_deg_clockwise_from_north"]
            resultant = item["mean_resultant_length"]
            lines.append(
                f"| {item['partition_scheme']} | {item['region_id']} | {int(item['aspect_paired_valid_cells'])} | "
                f"{'n/a' if pd.isna(direction) else f'{direction:.2f}'} | "
                f"{'n/a' if pd.isna(resultant) else f'{resultant:.4f}'} |"
            )
    lines += ["", "## Local variogram coverage", ""]
    if not variogram_summary.empty:
        ok = int((variogram_summary["valid_lag_rows"] > 0).sum())
        total = int(len(variogram_summary))
        lines.append(f"- Local region/surface/direction groups with at least one estimate meeting the pair threshold: **{ok:,}/{total:,}**")
        lines.append(f"- Total local variogram records: **{int(variogram_summary['lag_rows'].sum()):,}**")
        lines.append("- Review individual lag pair counts, valid-pair fractions and pair-midpoint coordinates in `local_spatial_variograms.csv`.")
        lines.append("- Low pair coverage at long lags must not be interpreted as evidence of a sill or spatial independence.")
    else:
        lines.append("No local variogram estimates were generated.")
    lines += [
        "", "## Interpretation safeguards", "",
        "- The grid is partitioned by row/column coordinates, but only source cells actually present in the feature table are analysed. Empty slots are not treated as dry, zero-valued or observed.",
        "- Partition layouts are sensitivity views, not validation folds and not approved block widths.",
        "- Local variograms are exploratory Matheron estimates. They are reported with pair counts, pair coverage and pair-midpoint summaries; no automatic sill or range is declared.",
        "- Pair composition can vary with lag even within a region. Inspect midpoint shifts and coverage before comparing local curves.",
        "- Global trend residuals are used only for sensitivity diagnostics. Any model transformation must be fitted on training data only after valid labels and splits exist.",
        "- This script does not use flood labels. It cannot establish spatial independence of target labels or model residuals.",
        "- The frozen 72-hour supervised objective remains subject to the Task 1 label and independent-event readiness gates.",
        "", "## Outputs", "",
        f"- `{OUTPUT_FEATURE_SUMMARY.relative_to(ROOT)}`",
        f"- `{OUTPUT_ASPECT_SUMMARY.relative_to(ROOT)}`",
        f"- `{OUTPUT_VARIograms.relative_to(ROOT)}`",
        f"- `{OUTPUT_VARIogram_SUMMARY.relative_to(ROOT)}`",
        f"- `{OUTPUT_JSON.relative_to(ROOT)}`",
        "", "## Reproducibility", "",
        "```bash",
        "python scripts/phase4/06_assess_spatial_nonstationarity.py",
        "```", "",
        "No labels, modelling datasets, imputations, split assignments or models were created or modified.", "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-lag", type=int, default=20,
                        help="Maximum local variogram lag in 100 m cells (default: 20).")
    parser.add_argument("--min-pairs", type=int, default=100,
                        help="Minimum valid cell pairs for a local variogram estimate (default: 100).")
    args = parser.parse_args()
    if args.max_lag < 1:
        raise SystemExit("--max-lag must be at least 1")
    if args.min_pairs < 3:
        raise SystemExit("--min-pairs must be at least 3")
    if not INPUT.is_file():
        raise FileNotFoundError(f"Required feature table not found: {INPUT.relative_to(ROOT)}")

    header = pd.read_csv(INPUT, nrows=0).columns.tolist()
    required = ["cell_id", "row", "col", "elevation_mean_m", "slope_mean_deg",
                "aspect_sin_mean", "aspect_cos_mean"]
    missing = [column for column in required if column not in header]
    if missing:
        raise ValueError("Feature table is missing required columns: " + ", ".join(missing))
    usecols = required + (["aspect_resultant_length"] if "aspect_resultant_length" in header else [])

    print("Repository root:", ROOT)
    print("Reading occupied cells and terrain predictors from:", INPUT.relative_to(ROOT))
    frame = pd.read_csv(INPUT, usecols=usecols, low_memory=False, dtype={"cell_id": "string"})
    if frame.empty:
        raise ValueError("Feature table contains no rows")
    if frame["cell_id"].isna().any() or frame["cell_id"].duplicated().any():
        raise ValueError("cell_id must be non-null and unique")
    if frame.duplicated(["row", "col"]).any():
        raise ValueError("Duplicate row/column grid positions found")
    for name in ("row", "col"):
        numeric = pd.to_numeric(frame[name], errors="coerce")
        if numeric.isna().any() or not np.equal(numeric, np.floor(numeric)).all():
            raise ValueError(f"{name} must contain finite integer grid indices")
        frame[name] = numeric.astype(np.int64)

    feature_names = [name for name in FEATURES if name in frame.columns]
    for name in feature_names:
        frame[name] = pd.to_numeric(frame[name], errors="coerce")

    row_min, row_max = int(frame.row.min()), int(frame.row.max())
    col_min, col_max = int(frame.col.min()), int(frame.col.max())
    nrows, ncols = row_max-row_min+1, col_max-col_min+1
    if nrows*ncols > 30_000_000:
        raise ValueError(f"Grid envelope too large: {nrows:,} x {ncols:,}")
    rr = frame.row.to_numpy(dtype=np.int64) - row_min
    cc = frame.col.to_numpy(dtype=np.int64) - col_min
    shape = (nrows, ncols)

    occupancy = np.zeros(shape, dtype=np.uint8)
    occupancy[rr, cc] = 1
    grids: dict[str, np.ndarray] = {}
    for name in feature_names:
        values = frame[name].to_numpy(dtype=np.float64)
        grid = np.full(shape, np.nan, dtype=np.float64)
        grid[rr, cc] = values
        grids[name] = grid

    # Global elevation trends for comparison with the earlier global diagnostic.
    elevation = grids["elevation_mean_m"]
    elevation_values = frame["elevation_mean_m"].to_numpy(dtype=np.float64)
    linear_grid, linear_info = fit_global_elevation_trend(elevation_values, rr, cc, shape, 1)
    quadratic_grid, quadratic_info = fit_global_elevation_trend(elevation_values, rr, cc, shape, 2)
    surfaces: dict[str, np.ndarray] = {
        "raw_elevation": elevation,
        "linear_plane_residuals": linear_grid,
        "quadratic_trend_residuals": quadratic_grid,
        "slope_mean_deg": grids["slope_mean_deg"],
        "aspect_sin_mean": grids["aspect_sin_mean"],
        "aspect_cos_mean": grids["aspect_cos_mean"],
    }

    lags = parse_lags(args.max_lag)
    feature_rows: list[dict[str, Any]] = []
    aspect_rows: list[dict[str, Any]] = []
    variogram_rows: list[dict[str, Any]] = []
    region_register_rows: list[dict[str, Any]] = []
    scheme_summaries: list[dict[str, Any]] = []

    for scheme in PARTITIONS:
        register, bounds = make_partition_register(occupancy, row_min, col_min, scheme)
        region_register_rows.extend(register)
        occupied_counts = [r["occupied_cells"] for r in register if r["occupied_cells"] > 0]
        scheme_summaries.append({
            "scheme": scheme["scheme"],
            "n_region_rows": scheme["n_region_rows"],
            "n_region_cols": scheme["n_region_cols"],
            "total_regions": len(register),
            "non_empty_regions": len(occupied_counts),
            "empty_regions": len(register)-len(occupied_counts),
            "min_occupied_cells": int(min(occupied_counts)) if occupied_counts else 0,
            "median_occupied_cells": float(np.median(occupied_counts)) if occupied_counts else 0.0,
            "max_occupied_cells": int(max(occupied_counts)) if occupied_counts else 0,
            "local_variograms_computed": bool(scheme["local_variograms"]),
        })

        for reg in register:
            region_id = reg["region_id"]
            r0, r1, c0, c1 = bounds[region_id]
            region_occupancy = occupancy[r0:r1, c0:c1].astype(bool)
            if reg["occupied_cells"] == 0:
                # Keep empty regions in the occupancy register, no feature stats.
                continue
            local_grids: dict[str, np.ndarray] = {}
            for feature in feature_names:
                tile = grids[feature][r0:r1, c0:c1]
                selected = tile[region_occupancy & np.isfinite(tile)]
                stats = descriptive_stats(selected)
                feature_rows.append({
                    "partition_scheme": scheme["scheme"],
                    "region_id": region_id,
                    "feature_name": feature,
                    "occupied_cells_in_region": int(reg["occupied_cells"]),
                    "rectangular_grid_slots": int(reg["rectangular_grid_slots"]),
                    "occupied_slot_fraction": reg["occupied_slot_fraction"],
                    "feature_valid_cells": stats["valid_cells"],
                    "feature_missing_among_occupied_cells": int(reg["occupied_cells"]-stats["valid_cells"]),
                    "feature_coverage_pct_of_occupied_cells": (
                        100.0*stats["valid_cells"]/reg["occupied_cells"]
                    ),
                    **{k: v for k, v in stats.items() if k != "valid_cells"},
                })
                if scheme["local_variograms"] and feature in ("slope_mean_deg", "aspect_sin_mean", "aspect_cos_mean"):
                    local_grids[feature] = tile

            sin_tile = grids["aspect_sin_mean"][r0:r1, c0:c1]
            cos_tile = grids["aspect_cos_mean"][r0:r1, c0:c1]
            aspect_summary = circular_aspect_summary(
                sin_tile[region_occupancy], cos_tile[region_occupancy]
            )
            resultant_values = None
            if "aspect_resultant_length" in grids:
                resultant_tile = grids["aspect_resultant_length"][r0:r1, c0:c1]
                resultant_values = descriptive_stats(resultant_tile[region_occupancy & np.isfinite(resultant_tile)])
            aspect_rows.append({
                "partition_scheme": scheme["scheme"],
                "region_id": region_id,
                "occupied_cells_in_region": int(reg["occupied_cells"]),
                **aspect_summary,
                "within_cell_aspect_resultant_mean": (
                    resultant_values["mean"] if resultant_values else None
                ),
                "within_cell_aspect_resultant_median": (
                    resultant_values["median"] if resultant_values else None
                ),
                "within_cell_aspect_resultant_valid_cells": (
                    resultant_values["valid_cells"] if resultant_values else None
                ),
            })

            if scheme["local_variograms"]:
                for surface_name in VARIOGRAM_SURFACES:
                    tile = surfaces[surface_name][r0:r1, c0:c1]
                    variogram_rows.extend(local_variogram_records(
                        tile=tile,
                        surface_name=surface_name,
                        scheme_name=scheme["scheme"],
                        region_id=region_id,
                        tile_row_origin=row_min+r0,
                        tile_col_origin=col_min+c0,
                        lags=lags,
                        min_pairs=args.min_pairs,
                    ))

    feature_summary = pd.DataFrame(feature_rows)
    aspect_summary = pd.DataFrame(aspect_rows)
    variograms = pd.DataFrame(variogram_rows)
    region_register = pd.DataFrame(region_register_rows)

    # Compact local variogram group summary. No sill or range is estimated.
    if not variograms.empty:
        summary_rows = []
        for keys, group in variograms.groupby(
            ["partition_scheme", "region_id", "surface", "direction"], sort=True
        ):
            scheme_name, region_id, surface_name, direction = keys
            valid = group[group["status"] == "OK"].sort_values("distance_m")
            last = valid.iloc[-1] if not valid.empty else None
            summary_rows.append({
                "partition_scheme": scheme_name,
                "region_id": region_id,
                "surface": surface_name,
                "direction": direction,
                "lag_rows": int(len(group)),
                "valid_lag_rows": int(len(valid)),
                "minimum_pair_count": int(group["pair_count"].min()),
                "maximum_pair_count": int(group["pair_count"].max()),
                "minimum_pair_coverage": float(group["valid_pair_fraction_of_local_grid_slots"].min()),
                "maximum_pair_coverage": float(group["valid_pair_fraction_of_local_grid_slots"].max()),
                "last_valid_lag_cells": int(last["lag_cells"]) if last is not None else None,
                "last_valid_distance_m": float(last["distance_m"]) if last is not None else None,
                "last_valid_semivariance_over_local_variance": (
                    float(last["semivariance_over_local_variance"])
                    if last is not None and pd.notna(last["semivariance_over_local_variance"]) else None
                ),
                "last_valid_pair_count": int(last["pair_count"]) if last is not None else None,
                "last_valid_pair_fraction": (
                    float(last["valid_pair_fraction_of_local_grid_slots"]) if last is not None else None
                ),
                "last_valid_pair_midpoint_row_mean": (
                    float(last["pair_midpoint_row_mean"]) if last is not None else None
                ),
                "last_valid_pair_midpoint_col_mean": (
                    float(last["pair_midpoint_col_mean"]) if last is not None else None
                ),
            })
        variogram_summary = pd.DataFrame(summary_rows)
    else:
        variogram_summary = pd.DataFrame()

    # Regional contrast summaries for continuous elevation and slope means.
    contrast_rows = regional_contrast_rows(feature_summary)

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    ML_DIR.mkdir(parents=True, exist_ok=True)
    feature_summary.to_csv(OUTPUT_FEATURE_SUMMARY, index=False)
    aspect_summary.to_csv(OUTPUT_ASPECT_SUMMARY, index=False)
    variograms.to_csv(OUTPUT_VARIograms, index=False)
    variogram_summary.to_csv(OUTPUT_VARIogram_SUMMARY, index=False)

    generated = datetime.now(timezone.utc).isoformat()
    report: dict[str, Any] = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 2 — Spatial non-stationarity assessment",
        "generated_at_utc": generated,
        "status": "DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL",
        "input": {
            "path": str(INPUT.relative_to(ROOT)),
            "sha256": sha256(INPUT),
            "rows": int(len(frame)),
            "unique_cell_ids": int(frame.cell_id.nunique()),
            "grid_shape_rows_cols": [nrows, ncols],
            "row_index_min": row_min,
            "row_index_max": row_max,
            "col_index_min": col_min,
            "col_index_max": col_max,
            "occupied_grid_cells": int(occupancy.sum()),
            "rectangular_grid_slots": int(nrows*ncols),
            "overall_occupied_slot_fraction": float(occupancy.mean()),
        },
        "method": {
            "cell_size_m": CELL_SIZE_M,
            "partition_schemes": PARTITIONS,
            "partition_rule": "Regular row/column partitions over the grid index envelope. Statistics and variograms use only cell positions present in the input feature table; empty slots remain missing.",
            "feature_summary_statistics": ["count", "mean", "sample standard deviation", "sample variance", "minimum", "5th/25th/50th/75th/95th percentiles", "maximum"],
            "aspect_summary": "Paired aspect_sin_mean/aspect_cos_mean components; circular mean direction derived from atan2(mean sine, mean cosine); mean resultant length reported. No arithmetic mean of angles.",
            "variogram_estimator": "Matheron empirical semivariance, 0.5 * mean((z_i-z_j)^2), with normalization by the local region variance.",
            "variogram_surfaces": VARIOGRAM_SURFACES,
            "variogram_directions": list(DIRECTIONS),
            "max_lag_cells": args.max_lag,
            "lag_schedule_cells": lags,
            "minimum_valid_pairs": args.min_pairs,
            "pair_coverage_denominator": "All possible grid-position pairs at that offset within the region's rectangular bounding tile; unoccupied and missing-feature positions are not valid pairs.",
            "pair_midpoint": "Mean row/column midpoint of actual valid cell pairs at each lag.",
            "range_or_sill_automatically_estimated": False,
        },
        "global_elevation_trend_fits": {
            "linear_plane": linear_info,
            "quadratic_polynomial": quadratic_info,
        },
        "partition_summaries": scheme_summaries,
        "region_occupancy": region_register_rows,
        "regional_terrain_contrasts": contrast_rows,
        "counts": {
            "feature_summary_rows": int(len(feature_summary)),
            "aspect_summary_rows": int(len(aspect_summary)),
            "local_variogram_rows": int(len(variograms)),
            "local_variogram_group_summary_rows": int(len(variogram_summary)),
            "local_variogram_groups_with_any_valid_lag": (
                int((variogram_summary["valid_lag_rows"] > 0).sum()) if not variogram_summary.empty else 0
            ),
        },
        "safeguards": {
            "only_actual_occupied_cells_analysed": True,
            "empty_grid_slots_treated_as_missing": True,
            "unknown_or_missing_values_imputed": False,
            "target_labels_read": False,
            "modelling_dataset_created": False,
            "split_assignments_created": False,
            "models_fitted": False,
            "spatial_block_width_approved": False,
        },
        "limitations": [
            "Subregions are rectangular partitions of the grid envelope; they preserve irregular occupancy by retaining only actual input cells, but boundaries do not follow an LGA polygon or hydrological units.",
            "The three partition resolutions are descriptive sensitivity views, not validation folds or approved block widths.",
            "Local variograms use a short default lag range (up to 2 km cardinal distance at --max-lag 20) to characterize within-region structure; increase only with care and inspect pair counts and midpoints.",
            "Global trend residuals are exploratory diagnostics; they do not prove stationarity and are not model predictors.",
            "Local empirical variograms may remain unstable where occupied footprint, valid pair counts or pair-midpoint locations change markedly with lag.",
            "Predictor-only analysis cannot establish independence of flood labels or model residuals.",
            "No final spatial block width is approved. The Task 1 supervised 72-hour label and event-readiness gates remain in force.",
        ],
        "outputs": [
            str(OUTPUT_FEATURE_SUMMARY.relative_to(ROOT)),
            str(OUTPUT_ASPECT_SUMMARY.relative_to(ROOT)),
            str(OUTPUT_VARIograms.relative_to(ROOT)),
            str(OUTPUT_VARIogram_SUMMARY.relative_to(ROOT)),
            str(OUTPUT_JSON.relative_to(ROOT)),
            str(OUTPUT_MD.relative_to(ROOT)),
        ],
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    OUTPUT_JSON.write_text(json.dumps(json_safe(report), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    OUTPUT_MD.write_text(markdown_report(
        generated, len(frame), shape,
        {"linear_plane": linear_info, "quadratic_polynomial": quadratic_info},
        region_register, feature_summary, aspect_summary, variogram_summary, args,
    ), encoding="utf-8")

    print("\nPHASE 4 TASK 2 — SPATIAL NON-STATIONARITY ASSESSMENT")
    print("Status:", report["status"])
    print(f"Feature rows: {len(frame):,}")
    print(f"Unique occupied cells: {frame.cell_id.nunique():,}")
    print(f"Grid dimensions: {nrows:,} rows x {ncols:,} columns")
    print(f"Overall occupied-grid fraction: {occupancy.mean():.4%}")
    print(f"Linear-plane trend R-squared: {linear_info['r_squared']:.6f}")
    print(f"Quadratic-trend R-squared: {quadratic_info['r_squared']:.6f}")
    print("\nSpatial partition summaries:")
    for item in scheme_summaries:
        print(
            f"- {item['scheme']}: {item['non_empty_regions']}/{item['total_regions']} non-empty; "
            f"occupied cells per region min/median/max="
            f"{item['min_occupied_cells']}/{item['median_occupied_cells']:.0f}/{item['max_occupied_cells']}"
        )
    print("\nLocal variogram outputs:")
    print(f"- Records: {len(variograms):,}")
    print(f"- Region/surface/direction groups: {len(variogram_summary):,}")
    print(
        "- Groups with at least one valid lag:",
        report["counts"]["local_variogram_groups_with_any_valid_lag"],
    )
    print("\nOutputs:")
    for output in (OUTPUT_FEATURE_SUMMARY, OUTPUT_ASPECT_SUMMARY, OUTPUT_VARIograms,
                   OUTPUT_VARIogram_SUMMARY, OUTPUT_JSON, OUTPUT_MD):
        print("-", output.relative_to(ROOT))
    print("\nNo labels, modelling datasets, imputations, split assignments or models were created or modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
