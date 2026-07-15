"""The audit itself: coverage matrix + ranked gap findings.

Deterministic on purpose — an auditor's output must be reproducible and
defensible line by line. Four finding types, ranked by how directly the gap
has already hurt:

1. unmonitored-incident-service (critical): a service that has had incidents
   and has zero alert rules.
2. detection-gap (high): an incident a human found before any alert did.
3. coverage-gap (medium): a golden signal a service dashboards but never
   alerts on — someone watches it, nobody is paged on it.
4. triage-blindspot (low): a signal that pages but has no dashboard — the
   responder gets an alert and nowhere to look.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import SIGNALS, AlertRule, Incident, Panel

_SEVERITY_ORDER = {"critical": 0, "high": 1, "medium": 2, "low": 3}


@dataclass(frozen=True)
class Finding:
    severity: str
    kind: str
    service: str
    detail: str


@dataclass
class Coverage:
    """Per-service, per-signal: is it dashboarded, is it alerted?"""

    dashboarded: dict[str, set[str]] = field(default_factory=dict)  # service -> signals
    alerted: dict[str, set[str]] = field(default_factory=dict)

    @property
    def services(self) -> list[str]:
        return sorted(set(self.dashboarded) | set(self.alerted))

    def cell(self, service: str, signal: str) -> str:
        has_dash = signal in self.dashboarded.get(service, set())
        has_alert = signal in self.alerted.get(service, set())
        if has_dash and has_alert:
            return "dash+alert"
        if has_alert:
            return "alert only"
        if has_dash:
            return "dash only"
        return "none"


def build_coverage(panels: list[Panel], rules: list[AlertRule]) -> Coverage:
    coverage = Coverage()
    for panel in panels:
        if panel.signal:
            coverage.dashboarded.setdefault(panel.service, set()).add(panel.signal)
    for rule in rules:
        if rule.signal:
            coverage.alerted.setdefault(rule.service, set()).add(rule.signal)
    return coverage


def find_gaps(
    coverage: Coverage, incidents: list[Incident], rules: list[AlertRule]
) -> list[Finding]:
    findings: list[Finding] = []
    alerted_services = {rule.service for rule in rules}

    for incident in incidents:
        if incident.service not in alerted_services:
            findings.append(
                Finding(
                    severity="critical",
                    kind="unmonitored-incident-service",
                    service=incident.service,
                    detail=(
                        f"{incident.id} ({incident.failure_mode}) hit this service, "
                        "which has zero alert rules. It will only break loudly again."
                    ),
                )
            )
        elif incident.detected_by != "alert":
            findings.append(
                Finding(
                    severity="high",
                    kind="detection-gap",
                    service=incident.service,
                    detail=(
                        f"{incident.id} was detected by {incident.detected_by}, not an alert"
                        + (
                            f"; no rule covers the '{incident.signal}' signal it manifested on."
                            if incident.signal
                            and incident.signal not in coverage.alerted.get(incident.service, set())
                            else ", despite alert rules existing for this service — check thresholds."
                        )
                    ),
                )
            )

    for service in coverage.services:
        for signal in SIGNALS:
            cell = coverage.cell(service, signal)
            if cell == "dash only":
                findings.append(
                    Finding(
                        severity="medium",
                        kind="coverage-gap",
                        service=service,
                        detail=f"'{signal}' is dashboarded but has no alert — watched, never paged.",
                    )
                )
            elif cell == "alert only":
                findings.append(
                    Finding(
                        severity="low",
                        kind="triage-blindspot",
                        service=service,
                        detail=f"'{signal}' pages but has no dashboard — responders land nowhere.",
                    )
                )

    # Deduplicate (several incidents can produce the identical critical finding).
    unique = list(dict.fromkeys(findings))
    return sorted(unique, key=lambda f: (_SEVERITY_ORDER[f.severity], f.service, f.kind))
