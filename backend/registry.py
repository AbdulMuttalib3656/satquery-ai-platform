from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any


@dataclass
class ModelSpec:
    name: str
    kind: str
    version: str
    status: str = "ready"
    safe_parameters: dict[str, Any] = field(default_factory=dict)
    task: str = ""
    modality: str = ""
    checkpoint: str | None = None
    adaptation_dataset: str | None = None
    adaptation_method: str | None = None
    evaluation_metrics: dict[str, Any] = field(default_factory=dict)


class ModelRegistry:
    def __init__(self):
        self._models: dict[str, ModelSpec] = {}

    def register(self, model: ModelSpec) -> None:
        self._models[model.name] = model

    def get(self, name: str) -> ModelSpec | None:
        return self._models.get(name)

    def list(self) -> list[ModelSpec]:
        return list(self._models.values())


@dataclass
class ToolSpec:
    name: str
    kind: str
    version: str
    description: str = ""


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, tool: ToolSpec) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def list(self) -> list[ToolSpec]:
        return list(self._tools.values())


_ADAPTER_CHECKPOINT = Path("models/checkpoints/bigearthnet_adapter.npz")
_ADAPTER_METRICS_PATH = Path("evaluation/results/bigearthnet_adapter_metrics.json")
_FALLBACK_METRICS_PATH = Path("data/processed/bigearthnet_adapter_metrics.json")
_adapter_metrics: dict[str, Any] = {}
if _ADAPTER_METRICS_PATH.exists():
    _adapter_metrics = json.loads(_ADAPTER_METRICS_PATH.read_text(encoding="utf-8"))
elif _FALLBACK_METRICS_PATH.exists():
    _adapter_metrics = json.loads(_FALLBACK_METRICS_PATH.read_text(encoding="utf-8"))

DEFAULT_MODEL_REGISTRY = ModelRegistry()
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="deterministic_raster_baseline",
        kind="local_spectral_and_geospatial_engine",
        version="1.0.0",
        status="ready",
        task="NDVI/NDWI, change detection, optical–SAR fusion",
        modality="GeoTIFF / multispectral / RGB / SAR",
        adaptation_dataset="Sentinel-2 L2A (NYC)",
        adaptation_method="Physics-based reflectance indices + adaptive thresholding + BFS hotspot extraction",
    )
)
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="bigearthnet_spectral_adapter",
        kind="lightweight_multilabel_visual_adapter",
        version="0.2.0",
        status="ready" if _ADAPTER_CHECKPOINT.exists() else "not_produced",
        task="remote-sensing land-cover adaptation",
        modality="multispectral / RGB patch",
        checkpoint=str(_ADAPTER_CHECKPOINT).replace("\\", "/"),
        adaptation_dataset="BigEarthNet official sample (spatial CV)",
        adaptation_method="L2-regularized logistic classifier on spectral + spatial features",
        evaluation_metrics=_adapter_metrics,
    )
)
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="task_router",
        kind="task_classifier",
        version="1.0.0",
        status="ready",
        task="intent + modality task routing",
        modality="text + raster metadata",
    )
)
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="geochat",
        kind="remote_sensing_vlm_slot",
        version="adapter-interface-v1",
        status="planned_external",
        task="captioning / VQA / visual grounding",
        modality="optical / multispectral",
    )
)
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="change_adapter",
        kind="change_vlm_slot",
        version="adapter-interface-v1",
        status="planned_external",
        task="learned temporal change-VQA",
        modality="bi-temporal optical pair",
    )
)
DEFAULT_MODEL_REGISTRY.register(
    ModelSpec(
        name="optical_sar_fusion",
        kind="multimodal_vlm_slot",
        version="adapter-interface-v1",
        status="planned_external",
        task="learned cross-modal fusion",
        modality="optical + SAR",
    )
)

DEFAULT_TOOL_REGISTRY = ToolRegistry()
DEFAULT_TOOL_REGISTRY.register(ToolSpec(name="task_router", kind="routing", version="1.0.0", description="Deterministic query + modality task router."))
DEFAULT_TOOL_REGISTRY.register(ToolSpec(name="real_raster_analyzer", kind="raster_analysis", version="1.0.0", description="GeoTIFF/RGB spectral indices, change detection, hotspot BFS, and optical–SAR fusion."))
DEFAULT_TOOL_REGISTRY.register(ToolSpec(name="overlay_renderer", kind="visualization", version="1.0.0", description="Generates NDVI, NDWI, land-cover, change heatmap, hotspot bbox, and SAR fusion overlays."))
DEFAULT_TOOL_REGISTRY.register(ToolSpec(name="capability_guard", kind="safety", version="1.0.0", description="Honest refusal layer for unsupported instance-counting or exact-geolocation queries."))
DEFAULT_TOOL_REGISTRY.register(ToolSpec(name="evidence_aggregator", kind="evidence", version="1.0.0", description="Normalizes structured evidence, geometry, and trace events."))
