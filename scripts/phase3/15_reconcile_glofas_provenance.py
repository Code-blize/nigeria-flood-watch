from __future__ import annotations

import csv
import io
import json
from pathlib import Path


# Save this complete file as:
# scripts/phase3/15_reconcile_glofas_provenance.py
# Run it from the nigeria-flood-watch repository root.


def find_repository_root(script_path: Path) -> Path:
    """Find the repository root from the script's location."""
    resolved = script_path.resolve()

    for candidate in (resolved.parent, *resolved.parents):
        if all(
            (candidate / folder).is_dir()
            for folder in ("data", "docs", "scripts")
        ):
            return candidate

    raise RuntimeError(
        "Could not find the repository root. "
        "The root must contain data/, docs/ and scripts/."
    )


ROOT = find_repository_root(Path(__file__))
STAGED_WRITES: dict[str, str] = {}

REQUEST_DETAILS = (
    "EWDS request configuration: dataset=cems-glofas-historical; "
    "system_version=version_4_0; hydrological_model=lisflood; "
    "product_type=consolidated; timespan=time_mean; "
    "variable=average_river_discharge_in_the_last_24_hours."
)

GRIB_DETAILS = (
    "The independent GRIB audit records edition=2, centre=ecmf, subCentre=0, "
    "class=gf, stream=rfsd, type=sfo, expver=0001, dataType=sfo, "
    "generatingProcessIdentifier=41, productDefinitionTemplateNumber=72, "
    "localDefinitionNumber=44, experimentVersionNumber=0001, "
    "shortName=avg_dis, and units=m**3 s**-1. The audited GRIB keys do not "
    "contain an explicit GloFAS release label such as v4.0. expver=0001 and "
    "experimentVersionNumber=0001 must not be interpreted as the GloFAS release."
)

MULTIYEAR_CAVEAT = (
    "The 2015-2020 acquisition script reuses an existing valid ZIP without "
    "submitting a new CDS request. Its request block documents the settings "
    "used for a fresh retrieval, but is not a per-file retrieval receipt for "
    "ZIPs already present. No per-file CDS request receipt is retained."
)

IDENTITY_STATUS = (
    "Product family verified; v4.0 retrieval configuration documented; "
    "GRIB release not independently identified"
)

VERSION_VALUE = (
    "Requested system_version=version_4_0 (retrieval configuration; "
    "not independently confirmed by a GloFAS release field in the GRIB)"
)

IDENTITY_NOTES = f"{REQUEST_DETAILS} {GRIB_DETAILS} {MULTIYEAR_CAVEAT}"


def require_files(relative_paths: list[str]) -> None:
    missing = [
        path for path in relative_paths
        if not (ROOT / path).is_file()
    ]

    if missing:
        raise FileNotFoundError(
            "Required files are missing; no files have been changed:\n"
            + "\n".join(f"- {path}" for path in missing)
        )


def stage_text_updates(
    relative_path: str,
    replacements: list[tuple[str, str]],
) -> None:
    """Validate exact text replacements and stage the file in memory."""

    if relative_path in STAGED_WRITES:
        content = STAGED_WRITES[relative_path]
    else:
        content = (
            ROOT / relative_path
        ).read_text(encoding="utf-8")

    for old, new in replacements:
        count = content.count(old)

        if count == 1:
            content = content.replace(old, new, 1)

        elif count == 0 and new in content:
            # Makes the script safe to rerun after a successful run.
            continue

        else:
            raise RuntimeError(
                f"Expected one exact text block in {relative_path}; "
                f"found {count}. The repository file differs from the "
                "expected version. No files have been written."
            )

    STAGED_WRITES[relative_path] = content
    print(f"CHECKED  {relative_path}")


