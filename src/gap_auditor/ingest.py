"""Loaders: vendor exports in, normalized models out.

- `dashboards/*.json` — Grafana dashboard JSON model (panels with PromQL
  targets). Service comes from panel/dashboard tags or the expr's job label.
- `alerts.yaml` — alert rules: name, service, severity, expr.
- `incidents.yaml` — incident history: id, service, failure_mode, detected_by.

Only the fields the audit needs are read; unknown keys are ignored, so real
exports work unmodified.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

from .models import AlertRule, Incident, Panel, classify_signal

_JOB_LABEL = re.compile(r'(?:job|service)\s*=\s*"([^"]+)"')


def _service_from_expr(expr: str) -> str | None:
    match = _JOB_LABEL.search(expr)
    return match.group(1) if match else None


def load_dashboards(root: Path) -> list[Panel]:
    panels: list[Panel] = []
    for path in sorted((root / "dashboards").glob("*.json")):
        dashboard = json.loads(path.read_text())
        dash_title = dashboard.get("title", path.stem)
        dash_service = next(iter(dashboard.get("tags", [])), None)
        for raw in dashboard.get("panels", []):
            exprs = [t.get("expr", "") for t in raw.get("targets", [])]
            joined = " ".join(exprs)
            service = _service_from_expr(joined) or dash_service or dash_title
            panels.append(
                Panel(
                    dashboard=dash_title,
                    title=raw.get("title", "untitled"),
                    service=service,
                    signal=classify_signal(f"{raw.get('title', '')} {joined}"),
                )
            )
    return panels


def load_alert_rules(root: Path) -> list[AlertRule]:
    path = root / "alerts.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text()) or {}
    return [
        AlertRule(
            name=rule["name"],
            service=rule.get("service") or _service_from_expr(rule.get("expr", "")) or "unknown",
            severity=rule.get("severity", "unknown"),
            signal=classify_signal(f"{rule['name']} {rule.get('expr', '')}"),
        )
        for rule in data.get("rules", [])
    ]


def load_incidents(root: Path) -> list[Incident]:
    path = root / "incidents.yaml"
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text()) or {}
    return [
        Incident(
            id=str(item["id"]),
            service=item["service"],
            failure_mode=item.get("failure_mode", ""),
            signal=classify_signal(item.get("failure_mode", "")),
            detected_by=item.get("detected_by", "unknown"),
            summary=item.get("summary", ""),
        )
        for item in data.get("incidents", [])
    ]
