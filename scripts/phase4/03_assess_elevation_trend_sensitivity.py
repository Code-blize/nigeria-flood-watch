#!/usr/bin/env python3
"""Assess whether large-scale elevation trend inflates directional lag correlations.

Run from repository root:
    python scripts/phase4/03_assess_elevation_trend_sensitivity.py

This is a diagnostic only. It compares raw elevation lag correlations with
correlations from residuals after removing (a) a global linear spatial plane
and (b) a global quadratic spatial trend. Detrended values are NOT model
predictors and are not written into the feature table.

No labels, modelling datasets, split assignments, imputations or models are
read/created/modified.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import platform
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
OUTPUT_CSV = ROOT / "reports/phase4/elevation_trend_sensitivity_correlations.csv"
OUTPUT_JSON = ROOT / "data/processed/ml/elevation_trend_sensitivity_assessment.json"
OUTPUT_MD = ROOT / "reports/phase4/ELEVATION_TREND_SENSITIVITY_ASSESSMENT.md"
CELL_SIZE_M = 100.0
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
    r1 = slice(max(0, -dr), nrows - max(0, dr))
    r2 = slice(max(0, dr), nrows - max(0, -dr))
    c1 = slice(max(0, -dc), ncols - max(0, dc))
    c2 = slice(max(0, dc), ncols - max(0, -dc))
    return (r1, c1), (r2, c2)


def safe_corr(a: np.ndarray, b: np.ndarray, min_pairs: int):
    valid = np.isfinite(a) & np.isfinite(b)
    n = int(valid.sum())
    if n < min_pairs:
        return None, n
    x = a[valid].astype(np.float64, copy=False)
    y = b[valid].astype(np.float64, copy=False)
    if np.std(x) == 0 or np.std(y) == 0:
        return None, n
    value = float(np.corrcoef(x, y)[0, 1])
    return (value if math.isfinite(value) else None), n


def trend_design(row: np.ndarray, col: np.ndarray, degree: int):
    """Create numerically stable global spatial polynomial basis."""
    r = row.astype(np.float64)
    c = col.astype(np.float64)
    r_scale = max(float(np.max(np.abs(r))), 1.0)
    c_scale = max(float(np.max(np.abs(c))), 1.0)
    r = r / r_scale
    c = c / c_scale
    if degree == 1:
        return np.column_stack([np.ones_like(r), r, c]), ["intercept", "row", "col"]
    if degree == 2:
        return np.column_stack([np.ones_like(r), r, c, r * r, r * c, c * c]), [
            "intercept", "row", "col", "row_squared", "row_col", "col_squared"
        ]
    raise ValueError("Only linear (1) and quadratic (2) trend models are supported.")


def fit_trend(
    values: np.ndarray,
    row_idx: np.ndarray,
    col_idx: np.ndarray,
    grid_shape: tuple[int, int],
    degree: int,
):
    """Fit a trend to the flat cell table and return residuals on the 2-D grid."""
    valid = np.isfinite(values)
    if not valid.any():
        raise ValueError("No valid elevation values are available for trend fitting.")

    design, names = trend_design(row_idx[valid], col_idx[valid], degree)
    y = values[valid].astype(np.float64)
    coefficients, _, rank, _ = np.linalg.lstsq(design, y, rcond=None)
    fitted = design @ coefficients
    residual_values = y - fitted
    ss_res = float(np.sum(residual_values ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    r_squared = 1.0 - ss_res / ss_tot if ss_tot > 0 else None

    # The feature table is one-dimensional (one value per cell). The lag
    # diagnostic, however, requires a two-dimensional residual grid indexed
    # by row/column. Place fitted residuals back at their actual grid cells.
    residual_grid = np.full(grid_shape, np.nan, dtype=np.float64)
    residual_grid[row_idx[valid], col_idx[valid]] = residual_values
    return residual_grid, {
        "degree": degree,
        "basis_terms": names,
        "rank": int(rank),
        "valid_cells_used": int(valid.sum()),
        "r_squared": r_squared,
        "residual_std": float(np.std(residual_values, ddof=1)) if len(residual_values) > 1 else None,
    }


def estimate_ranges(rows: list[dict[str, Any]], threshold: float, persistence: int):
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for item in rows:
        groups.setdefault((item["surface"], item["direction"]), []).append(item)
    results = []
    for (surface, direction), items in groups.items():
        items.sort(key=lambda x: x["lag_cells"])
        found = None
        for i in range(len(items) - persistence + 1):
            window = items[i:i + persistence]
            vals = [x["pearson_r"] for x in window]
            if all(v is not None and abs(v) <= threshold for v in vals):
                found = window[0]
                break
        results.append({
            "surface": surface,
            "direction": direction,
            "range_lag_cells": found["lag_cells"] if found else None,
            "range_distance_m": found["distance_m"] if found else None,
            "resolved_within_search_range": found is not None,
        })
    summaries = {}
    for surface in sorted({x["surface"] for x in results}):
        part = [x for x in results if x["surface"] == surface]
        ranges = [x["range_distance_m"] for x in part if x["range_distance_m"] is not None]
        summaries[surface] = {
            "resolved_directions": len(ranges),
            "total_directions": len(part),
            "unresolved_directions": [x["direction"] for x in part if not x["resolved_within_search_range"]],
            "maximum_resolved_range_m": max(ranges) if ranges else None,
            "all_directions_resolved": bool(part and len(ranges) == len(part)),
        }
    return results, summaries


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-lag", type=int, default=500)
    parser.add_argument("--threshold", type=float, default=0.10)
    parser.add_argument("--persistence-lags", type=int, default=3)
    parser.add_argument("--min-pairs", type=int, default=100)
    args = parser.parse_args()
    if args.max_lag < args.persistence_lags or args.persistence_lags < 1:
        raise SystemExit("max-lag must be >= persistence-lags and persistence-lags must be >= 1")
    if not 0 < args.threshold < 1:
        raise SystemExit("threshold must be between 0 and 1")
    if args.min_pairs < 3:
        raise SystemExit("min-pairs must be at least 3")
    if not INPUT.is_file():
        raise FileNotFoundError(f"Required input not found: {INPUT.relative_to(ROOT)}")

    required = ["cell_id", "row", "col", "elevation_mean_m"]
    header = pd.read_csv(INPUT, nrows=0).columns.tolist()
    missing = [x for x in required if x not in header]
    if missing:
        raise ValueError("Feature table missing required columns: " + ", ".join(missing))

    print("Repository root:", ROOT)
    print("Reading elevation and grid indices from:", INPUT.relative_to(ROOT))
    df = pd.read_csv(INPUT, usecols=required, dtype={"cell_id": "string"}, low_memory=False)
    if df.empty:
        raise ValueError("Feature table is empty")
    if df["cell_id"].isna().any() or df["cell_id"].duplicated().any():
        raise ValueError("cell_id must be non-null and unique")
    if df.duplicated(["row", "col"]).any():
        raise ValueError("Duplicate row/col grid positions found")

    for col in ("row", "col"):
        num = pd.to_numeric(df[col], errors="coerce")
        if num.isna().any() or not np.equal(num, np.floor(num)).all():
            raise ValueError(f"{col} must contain finite integer indices")
        df[col] = num.astype(np.int64)
    values = pd.to_numeric(df["elevation_mean_m"], errors="coerce").to_numpy(dtype=np.float64)
    row_min, row_max = int(df.row.min()), int(df.row.max())
    col_min, col_max = int(df.col.min()), int(df.col.max())
    nrows, ncols = row_max - row_min + 1, col_max - col_min + 1
    if nrows * ncols > 30_000_000:
        raise ValueError(f"Grid too large: {nrows:,} x {ncols:,}")

    rr = df.row.to_numpy(dtype=np.int64) - row_min
    cc = df.col.to_numpy(dtype=np.int64) - col_min
    raw = np.full((nrows, ncols), np.nan, dtype=np.float64)
    raw[rr, cc] = values
    row_grid, col_grid = np.indices((nrows, ncols), dtype=np.float64)

    grid_shape = (nrows, ncols)
    linear_resid, linear_info = fit_trend(values, rr, cc, grid_shape, degree=1)
    quadratic_resid, quadratic_info = fit_trend(values, rr, cc, grid_shape, degree=2)
    surfaces = {
        "raw_elevation": raw,
        "linear_plane_residuals": linear_resid,
        "quadratic_trend_residuals": quadratic_resid,
    }
    for surface_name, surface_grid in surfaces.items():
        if surface_grid.shape != grid_shape:
            raise RuntimeError(
                f"{surface_name} has shape {surface_grid.shape}; expected 2-D grid {grid_shape}."
            )

    records: list[dict[str, Any]] = []
    for surface, grid in surfaces.items():
        for direction, (base_dr, base_dc) in DIRECTIONS.items():
            for lag in range(1, args.max_lag + 1):
                dr, dc = base_dr * lag, base_dc * lag
                if abs(dr) >= nrows or abs(dc) >= ncols:
                    continue
                first, second = pair_slices(nrows, ncols, dr, dc)
                corr, n_pairs = safe_corr(grid[first], grid[second], args.min_pairs)
                records.append({
                    "surface": surface,
                    "direction": direction,
                    "lag_cells": lag,
                    "row_offset_cells": dr,
                    "col_offset_cells": dc,
                    "distance_m": round(CELL_SIZE_M * math.hypot(dr, dc), 3),
                    "pair_count": n_pairs,
                    "pearson_r": corr,
                    "abs_pearson_r": abs(corr) if corr is not None else None,
                })

    range_rows, summaries = estimate_ranges(records, args.threshold, args.persistence_lags)
    selected_lags = [470, 475, 480, 485, 490, 495, 500]
    high_lag = [
        r for r in records
        if r["direction"] == "diagonal_up" and r["lag_cells"] in selected_lags
    ]

    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(records).to_csv(OUTPUT_CSV, index=False)
    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 2 — Elevation trend sensitivity diagnostic",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input": {
            "path": str(INPUT.relative_to(ROOT)),
            "sha256": sha256(INPUT),
            "rows": int(len(df)),
            "unique_cells": int(df.cell_id.nunique()),
            "grid_shape_rows_cols": [nrows, ncols],
            "valid_elevation_cells": int(np.isfinite(values).sum()),
        },
        "method": {
            "surfaces_compared": list(surfaces),
            "detrending_note": "Global linear-plane and quadratic-polynomial trends are fitted to elevation across valid grid cells. Residuals are used only to diagnose large-scale trend sensitivity; they are not model predictors.",
            "directions": list(DIRECTIONS),
            "max_lag_cells": args.max_lag,
            "threshold_abs_pearson_r": args.threshold,
            "persistence_lags": args.persistence_lags,
            "minimum_valid_pairs": args.min_pairs,
            "range_rule": "First lag with abs(Pearson r) <= threshold for the specified number of consecutive lag steps.",
        },
        "trend_fits": {
            "linear_plane": linear_info,
            "quadratic_polynomial": quadratic_info,
        },
        "range_assessment": range_rows,
        "surface_summaries": summaries,
        "high_lag_diagonal_up_comparison": high_lag,
        "limitations": [
            "This is a predictor-only diagnostic and does not use flood labels.",
            "Global detrending is a sensitivity analysis, not an approved transformation for model predictors.",
            "A polynomial trend may not represent hydrological or geomorphological structure; compare both detrending orders and inspect maps/variograms before selecting a block scale.",
            "Pairwise lag correlation can be affected by non-stationarity, irregular AOI geometry, missing-cell patterns and changing pair composition across lags.",
            "Trend residual ranges do not establish target-label or model-residual spatial dependence.",
            "No block assignments, modelling datasets, labels or models are created.",
        ],
        "outputs": [str(OUTPUT_CSV.relative_to(ROOT)), str(OUTPUT_JSON.relative_to(ROOT)), str(OUTPUT_MD.relative_to(ROOT))],
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    OUTPUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Elevation Trend Sensitivity Assessment", "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        "**Status:** DIAGNOSTIC_ONLY_NOT_A_BLOCK_WIDTH_APPROVAL", "",
        "## Purpose", "",
        "Investigate whether the strong increase in raw elevation correlation at long diagonal-up lags reflects a broad spatial trend rather than a finite local correlation range.", "",
        "## Trend fits", "",
        f"- Linear-plane R²: **{linear_info['r_squared']:.6f}**",
        f"- Quadratic-trend R²: **{quadratic_info['r_squared']:.6f}**", "",
        "## Directional range comparison", "",
        "| Surface | Resolved directions | Unresolved directions | Maximum resolved range (m) |",
        "|---|---:|---|---:|",
    ]
    for surface, summary in summaries.items():
        unresolved = ", ".join(summary["unresolved_directions"]) or "none"
        maximum = summary["maximum_resolved_range_m"]
        lines.append(f"| {surface} | {summary['resolved_directions']}/{summary['total_directions']} | {unresolved} | {maximum if maximum is not None else 'n/a'} |")
    lines += ["", "## Diagonal-up long-lag correlations", "", "| Surface | Lag | Distance (m) | Pair count | Pearson r |", "|---|---:|---:|---:|---:|"]
    for item in high_lag:
        r_text = f"{item['pearson_r']:.6f}" if item["pearson_r"] is not None else "n/a"
        lines.append(f"| {item['surface']} | {item['lag_cells']} | {item['distance_m']:.3f} | {item['pair_count']} | {r_text} |")
    lines += [
        "", "## Interpretation safeguards", "",
        "Do not select a final spatial block width from the raw elevation range alone. If raw elevation correlations rise at long distances but detrended residual correlations decay, the raw result is likely dominated by broad spatial trend/non-stationarity. If residual correlations also remain high or unresolved, investigate AOI shape, pair composition and topographic structure; do not simply declare a very large block width.",
        "", "The detrended surfaces are diagnostic residuals only. They must not replace the original elevation predictor in a future model without a separate modelling rationale and train-only transformation design.",
        "", "## Reproducibility", "", "```bash",
        "python scripts/phase4/03_assess_elevation_trend_sensitivity.py",
        "```", "",
    ]
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")

    print("\nPHASE 4 TASK 2 — ELEVATION TREND SENSITIVITY DIAGNOSTIC")
    print("Status: DIAGNOSTIC_ONLY_NOT_A_BLOCK_WIDTH_APPROVAL")
    print(f"Feature rows: {len(df):,}")
    print(f"Valid elevation cells: {np.isfinite(values).sum():,}")
    print(f"Linear-plane trend R-squared: {linear_info['r_squared']:.6f}")
    print(f"Quadratic-trend R-squared: {quadratic_info['r_squared']:.6f}")
    for surface, summary in summaries.items():
        print(f"{surface}: resolved {summary['resolved_directions']}/{summary['total_directions']}; "
              f"maximum resolved range={summary['maximum_resolved_range_m']}")
        if summary["unresolved_directions"]:
            print("  unresolved:", ", ".join(summary["unresolved_directions"]))
    print("\nOutputs:")
    for output in (OUTPUT_CSV, OUTPUT_JSON, OUTPUT_MD):
        print("-", output.relative_to(ROOT))
    print("\nNo modelling inputs, labels, split assignments or models were modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
