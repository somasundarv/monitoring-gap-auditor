from __future__ import annotations

import json
from pathlib import Path

import click

from .audit import build_coverage, diff_findings, find_gaps, findings_to_dicts
from .ingest import load_alert_rules, load_dashboards, load_incidents
from .report import render_html, render_report


@click.group()
def main() -> None:
    """Audit monitoring coverage against real incident history.

    `pull-grafana` and `import-incidents` build the org directory from live
    Grafana and a CSV incident export; `audit` produces the report.
    """


@main.command()
@click.option(
    "--org-dir",
    required=True,
    type=click.Path(exists=True, file_okay=False),
    help="Directory with dashboards/*.json, alerts.yaml, incidents.yaml.",
)
@click.option("--name", default=None, help="Organization name for the report (defaults to directory name).")
@click.option("--out", type=click.Path(dir_okay=False), default=None, help="Write the report here instead of stdout.")
@click.option("--html", "html_out", type=click.Path(dir_okay=False), default=None, help="Also write an HTML report here.")
@click.option("--json", "json_out", type=click.Path(dir_okay=False), default=None, help="Also write findings as JSON (the next audit's --baseline).")
@click.option("--baseline", type=click.Path(exists=True, dir_okay=False), default=None, help="Previous audit's findings JSON: report shows closed/new gaps.")
@click.option("--fail-on-critical", is_flag=True, help="Exit 1 if any critical finding exists (CI gate).")
def audit(
    org_dir: str,
    name: str | None,
    out: str | None,
    html_out: str | None,
    json_out: str | None,
    baseline: str | None,
    fail_on_critical: bool,
) -> None:
    """Run the audit and render the report."""
    root = Path(org_dir)
    org = name or root.name

    panels = load_dashboards(root)
    rules = load_alert_rules(root)
    incidents = load_incidents(root)

    coverage = build_coverage(panels, rules)
    findings = find_gaps(coverage, incidents, rules)

    baseline_diff = None
    if baseline:
        baseline_diff = diff_findings(findings, json.loads(Path(baseline).read_text()))

    report = render_report(
        org, coverage, findings, incidents, panels=panels, rules=rules, baseline_diff=baseline_diff
    )

    if json_out:
        Path(json_out).parent.mkdir(parents=True, exist_ok=True)
        Path(json_out).write_text(json.dumps(findings_to_dicts(findings), indent=2) + "\n")
    if html_out:
        Path(html_out).parent.mkdir(parents=True, exist_ok=True)
        Path(html_out).write_text(render_html(report, f"Monitoring Gap Audit: {org}"))
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(report + "\n")
        click.echo(f"Report written to {out} ({len(findings)} findings)")
    else:
        click.echo(report)

    if fail_on_critical and any(f.severity == "critical" for f in findings):
        raise click.exceptions.Exit(1)


@main.command("pull-grafana")
@click.option("--url", required=True, help="Grafana base URL, e.g. https://grafana.example.com")
@click.option("--token", required=True, envvar="GRAFANA_TOKEN", help="Grafana service-account token (or GRAFANA_TOKEN env).")
@click.option("--org-dir", required=True, type=click.Path(file_okay=False), help="Org directory to write dashboards/ and alerts.yaml into.")
def pull_grafana(url: str, token: str, org_dir: str) -> None:
    """Fetch every dashboard's JSON model and the provisioned alert rules."""
    from .grafana import pull_alert_rules, pull_dashboards

    written = pull_dashboards(url, token, org_dir)
    click.echo(f"Wrote {len(written)} dashboard(s) to {org_dir}/dashboards/")
    try:
        count = pull_alert_rules(url, token, org_dir)
        click.echo(f"Wrote {count} alert rule(s) to {org_dir}/alerts.yaml")
    except Exception as error:  # older Grafana without the provisioning API
        click.echo(f"Alert-rule pull skipped ({error}) — supply alerts.yaml manually.", err=True)


@main.command("pull-pagerduty")
@click.option("--token", required=True, envvar="PAGERDUTY_TOKEN", help="PagerDuty REST API token (or PAGERDUTY_TOKEN env).")
@click.option("--org-dir", required=True, type=click.Path(file_okay=False), help="Org directory to write incidents.yaml into.")
@click.option("--since", default=None, help="ISO8601 lower bound for incident history.")
def pull_pagerduty(token: str, org_dir: str, since: str | None) -> None:
    """Fetch incident history from the PagerDuty API."""
    from .grafana import pull_pagerduty_incidents

    count = pull_pagerduty_incidents(token, org_dir, since=since)
    click.echo(f"Wrote {count} incident(s) to {org_dir}/incidents.yaml")


@main.command("import-incidents")
@click.option("--csv", "csv_path", required=True, type=click.Path(exists=True, dir_okay=False), help="Incident export CSV (PagerDuty/Jira column names accepted).")
@click.option("--org-dir", required=True, type=click.Path(file_okay=False), help="Org directory to write incidents.yaml into.")
def import_incidents(csv_path: str, org_dir: str) -> None:
    """Convert a CSV incident export into incidents.yaml."""
    from .importers import import_incidents_csv

    count = import_incidents_csv(csv_path, org_dir)
    click.echo(f"Imported {count} incident(s) into {org_dir}/incidents.yaml")


if __name__ == "__main__":
    main()
