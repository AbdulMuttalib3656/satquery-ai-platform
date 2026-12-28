import json
from pathlib import Path

from fastapi.testclient import TestClient

from backend.geospatial import inspect_raster
import backend.main as main_mod
from backend.routing import route_request
from backend.schemas import AnalysisRequest, ImageInput

ROOT = Path(__file__).parents[1]
ASSETS = ROOT / "frontend" / "demo-assets"
S2_TIF = ASSETS / "sentinel2-urban-multispectral.tif"
S2_OPT = ASSETS / "optical.png"
S1_SAR = ASSETS / "sar.png"
CHG_T1 = ASSETS / "change-before.jpg"
CHG_T2 = ASSETS / "change-after.jpg"


def test_sentinel2_geotiff_metadata_extracted():
    metadata = inspect_raster(S2_TIF)
    assert metadata["format"] == "GeoTIFF"
    assert metadata["bands"] == 4
    assert metadata["crs"] == "EPSG:32618"
    assert metadata["width"] > 0 and metadata["height"] > 0
    assert metadata["valid_pixel_ratio"] > 0.5


def test_real_multispectral_pipeline_and_artifacts(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "JOB_ROOT", tmp_path)
    client = TestClient(main_mod.app)
    request = {
        "query": "Describe the major land-cover elements visible in this image.",
        "images": [{"client_id": "s2", "modality": "optical", "source": "Sentinel-2 L2A"}],
        "options": {"include_report": True},
    }
    resp = client.post(
        "/api/v1/analysis/jobs",
        data={"request": json.dumps(request)},
        files=[("files", (S2_TIF.name, S2_TIF.read_bytes(), "image/tiff"))],
    )
    assert resp.status_code == 200, resp.text
    job_id = resp.json()["job_id"]

    res = client.get(f"/api/v1/analysis/jobs/{job_id}")
    assert res.status_code == 200, res.text
    body = res.json()["result"]
    assert body["analysis_mode"] == "real_multispectral_analysis"
    assert body["metrics"]["ndvi_mean"] is not None
    assert body["metrics"]["ndwi_mean"] is not None
    assert len(body["visual_outputs"]) == 4

    # Verify artifact endpoint serves real PNG overlays
    first_uri = body["visual_outputs"][0]["uri"]
    art_resp = client.get(first_uri)
    assert art_resp.status_code == 200
    assert art_resp.headers["content-type"] == "image/png"
    assert art_resp.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_real_change_detection_hotspots_and_report(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "JOB_ROOT", tmp_path)
    client = TestClient(main_mod.app)
    request = {
        "query": "What changed between these two dates, and where did the change occur?",
        "images": [
            {"client_id": "t1", "modality": "optical", "acquisition_time": "2025-08-19T00:00:00Z"},
            {"client_id": "t2", "modality": "optical", "acquisition_time": "2026-08-30T00:00:00Z"},
        ],
        "options": {"include_report": True},
    }
    resp = client.post(
        "/api/v1/analysis/jobs",
        data={"request": json.dumps(request)},
        files=[
            ("files", (CHG_T1.name, CHG_T1.read_bytes(), "image/jpeg")),
            ("files", (CHG_T2.name, CHG_T2.read_bytes(), "image/jpeg")),
        ],
    )
    assert resp.status_code == 200, resp.text
    job_id = resp.json()["job_id"]
    body = client.get(f"/api/v1/analysis/jobs/{job_id}").json()["result"]
    assert body["task"] == "change_vqa"
    assert body["analysis_mode"] == "real_pixel_difference"
    assert body["metrics"]["changed_fraction"] > 0.0
    assert len(body["visual_outputs"]) == 2
    assert len(body["execution_trace"]) >= 3

    report = client.get(f"/api/v1/analysis/jobs/{job_id}/report").json()
    assert report["query"] == request["query"]
    assert report["metadata"][0]["modality"] == "optical"


def test_optical_sar_fusion_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(main_mod, "JOB_ROOT", tmp_path)
    client = TestClient(main_mod.app)
    request = {
        "query": "Use the optical and SAR images together to identify built-up and water-covered regions.",
        "images": [
            {"client_id": "opt", "modality": "optical", "acquisition_time": "2018-05-02T00:00:00Z"},
            {"client_id": "sar", "modality": "sar", "acquisition_time": "2018-05-02T00:00:00Z"},
        ],
    }
    resp = client.post(
        "/api/v1/analysis/jobs",
        data={"request": json.dumps(request)},
        files=[
            ("files", (S2_OPT.name, S2_OPT.read_bytes(), "image/png")),
            ("files", (S1_SAR.name, S1_SAR.read_bytes(), "image/png")),
        ],
    )
    assert resp.status_code == 200
    job_id = resp.json()["job_id"]
    body = client.get(f"/api/v1/analysis/jobs/{job_id}").json()["result"]
    assert body["task"] == "optical_sar_analysis"
    assert body["analysis_mode"] == "real_optical_sar_fusion"
    assert "cross_modal_correlation" in body["metrics"]
    assert len(body["visual_outputs"]) == 2


def test_capability_guard_refuses_counting():
    unsupported = AnalysisRequest(
        query="How many individual buildings are visible?",
        images=[ImageInput(client_id="sample", modality="optical")],
    )
    result = route_request(unsupported, [str(S2_OPT)])
    assert result["analysis_mode"] == "unsupported_capability"
    assert result["confidence"].score == 0.0
    assert "Unsupported query" in result["answer"]


def test_benchmarks_endpoint_serves_real_metrics():
    client = TestClient(main_mod.app)
    resp = client.get("/api/v1/benchmarks")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["routing"]["total_queries_evaluated"] > 1000
    assert "api_latency" in payload
