# SATQUERY AI

**SATQUERY AI** is a containerized geospatial remote-sensing analysis platform and web console for multispectral Earth Observation imagery, bi-temporal change detection, optical–SAR cross-modal fusion, and capability-bounded reasoning.

Upload real satellite scenes (GeoTIFF, PNG, JPEG) or launch any of the four included open-data missions to compute calibrated spectral indices, extract spatial change hotspots, render PNG visualization overlays, inspect structured evidence with real per-stage latency telemetry, and export JSON reports.

---

## Screenshots

### Bi-Temporal Change Detection — Interactive T1 / T2 Wipe Slider
![Bi-temporal change detection wipe slider](docs/screenshots/workbench-change-wipe.png)

### Change Magnitude Heatmap with BFS Hotspot Bounding Boxes & Execution Trace
![Change heatmap with hotspot bounding boxes and execution trace](docs/screenshots/workbench-change-heatmap.png)

### Sentinel-2 L2A Multispectral — NDVI Vegetation Overlay
![Sentinel-2 L2A NDVI vegetation overlay](docs/screenshots/workbench-multispectral-ndvi.png)

### Optical + SAR Cross-Modal Fusion Composite
![Optical and SAR cross-modal fusion composite](docs/screenshots/workbench-optical-sar.png)

### Evaluation & Benchmarks (Live from `/api/v1/benchmarks`)
![Benchmarks dashboard showing measured routing, Sentinel-2 SCL, capability guard, and latency metrics](docs/screenshots/benchmarks.png)

### Model & Tool Registry (Live from `/api/v1/health/ready`)
![Model and tool registry table](docs/screenshots/model-registry.png)

---

## System Architecture

```mermaid
flowchart TB
  subgraph Client["EO Web Console (Zero-Build ES Modules)"]
    WB["Workbench<br/>Wipe Slider · Overlays · Inspector"]
    BM["Benchmarks View<br/>Live JSON Charts"]
    MR["Model Registry<br/>Status & Checkpoints"]
  end

  subgraph API["FastAPI Single-Origin Server (/api/v1)"]
    HP["Health & Registry Endpoints"]
    JOB["Job Intake & Artifact Server"]
    REP["Report & Benchmarks API"]
  end

  subgraph Sec["Security & Validation Layer"]
    EXT["Extension Allowlist & 25 MB Cap"]
    MAG["Header Magic-Byte Verification"]
    PATH["Sanitize Filename & Path Containment"]
    REQ["Pydantic Request Validation"]
  end

  subgraph Core["Geospatial & Routing Core"]
    TR["Task Router (task_router)"]
    CG["Capability Boundary Guard"]
    MS["Multispectral Engine<br/>Reflectance · NDVI · NDWI · 4-Class Cover"]
    CHG["Change Detection Engine<br/>Adaptive Δ · ExG Shift · 4-Connected BFS"]
    SAR["Optical + SAR Fusion Engine<br/>3×3 Speckle Filter · Pearson r"]
    ADP["BigEarthNet Spectral-Spatial Adapter<br/>18-dim L2 Logistic (.npz)"]
  end

  subgraph Out["Artifacts & Observability"]
    OV["Overlay Renderer (PNG)<br/>True Color · NDVI · NDWI · Heatmap · Fusion"]
    EV["Evidence, Confidence & Trace Aggregator"]
    FS[("Job Artifact Store")]
  end

  WB --> JOB
  WB --> REP
  BM --> REP
  MR --> HP

  JOB --> EXT --> MAG --> PATH --> REQ --> TR
  TR --> CG
  TR --> MS
  TR --> CHG
  TR --> SAR
  MS -. optional patch score .-> ADP

  MS --> OV
  CHG --> OV
  SAR --> OV
  OV --> FS
  CG --> EV
  MS --> EV
  CHG --> EV
  SAR --> EV
  OV --> EV
  FS --> JOB
  EV --> REP
```

### Request Lifecycle

```mermaid
sequenceDiagram
  autonumber
  participant U as Browser UI
  participant A as FastAPI (/api/v1)
  participant S as Security Layer
  participant R as Task Router & Engines
  participant O as Overlay Renderer

  U->>A: POST /analysis/jobs (JSON query + raster files)
  A->>S: Validate schema, extension, magic bytes, size, SHA-256
  S-->>A: Sanitized file paths inside isolated job dir
  A-->>U: 200 OK { job_id, status: "accepted" }

  U->>A: GET /analysis/jobs/{job_id}
  A->>R: Route by query intent + modality metadata
  alt Unsupported instance-level query
    R-->>A: Refusal (confidence=0.0, analysis_mode="unsupported_capability")
  else Supported raster analysis
    R->>O: Generate PNG overlays (NDVI, NDWI, Heatmap, Mask, Fusion)
    O-->>R: Saved overlay files
    R-->>A: Answer + metrics + evidence bboxes + per-stage duration_ms
  end
  A-->>U: 200 OK JobStatusResponse (cached)

  U->>A: GET /analysis/jobs/{job_id}/artifacts/{filename}
  A->>S: Verify artifact path containment
  A-->>U: 200 OK image/png
```

