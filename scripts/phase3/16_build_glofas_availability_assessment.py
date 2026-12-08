from __future__ import annotations

import csv
import json
import re
from datetime import date
from pathlib import Path


# Save this complete file as:
# scripts/phase3/16_build_glofas_availability_assessment.py
#
# Run from the nigeria-flood-watch repository root:
# python scripts/phase3/16_build_glofas_availability_assessment.py


def find_repository_root(script_path: Path) -> Path:
    """Find the repository root from scripts/phase3/."""
    for candidate in (
        script_path.resolve().parent,
        *script_path.resolve().parents
    ):
        if all(
            (candidate / folder).is_dir()
            for folder in ("data", "docs", "scripts")
        ):
            return candidate

    raise RuntimeError(
        "Repository root not found. Expected a directory "
        "containing data/, docs/ and scripts/."
    )


ROOT = find_repository_root(Path(__file__))

QUALITY_REPORT_PATH = (
    ROOT / "data/processed/glofas/"
    "glofas_2015_2020_quality_report.json"
)

PROVENANCE_NOTE_PATH = (
    ROOT / "data/processed/glofas/"
    "glofas_provenance_reconciliation.md"
)

GRIB_AUDIT_PATH = (
    ROOT / "data/processed/flood_evidence/"
    "product_version_grib_metadata.csv"
)

PROCESSING_LOG_PATH = (
    ROOT / "data/processed/glofas/"
    "glofas_processing_log.md"
)

OUTPUT_PATH = (
    ROOT / "data/processed/ml/"
    "glofas_availability_assessment.csv"
)


FIELDNAMES = [
    "assessment_date",
    "product_class",
    "dataset_short_name",
    "hydrological_variable",
    "product_role",
    "official_global_temporal_coverage",
    "local_lokoja_temporal_coverage",
    "local_repository_status",
    "temporal_resolution",
    "spatial_resolution",
    "ensemble_members",
    "initialisation_or_reference_schedule_utc",
    "forecast_lead_time",
    "update_frequency",
    "version_and_provenance_status",
    "as_of_availability_rule",
    "strict_september_2018_issue_time_eligibility",
    "72h_target_use_rule",
    "access_and_evidence_limitations",
    "local_evidence_files",
    "official_source_urls",
]


HISTORICAL_URLS = (
    "https://ewds.climate.copernicus.eu/"
    "datasets/cems-glofas-historical?tab=overview; "
    "https://confluence.ecmwf.int/spaces/CEMS/"
    "pages/242067364/Model+Output"
)

FORECAST_URLS = (
    "https://ewds.climate.copernicus.eu/"
    "datasets/cems-glofas-forecast?tab=overview; "
    "https://confluence.ecmwf.int/spaces/CEMS/"
    "pages/242067364/Model+Output"
)

REFORECAST_URLS = (
    "https://ewds.climate.copernicus.eu/"
    "datasets/cems-glofas-reforecast?tab=overview; "
    "https://confluence.ecmwf.int/spaces/CEMS/"
    "pages/242067364/Model+Output"
)


def require_evidence_files() -> None:
    """Check that the preceding GloFAS work exists."""

    required = [
        QUALITY_REPORT_PATH,
        PROVENANCE_NOTE_PATH,
        GRIB_AUDIT_PATH,
        PROCESSING_LOG_PATH,
    ]

    missing = [
        str(path.relative_to(ROOT))
        for path in required
        if not path.is_file()
    ]

    if missing:
        raise FileNotFoundError(
            "Required GloFAS evidence is missing; "
            "no output was written:\n"
            + "\n".join(f"- {item}" for item in missing)
        )


