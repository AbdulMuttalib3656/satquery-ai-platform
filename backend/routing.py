from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import time
from typing import Any

from .adaptation import CHECKPOINT
from .registry import DEFAULT_MODEL_REGISTRY, DEFAULT_TOOL_REGISTRY
from .schemas import AnalysisRequest, Confidence, ExecutionTraceEvent


_CHANGE_TOKENS = (
    "change",
    "changed",
    "changes",
    "diff",
    "difference",
    "before and after",
    "between these two",
    "between the two",
    "earlier and later",
    "compare",
    "increase",
    "increased",
    "decrease",
    "decreased",
    "expand",
    "expanded",
    "disappear",
    "disappeared",
    "appear",
    "appeared",
    "new construction",
)

_CAPTION_TOKENS = (
    "describe",
    "caption",
    "summarize",
    "summary",
    "overview",
)

_GROUNDING_TOKENS = (
    "where is",
    "where are",
    "locate",
    "highlight",
    "ground ",
    "bounding",
    "situated",
    "closest to",
    "positioned",
    "bbox",
)

_SPATIAL_CUES = (
    "top",
    "bottom",
    "left",
    "right",
    "middle",
    "center",
    "corner",
    "edge",
    "upper",
    "lower",
    "side",
    "near the",
    "next to",
)


