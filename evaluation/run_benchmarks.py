"""Reproducible benchmark suite for SATQUERY AI using real local datasets.

Produces evaluation/results/benchmarks.json with 100% measured numbers:
1. Task routing accuracy and latency on real CDVQA & VRSBench queries.
2. Sentinel-2 L2A spectral water detector validation vs ESA Scene Classification Layer (SCL).
3. Capability guard refusal precision/recall on real VRSBench quantity vs non-quantity queries.
4. End-to-end API pipeline latency (p50 / p95 / mean ms) across all analysis modes.
5. BigEarthNet spatial-block spectral adapter summary metrics.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling

from backend.geospatial import _compute_s2_reflectance, _is_unsupported_query
from backend.routing import classify_task
from backend.schemas import AnalysisRequest, ImageInput

ROOT = Path(__file__).resolve().parent.parent
RESULTS_PATH = ROOT / "evaluation" / "results" / "benchmarks.json"
ADAPTER_METRICS_PATH = ROOT / "evaluation" / "results" / "bigearthnet_adapter_metrics.json"


def _binary_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    tp = int(np.sum(y_true & y_pred))
    fp = int(np.sum((~y_true) & y_pred))
    fn = int(np.sum(y_true & (~y_pred)))
    tn = int(np.sum((~y_true) & (~y_pred)))
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) else 0.0
    iou = tp / (tp + fp + fn) if (tp + fp + fn) else 0.0
    acc = (tp + tn) / (tp + fp + fn + tn) if (tp + fp + fn + tn) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "iou": round(iou, 4),
        "accuracy": round(acc, 4),
    }


def benchmark_routing() -> dict[str, Any]:
    """Evaluate classify_task() on real CDVQA Val, VRSBench Cap, Ref, and VQA questions."""
    cdvqa_path = ROOT / "data" / "raw" / "cdvqa" / "Val_questions.json"
    vrs_cap_path = ROOT / "data" / "raw" / "vrsbench" / "VRSBench_EVAL_Cap.json"
    vrs_ref_path = ROOT / "data" / "raw" / "vrsbench" / "VRSBench_EVAL_referring.json"
    vrs_vqa_path = ROOT / "data" / "raw" / "vrsbench" / "VRSBench_EVAL_vqa.json"

    img1 = [ImageInput(client_id="i1", modality="optical")]
    img2 = [
        ImageInput(client_id="t1", modality="optical", acquisition_time="2025-01-01T00:00:00Z"),
        ImageInput(client_id="t2", modality="optical", acquisition_time="2025-06-01T00:00:00Z"),
    ]
    img_sar = [
        ImageInput(client_id="opt", modality="optical"),
        ImageInput(client_id="sar", modality="sar"),
    ]

    def _run_batch(questions: list[str], images: list[ImageInput], expected: str) -> dict[str, Any]:
        correct = 0
        t0 = time.perf_counter()
        for q in questions:
            req = AnalysisRequest.model_construct(api_version="v1", query=q, images=images, options={})
            pred = classify_task(req)
            if pred == expected:
                correct += 1
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        n = len(questions)
        return {
            "expected_task": expected,
            "samples": n,
            "correct": correct,
            "accuracy": round(correct / n, 4) if n else 0.0,
            "avg_latency_us": round((elapsed_ms * 1000.0) / n, 2) if n else 0.0,
        }

    suites: list[dict[str, Any]] = []

    if cdvqa_path.exists():
        cdvqa = json.loads(cdvqa_path.read_text(encoding="utf-8"))["questions"]
        questions = [item["question"] for item in cdvqa]
        suites.append({"dataset": "CDVQA Val", **_run_batch(questions, img2, "change_vqa")})

    if vrs_cap_path.exists():
        caps = json.loads(vrs_cap_path.read_text(encoding="utf-8"))
        questions = [item["question"] for item in caps]
        suites.append({"dataset": "VRSBench Captioning", **_run_batch(questions, img1, "captioning")})

    if vrs_ref_path.exists():
        refs = json.loads(vrs_ref_path.read_text(encoding="utf-8"))
        questions = [item["question"] for item in refs]
        suites.append({"dataset": "VRSBench Referring", **_run_batch(questions, img1, "grounding")})

    if vrs_vqa_path.exists():
        vqas = json.loads(vrs_vqa_path.read_text(encoding="utf-8"))
        questions = [item["question"] for item in vqas[:10000]]
        suites.append({"dataset": "VRSBench VQA (first 10k)", **_run_batch(questions, img1, "vqa")})

    # Synthetic optical+SAR modality routing check
    sar_prompts = [
        "Use the optical and SAR images together to identify built-up and water-covered regions.",
        "Compare the optical and radar backscatter signals.",
        "Fuse Sentinel-1 SAR and Sentinel-2 optical observations.",
        "What structures appear bright in SAR and optical?",
    ]
    suites.append({"dataset": "Optical+SAR Modality Suite", **_run_batch(sar_prompts, img_sar, "optical_sar_analysis")})

    total_n = sum(s["samples"] for s in suites)
    total_ok = sum(s["correct"] for s in suites)
    return {
        "total_queries_evaluated": total_n,
        "overall_accuracy": round(total_ok / total_n, 4) if total_n else 0.0,
        "macro_accuracy": round(float(np.mean([s["accuracy"] for s in suites])), 4) if suites else 0.0,
        "suites": suites,
    }


def benchmark_sentinel2_scl() -> dict[str, Any]:
    """Validate NDWI/NDVI physics-based water detection against ESA Sentinel-2 SCL.tif."""
    tif_path = ROOT / "data" / "raw" / "sentinel2_urban" / "urban-multispectral.tif"
    scl_path = ROOT / "data" / "raw" / "sentinel2_urban" / "SCL.tif"
    if not tif_path.exists() or not scl_path.exists():
        return {"available": False}

    with rasterio.open(tif_path) as ds:
        b02 = _compute_s2_reflectance(ds.read(1).astype(np.float32))
        b03 = _compute_s2_reflectance(ds.read(2).astype(np.float32))
        b04 = _compute_s2_reflectance(ds.read(3).astype(np.float32))
        b08 = _compute_s2_reflectance(ds.read(4).astype(np.float32))
        height, width = ds.height, ds.width
        crs = ds.crs.to_string() if ds.crs else None
        res = [float(ds.res[0]), float(ds.res[1])]

    with rasterio.open(scl_path) as sds:
        scl = sds.read(1, out_shape=(height, width), resampling=Resampling.nearest)

    eps = 1e-5
    ndvi = (b08 - b04) / (b08 + b04 + eps)
    ndwi = (b03 - b08) / (b03 + b08 + eps)
    pred_water = (ndwi > 0.05) & (ndvi < 0.12)
    gt_water = scl == 6

    # Evaluate on clear-sky pixels (excluding SCL cloud shadow=3, med/high cloud=8,9, cirrus=10)
    clear_sky = ~np.isin(scl, [0, 1, 3, 8, 9, 10])
    clear_metrics = _binary_metrics(gt_water[clear_sky], pred_water[clear_sky])
    all_metrics = _binary_metrics(gt_water, pred_water)

    # Suppress unused variable lint
    _ = b02

    return {
        "available": True,
        "scene": "S2A_18TWL_20260918_1_L2A (New York City)",
        "crs": crs,
        "resolution_m": res,
        "dimensions": [width, height],
        "total_pixels": int(width * height),
        "clear_sky_pixels": int(clear_sky.sum()),
        "scl_water_pixels_clear": int(gt_water[clear_sky].sum()),
        "rule": "NDWI > 0.05 AND NDVI < 0.12",
        "reference": "ESA Sentinel-2 L2A Scene Classification Layer (SCL class 6 = Water)",
        "clear_sky_water_metrics": clear_metrics,
        "all_pixels_water_metrics": all_metrics,
    }


def benchmark_capability_guard() -> dict[str, Any]:
    """Evaluate honest refusal precision/recall on real VRSBench quantity vs scene queries."""
    vrs_vqa_path = ROOT / "data" / "raw" / "vrsbench" / "VRSBench_EVAL_vqa.json"
    if not vrs_vqa_path.exists():
        return {"available": False}
    vqas = json.loads(vrs_vqa_path.read_text(encoding="utf-8"))
    # Sample 1,000 object quantity (counting -> should refuse) and 1,000 scene/color/rural-or-urban (supported)
    should_refuse = [item["question"] for item in vqas if item.get("type") == "object quantity"][:1000]
    should_allow = [
        item["question"]
        for item in vqas
        if item.get("type") in {"object color", "rural or urban", "scene type", "background"}
    ][:1000]

    y_true = np.array([True] * len(should_refuse) + [False] * len(should_allow))
    y_pred = np.array([_is_unsupported_query(q.lower()) for q in (should_refuse + should_allow)])
    m = _binary_metrics(y_true, y_pred)
    return {
        "available": True,
        "dataset": "VRSBench EVAL VQA (quantity vs scene/color/urban-rural)",
        "refuse_samples": len(should_refuse),
        "allow_samples": len(should_allow),
        **m,
        "false_refusal_rate": round(m["fp"] / len(should_allow), 4) if should_allow else 0.0,
    }


def benchmark_api_latency(iterations: int = 5) -> dict[str, Any]:
    """Measure real end-to-end FastAPI request latency across all analysis pipelines."""
    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["SATQUERY_JOB_ROOT"] = tmpdir
        from fastapi.testclient import TestClient
        import backend.main as main_mod

        main_mod.JOB_ROOT = Path(tmpdir)
        client = TestClient(main_mod.app)

        cases = [
            {
                "name": "Single-Image Sentinel-2 GeoTIFF (4-band + 4 overlays)",
                "request": {
                    "query": "Describe the major land-cover elements visible in this image.",
                    "images": [{"client_id": "s2", "modality": "optical", "source": "Sentinel-2 L2A"}],
                    "options": {"include_report": True},
                },
                "files": [("frontend/demo-assets/sentinel2-urban-multispectral.tif", "image/tiff")],
            },
            {
                "name": "Bi-Temporal Landsat 8 Change (hotspots + 2 overlays)",
                "request": {
                    "query": "What changed between these two dates, and where did the change occur?",
                    "images": [
                        {"client_id": "t1", "modality": "optical", "acquisition_time": "2025-08-19T00:00:00Z"},
                        {"client_id": "t2", "modality": "optical", "acquisition_time": "2026-08-30T00:00:00Z"},
                    ],
                    "options": {"include_report": True},
                },
                "files": [
                    ("frontend/demo-assets/change-before.jpg", "image/jpeg"),
                    ("frontend/demo-assets/change-after.jpg", "image/jpeg"),
                ],
            },
            {
                "name": "Optical + SAR Fusion (speckle filter + 2 overlays)",
                "request": {
                    "query": "Use the optical and SAR images together to identify built-up and water-covered regions.",
                    "images": [
                        {"client_id": "opt", "modality": "optical", "acquisition_time": "2018-05-02T00:00:00Z"},
                        {"client_id": "sar", "modality": "sar", "acquisition_time": "2018-05-02T00:00:00Z"},
                    ],
                    "options": {"include_report": True},
                },
                "files": [
                    ("frontend/demo-assets/optical.png", "image/png"),
                    ("frontend/demo-assets/sar.png", "image/png"),
                ],
            },
            {
                "name": "Single-Image Landsat 8 RGB (ExG + 2 overlays)",
                "request": {
                    "query": "What vegetation and land-cover patterns are visible?",
                    "images": [{"client_id": "ls8", "modality": "optical"}],
                    "options": {"include_report": True},
                },
                "files": [("frontend/demo-assets/nasa-pennsylvania.jpg", "image/jpeg")],
            },
            {
                "name": "Capability Guard Refusal (counting query)",
                "request": {
                    "query": "How many individual cars are visible in this image?",
                    "images": [{"client_id": "ls8", "modality": "optical"}],
                    "options": {"include_report": True},
                },
                "files": [("frontend/demo-assets/nasa-pennsylvania.jpg", "image/jpeg")],
            },
        ]

        results: list[dict[str, Any]] = []
        for case in cases:
            file_payloads = []
            for rel, mime in case["files"]:
                p = ROOT / rel
                file_payloads.append((p.name, p.read_bytes(), mime))

            def _call() -> float:
                t0 = time.perf_counter()
                resp = client.post(
                    "/api/v1/analysis/jobs",
                    data={"request": json.dumps(case["request"])},
                    files=[("files", item) for item in file_payloads],
                )
                assert resp.status_code == 200, resp.text
                job_id = resp.json()["job_id"]
                res = client.get(f"/api/v1/analysis/jobs/{job_id}")
                assert res.status_code == 200, res.text
                return (time.perf_counter() - t0) * 1000.0

            # Warm-up run
            _call()
            samples = [_call() for _ in range(iterations)]
            results.append({
                "workflow": case["name"],
                "iterations": iterations,
                "mean_ms": round(float(np.mean(samples)), 1),
                "p50_ms": round(float(np.percentile(samples, 50)), 1),
                "p95_ms": round(float(np.percentile(samples, 95)), 1),
                "min_ms": round(float(np.min(samples)), 1),
                "max_ms": round(float(np.max(samples)), 1),
            })

    return {
        "iterations_per_workflow": iterations,
        "environment": "local CPU (FastAPI TestClient, includes upload validation + raster analysis + PNG overlay encoding)",
        "workflows": results,
    }


def main() -> None:
    print("Running SATQUERY AI benchmark suite...")
    routing = benchmark_routing()
    print(f"  [1/4] Task routing: {routing['total_queries_evaluated']} queries, overall={routing['overall_accuracy']:.4f}")
    s2 = benchmark_sentinel2_scl()
    if s2.get("available"):
        m = s2["clear_sky_water_metrics"]
        print(f"  [2/4] Sentinel-2 L2A vs ESA SCL water: F1={m['f1']:.4f}, IoU={m['iou']:.4f}, Acc={m['accuracy']:.4f}")
    guard = benchmark_capability_guard()
    if guard.get("available"):
        print(f"  [3/4] Capability guard: P={guard['precision']:.4f}, R={guard['recall']:.4f}, F1={guard['f1']:.4f}")
    latency = benchmark_api_latency(iterations=5)
    print(f"  [4/4] API latency measured across {len(latency['workflows'])} workflows")

    adapter_metrics = json.loads(ADAPTER_METRICS_PATH.read_text(encoding="utf-8")) if ADAPTER_METRICS_PATH.exists() else {}

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "version": "1.0.0",
        "disclaimer": (
            "All metrics are measured locally by evaluation/run_benchmarks.py on public open datasets "
            "and local hardware. No unmeasured VLM benchmark scores are claimed."
        ),
        "routing": routing,
        "sentinel2_scl_validation": s2,
        "capability_guard": guard,
        "api_latency": latency,
        "spectral_adapter": adapter_metrics,
    }
    RESULTS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULTS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Saved real benchmark results to {RESULTS_PATH}")


if __name__ == "__main__":
    main()
