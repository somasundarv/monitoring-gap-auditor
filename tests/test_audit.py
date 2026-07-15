from pathlib import Path

from gap_auditor.audit import build_coverage, find_gaps
from gap_auditor.ingest import load_alert_rules, load_dashboards, load_incidents
from gap_auditor.models import Incident, canonical_service, classify_signals
from gap_auditor.report import render_report

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "demo-org"


def _audit():
    panels = load_dashboards(FIXTURE)
    rules = load_alert_rules(FIXTURE)
    incidents = load_incidents(FIXTURE)
    coverage = build_coverage(panels, rules)
    return coverage, find_gaps(coverage, incidents, rules), incidents


def test_signal_classification_multi_signal():
    assert classify_signals("histogram_quantile(0.99, http_request_duration_seconds)") == {"latency"}
    # a mixed expression covers several signals — the norm in overview panels
    assert classify_signals('rate(http_requests_total{code=~"5.."}[5m])') == {"errors", "traffic"}
    assert classify_signals("search_indexing_queue_depth > 10000") == {"saturation"}
    assert classify_signals("some_unrelated_metric") == frozenset()


def test_canonical_service_collapses_naming_drift():
    assert canonical_service("checkout-service") == "checkout"
    assert canonical_service("Checkout_Service") == "checkout"
    assert canonical_service("checkout-svc") == "checkout"
    assert canonical_service("checkout") == "checkout"
    # api/worker suffixes are distinct components, never collapsed
    assert canonical_service("checkout-api") == "checkout-api"


def test_ingest_normalizes_fixture():
    panels = load_dashboards(FIXTURE)
    rules = load_alert_rules(FIXTURE)
    incidents = load_incidents(FIXTURE)

    assert {p.service for p in panels} == {"checkout", "payments"}
    assert {r.service for r in rules} == {"checkout", "search"}
    assert len(incidents) == 3


def test_template_variable_never_becomes_a_service(tmp_path):
    import json

    (tmp_path / "dashboards").mkdir()
    (tmp_path / "dashboards" / "templated.json").write_text(
        json.dumps(
            {
                "title": "Templated",
                "tags": ["orders-service"],
                "panels": [
                    {"title": "errors", "targets": [{"expr": 'rate(errors_total{job="$service"}[5m])'}]},
                    # row panel: children must be walked, not skipped
                    {
                        "title": "row",
                        "panels": [
                            {"title": "p99", "targets": [{"expr": 'http_request_duration{job="orders-service"}'}]}
                        ],
                    },
                ],
            }
        )
    )
    panels = load_dashboards(tmp_path)

    assert len(panels) == 2  # nested panel found, row container itself not counted
    assert all(p.service == "orders" for p in panels)  # $service rejected, tag fallback used


def test_incident_service_without_alerts_is_critical():
    _, findings, _ = _audit()

    critical = [f for f in findings if f.severity == "critical"]
    assert len(critical) == 1
    assert critical[0].service == "payments"
    assert critical[0].kind == "unmonitored-incident-service"
    assert "INC-102" in critical[0].detail


def test_human_detected_incident_with_existing_alerts_flags_thresholds():
    _, findings, _ = _audit()

    detection = [f for f in findings if f.kind == "detection-gap"]
    assert len(detection) == 1
    assert detection[0].service == "search"
    assert "thresholds" in detection[0].detail


def test_multi_signal_alert_removes_false_coverage_gap():
    coverage, findings, _ = _audit()

    # CheckoutHighErrorRate's expr also covers traffic — so traffic is alerted,
    # and the old single-signal false "dash only" gap must not appear.
    assert coverage.cell("checkout", "traffic") == "dash+alert"
    coverage_gaps = {(f.service, f.detail.split("'")[1]) for f in findings if f.kind == "coverage-gap"}
    assert ("checkout", "traffic") not in coverage_gaps
    assert ("checkout", "latency") in coverage_gaps
    assert ("payments", "latency") in coverage_gaps

    blindspots = [f for f in findings if f.kind == "triage-blindspot"]
    assert len(blindspots) == 1
    assert blindspots[0].service == "search"


def test_cross_tool_name_drift_does_not_create_false_critical(tmp_path):
    import json

    (tmp_path / "dashboards").mkdir()
    (tmp_path / "alerts.yaml").write_text(
        "rules:\n  - name: OrdersErrors\n    service: Orders_Service\n    severity: critical\n"
        "    expr: rate(errors_total[5m]) > 0\n"
    )
    (tmp_path / "incidents.yaml").write_text(
        "incidents:\n  - id: INC-1\n    service: orders-svc\n    failure_mode: error spike\n"
        "    detected_by: alert\n    summary: ok\n"
    )
    (tmp_path / "dashboards" / "d.json").write_text(json.dumps({"title": "d", "panels": []}))

    rules = load_alert_rules(tmp_path)
    incidents = load_incidents(tmp_path)
    findings = find_gaps(build_coverage([], rules), incidents, rules)

    # Orders_Service (alerts) and orders-svc (incident log) are the same service
    assert not any(f.severity == "critical" for f in findings)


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
    assert "| checkout | dash only | dash+alert | none | dash+alert |" in report
    assert "customer ⚠️" in report


