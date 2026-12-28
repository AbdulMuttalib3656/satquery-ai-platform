export function resolveViewMode(task = "vqa") {
  if (task === "change_vqa") return "bi-temporal";
  if (task === "optical_sar_analysis") return "multimodal";
  return "single-image";
}

export function buildViewerCards(task = "vqa", imageUrls = []) {
  const mode = resolveViewMode(task);
  const labels = {
    "single-image": ["Input image", "Analysis detail"],
    "bi-temporal": ["T1", "T2"],
    "multimodal": ["Optical", "Radar / SAR"],
  };

  return labels[mode].map((label, index) => {
    const image = imageUrls[index];
    const fallback = mode === "single-image" ? "No layer" : mode === "bi-temporal" ? `Temporal ${index === 0 ? "T1" : "T2"}` : `${label} input`;
    return `<div class="viewer-card"><h3>${label}</h3><div class="image-placeholder">${image ? `<img class="image-preview" src="${image}" alt="${label}" />` : fallback}</div></div>`;
  }).join("");
}

export function formatBytes(bytes) {
  if (bytes == null || !Number.isFinite(bytes)) return "—";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatPercent(value, digits = 1) {
  if (value == null || !Number.isFinite(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}
