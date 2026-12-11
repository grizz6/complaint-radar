"""Validation checks per source (KICKOFF.md, Section 7)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class CheckResult:
    name: str
    passed: bool
    detail: str


def run(source_id: str) -> list[CheckResult]:
    """Run every check for a source and return the results."""
    raise NotImplementedError("Implemented in Phase 0, Step 0.6")