def test_pipe_characters_in_free_text_escaped(tmp_path):
    incident = Incident(
        id="INC-9",
        service="svc",
        failure_mode="queue backlog | index lag",
        signals=frozenset(),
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


def test_unknown_detection_never_claims_detection_gap():
    incident = Incident(
        id="INC-8", service="search", failure_mode="error spike",
        signals=frozenset({"errors"}), detected_by="unknown", summary="",
    )
    rules = load_alert_rules(FIXTURE)
    findings = find_gaps(build_coverage([], rules), [incident], rules)

    assert not any(f.kind == "detection-gap" for f in findings)


def test_classification_evidence_appendix_shows_matched_keywords():
    panels = load_dashboards(FIXTURE)
    rules = load_alert_rules(FIXTURE)
    coverage = build_coverage(panels, rules)
    report = render_report("demo-org", coverage, [], [], panels=panels, rules=rules)

    assert "## Appendix: Classification Evidence" in report
    assert "latency ← `p99`" in report or "latency ← `duration`" in report
    assert "alert: CheckoutHighErrorRate" in report


def test_baseline_diff_reports_closed_and_new():
    from gap_auditor.audit import diff_findings, findings_to_dicts

    _, findings, incidents = _audit()
    baseline = findings_to_dicts(findings)
    baseline.append({"severity": "medium", "kind": "coverage-gap", "service": "old", "detail": "'errors' gone now"})

    closed, new = diff_findings(findings, baseline)
    assert len(closed) == 1 and closed[0]["service"] == "old"
    assert new == []

    coverage, _, _ = _audit()
    report = render_report("demo-org", coverage, findings, incidents, baseline_diff=(closed, new))
    assert "## Since last audit" in report
    assert "1 gap(s) closed, 0 new" in report


def test_html_report_renders_tables_and_headings():
    from gap_auditor.report import render_html

    coverage, findings, incidents = _audit()
    page = render_html(render_report("demo-org", coverage, findings, incidents), "audit")

    assert page.startswith("<!doctype html>")
    assert "<h1>Monitoring Gap Audit: demo-org</h1>" in page
    assert "<table>" in page and "<th>Service</th>" in page


def test_csv_importer_maps_loose_columns(tmp_path):
    from gap_auditor.importers import import_incidents_csv

    csv_file = tmp_path / "pd.csv"
    csv_file.write_text(
        "Incident_ID,Impacted_Service,Title,Detection\n"
        "PD-1,checkout-service,Error spike after deploy,Alert\n"
        "PD-2,payments-service,Provider timeouts,\n"
        ",,orphan row without service,\n"
    )
    count = import_incidents_csv(csv_file, tmp_path)
    incidents = load_incidents(tmp_path)

    assert count == 2  # serviceless row skipped
    assert incidents[0].service == "checkout" and incidents[0].detected_by == "alert"
    assert incidents[1].detected_by == "unknown"  # honest default, never guessed


def test_grafana_pull_writes_dashboards_and_alert_rules(tmp_path, monkeypatch):
    from gap_auditor import grafana

    payloads = {
        "/api/search?type=dash-db": [{"uid": "abc", "title": "Checkout"}],
        "/api/dashboards/uid/abc": {"dashboard": {"title": "Checkout", "panels": []}},
        "/api/v1/provisioning/alert-rules": [
            {
                "title": "CheckoutHighErrorRate",
                "labels": {"service": "checkout-service", "severity": "critical"},
                "data": [{"model": {"expr": 'rate(http_requests_total{code=~"5.."}[5m]) > 0.05'}}],
            }
        ],
    }

    def fake_get(base_url, path, token):
        assert token == "tkn"
        return payloads[path]

    monkeypatch.setattr(grafana, "_grafana_get", fake_get)
    written = grafana.pull_dashboards("https://g.example.com", "tkn", tmp_path)
    rule_count = grafana.pull_alert_rules("https://g.example.com", "tkn", tmp_path)

    assert written == ["abc.json"]
    assert rule_count == 1
    rules = load_alert_rules(tmp_path)
    assert rules[0].service == "checkout" and "errors" in rules[0].signals
    assert load_dashboards(tmp_path) == []  # empty panels parse cleanly


def test_pagerduty_pull_writes_honest_unknown_detection(tmp_path, monkeypatch):
    from gap_auditor import grafana

    def fake_get(base_url, path, headers):
        assert "Token token=pd" in headers["Authorization"]
        return {
            "incidents": [
                {
                    "incident_number": 42,
                    "title": "Payments provider timeouts",
                    "service": {"summary": "payments-service"},
                    "description": "Cascading provider timeouts.",
                },
                {"title": "orphan without service", "service": {}},
            ]
        }

    monkeypatch.setattr(grafana, "_get", fake_get)
    count = grafana.pull_pagerduty_incidents("pd", tmp_path)
    incidents = load_incidents(tmp_path)

    assert count == 1  # serviceless entry skipped
    assert incidents[0].service == "payments"
    assert incidents[0].detected_by == "unknown"  # PD doesn't know; neither do we
