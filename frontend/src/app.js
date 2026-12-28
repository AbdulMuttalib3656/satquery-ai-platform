import {
  fetchBenchmarks,
  getJobStatus,
  getReport,
  healthCheck,
  readyCheck,
  resolveArtifactUrl,
  submitAnalysisJob,
} from "./api.js";
import { getDemo } from "./demoConfig.js";
import { createMockState, setErrorState, setLowConfidenceState, setReportState } from "./state.js";
import { escapeHtml, formatBytes, formatPercent } from "./viewerUtils.js";

// DOM references
const healthDot = document.getElementById("health-dot");
const systemStatus = document.getElementById("system-status");
const validationStatus = document.getElementById("validation-status");
const validationText = document.getElementById("validation-text");
const form = document.getElementById("analysis-form");
const queryInput = document.getElementById("query");
const fileInput = document.getElementById("file-input");
const dropzone = document.getElementById("dropzone");
const fileListEl = document.getElementById("file-list");
const runButton = document.getElementById("run-button");
const missionItems = Array.from(document.querySelectorAll(".mission-item"));
const promptChips = Array.from(document.querySelectorAll(".chip[data-prompt]"));

const taskBadge = document.getElementById("task-badge");
const modeBadge = document.getElementById("mode-badge");
const latencyBadge = document.getElementById("latency-badge");
const viewReportBtn = document.getElementById("view-report");
const downloadReportBtn = document.getElementById("download-report");
const resetBtn = document.getElementById("reset-demo");

const layerTabsEl = document.getElementById("layer-tabs");
const viewportStage = document.getElementById("viewport-stage");
const viewportCoords = document.getElementById("viewport-coords");
const legendText = document.getElementById("legend-text");

const answerBox = document.getElementById("answer-box");
const kpiStrip = document.getElementById("kpi-strip");
const evidenceCount = document.getElementById("evidence-count");
const metadataCount = document.getElementById("metadata-count");
const traceCount = document.getElementById("trace-count");
const paneEvidence = document.getElementById("pane-evidence");
const paneMetadata = document.getElementById("pane-metadata");
const paneTrace = document.getElementById("pane-trace");

const reportDialog = document.getElementById("report-dialog");
const reportContent = document.getElementById("report-content");
const closeReportBtn = document.getElementById("close-report");

const uiState = createMockState();
let previewUrls = [];
let selectedDemo = null;
let currentResult = null;
let activeLayers = [];
let activeLayerKey = "input";

// ---------------- Navigation ----------------
function switchView(viewName) {
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.classList.toggle("is-active", tab.dataset.view === viewName);
  });
  document.querySelectorAll(".view").forEach((view) => {
    view.classList.toggle("is-active", view.id === `view-${viewName}`);
  });
  if (viewName === "benchmarks") loadBenchmarksView();
  if (viewName === "models") loadModelsView();
}

document.querySelectorAll(".nav-tab").forEach((tab) => {
  tab.addEventListener("click", () => switchView(tab.dataset.view));
});
document.querySelectorAll("[data-view-link]").forEach((el) => {
  el.addEventListener("click", (e) => {
    e.preventDefault();
    switchView(el.dataset.viewLink);
  });
});

// Inspector tabs
document.querySelectorAll(".inspector-tab").forEach((tab) => {
  tab.addEventListener("click", () => {
    const key = tab.dataset.inspector;
    document.querySelectorAll(".inspector-tab").forEach((t) => t.classList.toggle("is-active", t === tab));
    document.querySelectorAll(".inspector-pane").forEach((p) => p.classList.toggle("is-active", p.id === `pane-${key}`));
  });
});

// ---------------- Helpers ----------------
function setStatus(message, tone = "neutral") {
  validationText.textContent = message;
  validationStatus.className = `status-line ${tone}`;
}

function revokePreviews() {
  previewUrls.forEach((u) => URL.revokeObjectURL(u));
  previewUrls = [];
}

function renderFileList(files) {
  if (!files || !files.length) {
    fileListEl.innerHTML = "";
    return;
  }
  fileListEl.innerHTML = files
    .map(
      (f) => `<div class="file-pill">
        <span class="file-pill-name">${escapeHtml(f.name)}</span>
        <span class="file-pill-size">${formatBytes(f.size)}</span>
      </div>`
    )
    .join("");
}

function taskLabel(task) {
  const map = {
    change_vqa: "CHANGE VQA",
    optical_sar_analysis: "OPTICAL + SAR",
    captioning: "CAPTIONING",
    grounding: "GROUNDING",
    vqa: "SCENE VQA",
  };
  return map[task] || String(task || "IDLE").toUpperCase();
}