def classify_task(request: AnalysisRequest) -> str:
    query = request.query.lower().strip()
    if len(request.images) == 2 and any(img.modality == "sar" for img in request.images):
        return "optical_sar_analysis"
    if len(request.images) == 2 and any(tok in query for tok in _CHANGE_TOKENS):
        return "change_vqa"
    if len(request.images) == 1:
        if any(tok in query for tok in _GROUNDING_TOKENS):
            return "grounding"
        if any(tok in query for tok in _CAPTION_TOKENS):
            return "captioning"
        # Declarative referring expressions (no question mark) with spatial cues
        if (
            not query.endswith("?")
            and query.startswith(("the ", "a ", "an ", "another "))
            and any(cue in query for cue in _SPATIAL_CUES)
        ):
            return "grounding"
    return "vqa"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def route_request(
    request: AnalysisRequest,
    image_paths: list[str] | None = None,
    artifact_dir: Path | None = None,
    job_id: str | None = None,
) -> dict[str, Any]:
    t_route = time.perf_counter()
    task = classify_task(request)
    route_ms = int(round((time.perf_counter() - t_route) * 1000))

    if image_paths:
        from .geospatial import analyze_real_images

        t_total = time.perf_counter()
        use_adapted_model = (
            CHECKPOINT.exists()
            and len(image_paths) == 1
            and any(
                "Earth Search" in str(image.model_extra.get("source", ""))
                or "Sentinel-2 L2A" in str(image.model_extra.get("source", ""))
                for image in request.images
            )
            and not image_paths[0].lower().endswith((".tif", ".tiff"))
        )
        real_result = analyze_real_images(
            task,
            request.query,
            image_paths,
            use_adapted_model=use_adapted_model,
            artifact_dir=artifact_dir,
        )
        score = float(real_result.pop("confidence_score"))
        stage_timings = real_result.pop("stage_timings", [])

        # Attach artifact URIs for frontend rendering
        raw_visuals = real_result.get("visual_outputs", [])
        bound_visuals: list[dict[str, Any]] = []
        primary_meta = real_result.get("metadata", [{}])[0] if real_result.get("metadata") else {}
        for vis in raw_visuals:
            filename = vis.get("filename")
            uri = f"/api/v1/analysis/jobs/{job_id}/artifacts/{filename}" if (job_id and filename) else f"/artifacts/{filename}"
            bound_visuals.append({
                "id": vis["id"],
                "type": vis["type"],
                "uri": uri,
                "crs": primary_meta.get("crs"),
                "bounds": primary_meta.get("bounds"),
                "legend": vis.get("legend"),
                "metadata": vis.get("metadata", {}),
            })
        real_result["visual_outputs"] = bound_visuals
        real_result["task"] = task

        level = "high" if score >= 0.85 else "medium" if score >= 0.6 else "low"
        factors = ["measured_pixel_statistics", "input_quality"]
        if real_result.get("analysis_mode") == "real_multispectral_analysis":
            factors.append("calibrated_reflectance_bands")
        elif real_result.get("analysis_mode") == "real_pixel_difference":
            factors.append("spatial_hotspot_extraction")
        elif real_result.get("analysis_mode") == "real_optical_sar_fusion":
            factors.append("cross_modal_alignment")
        elif real_result.get("analysis_mode") == "unsupported_capability":
            factors = ["capability_boundary_guard"]
        real_result["confidence"] = Confidence(score=score, level=level, factors=factors)

        active_model = (
            "bigearthnet_spectral_adapter"
            if any(item.get("source_tool") == "bigearthnet_spectral_adapter" for item in real_result.get("evidence", []))
            else "deterministic_raster_baseline"
        )
        now = _now_iso()
        trace: list[ExecutionTraceEvent] = [
            ExecutionTraceEvent(
                sequence=1,
                timestamp=now,
                stage="task_routing",
                status="success",
                tool="task_router",
                model="task_router",
                duration_ms=route_ms,
                safe_parameters={"task": task, "image_count": len(image_paths), "modalities": [img.modality for img in request.images]},
                output_summary=f"Classified request as '{task}' from query and modality metadata.",
            )
        ]
        for idx, st in enumerate(stage_timings, start=2):
            trace.append(
                ExecutionTraceEvent(
                    sequence=idx,
                    timestamp=now,
                    stage=st["stage"],
                    status="success",
                    tool=real_result.get("evidence", [{}])[0].get("source_tool", "real_raster_analyzer"),
                    model=active_model,
                    duration_ms=int(st["duration_ms"]),
                    safe_parameters={"task": task, "analysis_mode": real_result["analysis_mode"]},
                    output_summary=st["summary"],
                )
            )
        total_ms = int(round((time.perf_counter() - t_total) * 1000)) + route_ms
        trace.append(
            ExecutionTraceEvent(
                sequence=len(trace) + 1,
                timestamp=now,
                stage="evidence_aggregation",
                status="success",
                tool="evidence_aggregator",
                model=active_model,
                duration_ms=0,
                safe_parameters={"evidence_count": len(real_result.get("evidence", [])), "visual_count": len(bound_visuals)},
                output_summary=f"Packaged {len(real_result.get('evidence', []))} evidence item(s) and {len(bound_visuals)} visual overlay(s).",
            )
        )
        real_result["execution_trace"] = trace
        real_result["latency_ms"] = total_ms
        return real_result

    # Deterministic contract fallback for unit tests / requests with no uploaded files
    model = DEFAULT_MODEL_REGISTRY.get("geochat")
    tool = DEFAULT_TOOL_REGISTRY.get("mock_specialist")
    now = _now_iso()

    if task == "change_vqa":
        return {
            "task": task,
            "answer": "Deterministic contract mode (no raster uploaded): detected bi-temporal change request.",
            "confidence": Confidence(score=0.91, level="high", factors=["contract_mode", "temporal_metadata_present"]),
            "evidence": [
                {
                    "evidence_id": "ev_change_01",
                    "type": "bbox",
                    "geometry": {"type": "Polygon", "coordinates": [[[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8], [0.2, 0.2]]]},
                    "label": "Contract-mode change hotspot",
                    "source_tool": "change_adapter",
                    "confidence": 0.91,
                    "safe_display": {"mode": "contract_fixture"},
                }
            ],
            "visual_outputs": [],
            "execution_trace": [
                ExecutionTraceEvent(
                    sequence=1,
                    timestamp=now,
                    stage="routing",
                    status="complete",
                    tool=tool.name if tool else "mock_specialist",
                    model=model.name if model else "geochat",
                    duration_ms=route_ms,
                    safe_parameters={"task": task},
                    output_summary="Detected temporal change request and selected change_vqa pipeline.",
                )
            ],
            "analysis_mode": "contract_fixture",
            "metrics": {},
            "latency_ms": route_ms,
        }

    if task == "optical_sar_analysis":
        return {
            "task": task,
            "answer": "Deterministic contract mode (no raster uploaded): detected optical + SAR multimodal request.",
            "confidence": Confidence(score=0.87, level="high", factors=["contract_mode", "multimodal_pair"]),
            "evidence": [
                {
                    "evidence_id": "ev_fusion_01",
                    "type": "polygon",
                    "geometry": {"type": "Polygon", "coordinates": [[[0.1, 0.1], [0.7, 0.1], [0.7, 0.7], [0.1, 0.7], [0.1, 0.1]]]},
                    "label": "Contract-mode optical/SAR region",
                    "source_tool": "optical_sar_fusion",
                    "confidence": 0.87,
                    "safe_display": {"mode": "contract_fixture"},
                }
            ],
            "visual_outputs": [],
            "execution_trace": [
                ExecutionTraceEvent(
                    sequence=1,
                    timestamp=now,
                    stage="routing",
                    status="complete",
                    tool=tool.name if tool else "mock_specialist",
                    model=model.name if model else "geochat",
                    duration_ms=route_ms,
                    safe_parameters={"task": task, "modalities": ["optical", "sar"]},
                    output_summary="Detected optical + SAR input and selected multimodal fusion path.",
                )
            ],
            "analysis_mode": "contract_fixture",
            "metrics": {},
            "latency_ms": route_ms,
        }

    return {
        "task": task,
        "answer": "Deterministic contract mode (no raster uploaded): single-image scene query routed.",
        "confidence": Confidence(score=0.82, level="medium", factors=["contract_mode"]),
        "evidence": [
            {
                "evidence_id": "ev_vqa_01",
                "type": "text_span",
                "geometry": None,
                "label": "Contract-mode scene summary",
                "source_tool": "geochat",
                "confidence": 0.82,
                "safe_display": {"text": "contract_fixture"},
            }
        ],
        "visual_outputs": [],
        "execution_trace": [
            ExecutionTraceEvent(
                sequence=1,
                timestamp=now,
                stage="routing",
                status="complete",
                tool=tool.name if tool else "mock_specialist",
                model=model.name if model else "geochat",
                duration_ms=route_ms,
                safe_parameters={"task": task},
                output_summary="Selected single-image VQA path in contract fixture mode.",
            )
        ],
        "analysis_mode": "contract_fixture",
        "metrics": {},
        "latency_ms": route_ms,
    }
