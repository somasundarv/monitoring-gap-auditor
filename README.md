# monitoring-gap-auditor

Audits your Grafana dashboards and alert rules **against your real incident
history** and reports the failure modes nobody is paged for. Point it at three
exports; get a ranked, defensible gap report.

```bash
pip install -e .
gap-auditor --org-dir fixtures/demo-org
```

```
| # | Sev         | Service          | Kind                         | Detail                                   |
| 1 | 🔴 critical | payments-service | unmonitored-incident-service | INC-102 hit this service, zero alert rules… |
| 2 | 🟠 high     | search-service   | detection-gap                | INC-103 detected by engineer, not an alert… |
| 3 | 🟡 medium   | checkout-service | coverage-gap                 | 'latency' dashboarded but never alerts…     |
| 6 | ⚪ low      | search-service   | triage-blindspot             | 'saturation' pages but has no dashboard…    |
```

## Why incident history

Coverage tools compare dashboards to a checklist. This one compares them to
**what actually broke**: a service that already had an incident and still has
zero alert rules is not a style nit, it is the next 40-minute
customer-detected outage. Findings are ranked by how directly the gap has
already hurt:

| Severity | Kind | Meaning |
|---|---|---|
| critical | unmonitored-incident-service | Incident-proven service, zero alert rules |
| high | detection-gap | A human found the incident before any alert |
| medium | coverage-gap | Golden signal dashboarded but never alerted — watched, not paged |
| low | triage-blindspot | Signal pages but has no dashboard — responders land nowhere |

## Inputs

One directory per org (see `fixtures/demo-org/`):

| File | Source | Read |
|---|---|---|
| `dashboards/*.json` | Grafana dashboard JSON export | panel titles + PromQL exprs; service from `job=`/`service=` labels or dashboard tags |
| `alerts.yaml` | alert rules (name, service, severity, expr) | rule → service → golden signal |
| `incidents.yaml` | incident log (id, service, failure_mode, detected_by) | the ground truth coverage is judged against |

Unknown keys are ignored, so raw exports work unmodified. Everything maps to
four golden signals (latency, errors, saturation, traffic) via keyword
classification (`models.py`) — deterministic, no LLM, reproducible line by
line: an audit you can defend in a review meeting.

## CI gate

```bash
gap-auditor --org-dir ./exports --fail-on-critical
```

Exit 1 when any incident-proven service has zero alert rules — wire it into a
pipeline and the report becomes a regression test for observability.

## Tests

```bash
pip install -e .[dev]
pytest -q && ruff check .
```