def load_local_evidence() -> tuple[dict, str, str]:
    """
    Read and validate the completed historical
    QA and provenance evidence.
    """

    report = json.loads(
        QUALITY_REPORT_PATH.read_text(
            encoding="utf-8"
        )
    )

    provenance_note = PROVENANCE_NOTE_PATH.read_text(
        encoding="utf-8"
    )

    processing_log = PROCESSING_LOG_PATH.read_text(
        encoding="utf-8"
    )

    if report.get("status") != "PASS":
        raise RuntimeError(
            "The existing GloFAS historical quality "
            "report is not PASS. Resolve that QA status "
            "before building the availability register."
        )

    request = report.get(
        "retrieval_request_configuration", {}
    )

    if request.get("system_version_requested") != "version_4_0":
        raise RuntimeError(
            "The historical quality report does not "
            "document the expected system_version_requested="
            "version_4_0 configuration."
        )

    grib_interpretation = report.get(
        "grib_version_interpretation", {}
    )

    if (
        grib_interpretation.get(
            "explicit_glofas_release_label_found_in_audited_keys"
        ) is not False
    ):
        raise RuntimeError(
            "The historical quality report does not contain "
            "the expected GRIB release-identification result."
        )

    if (
        not report.get("period")
        or not isinstance(report.get("total_records"), int)
    ):
        raise RuntimeError(
            "The historical quality report is missing "
            "its period or total_records field."
        )

    if "request-side provenance" not in provenance_note.lower():
        raise RuntimeError(
            "The provenance note does not clearly distinguish "
            "request-side version metadata from GRIB evidence."
        )

    if "forecast-vintage availability" not in processing_log.lower():
        raise RuntimeError(
            "The GloFAS processing log does not contain "
            "the expected forecast-vintage limitation."
        )

    return report, provenance_note, processing_log


def find_local_forecast_candidates() -> list[str]:
    """
    Find forecast-named assets in the GloFAS
    raw and processed data folders.
    """

    candidates = []

    search_roots = [
        ROOT / "data/raw/glofas",
        ROOT / "data/processed/glofas",
    ]

    for search_root in search_roots:

        if not search_root.exists():
            continue

        for path in search_root.rglob("*"):

            if (
                path.is_file()
                and re.search(
                    r"forecast|reforecast",
                    path.name,
                    flags=re.IGNORECASE
                )
            ):
                candidates.append(
                    path.relative_to(ROOT).as_posix()
                )

    return sorted(set(candidates))