---

## Core Capabilities

| Capability | Details |
| --- | --- |
| **Multispectral Sentinel-2 L2A** | Converts uint16 DN to non-negative surface reflectance (auto-detecting PB04+ offset), computes `NDVI` and `NDWI`, produces 4-class cover fractions (`Water`, `Vegetation`, `Built-up`, `Bare/Cloud`), and renders True Color, NDVI, NDWI, and Land-Cover overlays. |
| **Bi-Temporal Change Detection** | Co-aligns T1/T2 imagery, applies adaptive thresholding (`max(12, μ + σ)`), computes per-channel RGB deltas and relative Excess-Green (`ExG`) shift, extracts top 5 distinct spatial hotspots via 4-connected BFS, and outputs an annotated heatmap plus T2 mask overlay. |
| **Optical + SAR Cross-Modal Fusion** | Applies a 3×3 spatial box filter to suppress SAR speckle, calculates speckle CV and optical–SAR Pearson correlation (`r`), estimates built-up and water candidate fractions, and renders backscatter and false-color fusion composites. |
| **Capability Boundary Guard** | Refuses out-of-scope instance-level queries (counting cars/buildings, exact object geolocation) with `confidence = 0.0` rather than fabricating answers. |
| **Lightweight Adaptation Pipeline** | Trains an L2-regularized logistic classifier on 18 spectral-spatial features extracted from a spatially blocked BigEarthNet patch grid and integrates it directly with the model registry. |
| **Security-Hardened Ingestion** | Strict allowlist (`.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`), header magic-byte checks, 25 MB limit, SHA-256 checksum prefixing, null-byte rejection, and `Path.relative_to()` traversal containment on both POSIX and Windows. |
| **Replaceable VLM Registry** | Typed `planned_external` adapter slots (`geochat`, `change_adapter`, `optical_sar_fusion`) allow plugging in GPU-hosted remote-sensing VLMs without changing API contracts or frontend code. |

---

## Measured Benchmarks (Real vs. Not Claimed)

Every metric in [`evaluation/results/benchmarks.json`](evaluation/results/benchmarks.json) is **actually measured on local hardware against real public datasets** — nothing is hardcoded, estimated, or cherry-picked.

Reproduce all numbers yourself:

```bash
python -m evaluation.run_benchmarks
```

### 1. Task Router Accuracy — `51,954` Real Benchmark Queries

Evaluated on downloaded public benchmark annotations (`CDVQA Val_questions.json`, `VRSBench_EVAL_Cap.json`, `VRSBench_EVAL_referring.json`, `VRSBench_EVAL_vqa.json`) plus 4 optical+SAR modality prompts:

| Dataset | Expected Task | Queries | Accuracy | Avg Latency |
| --- | --- | ---: | ---: | ---: |
| CDVQA Val | `change_vqa` | 16,441 | **100.00%** | 5.2 µs |
| VRSBench Captioning | `captioning` | 9,350 | **100.00%** | 5.5 µs |
| VRSBench Referring | `grounding` | 16,159 | **95.05%** | 18.8 µs |
| VRSBench VQA (first 10k) | `vqa` | 10,000 | **83.59%** | 30.2 µs |
| Optical + SAR Modality Suite | `optical_sar_analysis` | 4 | **100.00%** | 11.1 µs |
| **Overall** | — | **51,954** | **95.30%** | — |

### 2. Sentinel-2 L2A Water Detection vs. ESA Scene Classification Layer

Validated pixel-by-pixel on real `S2A_18TWL_20260918_1_L2A` imagery (New York City, `EPSG:32618`, 10 m, 429×560 = 240,240 px). Rule: `NDWI > 0.05 AND NDVI < 0.12`. Reference ground truth: ESA's official `SCL.tif` class `6` (Water).

| Split | Pixels | Precision | Recall | F1 | IoU | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Clear-sky (`SCL` cloud/shadow excluded) | 26,896 | **0.9967** | **0.8428** | **0.9133** | **0.8404** | **0.8941** |
| All pixels (incl. cloud edges) | 240,240 | 0.8718 | 0.8428 | 0.8571 | 0.7499 | 0.9792 |

