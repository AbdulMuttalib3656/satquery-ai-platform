from backend.confidence import estimate_confidence
from backend.evidence import aggregate_evidence
from backend.routing import route_request
from backend.schemas import AnalysisRequest, ImageInput


def test_aggregate_evidence_returns_structured_items():
    request = AnalysisRequest(
        query="What changed between these two dates?",
        images=[
            ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
            ImageInput(client_id="t2", modality="optical", acquisition_time="2025-06-01T00:00:00Z"),
        ],
    )
    result = route_request(request)
    evidence = aggregate_evidence(result)
    assert evidence
    assert evidence[0].label
    assert evidence[0].confidence >= 0.0


def test_estimate_confidence_generates_safe_score():
    request = AnalysisRequest(
        query="Use the optical and SAR images together to identify built-up and water-covered regions.",
        images=[
            ImageInput(client_id="opt", modality="optical"),
            ImageInput(client_id="sar", modality="sar"),
        ],
    )
    result = route_request(request)
    confidence = estimate_confidence(result)
    assert 0.0 <= confidence.score <= 1.0
    assert confidence.level in {"low", "medium", "high"}
    assert confidence.factors