function modeLabel(mode) {
  const map = {
    real_multispectral_analysis: "Sentinel-2 Reflectance",
    real_pixel_difference: "Adaptive Change Detection",
    real_optical_sar_fusion: "Cross-Modal SAR Fusion",
    real_pixel_statistics: "RGB Spectral Proxy",
    unsupported_capability: "Capability Guard Refusal",
    contract_fixture: "Contract Fixture",
  };
  return map[mode] || mode || "No active run";
}

function modeBadgeClass(mode) {
  if (mode === "unsupported_capability") return "badge badge-amber";
  if (mode?.startsWith("real_")) return "badge badge-green";
  return "badge badge-subtle";
}

// ---------------- Viewport & Layer Switcher ----------------
function buildLayers(result, inputUrls) {
  const layers = [];
  const visuals = result?.visual_outputs || [];
  const task = result?.task || "vqa";

  if (task === "change_vqa" && inputUrls.length === 2) {
    layers.push({
      key: "compare",
      label: "T1 / T2 Wipe",
      kind: "compare",
      urls: inputUrls,
      legend: "Drag divider to compare earlier (T1, left) vs later (T2, right) observation.",
    });
  } else if (task === "optical_sar_analysis" && inputUrls.length === 2) {
    layers.push({
      key: "pair",
      label: "Optical / SAR",
      kind: "pair",
      labels: ["Optical (S2)", "Radar / SAR (S1)"],
      urls: inputUrls,
      legend: "Side-by-side co-registered optical and synthetic aperture radar inputs.",
    });
  } else if (inputUrls.length > 0 && !visuals.some((v) => v.id === "vis_true_color")) {
    layers.push({
      key: "input",
      label: "Original Input",
      kind: "single",
      url: inputUrls[0],
      legend: "Original uploaded satellite observation.",
    });
  }

  for (const vis of visuals) {
    const cleanName = vis.id
      .replace(/^vis_/, "")
      .replace("change_heatmap", "Change Heatmap")
      .replace("change_mask", "Change Mask")
      .replace("true_color", "True Color (RGB)")
      .replace("ndvi", "NDVI Vegetation")
      .replace("ndwi", "NDWI Water")
      .replace("landcover_proxy", "Tonal Land Cover")
      .replace("landcover", "Land Cover")
      .replace("rgb_index", "ExG Proxy Map")
      .replace("sar_backscatter", "SAR Backscatter")
      .replace("optical_sar_fusion", "Fusion Composite");
    layers.push({
      key: vis.id,
      label: cleanName,
      kind: "single",
      url: resolveArtifactUrl(vis.uri),
      legend: vis.legend || "Generated raster overlay.",
    });
  }

  return layers;
}

function renderLayerTabs() {
  if (!activeLayers.length) {
    layerTabsEl.innerHTML = '<button class="layer-tab is-active" type="button">Input Scene</button>';
    return;
  }
  layerTabsEl.innerHTML = activeLayers
    .map(
      (layer) =>
        `<button class="layer-tab ${layer.key === activeLayerKey ? "is-active" : ""}" type="button" data-layer-key="${escapeHtml(layer.key)}">${escapeHtml(layer.label)}</button>`
    )
    .join("");
  layerTabsEl.querySelectorAll("[data-layer-key]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeLayerKey = btn.dataset.layerKey;
      renderLayerTabs();
      renderViewportLayer();
    });
  });
}

function renderViewportLayer() {
  const layer = activeLayers.find((l) => l.key === activeLayerKey) || activeLayers[0];
  if (!layer) {
    viewportStage.innerHTML = `
      <div class="viewport-empty">
        <div class="empty-grid" aria-hidden="true"></div>
        <p class="empty-title">No scene loaded</p>
        <p class="empty-sub">Choose a sample mission on the left to inspect real Sentinel-2, Landsat 8, or SAR imagery and generated overlays.</p>
      </div>`;
    legendText.textContent = "Overlay legend will appear after analysis.";
    return;
  }

  legendText.textContent = layer.legend || "";

  if (layer.kind === "compare") {
    viewportStage.innerHTML = `
      <div class="compare-wrapper" id="compare-wrapper">
        <img class="compare-layer" src="${layer.urls[1]}" alt="T2 observation" />
        <img class="compare-layer compare-top" id="compare-top" src="${layer.urls[0]}" alt="T1 observation" />
        <span class="compare-tag left">T1 BEFORE</span>
        <span class="compare-tag right">T2 AFTER</span>
        <div class="compare-divider" id="compare-divider"></div>
        <div class="compare-handle" id="compare-handle">⇆</div>
        <input class="compare-range" id="compare-range" type="range" min="0" max="100" value="50" aria-label="Before and after comparison slider" />
      </div>`;
    const range = document.getElementById("compare-range");
    const topImg = document.getElementById("compare-top");
    const divider = document.getElementById("compare-divider");
    const handle = document.getElementById("compare-handle");
    const updateSplit = (val) => {
      topImg.style.clipPath = `inset(0 ${100 - val}% 0 0)`;
      divider.style.left = `${val}%`;
      handle.style.left = `${val}%`;
    };
    range.addEventListener("input", () => updateSplit(Number(range.value)));
    return;
  }

  if (layer.kind === "pair") {
    viewportStage.innerHTML = `
      <div class="pair-frame">
        <div class="pair-pane">
          <span class="pair-label">${escapeHtml(layer.labels?.[0] || "Input A")}</span>
          <img src="${layer.urls[0]}" alt="${escapeHtml(layer.labels?.[0] || "Input A")}" />
        </div>
        <div class="pair-pane">
          <span class="pair-label">${escapeHtml(layer.labels?.[1] || "Input B")}</span>
          <img src="${layer.urls[1]}" alt="${escapeHtml(layer.labels?.[1] || "Input B")}" />
        </div>
      </div>`;
    return;
  }

  viewportStage.innerHTML = `
    <div class="single-frame">
      <img src="${layer.url}" alt="${escapeHtml(layer.label)}" />
    </div>`;
}

