from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .schemas import AnalysisRequest, ExecutionTraceEvent


def build_execution_trace(request: AnalysisRequest, task_name: str) -> list[ExecutionTraceEvent]:
    now = datetime.now(timezone.utc).isoformat()
    return [
        ExecutionTraceEvent(
            sequence=1,
            timestamp=now,
            stage="input_validation",
            status="success",
            tool="validator",
            model="mock_validation",
            duration_ms=15,
            safe_parameters={"image_count": len(request.images), "task": task_name},
            output_summary="Validated request structure and image count.",
        ),
        ExecutionTraceEvent(
            sequence=2,
            timestamp=now,
            stage="task_classification",
            status="success",
            tool="mock_specialist",
            model="geochat",
            duration_ms=20,
            safe_parameters={"task": task_name},
            output_summary="Selected task by query analysis.",
        ),
        ExecutionTraceEvent(
            sequence=3,
            timestamp=now,
            stage="tool_selected",
            status="success",
            tool="change_adapter" if task_name == "change_vqa" else "geochat",
            model="geochat",
            duration_ms=30,
            safe_parameters={"task": task_name, "modality_summary": [img.modality for img in request.images]},
            output_summary="Selected deterministic specialist for the task.",
        ),
        ExecutionTraceEvent(
            sequence=4,
            timestamp=now,
            stage="analysis_complete",
            status="success",
            tool="evidence_aggregator",
            model="mock_eval",
            duration_ms=40,
            safe_parameters={"evidence_count": 1, "task": task_name},
            output_summary="Completed observable analysis and evidence generation.",
        ),
    ]
