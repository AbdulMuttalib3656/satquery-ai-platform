import pytest
from pydantic import ValidationError

from backend.schemas import AnalysisRequest, ImageInput


def test_analysis_request_requires_temporal_metadata_for_change_task():
    with pytest.raises(ValidationError):
        AnalysisRequest(
            query="What changed?",
            images=[
                ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
            ],
        )


def test_analysis_request_accepts_valid_change_request():
    request = AnalysisRequest(
        query="What changed between these two dates?",
        images=[
            ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
            ImageInput(client_id="t2", modality="optical", acquisition_time="2025-06-01T00:00:00Z"),
        ],
        options={"include_report": True},
    )
    assert request.api_version == "v1"
    assert request.images[1].client_id == "t2"