// ---------------- KPIs & Inspector ----------------
function renderKpis(result) {
  const m = result?.metrics || {};
  const conf = result?.confidence || { score: 0, level: "low" };
  const confTone = conf.level === "high" ? "tone-green" : conf.level === "medium" ? "tone-cyan" : "tone-amber";

  let tiles = [];
  if (result?.analysis_mode === "real_pixel_difference") {
    tiles = [
      { label: "Changed Area", value: formatPercent(m.changed_fraction, 1), sub: `thresh ${m.threshold ?? "—"}`, tone: "tone-amber" },
      { label: "Mean Δ Intensity", value: m.mean_delta != null ? `${m.mean_delta}` : "—", sub: `p95 ${m.p95_delta ?? "—"}` },
      { label: "Hotspots", value: `${m.hotspot_count ?? 0}`, sub: `ExG Δ ${m.vegetation_exg_delta != null ? (m.vegetation_exg_delta >= 0 ? "+" : "") + m.vegetation_exg_delta.toFixed(3) : "—"}` },
      { label: "Confidence", value: conf.score.toFixed(2), sub: conf.level.toUpperCase(), tone: confTone },
    ];
  } else if (result?.analysis_mode === "real_multispectral_analysis") {
    tiles = [
      { label: "Mean NDVI", value: m.ndvi_mean != null ? m.ndvi_mean.toFixed(3) : "—", sub: `p90 ${m.ndvi_p90?.toFixed(2) ?? "—"}`, tone: "tone-green" },
      { label: "Mean NDWI", value: m.ndwi_mean != null ? m.ndwi_mean.toFixed(3) : "—", sub: `water ${formatPercent(m.water_fraction, 1)}`, tone: "tone-cyan" },
      { label: "Built-up Cover", value: formatPercent(m.built_up_fraction, 1), sub: `veg ${formatPercent(m.vegetation_fraction, 1)}` },
      { label: "Confidence", value: conf.score.toFixed(2), sub: conf.level.toUpperCase(), tone: confTone },
    ];
  } else if (result?.analysis_mode === "real_optical_sar_fusion") {
    tiles = [
      { label: "Built-up Proxy", value: formatPercent(m.built_up_candidate_fraction, 1), sub: "high SAR backscatter", tone: "tone-amber" },
      { label: "Water Proxy", value: formatPercent(m.water_candidate_fraction, 1), sub: "low SAR + low luma", tone: "tone-cyan" },
      { label: "Modal Corr (r)", value: m.cross_modal_correlation != null ? m.cross_modal_correlation.toFixed(3) : "—", sub: `speckle CV ${m.speckle_cv ?? "—"}` },
      { label: "Confidence", value: conf.score.toFixed(2), sub: conf.level.toUpperCase(), tone: confTone },
    ];
  } else if (result?.analysis_mode === "unsupported_capability") {
    tiles = [
      { label: "Guard Action", value: "REFUSED", sub: "out of scope", tone: "tone-amber" },
      { label: "Reason", value: "Instance", sub: "no object detector" },
      { label: "Hallucination", value: "0%", sub: "boundary enforced", tone: "tone-green" },
      { label: "Confidence", value: "0.00", sub: "ABSTAIN", tone: "tone-red" },
    ];
  } else {
    tiles = [
      { label: "RGB ExG Proxy", value: m.exg_mean != null ? (m.exg_mean >= 0 ? "+" : "") + m.exg_mean.toFixed(3) : "—", sub: "visual cue only", tone: "tone-green" },
      { label: "Veg-like Share", value: formatPercent(m.vegetation_proxy_fraction, 1), sub: `open ${formatPercent(m.open_bare_proxy_fraction, 1)}` },
      { label: "Mean Luminance", value: m.luminance_mean != null ? m.luminance_mean.toFixed(2) : "—", sub: `built ${formatPercent(m.bright_built_proxy_fraction, 1)}` },
      { label: "Confidence", value: conf.score.toFixed(2), sub: conf.level.toUpperCase(), tone: confTone },
    ];
  }

  kpiStrip.innerHTML = tiles
    .map(
      (t) => `<div class="kpi-tile ${t.tone || ""}">
        <span class="kpi-label">${escapeHtml(t.label)}</span>
        <span class="kpi-value">${escapeHtml(t.value)}</span>
        ${t.sub ? `<span class="kpi-sub">${escapeHtml(t.sub)}</span>` : ""}
      </div>`
    )
    .join("");
}