def build_rows(
    report: dict,
    forecast_candidates: list[str]
) -> list[dict[str, str]]:

    today = date.today().isoformat()

    local_period = str(report["period"])
    local_records = str(report["total_records"])

    candidate_cells = report.get("candidate_cells", [])

    cell_text = ", ".join(
        str(value) for value in candidate_cells
    )

    request = report["retrieval_request_configuration"]

    requested_version = request["system_version_requested"]

    if forecast_candidates:

        forecast_local_status = (
            "Forecast-named local files detected but not "
            "validated by this assessment: "
            + " | ".join(forecast_candidates)
        )

        reforecast_local_status = forecast_local_status

    else:

        forecast_local_status = (
            "No forecast-named files identified under "
            "data/raw/glofas/ or data/processed/glofas/ "
            "at assessment run; no operational forecast "
            "archive is validated in the current project evidence."
        )

        reforecast_local_status = (
            "No reforecast-named files identified under "
            "data/raw/glofas/ or data/processed/glofas/ "
            "at assessment run; no medium-range reforecast "
            "archive is validated in the current project evidence."
        )

    # --------------------------------------------------------
    # ROW 1: HISTORICAL DISCHARGE
    # --------------------------------------------------------

    historical_row = {

        "assessment_date": today,

        "product_class": "HISTORICAL_DISCHARGE_REANALYSIS",

        "dataset_short_name": "cems-glofas-historical",

        "hydrological_variable": (
            "River discharge in the last 24 hours "
            "(avg_dis; m3/s)"
        ),

        "product_role": (
            "Daily modelled historical discharge generated "
            "by LISFLOOD using ERA5 reanalysis forcing; "
            "suitable for historical hydrological context "
            "and climatology, subject to release and "
            "availability controls."
        ),

        "official_global_temporal_coverage": (
            "From 1979-01-01 to near real time, "
            "version-dependent. The intermediate product "
            "is near-real-time and updated daily; the "
            "consolidated product is updated monthly and "
            "is approximately two months behind."
        ),

        "local_lokoja_temporal_coverage": (
            f"{local_period}; {local_records} daily records; "
            f"seven candidate cells ({cell_text}); "
            "local request used a 7x6 grid at approximately "
            "0.05 degrees."
        ),

        "local_repository_status": (
            "PRESENT; historical quality report status PASS. "
            "The request configuration records "
            f"system_version={requested_version}, LISFLOOD, "
            "consolidated, time_mean and average river "
            "discharge in the last 24 hours."
        ),

        "temporal_resolution": (
            "Daily; daily discharge represents the last 24 hours."
        ),

        "spatial_resolution": (
            "0.05 degrees for GloFAS v4.0/v5.0 catalogue "
            "products; local subset is 7x6 grid points."
        ),

        "ensemble_members": (
            "Not applicable; historical deterministic "
            "reanalysis field."
        ),

        "initialisation_or_reference_schedule_utc": (
            "Not applicable; historical valid dates, "
            "not forecast initialisation cycles."
        ),

        "forecast_lead_time": (
            "Not applicable; this is not a forecast product."
        ),

        "update_frequency": (
            "Intermediate: daily. Consolidated: monthly; "
            "approximately two-month latency."
        ),

        "version_and_provenance_status": (
            "Local retrieval request specifies "
            "system_version=version_4_0. The independent "
            "GRIB audit does not contain an explicit "
            "GloFAS release label; expver=0001 and "
            "experimentVersionNumber=0001 are not "
            "GloFAS release identifiers."
        ),

        "as_of_availability_rule": (
            "For a prediction issued at time T, use only "
            "a product vintage whose actual publication/"
            "ingestion time is at or before T. For "
            "consolidated data, apply the approximately "
            "two-month delay and confirm the actual release "
            "time; do not assume a daily valid date was "
            "available on that date. The local archive was "
            "retrieved retrospectively and has no per-file "
            "as-issued receipt, so its availability at a "
            "historical issue time is not demonstrated."
        ),

        "strict_september_2018_issue_time_eligibility": (
            "NOT ESTABLISHED for the local archive as an "
            "as-issued predictor. The local archive is a "
            "later-retained consolidated series with no "
            "per-file 2018 publication/ingestion evidence. "
            "At a September 2018 issue time, only values "
            "already published by that cutoff (consolidated "
            "data approximately two months old) could "
            "qualify; validate each vintage before use."
        ),

        "72h_target_use_rule": (
            "Not a forward 72-hour forecast. It may provide "
            "lagged historical context only when its "
            "publication time is no later than the "
            "issue-time cutoff; it must not be treated "
            "as discharge predicted for T+72h."
        ),

        "access_and_evidence_limitations": (
            "The historical catalogue currently lists "
            "v4.0 and v5.0; the local archive's request-side "
            "v4.0 setting is not independently confirmed "
            "by its GRIB headers. No per-file CDS receipts/"
            "original download URLs are retained."
        ),

        "local_evidence_files": (
            "data/processed/glofas/"
            "glofas_2015_2020_quality_report.json; "
            "data/processed/glofas/"
            "glofas_2015_2020_candidate_timeseries.csv; "
            "data/processed/glofas/"
            "glofas_provenance_reconciliation.md; "
            "data/processed/flood_evidence/"
            "product_version_grib_metadata.csv"
        ),

        "official_source_urls": HISTORICAL_URLS,
    }

    # --------------------------------------------------------
    # ROW 2: OPERATIONAL FORECASTS
    # --------------------------------------------------------

    forecast_row = {

        "assessment_date": today,

        "product_class": "OPERATIONAL_FORECAST",

        "dataset_short_name": "cems-glofas-forecast",

        "hydrological_variable": (
            "Ensemble river discharge in the last 24 hours "
            "(m3/s)"
        ),

        "product_role": (
            "Operational ensemble prediction of future "
            "river discharge, forced by ECMWF medium-range "
            "ensemble forecasts combined with extended-range "
            "forecasts."
        ),

        "official_global_temporal_coverage": (
            "River-discharge forecast archive: "
            "2019-11-05 to near real time."
        ),

        "local_lokoja_temporal_coverage": (
            "No locally validated Lokoja operational "
            "forecast period is recorded in the current "
            "project evidence."
        ),

        "local_repository_status": forecast_local_status,

        "temporal_resolution": "Daily output.",

        "spatial_resolution": (
            "0.05 degrees for the current GloFAS v4.0 "
            "forecast catalogue product."
        ),

        "ensemble_members": "51 members.",

        "initialisation_or_reference_schedule_utc": (
            "The current EWDS overview describes daily "
            "updates but does not state the exact "
            "initialisation cycle time. Read and retain "
            "the forecast reference/initialisation time "
            "from each retrieved file; do not infer it "
            "from the valid date."
        ),

        "forecast_lead_time": (
            "Medium range, combining ECMWF ensemble and "
            "extended-range forecasts up to 30 days."
        ),

        "update_frequency": (
            "Updated daily according to the current EWDS "
            "catalogue (page update: 2026-12-07)."
        ),

        "version_and_provenance_status": (
            "Current EWDS forecast catalogue lists "
            "GloFAS v4.0 (released 2023-07-26). This is "
            "separate from the local historical archive's "
            "request-side provenance."
        ),

        "as_of_availability_rule": (
            "A forecast value is eligible only when the "
            "specific run had actually been published/"
            "accessible and ingested by the feature cutoff "
            "time T. Preserve the forecast reference/"
            "initialisation time, source publication or "
            "retrieval time, valid time, lead time/step "
            "and ensemble member. Require reference time "
            "<= T and actual available_at <= T; valid time "
            "alone is insufficient."
        ),

        "strict_september_2018_issue_time_eligibility": (
            "NO. The operational river-discharge forecast "
            "archive begins on 2019-11-05, after the "
            "September 2018 event/issue time."
        ),

        "72h_target_use_rule": (
            "For a 72-hour target, select a run available "
            "by issue time T and match its forecast valid "
            "time to T+72 hours (or a documented daily "
            "interval that contains that target). The "
            "product is daily, so do not claim exact "
            "sub-daily timing without a verified matching "
            "timestamp/aggregation convention. Never "
            "substitute a later run."
        ),

        "access_and_evidence_limitations": (
            "Official catalogue availability does not "
            "prove a local Lokoja extraction exists. "
            "No local forecast sample, as-issued timestamp "
            "or request receipt is currently validated "
            "in the project evidence."
        ),

        "local_evidence_files": (
            "data/processed/glofas/glofas_processing_log.md; "
            "data/processed/glofas/"
            "glofas_provenance_reconciliation.md; "
            "repository inventory under data/raw/glofas/ "
            "and data/processed/glofas/"
        ),

        "official_source_urls": FORECAST_URLS,
    }

    # --------------------------------------------------------
    # ROW 3: MEDIUM-RANGE REFORECASTS
    # --------------------------------------------------------

    reforecast_row = {

        "assessment_date": today,

        "product_class": "MEDIUM_RANGE_REFORECAST",

        "dataset_short_name": "cems-glofas-reforecast",

        "hydrological_variable": (
            "Ensemble river discharge in the last 24 hours "
            "(m3/s)"
        ),

        "product_role": (
            "Retrospective ensemble forecast runs used "
            "for forecast-skill assessment, research and "
            "post-processing; they are not observations "
            "and are not the operational forecast vintage "
            "available at the original historical date."
        ),

        "official_global_temporal_coverage": (
            "The current EWDS page says reforecasts are "
            "generated for each operational Monday/Thursday "
            "reference date for the past 20 years "
            "(2003-2022 inclusive); the first available "
            "reforecast reference date is 2023-03-27. "
            "These are distinct axes: retrospective dates "
            "represented versus the later reforecast "
            "reference date."
        ),

        "local_lokoja_temporal_coverage": (
            "No locally validated Lokoja medium-range "
            "reforecast period is recorded in the current "
            "project evidence."
        ),

        "local_repository_status": reforecast_local_status,

        "temporal_resolution": "24-hour steps.",

        "spatial_resolution": (
            "0.05 degrees for GloFAS v4.0; global "
            "river-discharge grid."
        ),

        "ensemble_members": "11 members.",

        "initialisation_or_reference_schedule_utc": (
            "Reforecasts are initialised at 00 UTC twice "
            "weekly, on Monday and Thursday. The EWDS "
            "overview states that operational reforecasts "
            "are generated near real time for these "
            "reference dates; first available reference "
            "date: 2023-03-27."
        ),

        "forecast_lead_time": (
            "Up to 46 days, at 24-hour steps."
        ),

        "update_frequency": (
            "Weekly for the operational reforecast version; "
            "catalogue notes publication with major "
            "GloFAS upgrades."
        ),

        "version_and_provenance_status": (
            "Current EWDS reforecast catalogue lists "
            "GloFAS v4.0 (released 2023-07-26). This does "
            "not establish a local archive or an as-issued "
            "historical vintage."
        ),

        "as_of_availability_rule": (
            "A reforecast for a past reference date is "
            "available only after that reforecast has "
            "been generated and published. Record the "
            "actual archive publication/download time "
            "separately from the historical reference date. "
            "A reforecast generated later must not be "
            "labelled as information available at the "
            "original historical issue time."
        ),

        "strict_september_2018_issue_time_eligibility": (
            "NO as an as-issued September 2018 predictor. "
            "The current operational reforecast archive's "
            "first available reference date is 2023-03-27; "
            "its retrospective coverage of 2003-2022 does "
            "not mean those forecast runs were available "
            "in 2018. They may be used only in a clearly "
            "labelled retrospective hindcast/skill-analysis "
            "design."
        ),

        "72h_target_use_rule": (
            "A reforecast run can provide a retrospective "
            "72-hour lead discharge estimate only after "
            "matching its reference time and the T+72h "
            "valid time. Treat it as a later hindcast/"
            "skill-analysis product, not a predictor "
            "available to an operational system at the "
            "original historical issue time."
        ),

        "access_and_evidence_limitations": (
            "The EWDS reforecast catalogue search result "
            "displays a temporary medium-range reforecast "
            "access-freeze notice dated 2024-11-11 and "
            "advises contacting ECMWF Support. Confirm "
            "current access before planning acquisition; "
            "catalogue metadata alone does not prove "
            "that a download can currently be made."
        ),

        "local_evidence_files": (
            "data/processed/glofas/glofas_processing_log.md; "
            "data/processed/glofas/"
            "glofas_provenance_reconciliation.md; "
            "repository inventory under data/raw/glofas/ "
            "and data/processed/glofas/"
        ),

        "official_source_urls": REFORECAST_URLS,
    }

    return [
        historical_row,
        forecast_row,
        reforecast_row,
    ]


