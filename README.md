# SATQUERY AI

**SATQUERY AI** is an agentic remote-sensing geospatial analysis platform and web console for multispectral Earth Observation imagery, bi-temporal change detection, optical–SAR cross-modal fusion, and verifiable capability-bounded reasoning.

Every analysis request runs locally against real raster data (GeoTIFF, PNG, JPEG), computes calibrated spectral indices or pixel-change statistics, extracts spatial hotspots, renders visual overlay artifacts, and returns structured evidence with real per-stage execution timings and downloadable JSON reports.

---

## Key Capabilities

- **Multispectral Sentinel-2 L2A Engine** — Converts uint16 DN to non-negative surface reflectance, computes `NDVI` and `NDWI`, produces 4-class spectral land-cover breakdowns (`Water`, `Vegetation`, `Built-up / Impervious`, `Bare / Cloud`), and renders True Color, NDVI, NDWI, and Land-Cover PNG overlays.
- **Bi-Temporal Change Detection** — Aligns T1/T2 imagery, applies adaptive thresholding (`max(12, μ + σ)`), computes per-channel deltas and relative ExG vegetation shift, extracts up to 5 distinct spatial hotspots via 4-connected BFS, and generates an annotated change heatmap and T2 mask overlay with an interactive stacked wipe slider in the UI.
- **Optical + SAR Cross-Modal Fusion** — Suppresses radar speckle via a 3×3 spatial filter, computes cross-modal Pearson correlation (`r`) and speckle coefficient of variation (`CV`), estimates built-up and water candidate fractions, and renders SAR backscatter and false-color fusion composites.
- **Capability Boundary Guard** — Explicitly refuses unsupported instance-level queries (object counting, exact geolocation) with `confidence = 0.0` instead of hallucinating answers.
- **Security-Hardened Ingestion** — Allowlisted extensions, header magic-byte verification, 25 MB upload cap, SHA-256 checksum prefixing, and strict POSIX/Windows path-containment (`Path.relative_to()`).
- **Single-Origin Web Console** — Zero-build ES-module interface with three views (**Workbench**, **Benchmarks**, **Model Registry**), dynamically backed by `/api/v1/*`.
- **Replaceable VLM Registry** — Typed adapter slots (`geochat`, `change_adapter`, `optical_sar_fusion`) decouple the API and console from future GPU-hosted remote-sensing VLMs.

---

## Architecture

