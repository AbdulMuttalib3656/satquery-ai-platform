import {
  createMockJobAccepted,
  createMockJobResult,
  createMockReport,
  mockHealth,
  mockReady,
} from "../mocks.js";

const API_BASE_URL =
  typeof window !== "undefined" && window.location && window.location.protocol.startsWith("http")
    ? window.location.port === "8080"
      ? "http://127.0.0.1:8000/api/v1"
      : `${window.location.origin}/api/v1`
    : "http://127.0.0.1:8000/api/v1";

export function resolveArtifactUrl(uri) {
  if (!uri) return "";
  if (/^https?:\/\//.test(uri) || uri.startsWith("blob:") || uri.startsWith("data:")) return uri;
  if (typeof window !== "undefined" && window.location && window.location.port === "8080") {
    return `http://127.0.0.1:8000${uri}`;
  }
  return uri;
}

async function withFallback(promiseFactory, fallbackValue) {
  try {
    return await promiseFactory();
  } catch (error) {
    if (typeof window === "undefined" || !error?.status) {
      return fallbackValue;
    }
    throw error;
  }
}

function buildFormData({ query, files, imageMetadata = [] }) {
  const formData = new FormData();
  const images = files.map((file, index) => ({
    client_id: `upload_${index + 1}`,
    modality: imageMetadata[index]?.modality || (/sar/i.test(file.name) ? "sar" : "optical"),
    acquisition_time: imageMetadata[index]?.acquisition_time || null,
    filename: file.name,
    source: imageMetadata[index]?.source || null,
  }));
  formData.append("request", JSON.stringify({ query, images, options: { include_report: true } }));
  files.forEach((file) => formData.append("files", file));
  return formData;
}

export async function healthCheck() {
  return withFallback(async () => {
    if (typeof fetch !== "function") throw new Error("Fetch unavailable");
    const response = await fetch(`${API_BASE_URL}/health/live`);
    if (!response.ok) {
      const error = new Error("Health check failed");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  }, mockHealth);
}

export async function readyCheck() {
  return withFallback(async () => {
    if (typeof fetch !== "function") throw new Error("Fetch unavailable");
    const response = await fetch(`${API_BASE_URL}/health/ready`);
    if (!response.ok) {
      const error = new Error("Readiness check failed");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  }, mockReady);
}

export async function fetchBenchmarks() {
  if (typeof fetch !== "function") return null;
  const response = await fetch(`${API_BASE_URL}/benchmarks`);
  if (!response.ok) return null;
  return await response.json();
}

export async function submitAnalysisJob({ query, files, imageMetadata = [] }) {
  const safeQuery = typeof query === "string" ? query.trim() : "";
  if (!safeQuery || !Array.isArray(files) || files.length === 0) {
    throw new Error("Provide a query and at least one image file.");
  }

  return withFallback(async () => {
    if (typeof fetch !== "function") throw new Error("Fetch unavailable");
    const formData = buildFormData({ query, files, imageMetadata });
    const response = await fetch(`${API_BASE_URL}/analysis/jobs`, {
      method: "POST",
      body: formData,
    });
    if (!response.ok) {
      let detailMsg = "Submission failed";
      try {
        const body = await response.json();
        detailMsg = body?.detail?.error?.message || body?.detail || detailMsg;
      } catch {
        // ignore JSON parse failure
      }
      const error = new Error(detailMsg);
      error.status = response.status;
      throw error;
    }
    return await response.json();
  }, createMockJobAccepted());
}

export async function getJobStatus(jobId) {
  if (typeof window === "undefined") {
    return createMockJobResult(jobId);
  }
  return withFallback(async () => {
    if (typeof fetch !== "function") throw new Error("Fetch unavailable");
    const response = await fetch(`${API_BASE_URL}/analysis/jobs/${encodeURIComponent(jobId)}`);
    if (!response.ok) {
      const error = new Error("Job status failed");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  }, createMockJobResult(jobId));
}

export async function getReport(jobId) {
  if (typeof window === "undefined") {
    return createMockReport(jobId);
  }
  return withFallback(async () => {
    if (typeof fetch !== "function") throw new Error("Fetch unavailable");
    const response = await fetch(`${API_BASE_URL}/analysis/jobs/${encodeURIComponent(jobId)}/report`);
    if (!response.ok) {
      const error = new Error("Report fetch failed");
      error.status = response.status;
      throw error;
    }
    return await response.json();
  }, createMockReport(jobId));
}
