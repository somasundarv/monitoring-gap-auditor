"""Normalized models: everything the auditor reasons over, source-agnostic.

Grafana JSON, alert-rule exports, and incident logs all normalize into these
four shapes, so the audit logic never touches vendor formats.
"""

from __future__ import annotations

from dataclasses import dataclass

# The four golden signals every service should be observable on.
SIGNALS: tuple[str, ...] = ("latency", "errors", "saturation", "traffic")

_SIGNAL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "latency": ("latency", "duration", "p50", "p95", "p99", "response_time"),
    "errors": ("error", "5xx", "5..", "failed", "failure", "exception", "timeout"),
    "saturation": ("cpu", "memory", "disk", "saturation", "queue", "backlog", "connections", "utilization"),
    "traffic": ("rps", "qps", "requests_total", "throughput", "rate(http", "traffic"),
}


def classify_signal(expression: str) -> str | None:
    """Map a metric expression/name to a golden signal (first keyword match)."""
    lowered = expression.lower()
    for signal, keywords in _SIGNAL_KEYWORDS.items():
        if any(keyword in lowered for keyword in keywords):
            return signal
    return None


@dataclass(frozen=True)
class Panel:
    dashboard: str
    title: str
    service: str
    signal: str | None  # classified from the panel's metric expressions


@dataclass(frozen=True)
class AlertRule:
    name: str
    service: str
    severity: str
    signal: str | None  # classified from the rule's expression


@dataclass(frozen=True)
class Incident:
    id: str
    service: str
    failure_mode: str  # free text, e.g. "provider timeout cascade"
    signal: str | None  # classified from the failure mode
    detected_by: str  # "alert" | "customer" | "engineer" | ...
    summary: str
