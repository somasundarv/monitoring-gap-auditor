# monitoring-gap-auditor — Specification

## Problem statement

Monitoring grows organically: dashboards get built during incidents, alerts
get added after outages, and nobody holds the map of what is *not* covered.
The gap is invisible until a customer reports the outage the pager missed.

## Goals

1. Report every service/golden-signal pair that is dashboarded but not
   alerted, alerted but not dashboarded, or neither — from real exports.
2. Judge coverage against incident history, not a checklist: gaps that have
   already caused incidents rank first.
3. Deterministic and reproducible — the same inputs always produce the same
   report, so findings are defensible and diffable between audits.
4. Runnable as a CI gate (`--fail-on-critical`).

## Non-goals

- Live API integration (Grafana/PagerDuty pulls). Inputs are file exports;
  connectors can wrap the loaders later without touching audit logic.
- Alert threshold tuning. A detection-gap finding says *where* to look, the
  threshold itself is human judgment.
- LLM narrative. The report is the deliverable; prose can be layered on.

## Model

Everything normalizes to four shapes (`models.py`): `Panel`, `AlertRule`,
`Incident`, and a classified golden signal (latency / errors / saturation /
traffic) derived from metric expressions and failure-mode text by keyword
match.

## Findings (ranked)

| Severity | Kind | Trigger |
|---|---|---|
| critical | unmonitored-incident-service | incident's service has zero alert rules |
| high | detection-gap | incident `detected_by != alert`; detail says whether the manifested signal is unalerted or thresholds need review |
| medium | coverage-gap | signal dashboarded, never alerted |
| low | triage-blindspot | signal alerted, never dashboarded |

Findings are deduplicated, then sorted by severity, service, kind.

## Output contract

Markdown report with exactly: header + finding counts, Findings table,
Coverage matrix (service × four signals; cells `dash+alert` / `alert only` /
`dash only` / `none`), Incident detection record (non-alert detections marked
⚠️), generation timestamp.

## Business model (seed)

Consulting deliverable first: run the audit against a client's exports,
deliver the report plus remediation plan. Productize later as the CI gate.
