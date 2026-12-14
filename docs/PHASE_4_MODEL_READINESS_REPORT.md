# Phase 4 — Model Readiness Report

**Generated (UTC):** 2026-12-14T13:02:36.157761+00:00
**Readiness status:** `READY_FOR_SINGLE_EVENT_SPATIAL_BASELINE_ONLY`

## Decision

The audited 2018 labels and time-valid static predictors support Task 2 preparation for a single-event spatially blocked retrospective benchmark. Event-held-out validation is unavailable and the issue time is hypothetical; do not claim operational 72-hour forecast skill.

## Label population

- Confirmed positive: **5,009**
- Assessed-not-flooded: **17,007**
- Unknown: **298,609**
- Labelled sample rows: **22,016**

## Validation scope

- Primary track: spatially blocked evaluation within the 2018 snapshot.
- Event-held-out evaluation: unavailable with one eligible event.
- Operational 72-hour forecast: not established because the issue time is hypothetical.
- No model has been fitted and no performance metrics have been calculated.

## Temporal checks

- Rows checked: 320,626
- Invalid timestamp rows: 0
- Rows not exactly 72 hours: 0
- Feature cutoff after issue time: 0

## Blockers

- None for the single-event spatial benchmark.

## Limitations

- Event-held-out evaluation is unavailable: only one event has suitable time-specific cell labels.
- The 2018 issue time is back-calculated, not an observed operational issuance; do not claim operational 72-hour forecast skill.
- The baseline evaluation is a single-event, spatially blocked retrospective benchmark. It does not establish generalisation to unseen flood events.

## Reproduction

```bash
python scripts/phase4/01_audit_model_readiness.py
```