function renderEvidenceTable(items = []) {
  evidenceCount.textContent = String(items.length);
  if (!items.length) {
    paneEvidence.innerHTML = '<div class="empty-table">No evidence records returned.</div>';
    return;
  }
  const rows = items
    .map((item) => {
      const sd = item.safe_display || {};
      const severity = sd.severity ? `<span class="severity-dot severity-${escapeHtml(sd.severity)}"></span>` : "";
      const bbox = Array.isArray(sd.bbox) ? `[${sd.bbox.map((v) => Number(v).toFixed(2)).join(", ")}]` : "—";
      return `<tr>
        <td>${severity}${escapeHtml(item.label)}</td>
        <td class="mono muted">${escapeHtml(item.type)}</td>
        <td class="mono muted">${escapeHtml(item.source_tool)}</td>
        <td class="mono muted">${escapeHtml(bbox)}</td>
        <td class="num">${Number(item.confidence).toFixed(2)}</td>
      </tr>`;
    })
    .join("");
  paneEvidence.innerHTML = `
    <table class="data-table">
      <thead><tr><th>Evidence</th><th>Type</th><th>Tool</th><th>BBox (norm)</th><th class="num">Conf</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
}

function renderMetadataTable(items = []) {
  metadataCount.textContent = String(items.length);
  if (!items.length) {
    paneMetadata.innerHTML = '<div class="empty-table">No raster metadata ingested yet.</div>';
    return;
  }
  const rows = items
    .map(
      (m) => `<tr>
        <td class="mono">${escapeHtml(m.client_id || "—")}</td>
        <td class="mono">${escapeHtml(m.modality || "—")}</td>
        <td class="mono">${escapeHtml(m.format || "—")}</td>
        <td class="mono">${m.width ?? "—"}×${m.height ?? "—"} · ${m.bands ?? "—"}b</td>
        <td class="mono muted">${escapeHtml(m.crs || "unprojected")}</td>
        <td class="mono muted">${m.resolution ? m.resolution.join("×") + " m" : "—"}</td>
        <td class="mono muted">${escapeHtml(m.sha256 || "—")}</td>
      </tr>`
    )
    .join("");
  paneMetadata.innerHTML = `
    <table class="data-table">
      <thead><tr><th>ID</th><th>Modality</th><th>Format</th><th>Dims / Bands</th><th>CRS</th><th>Resolution</th><th>SHA-256</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;

  const p = items[0];
  viewportCoords.textContent = `CRS: ${p.crs || "none"} · Res: ${p.resolution ? p.resolution[0] + " m" : "n/a"} · Size: ${p.width}×${p.height} (${p.bands}b)`;
}

function renderTraceTable(items = []) {
  traceCount.textContent = String(items.length);
  if (!items.length) {
    paneTrace.innerHTML = '<div class="empty-table">No execution trace recorded yet.</div>';
    return;
  }
  const maxMs = Math.max(1, ...items.map((i) => Number(i.duration_ms) || 0));
  const rows = items
    .map((item) => {
      const ms = Number(item.duration_ms) || 0;
      const pct = Math.max(2, Math.round((ms / maxMs) * 100));
      return `<tr>
        <td class="mono muted">${item.sequence}</td>
        <td class="mono">${escapeHtml(item.stage)}</td>
        <td class="mono muted">${escapeHtml(item.model)}</td>
        <td class="muted">${escapeHtml(item.output_summary)}</td>
        <td style="width:170px">
          <div class="bar-cell">
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
            <span class="mono" style="min-width:44px;text-align:right">${ms} ms</span>
          </div>
        </td>
      </tr>`;
    })
    .join("");
  paneTrace.innerHTML = `
    <table class="data-table">
      <thead><tr><th>#</th><th>Stage</th><th>Engine</th><th>Summary</th><th class="num">Duration</th></tr></thead>
      <tbody>${rows}</tbody>
    </table>`;
}