```mermaid
flowchart LR
  UI["EO Web Console"] --> API["FastAPI v1 (/api/v1)"]
  API --> SEC["Upload Validation & Path Guard"]
  SEC --> ROUTER["Task Router (task_router)"]
  ROUTER --> GUARD["Capability Guard"]
  ROUTER --> MS["Multispectral Engine (NDVI / NDWI)"]
  ROUTER --> CHG["Change Engine (Adaptive Δ + BFS)"]
  ROUTER --> SAR["Optical + SAR Fusion Engine"]
  ROUTER --> AD["BigEarthNet Adapter (.npz)"]
  MS --> OV["Overlay Renderer (PNG)"]
  CHG --> OV
  SAR --> OV
  OV --> EV["Evidence, Confidence & Trace"]
  EV --> API
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/SECURITY.md](docs/SECURITY.md), and [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md).

---

## Measured Benchmarks

All metrics below are generated reproducibly on local hardware and public datasets via:

```bash
python -m evaluation.run_benchmarks
```

Full machine-readable output: [`evaluation/results/benchmarks.json`](evaluation/results/benchmarks.json) (also exposed live at `GET /api/v1/benchmarks` and rendered in the **Benchmarks** tab).

### 1. Task Routing (`51,954` Real Benchmark Queries)

| Dataset | Expected Task | Queries | Accuracy | Avg Latency |
| --- | --- | ---: | ---: | ---: |
| CDVQA Val | `change_vqa` | 16,441 | **100.00%** | 5.2 µs |
| VRSBench Captioning | `captioning` | 9,350 | **100.00%** | 5.5 µs |
| VRSBench Referring | `grounding` | 16,159 | **95.05%** | 18.8 µs |
| VRSBench VQA (first 10k) | `vqa` | 10,000 | **83.59%** | 30.2 µs |
| Optical + SAR Modality Suite | `optical_sar_analysis` | 4 | **100.00%** | 11.1 µs |
| **Overall** | — | **51,954** | **95.30%** | — |

### 2. Sentinel-2 L2A Water Detection vs ESA Scene Classification Layer

Evaluated on `S2A_18TWL_20260918_1_L2A` (New York City, `EPSG:32618`, 10 m, 429×560 = 240,240 px; rule: `NDWI > 0.05 AND NDVI < 0.12`, reference: ESA `SCL == 6`).

| Split | Pixels | Precision | Recall | F1 | IoU | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clear-sky (`SCL` cloud/shadow excluded) | 26,896 | **0.9967** | **0.8428** | **0.9133** | **0.8404** | **0.8941** |
| All pixels (incl. cloud edges) | 240,240 | 0.8718 | 0.8428 | 0.8571 | 0.7499 | 0.9792 |

### 3. Capability Guard Honesty Evaluation (`VRSBench EVAL VQA`)

1,000 `object quantity` (counting — must refuse) vs 1,000 `object color` / `rural or urban` / `scene type` (supported).

| Precision | Recall | F1 | False Refusal Rate | Accuracy |
| ---: | ---: | ---: | ---: | ---: |
| **1.0000** | **0.9700** | **0.9848** | **0.00%** | **98.50%** |

### 4. End-to-End API Latency (Local CPU, FastAPI `TestClient`, 5 runs each)

Includes upload magic-byte validation, raster decoding, computation, and PNG overlay encoding.

| Workflow | Mean | p50 | p95 |
| --- | ---: | ---: | ---: |
| Capability guard refusal | 68.5 ms | 54.2 ms | 107.9 ms |
| Optical + SAR fusion (+ 2 overlays) | 308.7 ms | 299.4 ms | 361.3 ms |
| Sentinel-2 4-band GeoTIFF (+ 4 overlays) | 997.3 ms | 861.5 ms | 1,233.3 ms |
| Bi-temporal Landsat 8 change (+ hotspots + 2 overlays) | 1,314.9 ms | 1,266.6 ms | 1,665.1 ms |
| Single-image Landsat 8 RGB (+ 2 overlays) | 1,950.8 ms | 1,328.2 ms | 4,076.8 ms |

### 5. Lightweight Spectral-Spatial Adapter (Development Experiment)

Trained on a **spatially blocked** 6×6 patch split (24 train / 12 validation, 18 spectral-spatial features, L2-regularized logistic regression) from the official BigEarthNet S2 + reference map sample:

- Validation Element Accuracy: **77.78%**
- Validation Top-1 Accuracy: **58.33%** (vs **50.00%** majority baseline)
- Validation Macro-F1: **0.5429**

*Scope note: patches originate from a single scene; this validates the end-to-end training/registry/inference pipeline and is not claimed as a multi-scene benchmark.*

---

## Quickstart

### Local (single server serves API + UI + overlays)

```bash
python -m venv .venv
.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000`.

### Docker

```bash
docker compose up --build
```

### Tests

```bash
pytest -v
node --test frontend/src/*.test.js
```

---

## Project Layout

```text
satquery-ai/
├── backend/              # FastAPI app, geospatial engine, overlay renderer, routing, security
├── frontend/             # EO Console web UI (Workbench, Benchmarks, Model Registry) + demo scenes
├── evaluation/           # Reproducible benchmark suite & measured JSON outputs
├── training/             # BigEarthNet spatial-block adapter pipeline
├── models/checkpoints/   # Lightweight trained .npz adapter checkpoint
├── tests/                # API, pipeline, routing, schema, security & trace tests
├── docs/                 # Architecture, security, and data provenance
├── Dockerfile
└── docker-compose.yml
```

---

## Honest Limitations

- Scene interpretation currently relies on physics-based spectral indices, pixel-difference change detection, SAR intensity heuristics, and a lightweight patch classifier rather than a GPU-hosted remote-sensing VLM (e.g., GeoChat / RS-LLaVA).
- Instance-level counting and fine-grained object localization are intentionally refused by the capability guard.
- Private or proprietary evaluation imagery is excluded from this repository.
