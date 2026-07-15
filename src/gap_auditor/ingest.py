"""Loaders: vendor exports in, normalized models out.

- `dashboards/*.json` — Grafana dashboard JSON model. Panels may be nested
  inside row panels (`panels[].panels`), which real exports use heavily, so
  panel iteration recurses. Template variables (`job="$service"`) can't name a
  service, so `$…` values are rejected and the dashboard tag is the fallback.
- `alerts.yaml` — alert rules: name, service, severity, expr.
- `incidents.yaml` — incident history: id, service, failure_mode, detected_by.

Only the fields the audit needs are read; unknown keys are ignored, so real
exports work unmodified. Every service name is canonicalized on the way in.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterator

import yaml

from .models import AlertRule, Incident, Panel, basis_of, canonical_service, classify_signals

_JOB_LABEL = re.compile(r'(?:job|service)\s*=~?\s*"([^"$][^"]*)"')


def _service_from_expr(expr: str) -> str | None:
    match = _JOB_LABEL.search(expr)
    return match.group(1) if match else None


def _walk_panels(raw_panels: list[dict]) -> Iterator[dict]:
    for raw in raw_panels:
        if raw.get("panels"):  # row panel: children hold the queries
            yield from _walk_panels(raw["panels"])
        else:
            yield raw


def load_dashboards(root: Path) -> list[Panel]:
    panels: list[Panel] = []
    for path in sorted((root / "dashboards").glob("*.json")):
        dashboard = json.loads(path.read_text())
        dash_title = dashboard.get("title", path.stem)
        dash_service = next(iter(dashboard.get("tags", [])), None)
        for raw in _walk_panels(dashboard.get("panels", [])):
            exprs = [t.get("expr", "") for t in raw.get("targets", [])]
            joined = " ".join(exprs)
            service = _service_from_expr(joined) or dash_service or dash_title
            panels.append(
                Panel(
                    dashboard=dash_title,
                    title=raw.get("title", "untitled"),
                    service=canonical_service(service),
                    signals=classify_signals(f"{raw.get('title', '')} {joined}"),
                    basis=basis_of(f"{raw.get('title', '')} {joined}"),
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
            service=canonical_service(
                rule.get("service") or _service_from_expr(rule.get("expr", "")) or "unknown"
            ),
            severity=rule.get("severity", "unknown"),
            signals=classify_signals(f"{rule['name']} {rule.get('expr', '')}"),
            basis=basis_of(f"{rule['name']} {rule.get('expr', '')}"),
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
            service=canonical_service(item["service"]),
            failure_mode=item.get("failure_mode", ""),
            signals=classify_signals(item.get("failure_mode", "")),
            detected_by=item.get("detected_by", "unknown"),
            summary=item.get("summary", ""),
        )
        for item in data.get("incidents", [])
    ]
