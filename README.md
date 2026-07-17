# monitoring-gap-auditor

Audits your Grafana dashboards and alert rules **against your real incident
history** and reports the failure modes nobody is paged for. Point it at three
exports; get a ranked, defensible gap report.

```bash
pip install -e .

# build the org dir entirely from live APIs…
gap-auditor pull-grafana --url https://grafana.example.com --token $GRAFANA_TOKEN --org-dir ./acme   # dashboards + alert rules
gap-auditor pull-pagerduty --token $PAGERDUTY_TOKEN --org-dir ./acme                                  # incident history
# (or from a CSV export: gap-auditor import-incidents --csv pagerduty-export.csv --org-dir ./acme)

# …then audit (markdown + HTML for execs + JSON for the next run's baseline)
gap-auditor audit --org-dir ./acme --out report.md --html report.html --json findings.json

# next quarter: what closed, what's new
gap-auditor audit --org-dir ./acme --baseline findings.json --out report.md

# or try it immediately with the bundled fixture
gap-auditor audit --org-dir fixtures/demo-org
```

```
| # | Sev         | Service          | Kind                         | Detail                                   |
| 1 | 🔴 critical | payments | unmonitored-incident-service | INC-102 (provider timeout cascade) hit this service, which has zero alert rules… |
| 2 | 🟠 high     | search   | detection-gap                | INC-103 was detected by engineer, not an alert, despite alert rules existing…    |
| 3 | 🟡 medium   | checkout | coverage-gap                 | 'latency' is dashboarded but has no alert — watched, never paged.                |
| 5 | ⚪ low      | search   | triage-blindspot             | 'saturation' pages but has no dashboard — responders land nowhere.               |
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

Unknown keys are ignored, so raw exports work unmodified — and `pull-grafana`
/ `import-incidents` build the directory for you from a live Grafana and the
CSV export you already have. Everything maps to four golden signals (latency,
errors, saturation, traffic) via keyword classification (`models.py`) —
deterministic, no LLM, multi-signal per panel, service names canonicalized
across tools. Every classification cites its matched keyword in the report's
**Classification Evidence** appendix, an incident whose detection source is
unknown never produces a detection-gap claim, and `--baseline` diffs audits
across time (gaps closed / new) so progress is visible between engagements.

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