// ---------------- Analysis Submission ----------------
async function runAnalysis() {
  const query = queryInput.value.trim();
  const files = Array.from(fileInput.files || []);
  if (!query || !files.length) {
    setStatus("Provide a query and at least one raster file.", "warning");
    return;
  }

  runButton.disabled = true;
  runButton.textContent = "Running…";
  setStatus("Validating uploads and executing pipeline…", "neutral");

  try {
    const accepted = await submitAnalysisJob({
      query,
      files,
      imageMetadata: selectedDemo?.metadata || [],
    });
    const statusRes = await getJobStatus(accepted.job_id);
    if (!statusRes?.result) throw new Error("Empty analysis result.");
    currentResult = statusRes.result;

    revokePreviews();
    const displayFiles =
      selectedDemo?.previewFile && files.length === 1 ? [selectedDemo.previewFile] : files;
    previewUrls = displayFiles.map((f) => URL.createObjectURL(f));

    activeLayers = buildLayers(currentResult, previewUrls);
    // Default to change wipe or true color or first overlay
    if (currentResult.task === "change_vqa" && activeLayers.some((l) => l.key === "vis_change_heatmap")) {
      activeLayerKey = "compare";
    } else {
      activeLayerKey = activeLayers[0]?.key || "input";
    }
    renderLayerTabs();
    renderViewportLayer();

    taskBadge.textContent = taskLabel(currentResult.task);
    taskBadge.className = "badge badge-accent";
    modeBadge.textContent = modeLabel(currentResult.analysis_mode);
    modeBadge.className = modeBadgeClass(currentResult.analysis_mode);
    latencyBadge.textContent = currentResult.latency_ms != null ? `${currentResult.latency_ms} ms` : "";

    answerBox.textContent = currentResult.answer;
    renderKpis(currentResult);
    renderEvidenceTable(currentResult.evidence || []);
    renderMetadataTable(currentResult.metadata || []);
    renderTraceTable(currentResult.execution_trace || []);

    const report = await getReport(accepted.job_id).catch(() => null);
    if (report) {
      setReportState(uiState, report);
      viewReportBtn.disabled = false;
      downloadReportBtn.disabled = false;
    }

    if (currentResult.analysis_mode === "unsupported_capability") {
      setLowConfidenceState(uiState, true);
      setStatus("Capability guard refused out-of-scope instance query.", "warning");
    } else {
      setStatus(`Completed in ${currentResult.latency_ms ?? "—"} ms (${(currentResult.visual_outputs || []).length} overlay(s) generated).`, "success");
    }
  } catch (err) {
    setErrorState(uiState, err.message);
    setStatus(err.message || "Analysis failed.", "error");
  } finally {
    runButton.disabled = false;
    runButton.textContent = "Run Analysis";
  }
}

async function loadDemo(name) {
  const demo = getDemo(name);
  if (!demo) return;
  missionItems.forEach((btn) => btn.classList.toggle("is-selected", btn.dataset.demo === name));
  setStatus(`Loading ${demo.label}…`, "neutral");
  try {
    const files = await Promise.all(
      demo.files.map(async ([url, filename]) => {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`Asset missing: ${filename}`);
        const blob = await res.blob();
        return new File([blob], filename, { type: blob.type || "image/png" });
      })
    );
    const previewFile = demo.preview
      ? await (async () => {
          const res = await fetch(demo.preview);
          if (!res.ok) return null;
          const blob = await res.blob();
          return new File([blob], "preview.png", { type: blob.type || "image/png" });
        })()
      : null;

    selectedDemo = { ...demo, previewFile };
    queryInput.value = demo.query;
    const dt = new DataTransfer();
    files.forEach((f) => dt.items.add(f));
    fileInput.files = dt.files;
    renderFileList(files);
    await runAnalysis();
  } catch (err) {
    setStatus(err.message || "Failed to load demo scene.", "error");
  }
}

// Event bindings
missionItems.forEach((btn) => btn.addEventListener("click", () => loadDemo(btn.dataset.demo)));
promptChips.forEach((chip) => {
  chip.addEventListener("click", () => {
    queryInput.value = chip.dataset.prompt;
    queryInput.focus();
  });
});

fileInput.addEventListener("change", () => {
  const files = Array.from(fileInput.files || []);
  selectedDemo = null;
  missionItems.forEach((btn) => btn.classList.remove("is-selected"));
  renderFileList(files);
  if (files.length) {
    setStatus(`${files.length} file(s) staged — click Run Analysis.`, "neutral");
  }
});