*Engineering catch:* Real validation uncovered a DN offset bug where applying `-0.1` to un-offset Sentinel-2 water pixels turned NIR reflectance negative and dropped clear-sky F1 to `0.1116`. Fixing `_compute_s2_reflectance()` raised F1 from **`0.1116` → `0.9133`**.

### 3. Capability Guard Honesty Evaluation — `2,000` Real VRSBench Queries

1,000 `object quantity` (counting — must refuse) vs. 1,000 `object color` / `rural or urban` / `scene type` (supported):

| Precision | Recall | F1 | False Refusal Rate | Accuracy |
| ---: | ---: | ---: | ---: | ---: |
| **1.0000** | **0.9700** | **0.9848** | **0.00%** | **98.50%** |

### 4. End-to-End API Latency (Local CPU, FastAPI `TestClient`, 5 runs each)

Includes upload magic-byte validation, raster decode, analysis, and PNG overlay encoding:

| Workflow | Mean | p50 | p95 |
| --- | ---: | ---: | ---: |
| Capability guard refusal | 68.5 ms | 54.2 ms | 107.9 ms |
| Optical + SAR fusion (+ 2 overlays) | 308.7 ms | 299.4 ms | 361.3 ms |
| Sentinel-2 4-band GeoTIFF (+ 4 overlays) | 997.3 ms | 861.5 ms | 1,233.3 ms |
| Bi-temporal Landsat 8 change (+ hotspots + 2 overlays) | 1,314.9 ms | 1,266.6 ms | 1,665.1 ms |
| Single-image Landsat 8 RGB (+ 2 overlays) | 1,950.8 ms | 1,328.2 ms | 4,076.8 ms |

### 5. BigEarthNet Spectral-Spatial Adapter (Development Experiment)

Row-blocked 6×6 spatial split (24 train / 12 validation, 18 spectral-spatial features, L2 logistic regression) from the official BigEarthNet S2 + reference-map sample:
- Element Accuracy: **77.78%**
- Top-1 Accuracy: **58.33%** (vs. **50.00%** majority baseline)
- Macro-F1: **0.5429**

*Transparency note:* This is a single-scene development experiment verifying the training/registry/inference pipeline — it is **not** a multi-scene BigEarthNet benchmark. No GPU VLM benchmark scores (GeoChat, RS-LLaVA, RSVQA image accuracy, CDVQA answer accuracy) are claimed.

---

## REST API Surface

| Method | Endpoint | Description |
| --- | --- | --- |
| `GET` | `/api/v1/health/live` | Liveness probe and version |
| `GET` | `/api/v1/health/ready` | Readiness probe, model registry, and tool registry |
| `GET` | `/api/v1/benchmarks` | Machine-readable benchmark summary |
| `POST` | `/api/v1/analysis/jobs` | Multipart upload + JSON `AnalysisRequest` |
| `GET` | `/api/v1/analysis/jobs` | Recent jobs in the active session |
| `GET` | `/api/v1/analysis/jobs/{job_id}` | Completed result, metrics, overlays, and trace |
| `GET` | `/api/v1/analysis/jobs/{job_id}/details` | Detailed job snapshot |
| `GET` | `/api/v1/analysis/jobs/{job_id}/artifacts/{filename}` | Generated PNG overlays (path-contained) |
| `GET` | `/api/v1/analysis/jobs/{job_id}/report` | Structured downloadable JSON report |

Corrupted rasters return `422 Unprocessable Entity` (`INVALID_RASTER`). Unsupported file types, spoofed headers, or traversal attempts return `400 Bad Request`.

---

## CI / CD Pipeline

```mermaid
flowchart LR
  PUSH["Push / PR to main"] --> CI1["CI: Backend Tests<br/>python -m pytest"]
  PUSH --> CI2["CI: Frontend Tests<br/>node --check & node --test"]
  PUSH --> CI3["CI: Docker Build<br/>& Live Health Smoke Test"]
  CI1 --> GATE{"All CI Green<br/>on main?"}
  CI2 --> GATE
  CI3 --> GATE
  GATE -- Yes --> CD1["CD: Buildx Image<br/>& Verify Running Container"]
  CD1 --> CD2["CD: Push to GHCR<br/>ghcr.io/abdulmuttalib3656/satquery-ai-platform"]
```

