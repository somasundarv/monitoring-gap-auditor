"""Incident importers: turn the exports orgs actually have into incidents.yaml.

The audit's biggest adoption cost is hand-writing incident history, so the CSV
importer accepts the loose column names PagerDuty/Jira exports use. When a
column is missing, the value is honest ("unknown"), never guessed — the audit
already refuses to raise detection-gap findings on unknown detection.
"""

from __future__ import annotations

import csv
from pathlib import Path

import yaml

_ID_COLUMNS = ("id", "incident_id", "number", "#")
_SERVICE_COLUMNS = ("service", "service_name", "impacted_service", "component")
_MODE_COLUMNS = ("failure_mode", "title", "summary", "description")
_DETECTED_COLUMNS = ("detected_by", "detection", "source")


def _pick(row: dict[str, str], candidates: tuple[str, ...], default: str = "") -> str:
    lowered = {key.strip().lower(): value for key, value in row.items() if key}
    for candidate in candidates:
        value = lowered.get(candidate, "").strip()
        if value:
            return value
    return default


def import_incidents_csv(csv_path: str | Path, out_dir: str | Path) -> int:
    """Write incidents.yaml from a CSV export; returns the incident count."""
    incidents = []
    with Path(csv_path).open(newline="") as handle:
        for row in csv.DictReader(handle):
            service = _pick(row, _SERVICE_COLUMNS)
            if not service:
                continue  # a row without a service can't be audited
            incidents.append(
                {
                    "id": _pick(row, _ID_COLUMNS, default=f"row-{len(incidents) + 1}"),
                    "service": service,
                    "failure_mode": _pick(row, _MODE_COLUMNS),
                    "detected_by": _pick(row, _DETECTED_COLUMNS, default="unknown").lower(),
                    "summary": _pick(row, ("summary", "description")),
                }
            )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "incidents.yaml").write_text(yaml.safe_dump({"incidents": incidents}, sort_keys=False))
    return len(incidents)