def main() -> None:

    print(f"Repository root: {ROOT}")

    require_evidence_files()

    report, _provenance_note, _processing_log = (
        load_local_evidence()
    )

    forecast_candidates = find_local_forecast_candidates()

    rows = build_rows(
        report,
        forecast_candidates
    )

    OUTPUT_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with OUTPUT_PATH.open(
        "w",
        encoding="utf-8",
        newline=""
    ) as handle:

        writer = csv.DictWriter(
            handle,
            fieldnames=FIELDNAMES,
            extrasaction="raise",
            lineterminator="\n",
        )

        writer.writeheader()
        writer.writerows(rows)

    # Read back the generated file to verify it.

    with OUTPUT_PATH.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as handle:

        check_rows = list(
            csv.DictReader(handle)
        )

    if len(check_rows) != 3:
        raise RuntimeError(
            f"Expected exactly 3 GloFAS availability rows, "
            f"found {len(check_rows)}."
        )

    expected_classes = {
        "HISTORICAL_DISCHARGE_REANALYSIS",
        "OPERATIONAL_FORECAST",
        "MEDIUM_RANGE_REFORECAST",
    }

    actual_classes = {
        row["product_class"]
        for row in check_rows
    }

    if actual_classes != expected_classes:
        raise RuntimeError(
            "Output product classes do not match "
            "the three required GloFAS categories."
        )

    print("\nGloFAS availability assessment created and checked.")

    print(
        "Output:",
        OUTPUT_PATH.relative_to(ROOT).as_posix()
    )

    print("Rows:", len(check_rows))

    print(
        "Classes: historical discharge, operational forecast, "
        "medium-range reforecast"
    )

    print(
        "Forecast/reforecast files were not downloaded or modified."
    )


if __name__ == "__main__":
    main()