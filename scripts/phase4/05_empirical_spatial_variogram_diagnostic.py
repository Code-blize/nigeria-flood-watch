#!/usr/bin/env python3
"""Phase 4 Task 2: empirical directional variogram diagnostic.

Run from repository root:
    python scripts/phase4/05_empirical_spatial_variogram_diagnostic.py

Computes Matheron empirical semivariograms for the four primary terrain
predictors. For elevation, compares raw values with global linear-plane and
quadratic-trend residuals as diagnostic surfaces only.

This script does NOT assign labels, create modelling datasets or splits,
impute values, fit a predictive model, or approve a final spatial block width.
It preserves missing grid cells and reports pair counts and pair coverage so
that changes in spatial support across lags can be inspected.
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
OUTPUT_DIR = ROOT / "reports/phase4"
OUTPUT_CSV = OUTPUT_DIR / "empirical_spatial_variograms.csv"
OUTPUT_JSON = ROOT / "data/processed/ml/empirical_spatial_variogram_assessment.json"
OUTPUT_MD = OUTPUT_DIR / "EMPIRICAL_SPATIAL_VARIOGRAM_ASSESSMENT.md"
CELL_SIZE_M = 100.0
PRIMARY_FEATURES = [
    "elevation_mean_m",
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


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def pair_slices(nrows: int, ncols: int, dr: int, dc: int):
    first = (
        slice(max(0, -dr), nrows - max(0, dr)),
        slice(max(0, -dc), ncols - max(0, dc)),
    )
    second = (
        slice(max(0, dr), nrows - max(0, -dr)),
        slice(max(0, dc), ncols - max(0, -dc)),
    )
    return first, second


def trend_design(row: np.ndarray, col: np.ndarray, degree: int) -> tuple[np.ndarray, list[str]]:
    """Build a scaled polynomial trend basis from integer grid coordinates."""
    r = row.astype(np.float64)
    c = col.astype(np.float64)
    r_scale = max(float(np.max(np.abs(r))), 1.0)
    c_scale = max(float(np.max(np.abs(c))), 1.0)
    r /= r_scale
    c /= c_scale
    if degree == 1:
        return np.column_stack((np.ones_like(r), r, c)), ["intercept", "row", "col"]
    if degree == 2:
        return np.column_stack((np.ones_like(r), r, c, r*r, r*c, c*c)), [
            "intercept", "row", "col", "row_squared", "row_col", "col_squared"
        ]
    raise ValueError("Trend degree must be 1 or 2.")


def fit_trend_residual_grid(
    values: np.ndarray,
    row_index: np.ndarray,
    col_index: np.ndarray,
    grid_shape: tuple[int, int],
    degree: int,
) -> tuple[np.ndarray, dict[str, Any]]:
    valid = np.isfinite(values)
    if int(valid.sum()) <= (3 if degree == 1 else 6):
        raise ValueError(f"Insufficient valid cells for degree-{degree} trend fit.")
    design, terms = trend_design(row_index[valid], col_index[valid], degree)
    y = values[valid].astype(np.float64, copy=False)
    beta, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    residuals = y - design @ beta
    ss_res = float(np.dot(residuals, residuals))
    centered = y - float(y.mean())
    ss_tot = float(np.dot(centered, centered))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 0 else None
    residual_grid = np.full(grid_shape, np.nan, dtype=np.float64)
    residual_grid[row_index[valid], col_index[valid]] = residuals
    return residual_grid, {
        "degree": degree,
        "basis_terms": terms,
        "rank": int(rank),
        "valid_cells_used": int(valid.sum()),
        "r_squared": r2,
        "residual_variance": float(np.var(residuals, ddof=1)),
    }


def build_lags(max_lag: int, dense_to: int, step: int) -> list[int]:
    dense_end = min(max_lag, dense_to)
    lags = list(range(1, dense_end + 1))
    if max_lag > dense_to:
        lags.extend(range(dense_to + step, max_lag + 1, step))
        if lags[-1] != max_lag:
            lags.append(max_lag)
    return sorted(set(lags))


def semivariogram_at_lag(
    grid: np.ndarray,
    direction: str,
    base_offset: tuple[int, int],
    lag: int,
    min_pairs: int,
    sample_variance: float,
) -> dict[str, Any]:
    nrows, ncols = grid.shape
    dr, dc = base_offset[0] * lag, base_offset[1] * lag
    if abs(dr) >= nrows or abs(dc) >= ncols:
        return {}
    first_slice, second_slice = pair_slices(nrows, ncols, dr, dc)
    first = grid[first_slice]
    second = grid[second_slice]
    valid = np.isfinite(first) & np.isfinite(second)
    pair_count = int(valid.sum())
    geometric_slots = int(first.size)
    coverage = pair_count / geometric_slots if geometric_slots else None
    if pair_count < min_pairs:
        return {
            "direction": direction,
            "lag_cells": lag,
            "row_offset_cells": dr,
            "col_offset_cells": dc,
            "distance_m": CELL_SIZE_M * math.hypot(dr, dc),
            "pair_count": pair_count,
            "geometric_pair_slots": geometric_slots,
            "valid_pair_fraction_of_grid_slots": coverage,
            "semivariance": None,
            "semivariance_over_global_variance": None,
            "mean_absolute_difference": None,
            "pair_midpoint_row_mean": None,
            "pair_midpoint_col_mean": None,
            "status": "INSUFFICIENT_VALID_PAIRS",
        }

    differences = first[valid].astype(np.float64, copy=False) - second[valid].astype(np.float64, copy=False)
    gamma = float(0.5 * np.mean(differences * differences))
    ratio = gamma / sample_variance if sample_variance > 0 else None

    # Pair midpoint summaries expose shifts in the sampled geographic support.
    row_start = np.arange(first.shape[0], dtype=np.float64)[:, None] + max(0, -dr)
    col_start = np.arange(first.shape[1], dtype=np.float64)[None, :] + max(0, -dc)
    midpoint_row = row_start + 0.5 * dr
    midpoint_col = col_start + 0.5 * dc
    midpoint_row_mean = float(np.mean(np.broadcast_to(midpoint_row, valid.shape)[valid]))
    midpoint_col_mean = float(np.mean(np.broadcast_to(midpoint_col, valid.shape)[valid]))

    return {
        "direction": direction,
        "lag_cells": lag,
        "row_offset_cells": dr,
        "col_offset_cells": dc,
        "distance_m": CELL_SIZE_M * math.hypot(dr, dc),
        "pair_count": pair_count,
        "geometric_pair_slots": geometric_slots,
        "valid_pair_fraction_of_grid_slots": coverage,
        "semivariance": gamma,
        "semivariance_over_global_variance": ratio,
        "mean_absolute_difference": float(np.mean(np.abs(differences))),
        "pair_midpoint_row_mean": midpoint_row_mean,
        "pair_midpoint_col_mean": midpoint_col_mean,
        "status": "OK",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-lag", type=int, default=500)
    parser.add_argument("--dense-to", type=int, default=100,
                        help="Compute every lag up to this value (default: 100).")
    parser.add_argument("--lag-step", type=int, default=5,
                        help="Lag increment above --dense-to (default: 5).")
    parser.add_argument("--min-pairs", type=int, default=100)
    args = parser.parse_args()
    if args.max_lag < 1 or args.dense_to < 1 or args.lag_step < 1 or args.min_pairs < 3:
        raise SystemExit("max-lag, dense-to and lag-step must be positive; min-pairs must be >= 3.")

    if not INPUT.is_file():
        raise FileNotFoundError(f"Required feature table not found: {INPUT.relative_to(ROOT)}")
    required = ["cell_id", "row", "col", *PRIMARY_FEATURES]
    header = pd.read_csv(INPUT, nrows=0).columns.tolist()
    missing = [name for name in required if name not in header]
    if missing:
        raise ValueError("Feature table is missing required columns: " + ", ".join(missing))

    print("Repository root:", ROOT)
    print("Reading terrain predictors and grid indices from:", INPUT.relative_to(ROOT))
    df = pd.read_csv(INPUT, usecols=required, low_memory=False, dtype={"cell_id": "string"})
    if df.empty:
        raise ValueError("Feature table is empty.")
    if df["cell_id"].isna().any() or df["cell_id"].duplicated().any():
        raise ValueError("cell_id must be non-null and unique.")
    if df.duplicated(["row", "col"]).any():
        raise ValueError("Duplicate row/col grid positions found.")

    for column in ("row", "col"):
        numeric = pd.to_numeric(df[column], errors="coerce")
        if numeric.isna().any() or not np.equal(numeric, np.floor(numeric)).all():
            raise ValueError(f"{column} must contain finite integer grid indices.")
        df[column] = numeric.astype(np.int64)

    row_min, row_max = int(df.row.min()), int(df.row.max())
    col_min, col_max = int(df.col.min()), int(df.col.max())
    nrows, ncols = row_max - row_min + 1, col_max - col_min + 1
    if nrows * ncols > 30_000_000:
        raise ValueError(f"Constructed grid too large: {nrows:,} x {ncols:,}.")
    rr = df.row.to_numpy(dtype=np.int64) - row_min
    cc = df.col.to_numpy(dtype=np.int64) - col_min
    grid_shape = (nrows, ncols)

    surfaces: dict[str, np.ndarray] = {}
    trend_info: dict[str, Any] = {}
    feature_info: list[dict[str, Any]] = []
    for feature in PRIMARY_FEATURES:
        values = pd.to_numeric(df[feature], errors="coerce").to_numpy(dtype=np.float64)
        grid = np.full(grid_shape, np.nan, dtype=np.float64)
        grid[rr, cc] = values
        valid = np.isfinite(values)
        variance = float(np.var(values[valid], ddof=1)) if int(valid.sum()) > 1 else 0.0
        feature_info.append({
            "feature_name": feature,
            "valid_cells": int(valid.sum()),
            "missing_cells": int((~valid).sum()),
            "coverage_pct": float(valid.mean() * 100.0),
            "global_variance": variance,
        })
        if feature == "elevation_mean_m":
            surfaces["raw_elevation"] = grid
            linear_grid, linear = fit_trend_residual_grid(values, rr, cc, grid_shape, degree=1)
            quadratic_grid, quadratic = fit_trend_residual_grid(values, rr, cc, grid_shape, degree=2)
            surfaces["linear_plane_residuals"] = linear_grid
            surfaces["quadratic_trend_residuals"] = quadratic_grid
            trend_info = {"linear_plane": linear, "quadratic_polynomial": quadratic}
        else:
            surfaces[feature] = grid

    lag_values = build_lags(args.max_lag, args.dense_to, args.lag_step)
    records: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    for surface_name, grid in surfaces.items():
        valid_values = grid[np.isfinite(grid)]
        variance = float(np.var(valid_values, ddof=1)) if len(valid_values) > 1 else 0.0
        for direction, offset in DIRECTIONS.items():
            direction_records = []
            for lag in lag_values:
                item = semivariogram_at_lag(
                    grid, direction, offset, lag, args.min_pairs, variance
                )
                if not item:
                    continue
                item["surface"] = surface_name
                item["global_variance"] = variance
                item["semivariance"] = (
                    round(item["semivariance"], 10)
                    if item["semivariance"] is not None else None
                )
                if item["semivariance_over_global_variance"] is not None:
                    item["semivariance_over_global_variance"] = round(
                        item["semivariance_over_global_variance"], 8
                    )
                item["distance_m"] = round(item["distance_m"], 3)
                direction_records.append(item)
                records.append(item)
            valid_records = [x for x in direction_records if x["status"] == "OK"]
            summaries.append({
                "surface": surface_name,
                "direction": direction,
                "lag_rows": len(direction_records),
                "valid_lag_rows": len(valid_records),
                "maximum_valid_distance_m": max((x["distance_m"] for x in valid_records), default=None),
                "minimum_valid_pair_count": min((x["pair_count"] for x in valid_records), default=None),
                "maximum_valid_pair_count": max((x["pair_count"] for x in valid_records), default=None),
                "minimum_pair_coverage_fraction": min((x["valid_pair_fraction_of_grid_slots"] for x in valid_records), default=None),
                "maximum_pair_coverage_fraction": max((x["valid_pair_fraction_of_grid_slots"] for x in valid_records), default=None),
                "terminal_semivariance_ratio": (
                    valid_records[-1]["semivariance_over_global_variance"] if valid_records else None
                ),
                "terminal_lag_cells": valid_records[-1]["lag_cells"] if valid_records else None,
                "terminal_pair_midpoint_row_mean": valid_records[-1]["pair_midpoint_row_mean"] if valid_records else None,
                "terminal_pair_midpoint_col_mean": valid_records[-1]["pair_midpoint_col_mean"] if valid_records else None,
            })

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    csv_df = pd.DataFrame(records)
    csv_df.to_csv(OUTPUT_CSV, index=False)

    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 2 — Empirical spatial variogram diagnostic",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL",
        "input": {
            "path": str(INPUT.relative_to(ROOT)),
            "sha256": sha256(INPUT),
            "rows": int(len(df)),
            "unique_cell_ids": int(df.cell_id.nunique()),
            "grid_shape_rows_cols": [nrows, ncols],
            "row_index_range": [row_min, row_max],
            "col_index_range": [col_min, col_max],
        },
        "method": {
            "estimator": "Matheron empirical semivariance: one half the mean squared difference for valid cell pairs at each displacement.",
            "grid_cell_size_m": CELL_SIZE_M,
            "directions": list(DIRECTIONS),
            "lag_schedule_cells": lag_values,
            "minimum_valid_pairs": args.min_pairs,
            "pair_coverage_definition": "Valid paired cells divided by all geometric grid slots available at that displacement in the rectangular grid extent.",
            "surfaces": list(surfaces),
            "normalization": "Semivariance divided by the global sample variance of that surface; included for comparison, not used as an automatic range rule.",
        },
        "feature_coverage": feature_info,
        "elevation_trend_fits": trend_info,
        "directional_summaries": summaries,
        "interpretation_safeguards": [
            "No first-crossing or terminal-tail rule is used to approve a range or block width.",
            "Empirical semivariograms are descriptive; inspect for sill, nugget, anisotropy, trend and non-stationarity.",
            "Changing pair counts, pair coverage and pair-midpoint summaries expose changes in spatial support across lags but do not fully correct them.",
            "Global linear/quadratic elevation residuals are diagnostic surfaces only and are not modelling predictors.",
            "Predictor variograms do not establish flood-target or model-residual spatial dependence.",
            "No labels, modelling datasets, imputation, split assignments or models are created or modified.",
        ],
        "outputs": [
            str(OUTPUT_CSV.relative_to(ROOT)),
            str(OUTPUT_JSON.relative_to(ROOT)),
            str(OUTPUT_MD.relative_to(ROOT)),
        ],
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    OUTPUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Phase 4 — Empirical Spatial Variogram Assessment",
        "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        f"**Status:** `{report['status']}`",
        "",
        "## Dataset and method",
        "",
        f"- Feature rows: **{len(df):,}**",
        f"- Unique cells: **{df.cell_id.nunique():,}**",
        f"- Grid dimensions: **{nrows:,} rows × {ncols:,} columns**",
        f"- Grid cell size: **{CELL_SIZE_M:.0f} m**",
        f"- Lag schedule: **1–{min(args.max_lag, args.dense_to)} by 1 cell, then every {args.lag_step} cells up to {args.max_lag}**",
        f"- Minimum valid pairs: **{args.min_pairs}**",
        "- Estimator: **Matheron empirical semivariance**",
        "",
        "## Elevation trend fits",
        "",
        f"- Linear-plane R²: **{trend_info['linear_plane']['r_squared']:.6f}**",
        f"- Quadratic-trend R²: **{trend_info['quadratic_polynomial']['r_squared']:.6f}**",
        "",
        "## Directional summaries",
        "",
        "| Surface | Direction | Valid lags | Maximum valid distance (m) | Terminal semivariance / variance | Terminal pair count |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for item in summaries:
        ratio = item["terminal_semivariance_ratio"]
        ratio_text = f"{ratio:.4f}" if ratio is not None else "n/a"
        last_pairs = None
        subset = [x for x in records if x["surface"] == item["surface"] and x["direction"] == item["direction"] and x["status"] == "OK"]
        if subset:
            last_pairs = subset[-1]["pair_count"]
        lines.append(
            f"| {item['surface']} | {item['direction']} | {item['valid_lag_rows']} | "
            f"{item['maximum_valid_distance_m'] if item['maximum_valid_distance_m'] is not None else 'n/a'} | "
            f"{ratio_text} | {last_pairs if last_pairs is not None else 'n/a'} |"
        )
    lines += [
        "",
        "## Interpretation safeguards",
        "",
        "No spatial range or block width is approved by this script. Review empirical semivariance curves alongside pair counts, pair coverage and pair-midpoint summaries. A rising or non-plateauing variogram may indicate trend, non-stationarity or scale-dependent structure. The rectangular grid envelope is not the same as the irregular AOI support.",
        "",
        "Predictor-only variograms cannot establish spatial independence of flood labels or model residuals. The frozen 72-hour supervised objective remains blocked by the Task 1 label and event evidence gates.",
        "",
        "## Reproducibility",
        "",
        "```bash",
        "python scripts/phase4/05_empirical_spatial_variogram_diagnostic.py",
        "```",
        "",
        f"Full pair-level lag summaries are in `{OUTPUT_CSV.relative_to(ROOT)}`. Machine-readable results are in `{OUTPUT_JSON.relative_to(ROOT)}`.",
        "",
    ]
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")

    print("\nPHASE 4 TASK 2 — EMPIRICAL SPATIAL VARIOGRAM DIAGNOSTIC")
    print("Status:", report["status"])
    print(f"Feature rows: {len(df):,}")
    print(f"Unique cells: {df.cell_id.nunique():,}")
    print("Surfaces:", len(surfaces))
    print("Directions per surface:", len(DIRECTIONS))
    print("Lag values:", len(lag_values), f"(1–{min(args.max_lag, args.dense_to)} dense, step {args.lag_step} thereafter)")
    print("Variogram records:", len(records))
    print(f"Linear-plane trend R-squared: {trend_info['linear_plane']['r_squared']:.6f}")
    print(f"Quadratic-trend R-squared: {trend_info['quadratic_polynomial']['r_squared']:.6f}")
    print("No final spatial range or block width approved.")
    print("\nOutputs:")
    for path in (OUTPUT_CSV, OUTPUT_JSON, OUTPUT_MD):
        print("-", path.relative_to(ROOT))
    print("\nNo labels, modelling datasets, imputations, split assignments or models were created or modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
