#!/usr/bin/env python3
"""Phase 4 Task 2 support analysis: estimate spatial autocorrelation ranges.

Run from repository root:
    python scripts/phase4/02_assess_spatial_block_width.py

This is a predictor-only diagnostic. It does NOT read target labels, create
spatial/event splits, impute values, fit models, or modify the feature table.
It estimates lag correlations for the predeclared primary terrain predictors
on the regular 100 m row/column grid and writes diagnostic outputs only.

The estimated ranges are preliminary. Final block widths must be reviewed
against labelled target dependence and block-size sensitivity once valid
supervised labels are available.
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
OUTPUT_CSV = OUTPUT_DIR / "spatial_autocorrelation_lag_correlations.csv"
OUTPUT_JSON = ROOT / "data/processed/ml/spatial_block_width_assessment.json"
OUTPUT_MD = OUTPUT_DIR / "SPATIAL_BLOCK_WIDTH_ASSESSMENT.md"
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


def pair_slices(nrows: int, ncols: int, dr: int, dc: int) -> tuple[tuple[slice, slice], tuple[slice, slice]]:
    r1 = slice(max(0, -dr), nrows - max(0, dr))
    r2 = slice(max(0, dr), nrows - max(0, -dr))
    c1 = slice(max(0, -dc), ncols - max(0, dc))
    c2 = slice(max(0, dc), ncols - max(0, -dc))
    return (r1, c1), (r2, c2)


def safe_corr(a: np.ndarray, b: np.ndarray, min_pairs: int) -> tuple[float | None, int]:
    valid = np.isfinite(a) & np.isfinite(b)
    n = int(valid.sum())
    if n < min_pairs:
        return None, n
    x = a[valid].astype(np.float64, copy=False)
    y = b[valid].astype(np.float64, copy=False)
    if np.std(x) == 0 or np.std(y) == 0:
        return None, n
    corr = float(np.corrcoef(x, y)[0, 1])
    return (corr if math.isfinite(corr) else None), n


def estimate_range(rows: list[dict[str, Any]], threshold: float, persistence: int) -> dict[str, Any]:
    """First lag whose absolute correlation stays below threshold for N lags."""
    estimates: list[dict[str, Any]] = []
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault((row["feature_name"], row["direction"]), []).append(row)

    for (feature, direction), values in groups.items():
        values.sort(key=lambda item: item["lag_cells"])
        found = None
        for index in range(0, len(values) - persistence + 1):
            window = values[index:index + persistence]
            correlations = [item["pearson_r"] for item in window]
            if all(value is not None and abs(value) <= threshold for value in correlations):
                found = window[0]
                break
        estimates.append({
            "feature_name": feature,
            "direction": direction,
            "range_lag_cells": found["lag_cells"] if found else None,
            "range_distance_m": found["distance_m"] if found else None,
            "threshold_abs_r": threshold,
            "persistence_lags": persistence,
            "resolved_within_search_range": found is not None,
        })
    resolved = [item["range_distance_m"] for item in estimates if item["range_distance_m"] is not None]
    maximum = max(resolved) if resolved else None
    return {
        "directional_feature_ranges": estimates,
        "maximum_resolved_range_m": maximum,
        "maximum_resolved_range_cells_equivalent": maximum / CELL_SIZE_M if maximum is not None else None,
        "all_feature_directions_resolved": bool(estimates and len(resolved) == len(estimates)),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-lag", type=int, default=100,
                        help="Maximum grid-cell lag to inspect (default: 100 = 10 km cardinal distance).")
    parser.add_argument("--threshold", type=float, default=0.10,
                        help="Absolute lag-correlation threshold (default: 0.10).")
    parser.add_argument("--persistence-lags", type=int, default=3,
                        help="Consecutive lags below threshold required to resolve range (default: 3).")
    parser.add_argument("--min-pairs", type=int, default=100,
                        help="Minimum valid cell pairs for a correlation estimate (default: 100).")
    args = parser.parse_args()

    if args.max_lag < args.persistence_lags or args.persistence_lags < 1:
        raise SystemExit("max-lag must be >= persistence-lags, and persistence-lags must be >= 1.")
    if not (0 < args.threshold < 1):
        raise SystemExit("threshold must be between 0 and 1.")
    if args.min_pairs < 3:
        raise SystemExit("min-pairs must be at least 3.")
    if not INPUT.is_file():
        raise FileNotFoundError(f"Required feature table not found: {INPUT.relative_to(ROOT)}")

    required = ["cell_id", "row", "col", *PRIMARY_FEATURES]
    header = pd.read_csv(INPUT, nrows=0).columns.tolist()
    missing = [column for column in required if column not in header]
    if missing:
        raise ValueError("Feature table is missing required columns: " + ", ".join(missing))

    print("Repository root:", ROOT)
    print("Reading predictor columns from:", INPUT.relative_to(ROOT))
    frame = pd.read_csv(INPUT, usecols=required, low_memory=False,
                        dtype={"cell_id": "string"})
    if frame.empty:
        raise ValueError("Feature table contains no rows.")
    if frame["cell_id"].isna().any() or frame["cell_id"].duplicated().any():
        raise ValueError("cell_id must be non-null and unique for this single-snapshot grid diagnostic.")

    for name in ("row", "col"):
        numeric = pd.to_numeric(frame[name], errors="coerce")
        if numeric.isna().any() or not np.all(np.equal(numeric, np.floor(numeric))):
            raise ValueError(f"{name} must contain finite integer grid indices.")
        frame[name] = numeric.astype(np.int64)
    if frame.duplicated(["row", "col"]).any():
        raise ValueError("Duplicate row/col grid positions found; cannot construct a unique grid.")

    row_min, row_max = int(frame["row"].min()), int(frame["row"].max())
    col_min, col_max = int(frame["col"].min()), int(frame["col"].max())
    nrows, ncols = row_max - row_min + 1, col_max - col_min + 1
    if nrows * ncols > 30_000_000:
        raise ValueError(f"Constructed grid would be too large ({nrows:,} x {ncols:,}); inspect row/col indices.")

    rr = (frame["row"].to_numpy(dtype=np.int64) - row_min)
    cc = (frame["col"].to_numpy(dtype=np.int64) - col_min)
    all_rows: list[dict[str, Any]] = []
    feature_summary: list[dict[str, Any]] = []
    lags = range(1, args.max_lag + 1)

    for feature in PRIMARY_FEATURES:
        values = pd.to_numeric(frame[feature], errors="coerce").to_numpy(dtype=np.float64)
        grid = np.full((nrows, ncols), np.nan, dtype=np.float64)
        grid[rr, cc] = values
        feature_summary.append({
            "feature_name": feature,
            "valid_cells": int(np.isfinite(values).sum()),
            "missing_cells": int((~np.isfinite(values)).sum()),
            "coverage_pct": float(np.isfinite(values).mean() * 100),
        })
        for direction, (base_dr, base_dc) in DIRECTIONS.items():
            for lag in lags:
                dr, dc = base_dr * lag, base_dc * lag
                if abs(dr) >= nrows or abs(dc) >= ncols:
                    continue
                first, second = pair_slices(nrows, ncols, dr, dc)
                corr, pair_count = safe_corr(grid[first], grid[second], args.min_pairs)
                distance = CELL_SIZE_M * math.hypot(dr, dc)
                all_rows.append({
                    "feature_name": feature,
                    "direction": direction,
                    "lag_cells": lag,
                    "row_offset_cells": dr,
                    "col_offset_cells": dc,
                    "distance_m": round(distance, 3),
                    "pair_count": pair_count,
                    "pearson_r": corr,
                    "abs_pearson_r": abs(corr) if corr is not None else None,
                })

    ranges = estimate_range(all_rows, args.threshold, args.persistence_lags)
    if ranges["maximum_resolved_range_m"] is not None:
        range_cells = ranges["maximum_resolved_range_m"] / CELL_SIZE_M
        candidate_widths = sorted({
            max(1, int(math.ceil(range_cells))),
            max(1, int(math.ceil(1.5 * range_cells))),
            max(1, int(math.ceil(2.0 * range_cells))),
        })
    else:
        candidate_widths = []

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(all_rows).to_csv(OUTPUT_CSV, index=False)

    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 2 — Spatial block-width support analysis",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "input": {
            "path": str(INPUT.relative_to(ROOT)),
            "sha256": sha256(INPUT),
            "rows": int(len(frame)),
            "unique_cell_ids": int(frame["cell_id"].nunique()),
            "row_index_min": row_min,
            "row_index_max": row_max,
            "col_index_min": col_min,
            "col_index_max": col_max,
            "grid_shape_rows_cols": [nrows, ncols],
        },
        "method": {
            "grid_cell_size_m": CELL_SIZE_M,
            "features": PRIMARY_FEATURES,
            "directions": list(DIRECTIONS),
            "max_lag_cells": args.max_lag,
            "absolute_pearson_correlation_threshold": args.threshold,
            "persistence_lags": args.persistence_lags,
            "minimum_valid_pairs": args.min_pairs,
            "range_rule": "First lag where abs(Pearson r) is at or below threshold for the specified number of consecutive lag steps, separately for each feature and direction.",
        },
        "feature_coverage": feature_summary,
        "range_assessment": ranges,
        "candidate_block_widths_cells_for_sensitivity_only": candidate_widths,
        "limitations": [
            "This is a predictor-only spatial autocorrelation diagnostic; it does not use flood labels.",
            "Terrain-feature ranges do not establish target or model-residual autocorrelation ranges.",
            "A threshold crossing within the searched lag range is a heuristic diagnostic, not a universally optimal block size.",
            "If any feature-direction range is unresolved, increase max-lag and review the lag-correlation curves before choosing a block width.",
            "Final block width must be tested with multiple block-size sensitivities once defensible labels exist.",
            "Event-held-out and spatial-blocked validation remain separate evaluation tracks.",
        ],
        "outputs": [str(OUTPUT_CSV.relative_to(ROOT)), str(OUTPUT_JSON.relative_to(ROOT)), str(OUTPUT_MD.relative_to(ROOT))],
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    OUTPUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    lines = [
        "# Phase 4 — Spatial Block-Width Assessment", "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        "**Status:** PRELIMINARY_PREDICTOR_ONLY_DIAGNOSTIC", "",
        "## Dataset", "",
        f"- Feature rows: **{len(frame):,}**",
        f"- Unique cells: **{frame['cell_id'].nunique():,}**",
        f"- Grid dimensions: **{nrows:,} rows × {ncols:,} columns**",
        f"- Grid cell size: **{CELL_SIZE_M:.0f} m**", "",
        "## Method", "",
        f"- Primary predictors: {', '.join(PRIMARY_FEATURES)}",
        f"- Maximum lag: {args.max_lag} cells",
        f"- Absolute correlation threshold: {args.threshold}",
        f"- Consecutive lags required below threshold: {args.persistence_lags}",
        "- Directions: east-west, north-south and both diagonals.", "",
        "## Estimated ranges", "",
        f"- All feature-direction ranges resolved: **{ranges['all_feature_directions_resolved']}**",
        f"- Maximum resolved range: **{ranges['maximum_resolved_range_m']} m**",
        f"- Sensitivity widths to review (cells): **{candidate_widths or 'unresolved; increase --max-lag'}**", "",
        "| Feature | Direction | Range (cells) | Range (m) | Resolved |",
        "|---|---|---:|---:|---|",
    ]
    for item in ranges["directional_feature_ranges"]:
        lines.append(
            f"| {item['feature_name']} | {item['direction']} | "
            f"{item['range_lag_cells'] if item['range_lag_cells'] is not None else 'n/a'} | "
            f"{item['range_distance_m'] if item['range_distance_m'] is not None else 'n/a'} | "
            f"{item['resolved_within_search_range']} |"
        )
    lines += [
        "", "## Interpretation safeguards", "",
        "This diagnostic does not use labels and does not generate block assignments. Terrain autocorrelation is only a preliminary guide; it cannot prove that flood-target or model-residual dependence has been controlled. Review multiple candidate block widths and repeat the assessment when reliable labels become available.",
        "", "## Reproducibility", "",
        "```bash",
        "python scripts/phase4/02_assess_spatial_block_width.py",
        "```", "",
        "The full lag-by-direction correlations are in `reports/phase4/spatial_autocorrelation_lag_correlations.csv`; the machine-readable assessment is in `data/processed/ml/spatial_block_width_assessment.json`.", "",
    ]
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")

    unresolved = sum(not item["resolved_within_search_range"] for item in ranges["directional_feature_ranges"])
    print("\nPHASE 4 TASK 2 — SPATIAL BLOCK-WIDTH DIAGNOSTIC")
    print("Status: PRELIMINARY_PREDICTOR_ONLY_DIAGNOSTIC")
    print(f"Feature rows: {len(frame):,}")
    print(f"Unique cells: {frame['cell_id'].nunique():,}")
    print(f"Feature-direction ranges unresolved: {unresolved}/{len(ranges['directional_feature_ranges'])}")
    print("Maximum resolved range (m):", ranges["maximum_resolved_range_m"])
    print("Candidate sensitivity widths (cells):", candidate_widths or "Not resolved within max lag")
    print("\nOutputs:")
    for output in (OUTPUT_CSV, OUTPUT_JSON, OUTPUT_MD):
        print("-", output.relative_to(ROOT))
    print("\nNo labels, modelling dataset, split assignments or models were created or modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
