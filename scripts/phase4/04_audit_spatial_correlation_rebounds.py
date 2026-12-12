#!/usr/bin/env python3
"""Audit late-lag correlation rebounds before selecting spatial block widths.

Run from repository root:
    python scripts/phase4/04_audit_spatial_correlation_rebounds.py

Inputs (created by the prior Phase 4 diagnostics):
    reports/phase4/spatial_autocorrelation_lag_correlations.csv
    reports/phase4/elevation_trend_sensitivity_correlations.csv

This script does not calculate a final block width. It audits whether a
first-crossing range estimate is misleading because correlations later rise
above the threshold again. It compares raw predictor surfaces and the two
trend-residual elevation surfaces. The residuals remain diagnostic-only.

No feature table, labels, modelling dataset, split assignments or models are
modified or created.
"""
from __future__ import annotations

import argparse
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

REPORTS = ROOT / "reports/phase4"
RAW_CSV = REPORTS / "spatial_autocorrelation_lag_correlations.csv"
TREND_CSV = REPORTS / "elevation_trend_sensitivity_correlations.csv"
OUT_CSV = REPORTS / "spatial_correlation_rebound_audit.csv"
OUT_JSON = ROOT / "data/processed/ml/spatial_correlation_rebound_audit.json"
OUT_MD = REPORTS / "SPATIAL_CORRELATION_REBOUND_AUDIT.md"


def first_crossing(group: pd.DataFrame, threshold: float, persistence: int, min_pairs: int) -> int | None:
    """Return first lag starting a run of `persistence` low, valid correlations."""
    g = group.sort_values("lag_cells").reset_index(drop=True)
    for i in range(0, len(g) - persistence + 1):
        window = g.iloc[i:i + persistence]
        valid = (
            window["abs_pearson_r"].notna().all()
            and window["pair_count"].ge(min_pairs).all()
            and window["lag_cells"].diff().dropna().eq(1).all()
        )
        if valid and window["abs_pearson_r"].le(threshold).all():
            return int(window.iloc[0]["lag_cells"])
    return None


