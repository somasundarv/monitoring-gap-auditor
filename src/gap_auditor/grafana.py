"""Live pulls: Grafana dashboards + alert rules, PagerDuty incidents.

Removes the export-by-hand friction entirely: `pull-grafana` fetches every
dashboard JSON model *and* the provisioned alert rules; `pull-pagerduty`
fetches incident history. Together with `import-incidents` (CSV fallback),
the audit's whole input directory builds itself. stdlib urllib only — no new
dependency for a handful of GETs.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

import yaml


def _get(base_url: str, path: str, headers: dict[str, str]) -> dict | list:
    request = urllib.request.Request(
        base_url.rstrip("/") + path, headers={"Accept": "application/json", **headers}
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def _grafana_get(base_url: str, path: str, token: str) -> dict | list:
    return _get(base_url, path, {"Authorization": f"Bearer {token}"})


def pull_dashboards(base_url: str, token: str, out_dir: str | Path) -> list[str]:
    """Fetch every dashboard's JSON model; returns the written file names."""
    out = Path(out_dir) / "dashboards"
    out.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for entry in _grafana_get(base_url, "/api/search?type=dash-db", token):
        uid = entry["uid"]
        payload = _grafana_get(base_url, f"/api/dashboards/uid/{uid}", token)
        dashboard = payload["dashboard"]
        name = f"{uid}.json"
        (out / name).write_text(json.dumps(dashboard, indent=2) + "\n")
        written.append(name)
    return written


def pull_alert_rules(base_url: str, token: str, out_dir: str | Path) -> int:
    """Fetch provisioned alert rules (unified alerting) into alerts.yaml.

    Rule → {name, service, severity, expr}: service/severity from labels when
    present, expr from the first query model — enough for signal
    classification without replicating Grafana's full rule shape."""
    raw = _grafana_get(base_url, "/api/v1/provisioning/alert-rules", token)
    rules = []
    for rule in raw:
        labels = rule.get("labels", {})
        exprs = [
            q.get("model", {}).get("expr", "")
            for q in rule.get("data", [])
            if q.get("model", {}).get("expr")
        ]
        rules.append(
            {
                "name": rule.get("title", "untitled"),
                "service": labels.get("service", ""),
                "severity": labels.get("severity", "unknown"),
                "expr": exprs[0] if exprs else "",
            }
        )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "alerts.yaml").write_text(yaml.safe_dump({"rules": rules}, sort_keys=False))
    return len(rules)


def pull_pagerduty_incidents(token: str, out_dir: str | Path, since: str | None = None) -> int:
    """Fetch PagerDuty incident history into incidents.yaml.

    PagerDuty does not record *how* an incident was detected, so detected_by
    is honestly 'unknown' — the audit already refuses to raise detection-gap
    claims on unknown detection."""
    path = "/incidents?limit=100&total=false" + (f"&since={since}" if since else "")
    payload = _get(
        "https://api.pagerduty.com",
        path,
        {"Authorization": f"Token token={token}", "Content-Type": "application/json"},
    )
    incidents = [
        {
            "id": item.get("incident_number", item.get("id", "")),
            "service": item.get("service", {}).get("summary", ""),
            "failure_mode": item.get("title", ""),
            "detected_by": "unknown",
            "summary": item.get("description", item.get("title", "")),
        }
        for item in payload.get("incidents", [])
        if item.get("service", {}).get("summary")
    ]
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "incidents.yaml").write_text(yaml.safe_dump({"incidents": incidents}, sort_keys=False))
    return len(incidents)
