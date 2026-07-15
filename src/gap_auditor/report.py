"""Render the audit as a markdown report — the consulting deliverable."""

from __future__ import annotations

from datetime import datetime, timezone

from .audit import Coverage, Finding
from .models import SIGNALS, Incident

_SEVERITY_MARK = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}


def _cell(text: str) -> str:
    """Escape pipes so free text can't break the markdown table."""
    return text.replace("|", "\\|")


def render_report(
    org: str, coverage: Coverage, findings: list[Finding], incidents: list[Incident]
) -> str:
    parts = [f"# Monitoring Gap Audit: {org}", ""]

    counts = {sev: sum(1 for f in findings if f.severity == sev) for sev in _SEVERITY_MARK}
    summary = ", ".join(f"{n} {sev}" for sev, n in counts.items() if n)
    parts += [
        f"**{len(findings)} findings** ({summary or 'none'}) across "
        f"{len(coverage.services)} services and {len(incidents)} historical incidents.",
        "",
    ]

    parts += ["## Findings", ""]
    if findings:
        parts += ["| # | Sev | Service | Kind | Detail |", "|---|---|---|---|---|"]
        for index, finding in enumerate(findings, 1):
            parts.append(
                f"| {index} | {_SEVERITY_MARK[finding.severity]} {finding.severity} "
                f"| {_cell(finding.service)} | {finding.kind} | {_cell(finding.detail)} |"
            )
    else:
        parts.append("No gaps detected against the supplied evidence.")
    parts.append("")

    parts += ["## Coverage matrix", "", "| Service | " + " | ".join(SIGNALS) + " |"]
    parts.append("|---|" + "---|" * len(SIGNALS))
    for service in coverage.services:
        cells = " | ".join(coverage.cell(service, signal) for signal in SIGNALS)
        parts.append(f"| {service} | {cells} |")
    parts.append("")

    parts += ["## Incident detection record", ""]
    if incidents:
        parts += ["| Incident | Service | Failure mode | Detected by |", "|---|---|---|---|"]
        for incident in incidents:
            mark = "" if incident.detected_by == "alert" else " ⚠️"
            parts.append(
                f"| {_cell(incident.id)} | {_cell(incident.service)} | {_cell(incident.failure_mode)} "
                f"| {incident.detected_by}{mark} |"
            )
    else:
        parts.append("No incident history supplied — findings are coverage-only.")

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts += ["", f"_Generated {generated} by monitoring-gap-auditor._"]
    return "\n".join(parts)
