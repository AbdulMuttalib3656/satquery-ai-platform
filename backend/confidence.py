from __future__ import annotations

from typing import Any

from .schemas import Confidence


def estimate_confidence(result: dict[str, Any]) -> Confidence:
    raw_confidence = result.get("confidence")
    if hasattr(raw_confidence, "score"):
        score = float(raw_confidence.score)
    elif isinstance(raw_confidence, dict):
        score = float(raw_confidence.get("score", 0.5))
    else:
        score = 0.5
    if score < 0.0:
        score = 0.0
    if score > 1.0:
        score = 1.0

    if score >= 0.85:
        level = "high"
    elif score >= 0.6:
        level = "medium"
    else:
        level = "low"

    if hasattr(raw_confidence, "factors"):
        factors = list(raw_confidence.factors)
    elif isinstance(raw_confidence, dict):
        factors = list(raw_confidence.get("factors", []))
    else:
        factors = ["input_quality", "model_confidence"]
    if not factors:
        factors = ["input_quality", "model_confidence"]

    return Confidence(score=score, level=level, factors=factors)