def audit_group(
    group: pd.DataFrame,
    group_type: str,
    feature_or_surface: str,
    direction: str,
    threshold: float,
    persistence: int,
    terminal_tail_lags: int,
    min_pairs: int,
) -> dict[str, Any]:
    g = group.sort_values("lag_cells").reset_index(drop=True).copy()
    g["abs_pearson_r"] = pd.to_numeric(g["abs_pearson_r"], errors="coerce")
    g["pair_count"] = pd.to_numeric(g["pair_count"], errors="coerce").fillna(0).astype(int)
    g["lag_cells"] = pd.to_numeric(g["lag_cells"], errors="coerce").astype(int)
    g["distance_m"] = pd.to_numeric(g["distance_m"], errors="coerce")

    first = first_crossing(g, threshold, persistence, min_pairs)
    later = g[g["lag_cells"] > first] if first is not None else g.iloc[0:0]
    later_above = later[later["abs_pearson_r"].gt(threshold) & later["pair_count"].ge(min_pairs)]
    valid_corr = g[g["abs_pearson_r"].notna() & g["pair_count"].ge(min_pairs)]

    tail = g.tail(terminal_tail_lags)
    tail_contiguous = (
        len(tail) == terminal_tail_lags
        and tail["lag_cells"].diff().dropna().eq(1).all()
    )
    tail_valid = (
        tail_contiguous
        and tail["abs_pearson_r"].notna().all()
        and tail["pair_count"].ge(min_pairs).all()
    )
    tail_below = bool(tail_valid and tail["abs_pearson_r"].le(threshold).all())
    tail_start_lag = int(tail.iloc[0]["lag_cells"]) if tail_below else None

    above_all = g[g["abs_pearson_r"] > threshold]
    last_above = int(above_all["lag_cells"].max()) if len(above_all) else None
    first_lag = int(g["lag_cells"].min()) if len(g) else None
    last_lag = int(g["lag_cells"].max()) if len(g) else None
    last_valid = valid_corr.iloc[-1] if len(valid_corr) else None
    max_after = float(later["abs_pearson_r"].max()) if len(later.dropna(subset=["abs_pearson_r"])) else None

    if first is None:
        status = "NO_INITIAL_THRESHOLD_CROSSING"
    elif len(later_above) and tail_below:
        status = "REBOUND_THEN_LOW_TERMINAL_TAIL"
    elif len(later_above):
        status = "REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY"
    elif tail_below:
        status = "NO_REBOUND_LOW_TERMINAL_TAIL"
    else:
        status = "INITIAL_CROSSING_BUT_TERMINAL_TAIL_NOT_RESOLVED"

    return {
        "group_type": group_type,
        "feature_or_surface": feature_or_surface,
        "direction": direction,
        "first_crossing_lag_cells": first,
        "first_crossing_distance_m": (
            float(g.loc[g["lag_cells"].eq(first), "distance_m"].iloc[0]) if first is not None else None
        ),
        "lags_above_threshold_after_first_crossing": int(len(later_above)),
        "maximum_abs_r_after_first_crossing": max_after,
        "last_lag_above_threshold": last_above,
        "terminal_tail_lags_required": terminal_tail_lags,
        "terminal_tail_valid": bool(tail_valid),
        "terminal_tail_all_below_threshold": tail_below,
        "terminal_tail_start_lag_cells": tail_start_lag,
        "terminal_tail_start_distance_m": (
            float(tail.iloc[0]["distance_m"]) if tail_below else None
        ),
        "terminal_tail_max_abs_r": (
            float(tail["abs_pearson_r"].max()) if tail_valid else None
        ),
        "last_lag_examined": last_lag,
        "last_valid_pair_count": int(last_valid["pair_count"]) if last_valid is not None else None,
        "last_valid_abs_r": float(last_valid["abs_pearson_r"]) if last_valid is not None else None,
        "maximum_abs_r_any_lag": (
            float(valid_corr["abs_pearson_r"].max()) if len(valid_corr) else None
        ),
        "status": status,
    }