["dragenter", "dragover"].forEach((evt) => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.add("is-dragover");
  });
});
["dragleave", "drop"].forEach((evt) => {
  dropzone.addEventListener(evt, (e) => {
    e.preventDefault();
    dropzone.classList.remove("is-dragover");
  });
});
dropzone.addEventListener("drop", (e) => {
  const dropped = Array.from(e.dataTransfer?.files || []).slice(0, 2);
  if (!dropped.length) return;
  const dt = new DataTransfer();
  dropped.forEach((f) => dt.items.add(f));
  fileInput.files = dt.files;
  selectedDemo = null;
  missionItems.forEach((btn) => btn.classList.remove("is-selected"));
  renderFileList(dropped);
  setStatus(`${dropped.length} file(s) dropped — click Run Analysis.`, "neutral");
});

form.addEventListener("submit", (e) => {
  e.preventDefault();
  runAnalysis();
});

resetBtn.addEventListener("click", () => {
  revokePreviews();
  selectedDemo = null;
  currentResult = null;
  activeLayers = [];
  uiState.report = null;
  fileInput.value = "";
  queryInput.value = "";
  renderFileList([]);
  missionItems.forEach((btn) => btn.classList.remove("is-selected"));
  taskBadge.textContent = "IDLE";
  taskBadge.className = "badge badge-neutral";
  modeBadge.textContent = "No active run";
  modeBadge.className = "badge badge-subtle";
  latencyBadge.textContent = "—";
  viewportCoords.textContent = "CRS: — · Res: — · Size: —";
  viewReportBtn.disabled = true;
  downloadReportBtn.disabled = true;
  answerBox.textContent = "Select a mission or upload 1–2 satellite images to run deterministic geospatial analysis with structured evidence and visual overlays.";
  renderLayerTabs();
  renderViewportLayer();
  renderEvidenceTable([]);
  renderMetadataTable([]);
  renderTraceTable([]);
  kpiStrip.innerHTML = [
    ["Metric 1", "—"],
    ["Metric 2", "—"],
    ["Metric 3", "—"],
    ["Confidence", "—"],
  ]
    .map(([l, v]) => `<div class="kpi-tile"><span class="kpi-label">${l}</span><span class="kpi-value">${v}</span></div>`)
    .join("");
  setStatus("Workspace reset.", "neutral");
});

viewReportBtn.addEventListener("click", () => {
  if (!uiState.report) return;
  reportContent.textContent = JSON.stringify(uiState.report, null, 2);
  reportDialog.showModal();
});
closeReportBtn.addEventListener("click", () => reportDialog.close());

