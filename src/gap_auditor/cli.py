from __future__ import annotations

from pathlib import Path

import click

from .audit import build_coverage, find_gaps
from .ingest import load_alert_rules, load_dashboards, load_incidents
from .report import render_report


@click.command()
@click.option(
    "--org-dir",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Directory with dashboards/*.json, alerts.yaml, incidents.yaml.",
)
@click.option("--name", default=None, help="Organization name for the report (defaults to directory name).")
@click.option("--out", type=click.Path(dir_okay=False), default=None, help="Write the report here instead of stdout.")
@click.option("--fail-on-critical", is_flag=True, help="Exit 1 if any critical finding exists (CI gate).")
def main(org_dir: str, name: str | None, out: str | None, fail_on_critical: bool) -> None:
    """Audit monitoring coverage against real incident history."""
    root = Path(org_dir)
    org = name or root.name

    panels = load_dashboards(root)
    rules = load_alert_rules(root)
    incidents = load_incidents(root)

    coverage = build_coverage(panels, rules)
    findings = find_gaps(coverage, incidents, rules)
    report = render_report(org, coverage, findings, incidents)

    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(report + "\n")
        click.echo(f"Report written to {out} ({len(findings)} findings)")
    else:
        click.echo(report)

    if fail_on_critical and any(f.severity == "critical" for f in findings):
        raise click.exceptions.Exit(1)


if __name__ == "__main__":
    main()
