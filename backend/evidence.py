from __future__ import annotations

from typing import Any

from .schemas import Confidence, Evidence


def aggregate_evidence(result: dict[str, Any]) -> list[Evidence]:
    evidence = result.get("evidence", [])
    if not evidence:
        return [
            Evidence(
                evidence_id="ev_generated_01",
                type="statistic",
                geometry=None,
                label="No explicit evidence provided",
                source_tool="evidence_aggregator",
                confidence=0.5,
                safe_display={"summary": "Default evidence placeholder"},
            )
        ]
    normalized: list[Evidence] = []
    for item in evidence:
        if isinstance(item, Evidence):
            normalized.append(item)
            continue
        normalized.append(
            Evidence(
                evidence_id=str(item.get("evidence_id", "ev_anon")),
                type=item.get("type", "statistic"),
                geometry=item.get("geometry"),
                label=item.get("label", "Evidence"),
                source_tool=item.get("source_tool", "unknown_tool"),
                confidence=float(item.get("confidence", 0.5)),
                safe_display=item.get("safe_display"),
            )
        )
    return normalized


def build_report_evidence(result: dict[str, Any]) -> list[Evidence]:
    return aggregate_evidence(result)