downloadReportBtn.addEventListener("click", () => {
  if (!uiState.report) return;
  const blob = new Blob([JSON.stringify(uiState.report, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "satquery-report.json";
  a.click();
  URL.revokeObjectURL(url);
});

// ---------------- Benchmarks View ----------------
let benchmarksLoaded = false;
async function loadBenchmarksView() {
  if (benchmarksLoaded) return;
  const data = await fetchBenchmarks().catch(() => null);
  if (!data) {
    document.getElementById("bench-routing").innerHTML = '<div class="empty-table">No benchmark results found. Run <code>python -m evaluation.run_benchmarks</code>.</div>';
    return;
  }
  benchmarksLoaded = true;
  document.getElementById("bench-timestamp").textContent = `Measured: ${new Date(data.generated_at).toLocaleString()}`;

  const scl = data.sentinel2_scl_validation?.clear_sky_water_metrics || {};
  const guard = data.capability_guard || {};
  document.getElementById("bench-summary-kpis").innerHTML = [
    {
      label: "Queries Benchmarked",
      val: (data.routing?.total_queries_evaluated ?? 0).toLocaleString(),
      sub: "CDVQA + VRSBench + SAR suite",
    },
    {
      label: "Task Router Accuracy",
      val: formatPercent(data.routing?.overall_accuracy, 2),
      sub: `Macro avg ${formatPercent(data.routing?.macro_accuracy, 2)}`,
    },
    {
      label: "S2 Water Detection F1",
      val: scl.f1 != null ? scl.f1.toFixed(3) : "—",
      sub: `IoU ${scl.iou?.toFixed(3) ?? "—"} vs ESA SCL`,
    },
    {
      label: "Guard Refusal F1",
      val: guard.f1 != null ? guard.f1.toFixed(3) : "—",
      sub: `FRR ${formatPercent(guard.false_refusal_rate, 2)}`,
    },
  ]
    .map(
      (c) => `<div class="summary-card">
        <div class="summary-card-label">${escapeHtml(c.label)}</div>
        <div class="summary-card-val">${escapeHtml(c.val)}</div>
        <div class="summary-card-sub">${escapeHtml(c.sub)}</div>
      </div>`
    )
    .join("");

  // Routing table
  const rRows = (data.routing?.suites || [])
    .map((s) => {
      const pct = Math.round((s.accuracy || 0) * 100);
      return `<tr>
        <td>${escapeHtml(s.dataset)}</td>
        <td class="num muted">${s.samples.toLocaleString()}</td>
        <td style="width:180px">
          <div class="bar-cell">
            <div class="bar-track"><div class="bar-fill green" style="width:${pct}%"></div></div>
            <span class="mono" style="min-width:48px;text-align:right">${(s.accuracy * 100).toFixed(1)}%</span>
          </div>
        </td>
        <td class="num muted">${s.avg_latency_us.toFixed(1)} µs</td>
      </tr>`;
    })
    .join("");
  document.getElementById("bench-routing").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Dataset</th><th class="num">Queries</th><th>Accuracy</th><th class="num">Avg Latency</th></tr></thead>
      <tbody>${rRows}</tbody>
    </table>`;

  // Sentinel-2 SCL table
  const sclBlock = data.sentinel2_scl_validation;
  if (sclBlock?.available) {
    const cm = sclBlock.clear_sky_water_metrics;
    document.getElementById("bench-scl").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Metric</th><th class="num">Clear-Sky</th><th class="num">All Pixels</th></tr></thead>
        <tbody>
          <tr><td>Precision</td><td class="num">${cm.precision.toFixed(4)}</td><td class="num muted">${sclBlock.all_pixels_water_metrics.precision.toFixed(4)}</td></tr>
          <tr><td>Recall</td><td class="num">${cm.recall.toFixed(4)}</td><td class="num muted">${sclBlock.all_pixels_water_metrics.recall.toFixed(4)}</td></tr>
          <tr><td>F1 Score</td><td class="num"><strong>${cm.f1.toFixed(4)}</strong></td><td class="num muted">${sclBlock.all_pixels_water_metrics.f1.toFixed(4)}</td></tr>
          <tr><td>IoU (Jaccard)</td><td class="num">${cm.iou.toFixed(4)}</td><td class="num muted">${sclBlock.all_pixels_water_metrics.iou.toFixed(4)}</td></tr>
          <tr><td>Pixel Accuracy</td><td class="num">${cm.accuracy.toFixed(4)}</td><td class="num muted">${sclBlock.all_pixels_water_metrics.accuracy.toFixed(4)}</td></tr>
        </tbody>
      </table>
      <div class="confusion-grid">
        <div class="cm-cell"><div class="cm-label">TP</div><div class="cm-val">${cm.tp.toLocaleString()}</div></div>
        <div class="cm-cell"><div class="cm-label">FP</div><div class="cm-val">${cm.fp.toLocaleString()}</div></div>
        <div class="cm-cell"><div class="cm-label">FN</div><div class="cm-val">${cm.fn.toLocaleString()}</div></div>
        <div class="cm-cell"><div class="cm-label">TN</div><div class="cm-val">${cm.tn.toLocaleString()}</div></div>
      </div>
      <div class="card-note">${escapeHtml(sclBlock.scene)} · ${escapeHtml(sclBlock.rule)} · ${sclBlock.clear_sky_pixels.toLocaleString()} clear-sky px</div>`;
  }

  // Guard table
  if (guard?.available) {
    document.getElementById("bench-guard").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Metric</th><th class="num">Value</th></tr></thead>
        <tbody>
          <tr><td>Refusal Precision</td><td class="num">${guard.precision.toFixed(4)}</td></tr>
          <tr><td>Refusal Recall</td><td class="num">${guard.recall.toFixed(4)}</td></tr>
          <tr><td>F1 Score</td><td class="num"><strong>${guard.f1.toFixed(4)}</strong></td></tr>
          <tr><td>False Refusal Rate</td><td class="num">${(guard.false_refusal_rate * 100).toFixed(2)}%</td></tr>
          <tr><td>Overall Accuracy</td><td class="num">${guard.accuracy.toFixed(4)}</td></tr>
        </tbody>
      </table>
      <div class="card-note">${guard.refuse_samples.toLocaleString()} VRSBench quantity (counting) vs ${guard.allow_samples.toLocaleString()} scene/color/urban-rural queries.</div>`;
  }

  // API Latency table
  const workflows = data.api_latency?.workflows || [];
  const maxP95 = Math.max(1, ...workflows.map((w) => w.p95_ms));
  const lRows = workflows
    .map((w) => {
      const pct = Math.max(4, Math.round((w.p95_ms / maxP95) * 100));
      return `<tr>
        <td>${escapeHtml(w.workflow)}</td>
        <td class="num">${w.mean_ms.toFixed(1)} ms</td>
        <td class="num muted">${w.p50_ms.toFixed(1)} ms</td>
        <td style="width:160px">
          <div class="bar-cell">
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
            <span class="mono" style="min-width:52px;text-align:right">${w.p95_ms.toFixed(1)}</span>
          </div>
        </td>
      </tr>`;
    })
    .join("");
  document.getElementById("bench-latency").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Workflow</th><th class="num">Mean</th><th class="num">p50</th><th class="num">p95 (ms)</th></tr></thead>
      <tbody>${lRows}</tbody>
    </table>
    <div class="card-note">${escapeHtml(data.api_latency?.environment || "")} · ${data.api_latency?.iterations_per_workflow || 0} iterations each.</div>`;

  // Spectral Adapter
  const ad = data.spectral_adapter || {};
  if (ad.model_name) {
    document.getElementById("bench-adapter").innerHTML = `
      <table class="data-table">
        <thead><tr><th>Model</th><th>Method</th><th class="num">Features</th><th class="num">Train / Val</th><th class="num">Top-1 Acc</th><th class="num">Element Acc</th><th class="num">Macro-F1</th><th class="num">Majority Base</th></tr></thead>
        <tbody>
          <tr>
            <td class="mono">${escapeHtml(ad.model_name)}</td>
            <td class="muted">${escapeHtml(ad.method)}</td>
            <td class="num">${ad.feature_dim}</td>
            <td class="num">${ad.train_examples} / ${ad.validation_examples}</td>
            <td class="num"><strong>${(ad.validation_top1_accuracy * 100).toFixed(1)}%</strong></td>
            <td class="num">${(ad.validation_element_accuracy * 100).toFixed(1)}%</td>
            <td class="num">${ad.validation_macro_f1.toFixed(3)}</td>
            <td class="num muted">${(ad.majority_baseline_top1 * 100).toFixed(1)}%</td>
          </tr>
        </tbody>
      </table>
      <div class="card-note">${escapeHtml(ad.note || "")}</div>`;
  }
}

// ---------------- Model Registry View ----------------
let modelsLoaded = false;
async function loadModelsView() {
  if (modelsLoaded) return;
  const ready = await readyCheck().catch(() => null);
  if (!ready) return;
  modelsLoaded = true;
  const models = ready.models || [];
  const tools = ready.tools || [];
  document.getElementById("model-count-tag").textContent = `${models.length} entries`;
  document.getElementById("tool-count-tag").textContent = `${tools.length} tools`;

  const mRows = models
    .map((m) => {
      const badgeCls = m.status === "ready" ? "badge-green" : m.status === "planned_external" ? "badge-subtle" : "badge-amber";
      return `<tr>
        <td class="mono"><strong>${escapeHtml(m.name)}</strong></td>
        <td><span class="badge ${badgeCls}">${escapeHtml(m.status)}</span></td>
        <td class="mono muted">${escapeHtml(m.version)}</td>
        <td class="muted">${escapeHtml(m.task || "—")}</td>
        <td class="muted">${escapeHtml(m.modality || "—")}</td>
        <td class="mono muted">${escapeHtml(m.checkpoint || "—")}</td>
      </tr>`;
    })
    .join("");
  document.getElementById("models-table-wrap").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Model</th><th>Status</th><th>Version</th><th>Task</th><th>Modality</th><th>Checkpoint</th></tr></thead>
      <tbody>${mRows}</tbody>
    </table>`;

  const tRows = tools
    .map(
      (t) => `<tr>
        <td class="mono"><strong>${escapeHtml(t.name)}</strong></td>
        <td class="mono muted">${escapeHtml(t.kind || "—")}</td>
        <td class="mono muted">${escapeHtml(t.version)}</td>
        <td class="muted">${escapeHtml(t.description || "")}</td>
      </tr>`
    )
    .join("");
  document.getElementById("tools-table-wrap").innerHTML = `
    <table class="data-table">
      <thead><tr><th>Tool</th><th>Kind</th><th>Version</th><th>Description</th></tr></thead>
      <tbody>${tRows}</tbody>
    </table>`;
}

// ---------------- Init ----------------
async function initialize() {
  try {
    const [health, ready] = await Promise.all([healthCheck(), readyCheck()]);
    if (health?.status === "ok" && ready?.status === "ready") {
      healthDot.className = "health-dot online";
      systemStatus.textContent = `API ONLINE · v${health.version || "1.0.0"}`;
    } else {
      healthDot.className = "health-dot offline";
      systemStatus.textContent = "API DEGRADED";
    }
  } catch {
    healthDot.className = "health-dot offline";
    systemStatus.textContent = "API OFFLINE";
  }
}

initialize();
