from pathlib import Path

from gap_auditor.audit import build_coverage, find_gaps
from gap_auditor.ingest import load_alert_rules, load_dashboards, load_incidents
from gap_auditor.models import classify_signal
from gap_auditor.report import render_report

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "demo-org"


def _audit():
    panels = load_dashboards(FIXTURE)
    rules = load_alert_rules(FIXTURE)
    incidents = load_incidents(FIXTURE)
    coverage = build_coverage(panels, rules)
    return coverage, find_gaps(coverage, incidents, rules), incidents


def test_signal_classification():
    assert classify_signal("histogram_quantile(0.99, http_request_duration_seconds)") == "latency"
    assert classify_signal("rate(http_requests_total{code=~'5..'}[5m])") == "errors"
    assert classify_signal("search_indexing_queue_depth > 10000") == "saturation"
    assert classify_signal("rate(http_requests_total[1m])") == "traffic"
    assert classify_signal("some_unrelated_metric") is None


def test_ingest_normalizes_fixture():
    panels = load_dashboards(FIXTURE)
    rules = load_alert_rules(FIXTURE)
    incidents = load_incidents(FIXTURE)

    assert {p.service for p in panels} == {"checkout-service", "payments-service"}
    assert {r.service for r in rules} == {"checkout-service", "search-service"}
    assert len(incidents) == 3


def test_incident_service_without_alerts_is_critical():
    _, findings, _ = _audit()

    critical = [f for f in findings if f.severity == "critical"]
    assert len(critical) == 1
    assert critical[0].service == "payments-service"
    assert critical[0].kind == "unmonitored-incident-service"
    assert "INC-102" in critical[0].detail


def test_human_detected_incident_with_existing_alerts_flags_thresholds():
    _, findings, _ = _audit()

    detection = [f for f in findings if f.kind == "detection-gap"]
    assert len(detection) == 1
    assert detection[0].service == "search-service"
    assert "thresholds" in detection[0].detail


def test_dash_only_and_alert_only_signals_flagged():
    coverage, findings, _ = _audit()

    coverage_gaps = {(f.service, f.detail.split("'")[1]) for f in findings if f.kind == "coverage-gap"}
    assert ("checkout-service", "latency") in coverage_gaps
    assert ("checkout-service", "traffic") in coverage_gaps
    assert ("payments-service", "latency") in coverage_gaps

    blindspots = [f for f in findings if f.kind == "triage-blindspot"]
    assert len(blindspots) == 1
    assert blindspots[0].service == "search-service"
    assert coverage.cell("search-service", "saturation") == "alert only"


def test_findings_ranked_by_severity():
    _, findings, _ = _audit()
    order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    ranks = [order[f.severity] for f in findings]
    assert ranks == sorted(ranks)


def test_report_contains_all_sections_and_matrix():
    coverage, findings, incidents = _audit()
    report = render_report("demo-org", coverage, findings, incidents)

    for heading in ("# Monitoring Gap Audit: demo-org", "## Findings", "## Coverage matrix", "## Incident detection record"):
        assert heading in report
    assert "| checkout-service | dash only | dash+alert | none | dash only |" in report
    assert "customer ⚠️" in report


def test_pipe_characters_in_free_text_escaped(tmp_path):
    from gap_auditor.models import Incident

    incident = Incident(
        id="INC-9",
        service="svc",
        failure_mode="queue backlog | index lag",
        signal=None,
        detected_by="customer",
        summary="",
    )
    (tmp_path / "dashboards").mkdir()
    coverage = build_coverage([], [])
    findings = find_gaps(coverage, [incident], [])
    report = render_report("pipes", coverage, findings, [incident])

    assert "queue backlog \\| index lag" in report
    # every table row still has a consistent column count (escaped pipes excluded)
    rows = [line for line in report.splitlines() if line.startswith("| INC-9")]
    assert rows and all(row.replace("\\|", "").count("|") == 5 for row in rows)


def test_empty_org_dir_is_clean_audit(tmp_path):
    (tmp_path / "dashboards").mkdir()
    coverage = build_coverage(load_dashboards(tmp_path), load_alert_rules(tmp_path))
    findings = find_gaps(coverage, load_incidents(tmp_path), [])

    assert findings == []
    report = render_report("empty", coverage, findings, [])
    assert "No gaps detected" in report
    assert "No incident history supplied" in report
