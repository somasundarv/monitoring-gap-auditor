"""Live Grafana pull: dashboards straight from the API into an org dir.

Removes the export-by-hand friction: `gap-auditor pull-grafana` hits
/api/search for every dashboard, fetches each JSON model, and writes the
`dashboards/` directory the audit consumes. stdlib urllib only — no new
dependency for one GET loop.
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path


def _get(base_url: str, path: str, token: str) -> dict | list:
    request = urllib.request.Request(
        base_url.rstrip("/") + path,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode())


def pull_dashboards(base_url: str, token: str, out_dir: str | Path) -> list[str]:
    """Fetch every dashboard's JSON model; returns the written file names."""
    out = Path(out_dir) / "dashboards"
    out.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for entry in _get(base_url, "/api/search?type=dash-db", token):
        uid = entry["uid"]
        payload = _get(base_url, f"/api/dashboards/uid/{uid}", token)
        dashboard = payload["dashboard"]
        name = f"{uid}.json"
        (out / name).write_text(json.dumps(dashboard, indent=2) + "\n")
        written.append(name)
    return written