def stage_csv_updates(
    relative_path: str,
    key_column: str,
    row_updates: dict[str, dict[str, str]],
) -> None:
    """Update selected CSV rows and stage the complete CSV in memory."""

    path = ROOT / relative_path

    with path.open(
        "r",
        encoding="utf-8-sig",
        newline=""
    ) as handle:
        reader = csv.DictReader(handle)

        if not reader.fieldnames:
            raise RuntimeError(
                f"CSV has no header: {relative_path}"
            )

        fieldnames = list(reader.fieldnames)
        rows = list(reader)

    if key_column not in fieldnames:
        raise RuntimeError(
            f"Column {key_column!r} missing from {relative_path}"
        )

    found: set[str] = set()

    for row in rows:
        key = row.get(key_column, "")

        if key in row_updates:
            for column, value in row_updates[key].items():
                if column not in fieldnames:
                    raise RuntimeError(
                        f"Column {column!r} missing from {relative_path}"
                    )

                row[column] = value

            found.add(key)

    missing_rows = sorted(set(row_updates) - found)

    if missing_rows:
        raise RuntimeError(
            f"Expected row(s) {missing_rows} not found "
            f"in {relative_path}"
        )

    buffer = io.StringIO(newline="")

    writer = csv.DictWriter(
        buffer,
        fieldnames=fieldnames,
        extrasaction="raise",
        lineterminator="\n",
    )

    writer.writeheader()
    writer.writerows(rows)

    STAGED_WRITES[relative_path] = buffer.getvalue()

    print(
        f"CHECKED  {relative_path} "
        f"({len(found)} selected rows)"
    )


def stage_quality_report() -> None:
    relative_path = (
        "data/processed/glofas/"
        "glofas_2015_2020_quality_report.json"
    )

    report = json.loads(
        (ROOT / relative_path).read_text(encoding="utf-8")
    )

    report["dataset"] = "GloFAS historical"

    report["retrieval_request_configuration"] = {
        "dataset_short_name": "cems-glofas-historical",
        "system_version_requested": "version_4_0",
        "hydrological_model": "lisflood",
        "product_type": "consolidated",
        "timespan": "time_mean",
        "variable": "average_river_discharge_in_the_last_24_hours",
        "data_format": "grib",
        "download_format": "zip",
        "evidence_file": "scripts/acquire_glofas_2015_2020.py",
    }

    report["grib_version_interpretation"] = {
        "independent_audit_file": (
            "data/processed/flood_evidence/"
            "product_version_grib_metadata.csv"
        ),
        "observed_grib_fields": {
            "edition": 2,
            "centre": "ecmf",
            "subCentre": 0,
            "class": "gf",
            "stream": "rfsd",
            "type": "sfo",
            "expver": "0001",
            "dataType": "sfo",
            "generatingProcessIdentifier": 41,
            "productDefinitionTemplateNumber": 72,
            "localDefinitionNumber": 44,
            "experimentVersionNumber": "0001",
            "productionStatusOfProcessedData": 0,
            "typeOfProcessedData": "an",
            "shortName": "avg_dis",
            "name": "Time-mean discharge from rivers or streams",
            "units": "m**3 s**-1",
        },
        "explicit_glofas_release_label_found_in_audited_keys": False,
        "interpretation": (
            "The audited GRIB fields do not independently identify the "
            "GloFAS system release. expver=0001 and "
            "experimentVersionNumber=0001 are GRIB experiment-version "
            "metadata, not the GloFAS release version."
        ),
    }

    report["retrieval_provenance_qualification"] = MULTIYEAR_CAVEAT

    STAGED_WRITES[relative_path] = (
        json.dumps(report, indent=4) + "\n"
    )

    print(f"CHECKED  {relative_path}")


