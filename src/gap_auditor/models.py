"""Normalized models: everything the auditor reasons over, source-agnostic.

Grafana JSON, alert-rule exports, and incident logs all normalize into these
four shapes, so the audit logic never touches vendor formats.

Two normalization rules matter for real exports:

- A panel or rule can cover *several* golden signals (an overview panel mixing
  error rate and latency is the norm, not the exception), so classification
  returns a set — one-signal-per-panel undercounts coverage and produces false
  gap findings.
- Service names drift across tools ("checkout", "checkout-service",
  "Checkout_Service"), so every service passes through `canonical_service`
  before comparison — otherwise history and monitoring never line up and the
  audit reports false criticals.
"""

from __future__ import annotations

from dataclasses import dataclass

# The four golden signals every service should be observable on.
SIGNALS: tuple[str, ...] = ("latency", "errors", "saturation", "traffic")

_SIGNAL_KEYWORDS: dict[str, tuple[str, ...]] = {
    "latency": ("latency", "duration", "p50", "p95", "p99", "response_time", "slow"),
    "errors": ("error", "5xx", "5..", "failed", "failure", "exception", "timeout"),
    "saturation": ("cpu", "memory", "disk", "saturation", "queue", "backlog", "connections", "utilization", "lag"),
    "traffic": ("rps", "qps", "requests_total", "throughput", "rate(http", "traffic"),
}


def explain_signals(expression: str) -> dict[str, str]:
    """signal -> the keyword that matched. The audit's shown work: every
    classification in the report can cite exactly why it was made."""
    lowered = expression.lower()
    explained: dict[str, str] = {}
    for signal, keywords in _SIGNAL_KEYWORDS.items():
        for keyword in keywords:
            if keyword in lowered:
                explained[signal] = keyword
                break
    return explained


def classify_signals(expression: str) -> frozenset[str]:
    """Every golden signal a metric expression/name touches (may be several)."""
    return frozenset(explain_signals(expression))


def canonical_service(name: str) -> str:
    """Collapse cross-tool naming drift onto one comparable key."""
    lowered = name.strip().lower().replace("_", "-").replace(" ", "-")
    for suffix in ("-service", "-svc"):
        if lowered.endswith(suffix):
            lowered = lowered[: -len(suffix)]
            break
    return lowered


Basis = tuple[tuple[str, str], ...]  # ((signal, matched keyword), ...) — sorted


def basis_of(expression: str) -> Basis:
    return tuple(sorted(explain_signals(expression).items()))


@dataclass(frozen=True)
class Panel:
    dashboard: str
    title: str
    service: str  # canonical
    signals: frozenset[str]  # classified from the panel's metric expressions
    basis: Basis = ()  # why: (signal, keyword) pairs for the evidence appendix


@dataclass(frozen=True)
class AlertRule:
    name: str
    service: str  # canonical
    severity: str
    signals: frozenset[str]  # classified from the rule's expression
    basis: Basis = ()


@dataclass(frozen=True)
class Incident:
    id: str
    service: str  # canonical
    failure_mode: str  # free text, e.g. "provider timeout cascade"
    signals: frozenset[str]  # classified from the failure mode
    detected_by: str  # "alert" | "customer" | "engineer" | ...
    summary: str
