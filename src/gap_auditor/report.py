"""Render the audit as a markdown report — the consulting deliverable.

Every classification shows its work (the Classification Evidence appendix),
a previous run's JSON findings render as a closed/new trend section, and
`render_html` wraps the same content for exec distribution.
"""

from __future__ import annotations

import html as _html
from datetime import datetime, timezone

from .audit import Coverage, Finding
from .models import SIGNALS, AlertRule, Incident, Panel

_SEVERITY_MARK = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "⚪"}


def _cell(text: str) -> str:
    """Escape pipes so free text can't break the markdown table."""
    return text.replace("|", "\\|")


def render_report(
    org: str,
    coverage: Coverage,
    findings: list[Finding],
    incidents: list[Incident],
    panels: list[Panel] | None = None,
    rules: list[AlertRule] | None = None,
    baseline_diff: tuple[list[dict], list[Finding]] | None = None,
) -> str:
    parts = [f"# Monitoring Gap Audit: {org}", ""]

    counts = {sev: sum(1 for f in findings if f.severity == sev) for sev in _SEVERITY_MARK}
    summary = ", ".join(f"{n} {sev}" for sev, n in counts.items() if n)
    parts += [
        f"**{len(findings)} findings** ({summary or 'none'}) across "
        f"{len(coverage.services)} services and {len(incidents)} historical incidents.",
        "",
    ]

    if baseline_diff is not None:
        closed, new = baseline_diff
        parts += [
            "## Since last audit",
            "",
            f"**{len(closed)} gap(s) closed, {len(new)} new** relative to the baseline.",
            "",
        ]
        for item in closed:
            parts.append(f"- ✅ closed: [{item['severity']}] {item['service']} — {_cell(item['detail'])}")
        for finding in new:
            parts.append(f"- 🆕 new: [{finding.severity}] {finding.service} — {_cell(finding.detail)}")
        parts.append("")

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

    if panels or rules:
        parts += ["", "## Appendix: Classification Evidence", ""]
        parts += ["| Object | Service | Signal ← matched keyword |", "|---|---|---|"]
        for panel in panels or []:
            why = ", ".join(f"{s} ← `{k}`" for s, k in panel.basis) or "unclassified"
            parts.append(f"| panel: {_cell(panel.dashboard)} / {_cell(panel.title)} | {_cell(panel.service)} | {why} |")
        for rule in rules or []:
            why = ", ".join(f"{s} ← `{k}`" for s, k in rule.basis) or "unclassified"
            parts.append(f"| alert: {_cell(rule.name)} | {_cell(rule.service)} | {why} |")

    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    parts += ["", f"_Generated {generated} by monitoring-gap-auditor._"]
    return "\n".join(parts)


def render_html(markdown: str, title: str) -> str:
    """Minimal, dependency-free markdown→HTML for the report's own structure
    (headings, tables, paragraphs) — good enough for exec distribution."""
    lines = markdown.splitlines()
    out = [
        "<!doctype html><html><head><meta charset='utf-8'>",
        f"<title>{_html.escape(title)}</title>",
        "<style>body{font-family:system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem}"
        "table{border-collapse:collapse;width:100%;margin:1rem 0}"
        "td,th{border:1px solid #ccc;padding:.4rem .6rem;text-align:left}"
        "th{background:#f3f3f3}</style></head><body>",
    ]
    table: list[str] = []

    def flush_table() -> None:
        if not table:
            return
        out.append("<table>")
        for i, row in enumerate(table):
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            tag = "th" if i == 0 else "td"
            out.append("<tr>" + "".join(f"<{tag}>{_html.escape(c)}</{tag}>" for c in cells) + "</tr>")
        out.append("</table>")
        table.clear()

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("|"):
            if set(stripped) <= {"|", "-", " ", ":"}:  # separator row
                continue
            table.append(stripped.replace("\\|", "&#124;"))
            continue
        flush_table()
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            out.append(f"<h{level}>{_html.escape(stripped.lstrip('# '))}</h{level}>")
        elif stripped:
            out.append(f"<p>{_html.escape(stripped)}</p>")
    flush_table()
    out.append("</body></html>")
    return "\n".join(out)
