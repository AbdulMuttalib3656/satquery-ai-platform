from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import UnidentifiedImageError

from .confidence import estimate_confidence
from .evidence import aggregate_evidence
from .jobs import JobStore, generate_job_id
from .registry import DEFAULT_MODEL_REGISTRY, DEFAULT_TOOL_REGISTRY
from .routing import route_request
from .schemas import (
    AnalysisRequest,
    JobAcceptedResponse,
    JobStatusResponse,
    Report,
)
from .security import safe_join, validate_upload
from .trace import build_execution_trace

ROOT_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT_DIR / "frontend"
JOB_ROOT = Path(os.environ.get("SATQUERY_JOB_ROOT", str(ROOT_DIR / "data" / "generated" / "jobs")))
BENCHMARK_RESULTS_PATH = ROOT_DIR / "evaluation" / "results" / "benchmarks.json"
MAX_JOBS = max(5, int(os.environ.get("SATQUERY_MAX_JOBS", "25")))
_DEFAULT_ORIGINS = [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:8080",
    "http://localhost:8080",
]
_EXTRA_ORIGINS = [o.strip() for o in os.environ.get("SATQUERY_CORS_ORIGINS", "").split(",") if o.strip()]

app = FastAPI(
    title="SATQUERY AI",
    version="1.0.0",
    description="Geospatial remote-sensing analysis platform with spectral indices, bi-temporal change detection, optical–SAR fusion, and reproducible benchmarks.",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(dict.fromkeys(_DEFAULT_ORIGINS + _EXTRA_ORIGINS)),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
job_store = JobStore(max_jobs=MAX_JOBS)


def enrich_metadata(request: AnalysisRequest, raster_metadata: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for index, metadata in enumerate(raster_metadata):
        descriptor = request.images[index] if index < len(request.images) else None
        enriched.append({
            **metadata,
            "client_id": descriptor.client_id if descriptor else None,
            "modality": descriptor.modality if descriptor else None,
            "acquisition_time": descriptor.acquisition_time if descriptor else None,
            "source": descriptor.model_extra.get("source") if descriptor else None,
        })
    return enriched


def _execute_job(job_id: str) -> dict[str, Any]:
    job = job_store.get(job_id)
    if job.status == "completed" and job.result:
        return job.result

    request = job.request
    try:
        route_result = route_request(
            request,
            job.file_paths if job.file_paths else None,
            artifact_dir=job.artifact_dir,
            job_id=job_id,
        )
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        job_store.set_status(job_id, "failed")
        raise HTTPException(
            status_code=422,
            detail={"error": {"code": "INVALID_RASTER", "message": f"Uploaded raster could not be decoded: {exc}", "details": {}, "request_id": job_id}},
        ) from exc
    evidence = aggregate_evidence(route_result)
    confidence = estimate_confidence(route_result)
    trace = route_result.get("execution_trace") or build_execution_trace(request, route_result["task"])
    enriched_metadata = enrich_metadata(request, route_result.get("metadata", []))
    result = {
        "task": route_result["task"],
        "answer": route_result["answer"],
        "confidence": confidence,
        "evidence": evidence,
        "visual_outputs": route_result.get("visual_outputs", []),
        "execution_trace": trace,
        "analysis_mode": route_result.get("analysis_mode"),
        "metadata": enriched_metadata,
        "metrics": route_result.get("metrics", {}),
        "latency_ms": route_result.get("latency_ms"),
    }
    job_store.update_result(job_id, result)
    job_store.set_status(job_id, "completed")
    return result


@app.get("/api/v1/health/live")
def live() -> dict[str, str]:
    return {"status": "ok", "version": "1.0.0"}


@app.get("/api/v1/health/ready")
def ready() -> dict[str, Any]:
    return {
        "status": "ready",
        "version": "1.0.0",
        "models": [
            {
                "name": model.name,
                "status": model.status,
                "version": model.version,
                "kind": model.kind,
                "task": model.task,
                "modality": model.modality,
                "checkpoint": model.checkpoint,
                "adaptation_dataset": model.adaptation_dataset,
                "adaptation_method": model.adaptation_method,
                "evaluation_metrics": model.evaluation_metrics,
            }
            for model in DEFAULT_MODEL_REGISTRY.list()
        ],
        "tools": [
            {"name": tool.name, "kind": tool.kind, "version": tool.version, "description": tool.description}
            for tool in DEFAULT_TOOL_REGISTRY.list()
        ],
        "benchmarks_available": BENCHMARK_RESULTS_PATH.exists(),
    }


@app.get("/api/v1/benchmarks")
def get_benchmarks() -> dict[str, Any]:
    if not BENCHMARK_RESULTS_PATH.exists():
        raise HTTPException(status_code=404, detail="Benchmark results have not been generated yet.")
    return json.loads(BENCHMARK_RESULTS_PATH.read_text(encoding="utf-8"))


@app.get("/api/v1/analysis/jobs")
def list_analysis_jobs() -> dict[str, Any]:
    jobs = job_store.list()
    return {
        "count": len(jobs),
        "jobs": [
            {
                "job_id": j.job_id,
                "status": j.status,
                "created_at": j.created_at,
                "task": j.result.get("task") if j.result else None,
                "analysis_mode": j.result.get("analysis_mode") if j.result else None,
                "latency_ms": j.result.get("latency_ms") if j.result else None,
            }
            for j in reversed(jobs)
        ],
    }


@app.post("/api/v1/analysis/jobs", response_model=JobAcceptedResponse)
def create_analysis_job(
    request: str = Form(...),
    files: list[UploadFile] = File(default_factory=list),
) -> JobAcceptedResponse:
    try:
        payload = json.loads(request)
        parsed = AnalysisRequest.model_validate(payload)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"error": {"code": "INVALID_PARAMETER", "message": str(exc), "details": {}, "request_id": "req_invalid"}},
        ) from exc

    job_id = generate_job_id()
    job_dir = JOB_ROOT / job_id
    artifact_dir = job_dir / "artifacts"
    job_dir.mkdir(parents=True, exist_ok=True)
    validated_files: list[dict[str, Any]] = []
    for index, upload in enumerate(files):
        try:
            file_bytes = upload.file.read() if upload.file else b""
            meta = validate_upload(file_bytes, upload.filename or "unknown.bin")
            safe_path = safe_join(str(job_dir), f"{index}_{meta['filename']}")
            Path(safe_path).write_bytes(file_bytes)
            validated_files.append({"path": safe_path, **meta})
        except ValueError as exc:
            raise HTTPException(
                status_code=400,
                detail={"error": {"code": str(exc), "message": "Upload validation failed.", "details": {}, "request_id": "req_upload"}},
            ) from exc

    if not parsed.images:
        raise HTTPException(
            status_code=400,
            detail={"error": {"code": "INVALID_PARAMETER", "message": "At least one image descriptor is required.", "details": {}, "request_id": "req_images"}},
        )
    job_store.create_job(
        job_id,
        "accepted",
        request=parsed,
        file_paths=[item["path"] for item in validated_files],
        artifact_dir=artifact_dir,
    )
    return JobAcceptedResponse(job_id=job_id, status="accepted", api_version="v1")