def stage_reconciliation_note() -> None:
    relative_path = (
        "data/processed/glofas/"
        "glofas_provenance_reconciliation.md"
    )

    content = """# GloFAS Retrieval and GRIB Provenance Reconciliation

**Study area:** Lokoja, Kogi State, Nigeria  
**Scope:** Local 2015-2020 historical archives and September 2018 subset  
**Status:** Request-side v4.0 configuration documented; GRIB release not independently identified

## 1. Retrieval-request metadata

The repository acquisition scripts target the EWDS dataset `cems-glofas-historical` with this configuration:

- `system_version`: `version_4_0`
- `hydrological_model`: `lisflood`
- `product_type`: `consolidated`
- `timespan`: `time_mean`
- `variable`: `average_river_discharge_in_the_last_24_hours`
- Output format: GRIB in ZIP archives

This identifies the system version selected in the request configuration. It does not, by itself, prove how every existing local ZIP was originally retrieved.

**Per-file limitation:** `scripts/acquire_glofas_2015_2020.py` reuses an existing valid annual ZIP without making a new request. No per-file CDS retrieval receipts are retained in the repository.

## 2. Independently observed GRIB metadata

The audit output is `data/processed/flood_evidence/product_version_grib_metadata.csv`. The audited files record:

| GRIB key | Recorded value |
|---|---|
| `edition` | `2` |
| `centre` | `ecmf` |
| `subCentre` | `0` |
| `class` | `gf` |
| `stream` | `rfsd` |
| `type` | `sfo` |
| `expver` | `0001` |
| `dataType` | `sfo` |
| `generatingProcessIdentifier` | `41` |
| `productDefinitionTemplateNumber` | `72` |
| `localDefinitionNumber` | `44` |
| `experimentVersionNumber` | `0001` |
| `productionStatusOfProcessedData` | `0` |
| `typeOfProcessedData` | `an` |
| `shortName` | `avg_dis` |
| `name` | `Time-mean discharge from rivers or streams` |
| `units` | `m**3 s**-1` |

The audited fields do **not** contain an explicit GloFAS release label such as `v4.0`. `expver=0001` and `experimentVersionNumber=0001` are not evidence that independently confirms the GloFAS system release.

## 3. Approved provenance wording

> The repository's EWDS acquisition configuration specifies GloFAS system version `version_4_0` for the historical LISFLOOD consolidated daily average-discharge product. The GRIB audit independently records GRIB2 metadata including `class=gf`, `stream=rfsd`, `type=sfo`, `expver=0001`, `experimentVersionNumber=0001`, `shortName=avg_dis` and units of m³/s, but does not expose an explicit GloFAS release identifier. The v4.0 designation is therefore request-side provenance, not a release version independently confirmed from the GRIB headers. Because existing valid ZIPs may be reused without a new request, per-file retrieval receipts would be needed to prove the request configuration for each archived file.

Do not state that the GRIB headers independently confirm GloFAS v4.0. Do not interpret either `0001` field as the GloFAS system release.

## 4. Archive facts kept separate from version provenance

- Six annual archives cover 2015-01-01 to 2020-12-31 and pass the existing 2,192-record date-continuity checks.
- The September 2018 subset contains 30 records with validity dates 2018-09-02 to 2018-10-01; it is not a 1-30 September calendar subset.
- The September records match their corresponding records in the annual 2018 archive.
- The local candidate grid has 42 points; seven candidate cells are used in the existing spatial/time-series analysis.

These temporal and spatial checks do not establish the GloFAS release version or historical operational-forecast availability.

## 5. Repository evidence

- Request configuration: `scripts/acquire_glofas_2015_2020.py`, `scripts/acquire_glofas_september_2018.py` and `scripts/acquire_glofas_historical.py`.
- Independent GRIB audit: `scripts/audit_product_version_metadata.py`.
- Audit output: `data/processed/flood_evidence/product_version_grib_metadata.csv`.
- Historical-series QA: `data/processed/glofas/glofas_2015_2020_quality_report.json`.
"""

    existing_path = ROOT / relative_path

    if existing_path.exists():
        existing = existing_path.read_text(encoding="utf-8")

        if existing != content:
            raise RuntimeError(
                f"{relative_path} already exists with different content. "
                "Review it manually; no files have been written."
            )

    STAGED_WRITES[relative_path] = content

    print(
        f"CHECKED  {relative_path} "
        "(new file or already current)"
    )


