# Architecture

SATQUERY AI is a single-origin geospatial analysis platform built with FastAPI, NumPy, Pillow, Rasterio, and a zero-build ES-module web console.

## Pipeline

```mermaid
flowchart LR
  UI["Web Console (Workbench / Benchmarks / Registry)"] --> API["FastAPI v1 (/api/v1)"]
  API --> SEC["Upload Security (magic bytes, size cap, path guard)"]
  SEC --> ROUTER["Task Router (task_router)"]
  ROUTER --> GUARD["Capability Guard"]
  ROUTER --> MS["Multispectral Engine (NDVI / NDWI / Land Cover)"]
  ROUTER --> CHG["Bi-Temporal Change Engine (Adaptive Δ + BFS Hotspots)"]
  ROUTER --> SAR["Optical + SAR Fusion (Speckle Filter + Correlation)"]
  ROUTER --> AD["BigEarthNet Spectral-Spatial Adapter (.npz)"]
  MS --> OV["Overlay Renderer (PNG artifacts)"]
  CHG --> OV
  SAR --> OV
  OV --> EV["Evidence, Confidence & Trace Aggregator"]
  EV --> UI
```

## API Surface

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/api/v1/health/live` | Liveness probe and version |
| `GET` | `/api/v1/health/ready` | Readiness probe, model registry, tool registry |
| `GET` | `/api/v1/benchmarks` | Real measured benchmark summary (`evaluation/results/benchmarks.json`) |
| `POST` | `/api/v1/analysis/jobs` | Multipart upload + JSON `AnalysisRequest` |
| `GET` | `/api/v1/analysis/jobs` | Recent jobs in session |
| `GET` | `/api/v1/analysis/jobs/{job_id}` | Completed analysis result, metrics, overlays, and trace |
| `GET` | `/api/v1/analysis/jobs/{job_id}/details` | Detailed job snapshot |
| `GET` | `/api/v1/analysis/jobs/{job_id}/artifacts/{filename}` | Generated PNG overlays (strictly path-validated) |
| `GET` | `/api/v1/analysis/jobs/{job_id}/report` | Downloadable JSON analysis report |

## Model Registry Strategy

- **Active engines (`ready`)**: `deterministic_raster_baseline`, `bigearthnet_spectral_adapter`, `task_router`.
- **Replaceable external slots (`planned_external`)**: `geochat`, `change_adapter`, `optical_sar_fusion` define typed interfaces for plugging in GPU-hosted remote-sensing VLMs without changing the API or UI.
