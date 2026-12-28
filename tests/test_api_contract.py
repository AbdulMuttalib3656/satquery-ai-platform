from io import BytesIO
import json

from fastapi.testclient import TestClient
from PIL import Image

import backend.main as main_mod


def _make_png(color: tuple[int, int, int]) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (32, 32), color=color).save(buf, format="PNG")
    return buf.getvalue()


def test_health_endpoints():
    client = TestClient(main_mod.app)
    assert client.get("/api/v1/health/live").status_code == 200
    assert client.get("/api/v1/health/ready").status_code == 200


def test_analysis_job_accepts_and_returns_result(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "JOB_ROOT", tmp_path)
    client = TestClient(main_mod.app)
    request = {
        "query": "What changed between these two dates?",
        "images": [
            {
                "client_id": "t1",
                "modality": "optical",
                "acquisition_time": "2025-01-01T00:00:00Z",
            },
            {
                "client_id": "t2",
                "modality": "optical",
                "acquisition_time": "2025-06-01T00:00:00Z",
            },
        ],
        "options": {"include_report": True},
    }
    response = client.post(
        "/api/v1/analysis/jobs",
        data={"request": json.dumps(request)},
        files=[
            ("files", ("t1.png", _make_png((80, 90, 70)), "image/png")),
            ("files", ("t2.png", _make_png((60, 150, 75)), "image/png")),
        ],
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "accepted"
    assert body["api_version"] == "v1"
    job_id = body["job_id"]

    result = client.get(f"/api/v1/analysis/jobs/{job_id}")
    assert result.status_code == 200, result.text
    result_body = result.json()
    assert result_body["status"] == "completed"
    assert result_body["result"]["task"] == "change_vqa"
    assert "answer" in result_body["result"]
    assert result_body["result"]["confidence"]["level"] in {"low", "medium", "high"}

    report = client.get(f"/api/v1/analysis/jobs/{job_id}/report")
    assert report.status_code == 200, report.text
    assert "answer" in report.json()


def test_corrupted_png_returns_422(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "JOB_ROOT", tmp_path)
    client = TestClient(main_mod.app)
    request = {
        "query": "Describe this image.",
        "images": [{"client_id": "img", "modality": "optical"}],
    }
    resp = client.post(
        "/api/v1/analysis/jobs",
        data={"request": json.dumps(request)},
        files=[("files", ("corrupt.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 8, "image/png"))],
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    status_resp = client.get(f"/api/v1/analysis/jobs/{job_id}")
    assert status_resp.status_code == 422
    assert status_resp.json()["detail"]["error"]["code"] == "INVALID_RASTER"
