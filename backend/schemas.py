from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ImageInput(BaseModel):
    model_config = ConfigDict(extra="allow")

    client_id: str = Field(..., min_length=1)
    modality: Literal["optical", "sar"]
    acquisition_time: str | None = None
    filename: str | None = None
    checksum: str | None = None
    width: int | None = None
    height: int | None = None
    bands: int | None = None
    crs: str | None = None


class Confidence(BaseModel):
    model_config = ConfigDict(extra="allow")

    score: float = Field(..., ge=0.0, le=1.0)
    level: Literal["low", "medium", "high"]
    factors: list[str] = Field(default_factory=list)


class Evidence(BaseModel):
    model_config = ConfigDict(extra="allow")

    evidence_id: str
    type: Literal["bbox", "polygon", "raster_overlay", "text_span", "statistic"]
    geometry: dict[str, Any] | None = None
    label: str
    source_tool: str
    confidence: float = Field(..., ge=0.0, le=1.0)
    safe_display: dict[str, Any] | None = None


class ExecutionTraceEvent(BaseModel):
    model_config = ConfigDict(extra="allow")

    sequence: int
    timestamp: str
    stage: str
    status: str
    tool: str
    model: str
    duration_ms: int
    safe_parameters: dict[str, Any] = Field(default_factory=dict)
    output_summary: str


class VisualOutput(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: str
    type: Literal["image", "raster_overlay", "bbox_layer", "polygon_layer"]
    uri: str
    crs: str | None = None
    bounds: list[float] | None = None
    legend: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AnalysisOptions(BaseModel):
    model_config = ConfigDict(extra="allow")

    include_report: bool = False


class AnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    api_version: Literal["v1"] = "v1"
    query: str = Field(..., min_length=1)
    images: list[ImageInput] = Field(default_factory=list)
    options: AnalysisOptions | dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_request(self):
        if not self.images:
            raise ValueError("At least one image is required.")
        if len(self.images) > 2:
            raise ValueError("Only up to two images are supported.")

        query = self.query.lower()
        is_change_query = any(tok in query for tok in ("change", "changed", "diff", "before and after", "compare these two"))
        if is_change_query:
            if len(self.images) != 2:
                raise ValueError("Change analysis requires exactly two images.")
            for image in self.images:
                if not image.acquisition_time:
                    raise ValueError("TEMPORAL_METADATA_REQUIRED")

        if not isinstance(self.options, AnalysisOptions):
            self.options = AnalysisOptions.model_validate(self.options)
        return self


class JobResult(BaseModel):
    model_config = ConfigDict(extra="allow")

    task: str
    answer: str
    confidence: Confidence
    evidence: list[Evidence] = Field(default_factory=list)
    visual_outputs: list[VisualOutput] = Field(default_factory=list)
    execution_trace: list[ExecutionTraceEvent] = Field(default_factory=list)
    analysis_mode: str | None = None
    metadata: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int | None = None


class JobStatusResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    job_id: str
    status: str
    api_version: str = "v1"
    result: JobResult | None = None
    errors: list[str] = Field(default_factory=list)


class JobAcceptedResponse(BaseModel):
    model_config = ConfigDict(extra="allow")

    job_id: str
    status: Literal["accepted"] = "accepted"
    api_version: Literal["v1"] = "v1"


class Report(BaseModel):
    model_config = ConfigDict(extra="allow")

    query: str
    selected_task: str
    model_name: str
    safe_parameters: dict[str, Any] = Field(default_factory=dict)
    answer: str
    confidence: Confidence
    evidence: list[Evidence] = Field(default_factory=list)
    visual_outputs: list[VisualOutput] = Field(default_factory=list)
    execution_trace: list[ExecutionTraceEvent] = Field(default_factory=list)
    metadata: list[dict[str, Any]] = Field(default_factory=list)
    metrics: dict[str, Any] = Field(default_factory=dict)
    latency_ms: int | None = None
    evaluation_disclaimer: str | None = None