def prepare_all_updates() -> None:
    required = [
        "scripts/acquire_glofas_2015_2020.py",
        "scripts/build_source_identity_verification.py",
        "scripts/build_source_metadata_register.py",
        "scripts/build_product_specification_comparison.py",
        "scripts/build_event_association_register.py",
        "data/processed/flood_evidence/source_metadata_register.csv",
        "data/processed/flood_evidence/source_identity_verification.csv",
        "data/processed/flood_evidence/product_specification_comparison.csv",
        "data/processed/flood_evidence/source_event_association.csv",
        "data/processed/flood_evidence/flood_evidence_inventory.csv",
        "data/processed/flood_evidence/missing_evidence_register.csv",
        "data/processed/flood_evidence/product_version_grib_metadata.csv",
        "data/processed/glofas/glofas_2015_2020_quality_report.json",
        "data/processed/glofas/glofas_processing_log.md",
        "data/processed/flood_evidence/flood_evidence_processing_log.md",
        "docs/DATA_INVENTORY.md",
        "docs/PHASE_3_FEATURE_ENGINEERING_ML_DATASET_ROADMAP.md",
    ]

    require_files(required)

    # 1. Keep the future quality-report generator explicit
    # about request metadata.

    stage_text_updates(
        "scripts/acquire_glofas_2015_2020.py",
        [
            (
                'report = {\n'
                '    "dataset": "GloFAS historical v4.0",\n'
                '    "variable": "avg_dis",',

                'report = {\n'
                '    "dataset": "GloFAS historical",\n'
                '    "retrieval_request_configuration": {\n'
                '        "dataset_short_name": "cems-glofas-historical",\n'
                '        "system_version_requested": "version_4_0",\n'
                '        "hydrological_model": "lisflood",\n'
                '        "product_type": "consolidated",\n'
                '        "timespan": "time_mean",\n'
                '        "variable": "average_river_discharge_in_the_last_24_hours"\n'
                '    },\n'
                '    "grib_release_note": "The independent GRIB audit does not expose an explicit GloFAS release label.",\n'
                '    "variable": "avg_dis",',
            )
        ],
    )

    # 2. Keep source identity builder wording aligned with the evidence.

    stage_text_updates(
        "scripts/build_source_identity_verification.py",
        [
            (
                '"Product family verified; exact version unresolved"',
                f'"{IDENTITY_STATUS}"',
            ),
            (
                '"LISFLOOD and ERA5-forced historical hydrological product; local archive version and product type still require confirmation"',
                f'"{IDENTITY_NOTES}"',
            ),
            (
                '"Product family verified; archive identity unresolved"',
                f'"{IDENTITY_STATUS}"',
            ),
            (
                '"Exact version, product type and archive temporal coverage still require inspection"',
                '"The September request script specifies system_version=version_4_0, LISFLOOD, consolidated and time_mean. The 30 records match the annual 2018 archive and have validity dates 2018-09-02 to 2018-10-01. The audited GRIB fields do not expose an explicit GloFAS release label."',
            ),
        ],
    )

    # 3. Keep source metadata builder version values qualified.

    stage_text_updates(
        "scripts/build_source_metadata_register.py",
        [
            (
                '"product": "GloFAS river discharge GRIB archives",\n'
                '        "version": "Unknown",',

                '"product": "GloFAS historical river discharge GRIB archives",\n'
                f'        "version": "{VERSION_VALUE}",',
            ),
            (
                '"notes": "avg_dis; m3/s; 0-24 hour mean; 42 grid points; no missing calendar days in annual archive checks"',

                '"notes": "avg_dis; m3/s; 0-24 hour mean; 42 grid points; no missing calendar days in annual archive checks. Request configuration specifies v4.0; audited GRIB fields do not independently identify the GloFAS release. Existing ZIPs may be reused without a new request."',
            ),
            (
                '"product": "GloFAS GRIB September 2018 archive",\n'
                '        "version": "Unknown",',

                '"product": "GloFAS historical consolidated river discharge GRIB archive",\n'
                f'        "version": "{VERSION_VALUE}",',
            ),
            (
                '"temporal_coverage": "Archive exists; exact dates and record count not yet verified",',

                '"temporal_coverage": "30 daily records; validity dates 2018-09-02 to 2018-10-01; records match corresponding annual 2018 archive records",',
            ),
            (
                '"notes": "Do not assume its contents are identical to the annual 2018 archive"',

                '"notes": "The September request specifies v4.0, LISFLOOD, consolidated and time_mean; audited GRIB fields do not independently identify the GloFAS release. The 30 records match the annual 2018 archive."',
            ),
        ],
    )

    # 4. Update the product-comparison generator.

    stage_text_updates(
        "scripts/build_product_specification_comparison.py",
        [
            (
                '"Exact GloFAS version and original product variant unresolved"',

                '"The acquisition scripts specify system_version=version_4_0, LISFLOOD, consolidated, time_mean and avg_dis. The GRIB audit records GRIB2/product metadata but no explicit GloFAS release label. The 2015-2020 script may reuse existing ZIPs, so per-file request receipts are not retained."',
            ),
            (
                '"Verify first and last dates and compare records with annual 2018 archive"',

                '"The 30 records match the annual 2018 archive and have validity dates 2018-09-02 to 2018-10-01, not calendar September. The request specifies v4.0, but audited GRIB fields do not independently identify a GloFAS release label."',
            ),
        ],
    )

    # 5. Update the event-association generator.

    stage_text_updates(
        "scripts/build_event_association_register.py",
        [
            (
                '"Temporal coverage verified; product version unresolved"',

                '"Temporal coverage verified; v4.0 retrieval configuration documented; GRIB release not independently identified"',
            )
        ],
    )

    # 6. Update current generated registers.
    # The independent GRIB audit CSV is not edited.

    stage_csv_updates(
        "data/processed/flood_evidence/source_metadata_register.csv",
        "source_name",
        {
            "GloFAS_2015_2020": {
                "version": VERSION_VALUE,
                "notes": (
                    f"{REQUEST_DETAILS} "
                    f"{GRIB_DETAILS} "
                    f"{MULTIYEAR_CAVEAT}"
                ),
            },
            "GloFAS_September_2018": {
                "version": VERSION_VALUE,
                "temporal_coverage": (
                    "30 daily records; validity dates 2018-09-02 to "
                    "2018-10-01; records match corresponding annual "
                    "2018 archive records"
                ),
                "notes": (
                    "The September request script specifies version_4_0, "
                    "LISFLOOD, consolidated and time_mean. The audited "
                    "GRIB fields do not independently identify a GloFAS "
                    "release label. The 30 records match the annual "
                    "2018 archive."
                ),
            },
        },
    )

    stage_csv_updates(
        "data/processed/flood_evidence/source_identity_verification.csv",
        "source_name",
        {
            "GloFAS_2015_2020": {
                "identity_status": IDENTITY_STATUS,
                "verification_notes": IDENTITY_NOTES,
            },
            "GloFAS_September_2018": {
                "identity_status": IDENTITY_STATUS,
                "verification_notes": (
                    f"{REQUEST_DETAILS} "
                    "The 30 records match the annual 2018 archive and "
                    "have validity dates 2018-09-02 to 2018-10-01. "
                    f"{GRIB_DETAILS}"
                ),
            },
        },
    )

    stage_csv_updates(
        "data/processed/flood_evidence/product_specification_comparison.csv",
        "source_name",
        {
            "GloFAS_2015_2020": {
                "discrepancies_and_follow_up": (
                    f"{REQUEST_DETAILS} "
                    f"{GRIB_DETAILS} "
                    f"{MULTIYEAR_CAVEAT}"
                ),
            },
            "GloFAS_September_2018": {
                "discrepancies_and_follow_up": (
                    "The 30 records match the annual 2018 archive and "
                    "span validity dates 2018-09-02 to 2018-10-01, "
                    "not calendar September. "
                    f"{REQUEST_DETAILS} {GRIB_DETAILS}"
                ),
            },
        },
    )

    stage_csv_updates(
        "data/processed/flood_evidence/source_event_association.csv",
        "source_name",
        {
            "GloFAS_September_2018": {
                "verification_status": (
                    "Temporal coverage verified; v4.0 retrieval "
                    "configuration documented; GRIB release not "
                    "independently identified"
                ),
            },
        },
    )

    stage_csv_updates(
        "data/processed/flood_evidence/missing_evidence_register.csv",
        "item",
        {
            "GloFAS product version": {
                "status": "Partially documented",
                "required_action": (
                    "Keep request-side v4.0 configuration distinct "
                    "from GRIB metadata; obtain per-file CDS receipts "
                    "if independent release confirmation is required"
                ),
                "impact": (
                    "The request specifies version_4_0, but audited "
                    "GRIB fields do not independently identify the "
                    "GloFAS release"
                ),
            },
            "GloFAS download URL": {
                "status": "Not recorded",
                "required_action": (
                    "Recover original per-file CDS retrieval receipt "
                    "or download record; the official product catalogue "
                    "URL is recorded separately"
                ),
                "impact": (
                    "The original retrieval record for each local "
                    "archive is not retained"
                ),
            },
        },
    )

    stage_csv_updates(
        "data/processed/flood_evidence/flood_evidence_inventory.csv",
        "source_name",
        {
            "GloFAS_2015_2020": {
                "documented_gaps": (
                    "EWDS request code specifies system_version=version_4_0; "
                    "audited GRIB headers do not expose a GloFAS release "
                    "label; per-file CDS request receipt/original download "
                    "URL not retained"
                ),
                "recommended_use": (
                    "Historical modelled discharge; keep separate from "
                    "observed flood evidence; v4.0 is request-side "
                    "provenance only"
                ),
            },
            "GloFAS_September_2018": {
                "documented_gaps": (
                    "EWDS request code specifies system_version=version_4_0; "
                    "audited GRIB headers do not expose a GloFAS release "
                    "label; per-file CDS request receipt/original download "
                    "URL not retained; validity dates 2018-09-02 to "
                    "2018-10-01"
                ),
                "notes": (
                    "Historical modelled discharge; not a complete "
                    "calendar-September subset; records match annual "
                    "2018 archive; v4.0 is request-side provenance"
                ),
            },
        },
    )

    # 7. Update the existing quality report.
    # Preserve all QA counts and results.

    stage_quality_report()

    # 8. Update project documentation.

    stage_text_updates(
        "docs/DATA_INVENTORY.md",
        [
            (
                "| GloFAS | No sample listed | Not completed | Verify access, variables and grid cells |",

                "| GloFAS | Yes — annual 2015–2020 and September 2018 GRIB archives | Date continuity checks passed; GRIB headers audited; seven candidate cells assessed | Preserve request/GRIB provenance distinction; assess forecast-vintage availability |",
            ),
            (
                "| Repository sample | No downloaded file currently listed |\n"
                "| Acquisition status | Access and Lokoja-relevant grid-cell assessment outstanding |",

                "| Local archive | 2015–2020 annual historical GRIB archives (2,192 daily records) and a September 2018 subset (30 records) |\n"
                "| Retrieval configuration | `cems-glofas-historical`; `system_version=version_4_0`; LISFLOOD; consolidated; `time_mean`; average river discharge in the last 24 hours |\n"
                "| GRIB metadata audit | GRIB2; centre `ecmf`; class `gf`; stream `rfsd`; type `sfo`; `expver=0001`; `experimentVersionNumber=0001`; `avg_dis`; m³/s; no explicit GloFAS release label in audited keys |\n"
                "| Acquisition status | Historical archive QA and seven candidate-cell spatial context completed; forecast-vintage availability remains under assessment |",
            ),
            (
                "- Confirm the current historical and forecast product versions.\n"
                "- Identify grid cells and river reaches relevant to the two candidate upstream branches.\n"
                "- Check the relationship between GloFAS grid cells and local river topology.\n"
                "- Verify forecast issue time, valid time and lead time.",

                "- The historical acquisition scripts request `version_4_0`; the independent GRIB audit does not expose an explicit GloFAS release label. See `data/processed/glofas/glofas_provenance_reconciliation.md`.\n"
                "- Continue validating the hydrological relationship between the seven candidate cells, local river reaches and upstream catchments; point proximity/intersection alone is not proof of connectivity.\n"
                "- Assess forecast and reforecast product versions separately from the historical archive.\n"
                "- Verify forecast issue time, valid time and lead time, and establish whether the required forecast vintage was available at each prediction time.",
            ),
        ],
    )

    stage_text_updates(
        "docs/PHASE_3_FEATURE_ENGINEERING_ML_DATASET_ROADMAP.md",
        [
            (
                "- **GloFAS:** available local historical archives cover 2015–2020, with a coarse 7 × 6 local grid. The September 2018 archive spans 2 September to 1 October, not a complete calendar September. Exact product version remains unresolved. Historical discharge does not by itself establish archived operational forecast availability.",

                "- **GloFAS:** available local historical archives cover 2015–2020, with a coarse 7 × 6 local grid. The September 2018 archive spans validity dates 2 September to 1 October, not a complete calendar September. The retrieval scripts specify `system_version=version_4_0`, LISFLOOD, consolidated and `time_mean`; the GRIB audit records GRIB2/product metadata but no explicit GloFAS release label. The v4.0 designation is request-side provenance, not independent GRIB confirmation. The 2015–2020 script may reuse pre-existing ZIPs, so per-file retrieval receipts are not available. Historical discharge does not by itself establish archived operational forecast availability.",
            )
        ],
    )

    stage_text_updates(
        "data/processed/flood_evidence/flood_evidence_processing_log.md",
        [
            (
                "4.  GloFAS exact product release/version remains unresolved; the\n"
                "    September archive is not a complete calendar-month subset.",

                "4.  GloFAS retrieval scripts specify `system_version=version_4_0`,\n"
                "    LISFLOOD, consolidated and `time_mean`. The independent GRIB audit\n"
                "    records GRIB2/product metadata but no explicit GloFAS release label;\n"
                "    v4.0 is request-side provenance, not GRIB-confirmed release identity.\n"
                "    The 2015-2020 script may reuse pre-existing ZIPs, and no per-file CDS\n"
                "    request receipts are retained. The September archive spans validity\n"
                "    dates 2018-09-02 to 2018-10-01, not calendar September.",
            )
        ],
    )

    stage_text_updates(
        "data/processed/glofas/glofas_processing_log.md",
        [
            (
                "**Status:** Initial single-file inspection and candidate-cell preparation completed; historical-series validation and river-network association remain unresolved.",

                "**Status:** The 2015–2020 historical series and seven-cell upstream-area context have been validated. Retrieval configuration is documented as v4.0 request metadata; the GRIB files do not independently identify the GloFAS release. Forecast-vintage availability and river-specific hydrological connectivity remain unresolved.",
            ),
            (
                "- The extracted GRIB file was inspected directly. The exact GloFAS product/version and original download/source location were not established from the inspected metadata.",

                "- The acquisition scripts configure the historical request with `system_version=version_4_0`, `hydrological_model=lisflood`, `product_type=consolidated`, `timespan=time_mean` and daily average river discharge. The independent GRIB audit records GRIB2 fields (including `class=gf`, `stream=rfsd`, `type=sfo`, `expver=0001`, `experimentVersionNumber=0001`, `shortName=avg_dis` and units) but no explicit GloFAS release label. The v4.0 designation is request-side provenance, not a version independently read from the GRIB.",
            ),
            (
                "2. Exact GloFAS product/version and original download/source location remain to be documented.",

                "2. The v4.0 request configuration is documented. The audited GRIB fields do not independently expose a GloFAS release label. The 2015-2020 acquisition script reuses existing valid ZIPs without issuing a new request, and per-file CDS request receipts/original download URLs are not retained.",
            ),
            (
                "- **Still required:** identify and document the exact GloFAS product/version/source; inspect the multiyear archives and validate the complete historical series; establish river-specific association using suitable hydrography attributes or a documented network method.",

                "- **Still required:** obtain per-file CDS retrieval receipts or original download records if independent confirmation of the historical archive request is required; investigate archived forecast vintages; establish river-specific association using suitable hydrography attributes or a documented network method.",
            ),
        ],
    )

    # The independent GRIB audit CSV is required, but never edited.
    stage_reconciliation_note()


def main() -> None:
    print(f"Repository root: {ROOT}")
    print("Checking all inputs and exact replacement points...")

    prepare_all_updates()

    # Only write after every input and replacement has passed validation.
    for relative_path, content in STAGED_WRITES.items():
        destination = ROOT / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)

        destination.write_text(
            content,
            encoding="utf-8",
            newline=""
        )

        print(f"UPDATED  {relative_path}")

    print("\nGloFAS provenance reconciliation completed.")
    print("Request-side version: version_4_0")
    print("GRIB-side release identification: not independently available")
    print("Raw GRIB files and the independent GRIB audit CSV were not changed.")
    print("No grid extraction, river overlay or data download was performed.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(f"ERROR: {exc}")