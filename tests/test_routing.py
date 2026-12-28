from backend.schemas import AnalysisRequest, ImageInput
from backend.routing import classify_task, route_request


def test_single_image_vqa_routes_to_vqa():
    request = AnalysisRequest(
        query="What is in this image?",
        images=[ImageInput(client_id="img1", modality="optical")],
    )
    task = classify_task(request)
    assert task == "vqa"


def test_change_request_routes_to_change_vqa():
    request = AnalysisRequest(
        query="What changed between these two dates?",
        images=[
            ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
            ImageInput(client_id="t2", modality="optical", acquisition_time="2025-06-01T00:00:00Z"),
        ],
    )
    task = classify_task(request)
    assert task == "change_vqa"

    result = route_request(request)
    assert result["task"] == "change_vqa"
    assert "answer" in result


def test_optical_sar_pair_routes_to_multimodal_analysis():
    request = AnalysisRequest(
        query="Use the optical and SAR images together to identify built-up and water-covered regions.",
        images=[
            ImageInput(client_id="opt", modality="optical"),
            ImageInput(client_id="sar", modality="sar"),
        ],
    )
    task = classify_task(request)
    assert task == "optical_sar_analysis"