- **CI workflow:** [`.github/workflows/ci.yml`](.github/workflows/ci.yml) — runs pytest, validates `benchmarks.json`, syntax-checks and tests all frontend ES modules, builds the Docker image, and curls live container health/benchmark endpoints.
- **CD workflow:** [`.github/workflows/cd.yml`](.github/workflows/cd.yml) — triggers automatically after `CI` succeeds on `main` (or on `v*` tags / manual dispatch), verifies the built container boots cleanly, and publishes tagged images (`latest`, `main`, `sha-*`, semver) to GitHub Container Registry (`ghcr.io`).

---

## Quickstart

### Local (Single Server)

```bash
python -m venv .venv
.venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000`.

### Docker Compose

```bash
docker compose up --build
```

### Pull Published Container Image (GHCR)

```bash
docker pull ghcr.io/abdulmuttalib3656/satquery-ai-platform:latest
docker run -p 8000:8000 ghcr.io/abdulmuttalib3656/satquery-ai-platform:latest
```

### Free Hosting (No Credit Card Required)

**Recommended: Render Free Web Service** (uses the included [`render.yaml`](render.yaml) and `Dockerfile` with dynamic `$PORT` binding and automatic disk pruning via `SATQUERY_MAX_JOBS=25`):

1. Sign up at [render.com](https://render.com) with GitHub (no card required for free tier).
2. Click **New → Blueprint** (or **New → Web Service**), grant access to `AbdulMuttalib3656/satquery-ai-platform`.
3. Render detects `render.yaml` automatically (`plan: free`, `runtime: docker`, health check `/api/v1/health/live`).
4. Click **Deploy** — you get a live HTTPS URL (`https://satquery-ai.onrender.com`).

*Free-tier note:* Render Free gives 512 MB RAM and 750 hrs/month; idle services sleep after 15 minutes and wake in ~50–60 s on the next request.

### Run Tests & Benchmarks

```bash
python -m pytest
node --test frontend/src/*.test.js
python -m evaluation.run_benchmarks
```

---

## Project Layout

```text
satquery-ai/
├── .github/workflows/
│   ├── ci.yml                # Backend, frontend, and Docker smoke CI
│   └── cd.yml                # Verified GHCR container publish CD
├── backend/
│   ├── main.py               # FastAPI app, endpoints, static UI serving
│   ├── geospatial.py         # Reflectance calibration, NDVI/NDWI, change, SAR fusion
│   ├── overlays.py           # PNG overlay renderer & 4-connected BFS hotspots
│   ├── routing.py            # Query intent & modality task router
│   ├── adaptation.py         # BigEarthNet spectral-spatial inference
│   ├── security.py           # Magic-byte validation, SHA-256, path containment
│   ├── registry.py           # Model & tool registry
│   ├── schemas.py            # Pydantic API contracts
│   ├── jobs.py               # In-memory job store with UUID IDs
│   ├── evidence.py           # Evidence normalization
│   ├── confidence.py         # Confidence estimation
│   └── trace.py              # Structured execution trace builder
├── frontend/
│   ├── index.html            # Three-view EO console shell
│   ├── src/                  # ES modules (app, api, viewerUtils, demoConfig, styles, tests)
│   └── demo-assets/          # 4 public open satellite demo scenes
├── evaluation/
│   ├── run_benchmarks.py     # Reproducible local benchmark suite
│   ├── dataset_status.py     # Dataset manifest inventory reporter
│   └── results/              # Machine-readable measured JSON outputs
├── training/                 # BigEarthNet spatial-block adapter pipeline
├── models/checkpoints/       # Trained lightweight .npz checkpoint
├── tests/                    # 23 pytest unit & integration tests
├── docs/
│   ├── ARCHITECTURE.md       # Deep-dive architecture notes
│   ├── SECURITY.md           # Upload & runtime security controls
│   ├── DATA_PROVENANCE.md    # Open dataset sources & licenses
│   └── screenshots/          # Captured high-DPI console screenshots
├── pyproject.toml            # Pytest configuration
├── Dockerfile
└── docker-compose.yml
```

---

## Documentation

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/SECURITY.md](docs/SECURITY.md)
- [docs/DATA_PROVENANCE.md](docs/DATA_PROVENANCE.md)

## Honest Roadmap & Limitations

- Current analysis runs locally via physics-based spectral indices, adaptive pixel-change detection, SAR intensity filtering, and a lightweight patch classifier — **not** a GPU-hosted VLM.
- Instance-level counting and fine-grained object localization are intentionally refused by the capability guard until an object detector or grounding VLM is mounted into the existing registry slots.
- Next milestone for cloud/GPU deployment: wire GeoChat / RS-LLaVA behind the typed `geochat` and `change_adapter` slots and run full multi-scene image evaluations on BigEarthNet, RSVQA, and CDVQA.