@app.get("/api/v1/analysis/jobs/{job_id}/details")
def get_analysis_job_details(job_id: str) -> dict[str, Any]:
    try:
        job = job_store.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Job not found") from exc
    result = _execute_job(job_id)
    return {
        "job_id": job_id,
        "status": job.status,
        "created_at": job.created_at,
        "task": result["task"],
        "result": result,
    }


@app.get("/api/v1/analysis/jobs/{job_id}", response_model=JobStatusResponse)
def get_analysis_job(job_id: str) -> JobStatusResponse:
    try:
        job_store.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Job not found") from exc
    result = _execute_job(job_id)
    return JobStatusResponse(
        job_id=job_id,
        status="completed",
        api_version="v1",
        result=result,
        errors=[],
    )


@app.get("/api/v1/analysis/jobs/{job_id}/artifacts/{filename}")
def get_job_artifact(job_id: str, filename: str) -> FileResponse:
    try:
        job = job_store.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Job not found") from exc
    if job.artifact_dir is None:
        raise HTTPException(status_code=404, detail="No artifacts for this job")
    try:
        artifact_path = Path(safe_join(str(job.artifact_dir), filename))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid artifact path") from exc
    if not artifact_path.exists() or not artifact_path.is_file():
        raise HTTPException(status_code=404, detail="Artifact not found")
    return FileResponse(artifact_path, media_type="image/png")


@app.get("/api/v1/analysis/jobs/{job_id}/report")
def get_analysis_report(job_id: str) -> Report:
    try:
        job = job_store.get(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Job not found") from exc
    result = _execute_job(job_id)
    request = job.request
    return Report(
        query=request.query,
        selected_task=result["task"],
        model_name="deterministic_raster_baseline" if job.file_paths else "geochat",
        safe_parameters={
            "task": result["task"],
            "include_report": True,
            "image_count": len(request.images),
            "analysis_mode": result.get("analysis_mode"),
        },
        answer=result["answer"],
        confidence=result["confidence"],
        evidence=result["evidence"],
        visual_outputs=result["visual_outputs"],
        execution_trace=result["execution_trace"],
        metadata=result["metadata"],
        metrics=result.get("metrics", {}),
        latency_ms=result.get("latency_ms"),
        evaluation_disclaimer=(
            "Measured from local raster spectral physics and pixel statistics; not a generative VLM inference."
            if job.file_paths
            else "Contract fixture response (no raster uploaded)."
        ),
    )


# Serve the frontend workspace directly on the same origin for seamless local & Docker runs
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