def load_and_normalize(path: Path, group_col: str) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Required diagnostic CSV not found: {path.relative_to(ROOT)}")
    df = pd.read_csv(path, low_memory=False)
    required = {group_col, "direction", "lag_cells", "distance_m", "pair_count", "pearson_r"}
    missing = sorted(required - set(df.columns))
    if missing:
        raise ValueError(f"{path.name} is missing columns: {missing}")
    df["pearson_r"] = pd.to_numeric(df["pearson_r"], errors="coerce")
    df["abs_pearson_r"] = df["pearson_r"].abs()
    return df


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--threshold", type=float, default=0.10)
    parser.add_argument("--persistence-lags", type=int, default=3)
    parser.add_argument("--terminal-tail-lags", type=int, default=20,
                        help="Require this many final consecutive valid lags below threshold.")
    parser.add_argument("--min-pairs", type=int, default=100)
    args = parser.parse_args()
    if not 0 < args.threshold < 1:
        raise SystemExit("--threshold must be between 0 and 1")
    if args.persistence_lags < 1 or args.terminal_tail_lags < args.persistence_lags:
        raise SystemExit("terminal-tail-lags must be >= persistence-lags >= 1")
    if args.min_pairs < 3:
        raise SystemExit("--min-pairs must be at least 3")

    raw = load_and_normalize(RAW_CSV, "feature_name")
    trend = load_and_normalize(TREND_CSV, "surface")
    rows: list[dict[str, Any]] = []

    # Raw predictor diagnostics: include all features, including raw elevation.
    for (feature, direction), group in raw.groupby(["feature_name", "direction"], sort=True):
        rows.append(audit_group(
            group, "raw_predictor", str(feature), str(direction), args.threshold,
            args.persistence_lags, args.terminal_tail_lags, args.min_pairs,
        ))

    # Elevation trend diagnostics: raw surface plus the diagnostic-only residual surfaces.
    for (surface, direction), group in trend.groupby(["surface", "direction"], sort=True):
        rows.append(audit_group(
            group, "elevation_surface", str(surface), str(direction), args.threshold,
            args.persistence_lags, args.terminal_tail_lags, args.min_pairs,
        ))

    result = pd.DataFrame(rows).sort_values(["group_type", "feature_or_surface", "direction"])
    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(OUT_CSV, index=False)

    raw_max_lag = int(raw["lag_cells"].max()) if len(raw) else None
    trend_max_lag = int(trend["lag_cells"].max()) if len(trend) else None
    status_counts = result["status"].value_counts().to_dict()
    rebound_statuses = {
        "REBOUND_AND_UNRESOLVED_AT_SEARCH_BOUNDARY",
        "REBOUND_THEN_LOW_TERMINAL_TAIL",
    }
    rebound_by_status = int(result["status"].isin(rebound_statuses).sum())
    post_crossing_counts = pd.to_numeric(
        result["lags_above_threshold_after_first_crossing"], errors="coerce"
    ).fillna(0)
    rebound_by_exceedance = int(post_crossing_counts.gt(0).sum())
    low_terminal_tail_count = int(result["terminal_tail_all_below_threshold"].astype(bool).sum())

    # These two definitions must agree because a rebound status is assigned
    # only when at least one valid post-crossing lag exceeds the threshold.
    if rebound_by_status != rebound_by_exceedance:
        raise RuntimeError(
            "Rebound count inconsistency: "
            f"status-based={rebound_by_status}, "
            f"post-crossing-exceedance-based={rebound_by_exceedance}. "
            "Inspect audit_group() classification before publishing outputs."
        )
    if int(sum(status_counts.values())) != len(result):
        raise RuntimeError("Status counts do not sum to the number of audited groups.")

    report = {
        "project": "NigeriaFloodWatch",
        "phase": "Phase 4 — Baseline Modelling and Evaluation",
        "task": "Task 2 — Spatial correlation rebound audit",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "inputs": {
            "raw_predictor_lag_csv": str(RAW_CSV.relative_to(ROOT)),
            "elevation_trend_sensitivity_csv": str(TREND_CSV.relative_to(ROOT)),
            "raw_predictor_max_lag": raw_max_lag,
            "elevation_surface_max_lag": trend_max_lag,
        },
        "method": {
            "absolute_pearson_threshold": args.threshold,
            "first_crossing_persistence_lags": args.persistence_lags,
            "terminal_tail_lags": args.terminal_tail_lags,
            "minimum_valid_pairs_per_lag": args.min_pairs,
            "interpretation": (
                "The original first-crossing estimate is reported for comparison. "
                "A terminal tail is only considered below-threshold when the final "
                "configured number of consecutive lag rows are all valid and below "
                "threshold. This is a conservative diagnostic check, not a formal "
                "spatial covariance model or final block-width estimator."
            ),
        },
        "groups_audited": int(len(result)),
        "status_counts": {str(k): int(v) for k, v in status_counts.items()},
        "groups_with_late_rebounds": rebound_by_status,
        "groups_with_post_crossing_exceedances": rebound_by_exceedance,
        "groups_with_low_terminal_tail": low_terminal_tail_count,
        "groups_without_valid_low_terminal_tail": int(len(result) - low_terminal_tail_count),
        "groups_unresolved_at_search_boundary": int(len(result) - low_terminal_tail_count),
        "final_decision": "NO_BLOCK_WIDTH_APPROVED; inspect terminal-tail and rebound results, then consider a variogram or distance-binned residual analysis.",
        "limitations": [
            "Directional lag correlations use changing pairs and may be affected by the irregular AOI footprint and non-stationarity.",
            "A low terminal tail does not prove stationarity at all spatial scales.",
            "A high terminal tail may reflect broad trend, topographic structure or pair-composition effects rather than local dependence alone.",
            "Global polynomial detrending is a diagnostic sensitivity test, not a modelling transformation or proof of an appropriate trend model.",
            "Flood-label and model-residual spatial dependence cannot be assessed until valid labels and fitted models exist.",
            "This audit creates no block assignments, modelling data, labels or models.",
        ],
        "outputs": [str(OUT_CSV.relative_to(ROOT)), str(OUT_JSON.relative_to(ROOT)), str(OUT_MD.relative_to(ROOT))],
        "software": {"python": platform.python_version(), "pandas": pd.__version__, "numpy": np.__version__},
    }
    OUT_JSON.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    display_cols = [
        "group_type", "feature_or_surface", "direction", "first_crossing_lag_cells",
        "lags_above_threshold_after_first_crossing", "last_lag_above_threshold",
        "terminal_tail_all_below_threshold", "terminal_tail_start_lag_cells",
        "terminal_tail_max_abs_r", "last_valid_abs_r", "status",
    ]
    table_lines = [
        "| " + " | ".join(display_cols) + " |",
        "|" + "|".join(["---"] * len(display_cols)) + "|",
    ]
    for _, row in result[display_cols].iterrows():
        values = ["" if pd.isna(value) else str(value) for value in row.tolist()]
        table_lines.append("| " + " | ".join(value.replace("|", "\\|") for value in values) + " |")

    lines = [
        "# Spatial Correlation Rebound Audit", "",
        f"**Generated (UTC):** {report['generated_at_utc']}",
        "**Status:** DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL", "",
        "## Purpose", "",
        "Audit the first-crossing rule for late-lag correlation rebounds. A first run of three low correlations is not treated as a stable range if correlations subsequently rise above the threshold.", "",
        "## Configuration", "",
        f"- Absolute Pearson threshold: **{args.threshold}**",
        f"- First-crossing persistence: **{args.persistence_lags} lags**",
        f"- Required terminal below-threshold tail: **{args.terminal_tail_lags} consecutive lags**",
        f"- Minimum valid pairs: **{args.min_pairs:,}**",
        f"- Raw predictor maximum lag: **{raw_max_lag}**",
        f"- Elevation surface maximum lag: **{trend_max_lag}**", "",
        "## Results", "",
        f"- Groups audited: **{len(result)}**",
        f"- Groups with a late rebound (status-based): **{report['groups_with_late_rebounds']}**",
        f"- Groups with post-crossing exceedances: **{report['groups_with_post_crossing_exceedances']}**",
        f"- Groups with a valid low terminal tail: **{report['groups_with_low_terminal_tail']}**",
        f"- Groups without a valid low terminal tail: **{report['groups_without_valid_low_terminal_tail']}**", "",
        *table_lines, "",
        "## Interpretation", "",
        "A group with a first threshold crossing followed by a later above-threshold correlation is classified as a rebound. The final terminal-tail check requires the last configured number of consecutive lags to have valid pair counts and remain below threshold. This is more conservative than the original first-crossing estimate, but remains a diagnostic heuristic.", "",
        "Do not choose spatial block widths from these predictor-only correlations alone. Because the study AOI is irregular and pair composition changes with lag, inspect spatial maps and consider an empirical variogram or distance-binned pair analysis. Ultimately, flood-label and residual dependence require valid labels and fitted models.", "",
        "## Reproducibility", "",
        "```bash",
        "python scripts/phase4/04_audit_spatial_correlation_rebounds.py",
        "```", "",
    ]
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")

    print("\nPHASE 4 TASK 2 — SPATIAL CORRELATION REBOUND AUDIT")
    print("Status: DIAGNOSTIC_ONLY_NO_BLOCK_WIDTH_APPROVAL")
    print("Groups audited:", len(result))
    print("Groups with late rebounds (status-based):", report["groups_with_late_rebounds"])
    print("Groups with post-crossing exceedances:", report["groups_with_post_crossing_exceedances"])
    print("Groups with valid low terminal tails:", report["groups_with_low_terminal_tail"])
    print("Groups without valid low terminal tails:", report["groups_without_valid_low_terminal_tail"])
    print("\nKey results:")
    print(result[display_cols].to_string(index=False))
    print("\nOutputs:")
    for output in (OUT_CSV, OUT_JSON, OUT_MD):
        print("-", output.relative_to(ROOT))
    print("\nNo modelling inputs, labels, split assignments or models were modified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")
